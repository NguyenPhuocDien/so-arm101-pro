"""Boundary (hard-stop) homing for the SO-ARM101 Pro Follower (12V).

Every joint is driven slowly, with a soft torque limit, toward one known boundary
until it stalls. The tick where it stalls becomes a repeatable synchronisation
reference, independent of whatever pose the arm was left in.

Why it helps after calibration problems:
- It does not depend on the recorded homing offset or on where the arm was left.
- The stop tick is saved. The next run compares against it and reports drift
  (half-turn / one-turn jumps, moved horn, changed calibration).
- Each stop is labelled "co khi" (a real mechanical stop) or "eeprom" (the servo's own
  position limit clamped it). An "eeprom" label means the limit register is too narrow:
  unlock it first (Tu kiem tra 6 khop -> mo khoa EEPROM), then run again.

Safety rules baked in:
- Follower 12V only (refuses anything below 9 V on servo 1).
- Torque limit lowered in RAM only (nothing is written to EEPROM).
- Stall = commanded tick runs ahead of measured tick by > STALL_LAG_TICKS, so the
  commanded target never leads by more than a few degrees.
- Joints are swept one at a time (wrist, elbow, shoulder, then gripper), at ~14 deg/s.
- A joint with direction 0 is never driven (wrist_flex / pan / roll by default,
  because their stop direction has not been confirmed on this arm).
- On abort (E-STOP) nothing is written back, so torque stays released.

CLI (Web Studio must not hold the port):
  python scripts/so101_boundary_sync.py --port COM13 --plan
  python scripts/so101_boundary_sync.py --port COM13 --run [--rebase]
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Callable

from feetech_raw_driver import FeetechRawBus
from so101_rs4_check import (
    ADDR_MAX_LIMIT,
    ADDR_MIN_LIMIT,
    JOINT_LABELS_VI,
    JOINT_NAMES,
    TICKS_PER_DEG,
    _read_u16,
    _set_sram_torque_limit,
)

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "mcp_server" / "config.json"

# +1 = tick increases, -1 = tick decreases, 0 = do not drive this joint.
# Evidence from the live probes on this arm (factory frame, rest pose at ~tick 2048):
#   shoulder_lift: rest stop is on the low side   -> -1
#   elbow_flex   : rest stop is on the high side  -> +1 (hit the stop at +3 deg, load saturated)
#   gripper      : closing increases the angle    -> +1
# wrist_flex / shoulder_pan / wrist_roll are 0 until the stop direction is confirmed.
DEFAULT_DIRECTIONS: dict[str, int] = {
    "wrist_flex": 0,
    "elbow_flex": 1,
    "shoulder_lift": -1,
    "shoulder_pan": 0,
    "wrist_roll": 0,
    "gripper": 1,
}
SWEEP_ORDER = ["wrist_flex", "elbow_flex", "shoulder_lift", "shoulder_pan", "wrist_roll", "gripper"]

TORQUE_BODY = 320      # 32 % of full torque, RAM only
TORQUE_GRIPPER = 220   # 22 %, the gripper burns out first
SPEED_DPS = 14.0
HZ = 25
MAX_TRAVEL_DEG = 125.0
STALL_LAG_TICKS = 45   # about 4 degrees behind the command
STALL_HITS = 3
BACK_OFF_DEG = 2.0
EEPROM_EDGE_TOLERANCE = 14
DRIFT_WARN_TICKS = 25


def _guard(lock: Any):
    return lock if lock is not None else contextlib.nullcontext()


def _direction_text(direction: int) -> str:
    return {1: "tăng tick", -1: "giảm tick", 0: "không chạy"}[direction]


def _read_all(bus: FeetechRawBus) -> dict[str, dict[str, Any]]:
    states: dict[str, dict[str, Any]] = {}
    for sid, name in enumerate(JOINT_NAMES, start=1):
        st = bus.read_servo_state(sid)
        if st is None:
            raise RuntimeError(f"Không đọc được servo J{sid} ({name}) trên {bus.port}.")
        states[name] = st
    return states


def _require_follower(states: dict[str, dict[str, Any]], port: str) -> float:
    avg_v = sum(float(s["voltage_v"]) for s in states.values()) / len(states)
    if avg_v < 9.0:
        raise RuntimeError(f"Điện áp {avg_v:.1f}V trên {port} thấp hơn 9V — đây không phải Follower 12V.")
    return round(avg_v, 2)


def normalise_directions(directions: dict[str, int] | None) -> dict[str, int]:
    merged = {**DEFAULT_DIRECTIONS, **(directions or {})}
    return {name: (1 if merged.get(name, 0) > 0 else -1 if merged.get(name, 0) < 0 else 0) for name in JOINT_NAMES}


def plan_boundary_sync(
    bus: FeetechRawBus,
    directions: dict[str, int] | None = None,
    previous: dict[str, Any] | None = None,
    lock: Any = None,
) -> dict[str, Any]:
    """Read-only preview: what would be driven, in which direction, and how far the edge is."""
    dirs = normalise_directions(directions)
    with _guard(lock):
        states = _read_all(bus)
        avg_v = _require_follower(states, bus.port)
        limits = {
            name: (_read_u16(bus, sid, ADDR_MIN_LIMIT) or 0, _read_u16(bus, sid, ADDR_MAX_LIMIT) or 4095)
            for sid, name in enumerate(JOINT_NAMES, start=1)
        }
    saved = (previous or {}).get("stops", {})
    rows = []
    for name in SWEEP_ORDER:
        pos = int(states[name]["pos_ticks"])
        lo, hi = limits[name]
        d = dirs[name]
        edge = hi if d > 0 else lo if d < 0 else None
        rows.append(
            {
                "joint": name,
                "label": JOINT_LABELS_VI[name],
                "direction": d,
                "direction_text": _direction_text(d),
                "pos_ticks": pos,
                "eeprom_min": lo,
                "eeprom_max": hi,
                "edge_distance_deg": round(abs(edge - pos) / TICKS_PER_DEG, 1) if edge is not None else None,
                "saved_stop_tick": saved.get(name, {}).get("tick"),
                "will_sweep": d != 0,
            }
        )
    return {"port": bus.port, "avg_voltage_v": avg_v, "joints": rows, "has_reference": bool(saved)}


def _sweep_joint(
    bus: FeetechRawBus,
    sid: int,
    name: str,
    direction: int,
    start_tick: int,
    eeprom: tuple[int, int],
    *,
    lock: Any,
    abort: Callable[[], bool] | None,
    hz: int,
    speed_dps: float,
) -> dict[str, Any]:
    step = direction * speed_dps * TICKS_PER_DEG / hz
    max_ticks = MAX_TRAVEL_DEG * TICKS_PER_DEG
    period = 1.0 / hz
    cmd = float(start_tick)
    travel = 0.0
    hits = 0
    fails = 0
    stop_tick: int | None = None
    problem = ""
    next_t = time.perf_counter()

    while True:
        if abort is not None and abort():
            return {"aborted": True}
        cmd += step
        travel += abs(step)
        if not 40 <= cmd <= 4055:
            problem = "Chạm mép vòng encoder 0/4095 mà chưa gặp cữ — dừng để tránh nhảy một vòng."
            break
        if travel > max_ticks:
            problem = f"Đã đi {MAX_TRAVEL_DEG:.0f}° mà chưa gặp cữ — kiểm tra chiều quay hoặc dây."
            break
        with _guard(lock):
            # Re-check under the lock: an E-STOP may have released torque while we waited for it
            if abort is not None and abort():
                return {"aborted": True}
            bus.write_goal_position_ticks(sid, int(round(cmd)))
            st = bus.read_servo_state(sid)
        if st is None:
            fails += 1
            if fails >= 4:
                problem = "Mất tín hiệu servo khi đang tìm biên."
                break
            continue
        pos = int(st["pos_ticks"])
        lag = (cmd - pos) * direction
        hits = hits + 1 if lag > STALL_LAG_TICKS else 0
        if hits >= STALL_HITS:
            stop_tick = pos
            break
        next_t += period
        delay = next_t - time.perf_counter()
        if delay > 0:
            time.sleep(delay)

    if stop_tick is None:
        with _guard(lock):
            if abort is not None and abort():
                return {"aborted": True}
            st = bus.read_servo_state(sid)
            if st is not None:
                bus.write_goal_position_ticks(sid, int(st["pos_ticks"]))
        return {"ok": False, "message": problem, "travel_deg": round(travel / TICKS_PER_DEG, 1)}

    back_off = int(round(BACK_OFF_DEG * TICKS_PER_DEG))
    hold_goal = max(0, min(4095, stop_tick - direction * back_off))
    with _guard(lock):
        if abort is not None and abort():
            return {"aborted": True}
        bus.write_goal_position_ticks(sid, hold_goal)
    time.sleep(0.3)
    with _guard(lock):
        st = bus.read_servo_state(sid)
    hold_tick = int(st["pos_ticks"]) if st else hold_goal

    lo, hi = eeprom
    edge = hi if direction > 0 else lo
    stop_type = "eeprom" if abs(stop_tick - edge) <= EEPROM_EDGE_TOLERANCE else "mechanical"
    return {
        "ok": True,
        "stop_tick": stop_tick,
        "hold_tick": hold_tick,
        "travel_deg": round(travel / TICKS_PER_DEG, 1),
        "stop_type": stop_type,
    }


def run_boundary_sync(
    bus: FeetechRawBus,
    directions: dict[str, int] | None = None,
    previous: dict[str, Any] | None = None,
    *,
    lock: Any = None,
    abort: Callable[[], bool] | None = None,
    progress: Callable[[str], None] | None = None,
    hz: int = HZ,
    speed_dps: float = SPEED_DPS,
) -> dict[str, Any]:
    dirs = normalise_directions(directions)
    saved = (previous or {}).get("stops", {})
    say = progress or (lambda _text: None)

    with _guard(lock):
        states = _read_all(bus)
        avg_v = _require_follower(states, bus.port)
        start = {name: int(states[name]["pos_ticks"]) for name in JOINT_NAMES}
        for name in JOINT_NAMES:
            if not 0 <= start[name] <= 4095:
                raise RuntimeError(
                    f"{JOINT_LABELS_VI[name]} đang báo vị trí ngoài 1 vòng (tick={start[name]}) — "
                    "tắt/bật lại nguồn servo rồi thử lại."
                )
        limits = {
            name: (_read_u16(bus, sid, ADDR_MIN_LIMIT) or 0, _read_u16(bus, sid, ADDR_MAX_LIMIT) or 4095)
            for sid, name in enumerate(JOINT_NAMES, start=1)
        }
        aborted = abort is not None and abort()
        if not aborted:
            for sid, name in enumerate(JOINT_NAMES, start=1):
                _set_sram_torque_limit(bus, sid, TORQUE_GRIPPER if name == "gripper" else TORQUE_BODY)
                bus.write_goal_position_ticks(sid, start[name])
    time.sleep(0.25)

    results: list[dict[str, Any]] = []
    hold: dict[str, int | None] = dict(start)
    failed = False

    try:
        for name in SWEEP_ORDER:
            if aborted:
                break
            sid = JOINT_NAMES.index(name) + 1
            d = dirs[name]
            row: dict[str, Any] = {
                "joint": name,
                "label": JOINT_LABELS_VI[name],
                "direction": d,
                "direction_text": _direction_text(d),
                "start_tick": start[name],
                "eeprom_min": limits[name][0],
                "eeprom_max": limits[name][1],
            }
            if d == 0:
                row.update(grade="skip", grade_text="BỎ QUA", summary="Chưa cấu hình chiều tìm biên cho khớp này.")
                results.append(row)
                continue
            if failed:
                row.update(grade="skip", grade_text="BỎ QUA", summary="Dừng vì khớp trước chưa tìm được biên.")
                results.append(row)
                continue

            say(f"Đang tìm biên {JOINT_LABELS_VI[name]} ({_direction_text(d)})…")
            hold[name] = None  # moving: until the stop is found, only the live position is safe to hold
            res = _sweep_joint(
                bus, sid, name, d, start[name], limits[name], lock=lock, abort=abort, hz=hz, speed_dps=speed_dps
            )
            if res.get("aborted"):
                aborted = True
                break
            if not res["ok"]:
                failed = True
                row.update(grade="fail", grade_text="LỖI", summary=res["message"], travel_deg=res["travel_deg"])
                results.append(row)
                continue

            hold[name] = res["hold_tick"]
            row.update(
                stop_tick=res["stop_tick"],
                hold_tick=res["hold_tick"],
                travel_deg=res["travel_deg"],
                stop_type=res["stop_type"],
            )
            notes: list[str] = []
            grade = "pass"
            if res["stop_type"] == "eeprom":
                grade = "warn"
                notes.append("Dừng ở giới hạn EEPROM của servo, chưa phải cữ cơ khí — hãy mở khóa EEPROM rồi chạy lại.")
            else:
                notes.append("Đã chạm cữ cơ khí.")
            prev_tick = saved.get(name, {}).get("tick")
            if prev_tick is not None:
                drift = res["stop_tick"] - int(prev_tick)
                row["drift_ticks"] = drift
                if abs(abs(drift) - 4096) < 120:
                    grade = "fail"
                    notes.append("Lệch đúng một vòng so với mốc đã lưu.")
                elif abs(drift) > DRIFT_WARN_TICKS:
                    grade = "warn" if grade == "pass" else grade
                    notes.append(f"Lệch {drift:+d} tick so với mốc đã lưu (≈{drift / TICKS_PER_DEG:+.1f}°).")
                else:
                    notes.append(f"Khớp mốc đã lưu (lệch {drift:+d} tick).")
            row.update(
                grade=grade,
                grade_text={"pass": "ĐẠT", "warn": "CẢNH BÁO", "fail": "LỖI"}[grade],
                summary=" ".join(notes),
            )
            results.append(row)
    finally:
        with _guard(lock):
            aborted = aborted or (abort is not None and abort())
            try:
                if not aborted:
                    for sid, name in enumerate(JOINT_NAMES, start=1):
                        goal = hold[name]
                        if goal is None:
                            # Sweep failed or was interrupted: hold here, never snap back to the start tick
                            st = bus.read_servo_state(sid)
                            if st is None:
                                continue
                            goal = int(st["pos_ticks"])
                        bus.write_goal_position_ticks(sid, goal)
            finally:
                for sid, name in enumerate(JOINT_NAMES, start=1):
                    _set_sram_torque_limit(bus, sid, 500 if name == "gripper" else 1000)
        say("")

    graded = [r["grade"] for r in results if r["grade"] != "skip"]
    if aborted:
        overall = "aborted"
    elif "fail" in graded or not graded:
        overall = "fail"
    elif "warn" in graded:
        overall = "warn"
    else:
        overall = "pass"
    return {
        "port": bus.port,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "avg_voltage_v": avg_v,
        "overall": overall,
        "aborted": aborted,
        "directions": dirs,
        "joints": results,
    }


def build_reference(result: dict[str, Any], usb_serial_number: str | None) -> dict[str, Any]:
    return {
        "usb_serial_number": usb_serial_number,
        "recorded_at": result["timestamp"],
        "directions": result["directions"],
        "stops": {
            r["joint"]: {"tick": r["stop_tick"], "type": r["stop_type"], "direction": r["direction"]}
            for r in result["joints"]
            if "stop_tick" in r
        },
    }


def save_reference(reference: dict[str, Any]) -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    cfg["boundary_reference"] = reference
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_PATH.parent, delete=False) as f:
        pending = Path(f.name)
        try:
            json.dump(cfg, f, indent=2)
            f.close()
            pending.replace(CONFIG_PATH)
        finally:
            pending.unlink(missing_ok=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # cp1252 khi chuyển hướng ra file sẽ lỗi giữa chừng
    ap = argparse.ArgumentParser(description="SO-ARM101 Pro: tìm biên (cữ chặn) để đồng bộ Follower")
    ap.add_argument("--port", default="COM13", help="Cổng COM của Follower 12V")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="Chỉ đọc, không chuyển động")
    mode.add_argument("--run", action="store_true", help="Chạy tìm biên (tay sẽ tự chuyển động)")
    ap.add_argument("--rebase", action="store_true", help="Ghi đè mốc biên đã lưu")
    args = ap.parse_args()

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    previous = cfg.get("boundary_reference")
    directions = (cfg.get("boundary_sync") or {}).get("directions")

    bus = FeetechRawBus(args.port)
    bus.connect()
    try:
        if args.plan:
            plan = plan_boundary_sync(bus, directions, previous)
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return
        result = run_boundary_sync(bus, directions, previous, progress=lambda t: t and print(t))
    finally:
        bus.disconnect()

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["overall"] in ("pass", "warn") and (args.rebase or not previous):
        import serial.tools.list_ports

        serial_number = next((p.serial_number for p in serial.tools.list_ports.comports() if p.device == args.port), None)
        save_reference(build_reference(result, serial_number))
        print("Đã lưu mốc biên vào mcp_server/config.json")
    elif previous:
        print("Giữ nguyên mốc biên cũ (thêm --rebase để ghi đè).")


if __name__ == "__main__":
    main()

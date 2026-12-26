"""DJI RS3/RS4-Style Automatic 6-Joint Self-Test & Balance Checker for SO-ARM101 Pro.

Automatically separates Hardware vs. Mechanical vs. EEPROM/Calibration issues across
all 6 STS3215 joints without requiring manual ruler measurements:
1. Static Bus & Encoder Health: 40 rapid reads/joint -> packet loss, encoder jitter,
   voltage role check (12V Follower vs 5V Leader), temperature, hardware status flags,
   and clamped EEPROM limit detection (`ADDR 9..11`).
2. Optional EEPROM Limit Unlocker (`--unlock-limits`): restores full `0..4095` travel
   if a previous partial calibration locked a joint to a tiny window.
3. Active Soft-Torque Micro-Sweep & Balance Test (12V Follower only; auto-skipped on 5V Leader):
   - Caps volatile SRAM `Torque_Limit` (`ADDR 48`) to 26% (`260/1000`) for feather-soft safety.
   - Measures static gravity hold load (%) & current (mA) -> Gimbal Balance Grade.
   - Gently nudges each joint `±8 deg` (`91 ticks`, automatically picking unobstructed direction
     within limits), checks tracking response, then returns to exact start tick to measure
     mechanical backlash / horn play (`return_err_deg`).
   - Restores normal `Torque_Limit` and locks cleanly back at the initial pose.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from pathlib import Path
from typing import Any

from feetech_raw_driver import (
    ADDR_GOAL_POSITION,
    ADDR_PRESENT_POSITION,
    ADDR_TORQUE_ENABLE,
    FeetechRawBus,
    INST_READ,
    INST_WRITE,
    _decode_signed_mag,
)

JOINT_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]
JOINT_LABELS_VI = {
    "shoulder_pan": "J1 Xoay đế",
    "shoulder_lift": "J2 Nâng vai",
    "elbow_flex": "J3 Gập khuỷu",
    "wrist_flex": "J4 Gập cổ tay",
    "wrist_roll": "J5 Xoay cổ tay",
    "gripper": "J6 Ngàm kẹp",
}

ADDR_MIN_LIMIT = 9       # 2B EEPROM
ADDR_MAX_LIMIT = 11      # 2B EEPROM
ADDR_PHASE = 18          # 1B EEPROM
ADDR_HOMING_OFFSET = 31  # 2B EEPROM (signed bit 11)
ADDR_MODE = 33           # 1B EEPROM
ADDR_TORQUE_LIMIT = 48   # 2B SRAM (0..1000, volatile!)
ADDR_EEPROM_LOCK = 55    # 1B SRAM
ADDR_STATUS = 65         # 1B SRAM

TICKS_PER_DEG = 4096.0 / 360.0


def _read_u8(bus: FeetechRawBus, sid: int, addr: int) -> int | None:
    d = bus._transact(sid, INST_READ, bytes([addr, 1]), expect_len=1)
    return d[0] if d else None


def _read_u16(bus: FeetechRawBus, sid: int, addr: int) -> int | None:
    d = bus._transact(sid, INST_READ, bytes([addr, 2]), expect_len=2)
    return struct.unpack("<H", d)[0] if d else None


def _set_sram_torque_limit(bus: FeetechRawBus, sid: int, limit_0_1000: int) -> None:
    lim = max(50, min(1000, int(limit_0_1000)))
    bus._transact(sid, INST_WRITE, bytes([ADDR_TORQUE_LIMIT]) + struct.pack("<H", lim))


def _unlock_servo_eeprom_limits(bus: FeetechRawBus, sid: int, phase: int | None = None) -> None:
    bus.set_torque(sid, False)
    try:
        bus._transact(sid, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 0]))
        time.sleep(0.01)
        bus._transact(sid, INST_WRITE, bytes([ADDR_MIN_LIMIT]) + struct.pack("<HH", 0, 4095))
        time.sleep(0.015)
        if phase is not None and (phase & 0x10):
            bus._transact(sid, INST_WRITE, bytes([ADDR_PHASE, phase & ~0x10]))
            time.sleep(0.015)
    finally:
        bus._transact(sid, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 1]))
        time.sleep(0.01)


def _smooth_ticks(bus: FeetechRawBus, sid: int, start_t: int, goal_t: int, duration_s: float = 0.42, steps: int = 12) -> None:
    dt = duration_s / steps
    for i in range(1, steps + 1):
        u = i / steps
        s = u * u * (3.0 - 2.0 * u)
        cmd = max(0, min(4095, int(round(start_t + s * (goal_t - start_t)))))
        bus.write_goal_position_ticks(sid, cmd)
        time.sleep(dt)


def run_gimbal_check_on_bus(
    bus: FeetechRawBus,
    *,
    active_sweep: bool = True,
    unlock_clamped_eeprom: bool = False,
    sweep_deg: float = 8.0,
    soft_torque: int = 260,
) -> dict[str, Any]:
    report_joints: list[dict[str, Any]] = []
    voltages: list[float] = []
    start_ticks: dict[int, int] = {}

    # ---------------- PHASE 1: STATIC BUS, SENSOR & EEPROM AUDIT ----------------
    for sid, name in enumerate(JOINT_NAMES, start=1):
        samples: list[int] = []
        fails = 0
        last_state: dict[str, Any] | None = None
        for _ in range(40):
            st = bus.read_servo_state(sid)
            if st is None:
                fails += 1
            else:
                samples.append(int(st["pos_ticks"]))
                last_state = st
            time.sleep(0.003)

        if not samples or last_state is None:
            report_joints.append(
                {
                    "id": sid,
                    "joint": name,
                    "label": JOINT_LABELS_VI[name],
                    "grade": "fail",
                    "grade_text": "LỖI",
                    "summary": "Servo không phản hồi — kiểm tra dây 3-pin, nguồn hoặc ID.",
                }
            )
            continue

        pos_t = samples[-1]
        start_ticks[sid] = pos_t
        # Wrap-safe: 4095 <-> 0 is a 1-tick step, not 4095 ticks of noise
        rel = [((s - samples[0] + 2048) % 4096) - 2048 for s in samples]
        jitter = max(rel) - min(rel)
        min_lim = _read_u16(bus, sid, ADDR_MIN_LIMIT)
        max_lim = _read_u16(bus, sid, ADDR_MAX_LIMIT)
        off_raw = _read_u16(bus, sid, ADDR_HOMING_OFFSET)
        phase = _read_u8(bus, sid, ADDR_PHASE)
        mode = _read_u8(bus, sid, ADDR_MODE)
        hw_status = _read_u8(bus, sid, ADDR_STATUS)

        offset = _decode_signed_mag(off_raw, 11) if off_raw is not None else 0
        min_l = min_lim if min_lim is not None else 0
        max_l = max_lim if max_lim is not None else 4095
        span_ticks = (max_l - min_l) if max_l >= min_l else 4095
        span_deg = round(span_ticks / TICKS_PER_DEG, 1)

        # Auto-fix narrow clamped EEPROM limits (and factory multi-turn Phase bit 4) if requested
        eeprom_unlocked_now = False
        needs_phase_fix = phase is not None and bool(phase & 0x10)
        if unlock_clamped_eeprom and (0 < span_ticks < 950 or not (min_l <= pos_t <= max_l) or needs_phase_fix):
            _unlock_servo_eeprom_limits(bus, sid, phase=phase)
            new_min = _read_u16(bus, sid, ADDR_MIN_LIMIT)
            new_max = _read_u16(bus, sid, ADDR_MAX_LIMIT)
            new_phase = _read_u8(bus, sid, ADDR_PHASE)
            min_l = new_min if new_min is not None else min_l
            max_l = new_max if new_max is not None else max_l
            phase = new_phase if new_phase is not None else phase
            # Clearing Phase bit 4 changes how the position is reported: the old start tick is no longer valid
            st = bus.read_servo_state(sid)
            if st is not None:
                last_state = st
                pos_t = int(st["pos_ticks"])
                start_ticks[sid] = pos_t
            span_ticks = max_l - min_l
            span_deg = round(span_ticks / TICKS_PER_DEG, 1)
            eeprom_unlocked_now = (new_min, new_max) == (0, 4095)

        volt_v = float(last_state["voltage_v"])
        temp_c = int(last_state["temperature_c"])
        voltages.append(volt_v)

        issues: list[str] = []
        warnings: list[str] = []

        if fails > 0:
            issues.append(f"Mất {fails}/40 gói đọc (lỏng giắc hoặc nhiễu dây)")
        if unlock_clamped_eeprom and not eeprom_unlocked_now and 0 < span_ticks < 950:
            issues.append("Ghi mở khóa giới hạn EEPROM không thành công")
        if hw_status:
            issues.append(f"Cờ lỗi phần cứng servo = {hw_status}")
        if jitter > 5:
            warnings.append(f"Nhiễu encoder khi đứng yên ({jitter} tick)")
        if temp_c >= 55:
            warnings.append(f"Nhiệt độ cao ({temp_c}°C)")
        if not (0 <= pos_t <= 4095):
            warnings.append(f"Vị trí lệch ngoài 1 vòng (tick={pos_t}) — nên tắt/bật lại nguồn servo")
        elif phase is not None and (phase & 0x10):
            warnings.append("Chưa khóa chế độ 1 vòng (Phase bit 4) — tích 'Tự mở khóa giới hạn EEPROM' để tự chuẩn hóa")
        if name != "wrist_roll" and 0 < span_ticks < 900:
            warnings.append(f"Giới hạn EEPROM bị khóa hẹp ({span_deg}°, {min_l}..{max_l})")
        elif not (min_l - 25 <= pos_t <= max_l + 25):
            warnings.append(f"Vị trí hiện tại ({pos_t}) nằm ngoài giới hạn EEPROM ({min_l}..{max_l})")

        report_joints.append(
            {
                "id": sid,
                "joint": name,
                "label": JOINT_LABELS_VI[name],
                "pos_ticks": pos_t,
                "position_deg": round((pos_t - 2048) / TICKS_PER_DEG, 1),
                "packet_fails": fails,
                "jitter_ticks": jitter,
                "voltage_v": volt_v,
                "temperature_c": temp_c,
                "homing_offset": offset,
                "eeprom_min": min_l,
                "eeprom_max": max_l,
                "eeprom_span_deg": span_deg,
                "eeprom_unlocked_now": eeprom_unlocked_now,
                "mode": mode,
                "hold_load_pct": None,
                "balance_label": "Chỉ đo tĩnh",
                "tracking_err_deg": None,
                "return_err_deg": None,
                "_issues": issues,
                "_warnings": warnings,
            }
        )

    avg_v = round(sum(voltages) / len(voltages), 2) if voltages else 0.0
    detected_role = "follower_12v" if avg_v >= 9.0 else ("leader_5v" if avg_v >= 3.5 else "unknown")

    # ---------------- PHASE 2: ACTIVE SOFT-TORQUE BALANCE & MICRO-SWEEP ----------------
    ran_active = False
    want_active = active_sweep and detected_role == "follower_12v" and len(start_ticks) == 6
    if want_active:
        # Torque ON outside the limits makes the servo drive itself back to the limit: never energise then
        for item in report_joints:
            pos_t, min_l, max_l = item["pos_ticks"], item["eeprom_min"], item["eeprom_max"]
            if not (0 <= pos_t <= 4095) or (max_l > min_l and not (min_l - 25 <= pos_t <= max_l + 25)):
                item["_warnings"].append("Bỏ qua test nhích cả tay vì khớp này đang ở ngoài giới hạn")
                want_active = False
    if want_active:
        ran_active = True
        step_ticks = max(45, int(round(sweep_deg * TICKS_PER_DEG)))
        try:
            # Put all 6 joints into soft-compliance position hold at their current pose
            for sid in range(1, 7):
                _set_sram_torque_limit(bus, sid, soft_torque)
                bus.write_goal_position_ticks(sid, start_ticks[sid])
            time.sleep(0.25)

            for item in report_joints:
                if "pos_ticks" not in item:
                    continue
                sid = int(item["id"])
                origin = start_ticks[sid]
                min_l, max_l = int(item["eeprom_min"]), int(item["eeprom_max"])
                if max_l <= min_l:  # 0/0 = no limit set
                    min_l, max_l = 0, 4095

                # 1. Measure static gravity hold load ("Gimbal Balance")
                st_hold = bus.read_servo_state(sid)
                hold_pct = round(abs(int(st_hold["load"])) / 10.0, 1) if st_hold else None  # 1000 = 100%
                item["hold_load_pct"] = hold_pct
                if hold_pct is None:
                    item["balance_label"] = "Không đo được"
                    item["_issues"].append("Mất gói khi đo tải giữ tĩnh")
                elif hold_pct < 18.0:
                    item["balance_label"] = "Cân bằng tốt"
                elif hold_pct < 38.0:
                    item["balance_label"] = "Tải trung bình"
                else:
                    item["balance_label"] = "Tải nặng"
                    item["_warnings"].append(f"Tải giữ tĩnh cao ({hold_pct}%)")

                # 2. Pick safest unobstructed direction(s) inside EEPROM limits
                room_plus = (max_l - origin) if max_l > min_l else 1000
                room_minus = (origin - min_l) if max_l > min_l else 1000
                if room_plus < step_ticks and room_minus < step_ticks:
                    item["_warnings"].append("Biên độ EEPROM quá hẹp để test nhích cơ khí")
                    continue

                target_a = origin + step_ticks if room_plus >= room_minus else origin - step_ticks
                target_a = max(min_l + 6, min(max_l - 6, target_a))

                _smooth_ticks(bus, sid, origin, target_a, duration_s=0.38, steps=10)
                time.sleep(0.18)
                st_a = bus.read_servo_state(sid)
                reached_a = int(st_a["pos_ticks"]) if st_a else target_a
                track_err_deg = round(abs(target_a - reached_a) / TICKS_PER_DEG, 2) if st_a else None
                item["tracking_err_deg"] = track_err_deg

                # Return smoothly to exact origin and measure repeatability / backlash
                _smooth_ticks(bus, sid, reached_a, origin, duration_s=0.38, steps=10)
                time.sleep(0.20)
                st_ret = bus.read_servo_state(sid)
                ret_err_deg = round(abs(int(st_ret["pos_ticks"]) - origin) / TICKS_PER_DEG, 2) if st_ret else None
                item["return_err_deg"] = ret_err_deg

                if track_err_deg is None or ret_err_deg is None:
                    item["_issues"].append("Mất gói khi đo sai số nhích cơ khí")
                if track_err_deg is not None and track_err_deg > 4.0:
                    item["_issues"].append(f"Không đạt góc mục tiêu (lệch {track_err_deg}° — kẹt cơ khí, vướng dây hoặc chạm cữ)")
                if ret_err_deg is not None and ret_err_deg > 2.2:
                    item["_warnings"].append(f"Độ rơ trả về {ret_err_deg}° (kiểm tra ốc giữ horn servo)")
        finally:
            # Restore standard SRAM torque limits (500 on gripper for safety, 1000 on body)
            try:
                for sid in range(1, 7):
                    if sid in start_ticks:
                        bus.write_goal_position_ticks(sid, start_ticks[sid])
            finally:
                for sid in range(1, 7):
                    _set_sram_torque_limit(bus, sid, 500 if sid == 6 else 1000)

    # ---------------- PHASE 3: FINALIZE GRADES ----------------
    overall = "pass"
    for item in report_joints:
        if item.get("grade") == "fail":
            overall = "fail"
            continue
        iss = item.pop("_issues", [])
        wrn = item.pop("_warnings", [])
        if iss:
            item["grade"] = "fail"
            item["grade_text"] = "LỖI"
            item["summary"] = "; ".join(iss + wrn)
            overall = "fail"
        elif wrn:
            item["grade"] = "warn"
            item["grade_text"] = "CẢNH BÁO"
            item["summary"] = "; ".join(wrn)
            if overall == "pass":
                overall = "warn"
        else:
            item["grade"] = "pass"
            item["grade_text"] = "ĐẠT"
            unlock_note = " (đã mở khóa EEPROM 0..4095)" if item.get("eeprom_unlocked_now") else ""
            item["summary"] = f"Êm, sạch, cân bằng tốt{unlock_note}"

    return {
        "port": bus.port,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "avg_voltage_v": avg_v,
        "detected_role": detected_role,
        "active_sweep_ran": ran_active,
        "overall": overall,
        "joints": report_joints,
    }


def run_gimbal_check_port(
    port: str,
    *,
    active_sweep: bool = True,
    unlock_clamped_eeprom: bool = False,
) -> dict[str, Any]:
    bus = FeetechRawBus(port)
    bus.connect()
    try:
        return run_gimbal_check_on_bus(
            bus,
            active_sweep=active_sweep,
            unlock_clamped_eeprom=unlock_clamped_eeprom,
        )
    finally:
        bus.disconnect()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # cp1252 khi chuyển hướng ra file sẽ lỗi giữa chừng
    ap = argparse.ArgumentParser(description="SO-ARM101 Pro — Tu kiem tra 6 khop kieu Gimbal DJI RS3/RS4")
    ap.add_argument("port", help="Cong COM can kiem tra (VD: COM11, COM12, COM13)")
    ap.add_argument("--static-only", action="store_true", help="Chi do tinh, khong nhich thu co khi")
    ap.add_argument("--unlock-limits", action="store_true", help="Tu mo khoa gioi han EEPROM bi hep ve 0..4095")
    ap.add_argument("--out", default="", help="Duong dan luu JSON bao cao")
    args = ap.parse_args()

    res = run_gimbal_check_port(
        args.port,
        active_sweep=not args.static_only,
        unlock_clamped_eeprom=args.unlock_limits,
    )

    role_vi = {"follower_12v": "Follower 12V", "leader_5v": "Leader 5V"}.get(res["detected_role"], "Khong ro vai tro")
    print(f"\n=== KET QUA TU KIEM TRA 6 KHOP ({res['port']} · {role_vi} · {res['avg_voltage_v']}V) ===")
    print(f"Che do nhich co khi (±8 deg, luc mem 26%): {'DA CHAY' if res['active_sweep_ran'] else 'BO QUA (chi do tinh)'}")
    print("-" * 96)
    for j in res["joints"]:
        if "pos_ticks" not in j:
            print(f"[{j['grade_text']:<8}] {j['label']:<15} | {j['summary']}")
            continue
        act_str = (
            f"tai={j['hold_load_pct'] if j['hold_load_pct'] is not None else '-'}% ({j['balance_label']}) | bam={j['tracking_err_deg'] if j['tracking_err_deg'] is not None else '-'}° | ro={j['return_err_deg'] if j['return_err_deg'] is not None else '-'}°"
            if res["active_sweep_ran"]
            else f"EEPROM={j['eeprom_min']}..{j['eeprom_max']} ({j['eeprom_span_deg']}°)"
        )
        print(
            f"[{j['grade_text']:<8}] {j['label']:<15} | jitter={j['jitter_ticks']}t | "
            f"{j['voltage_v']}V {j['temperature_c']}°C | {act_str}\n"
            f"           -> {j['summary']}"
        )
    print("-" * 96)
    out_path = Path(args.out) if args.out else Path("data") / f"rs4_autotest_{args.port}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Da luu bao cao chi tiet tai: {out_path}")


if __name__ == "__main__":
    main()

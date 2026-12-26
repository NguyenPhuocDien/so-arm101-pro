r"""Master Start Pose Locker for SO-ARM101 Pro (Standalone CLI + Automation Helper).

Lets you define ONE single canonical physical Start Pose for your Follower arm,
lock torque right at that coordinate, and smoothly return & lock to that exact
Start Pose before every future workflow.

Usage (when Web Studio is not holding the COM port):
  1. Nhả mềm tay để đặt bằng tay tới vị trí bạn muốn chọn làm Điểm Start:
       .\.venv\Scripts\python.exe .\scripts\lock_start_pose.py --port COM13 --release

  2. Chốt & khóa cứng tọa độ hiện tại làm Điểm Start chuẩn duy nhất:
       .\.venv\Scripts\python.exe .\scripts\lock_start_pose.py --port COM13 --set

  3. Bất cứ lúc nào sau này — đưa & khóa cứng tay từ mọi vị trí về Điểm Start:
       .\.venv\Scripts\python.exe .\scripts\lock_start_pose.py --port COM13 --go

Bỏ --port thì lấy cổng Follower 12V trong mcp_server/config.json (pair.follower.port).
"""

from __future__ import annotations

import argparse
import json
import struct
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import serial.tools.list_ports
from feetech_raw_driver import (
    ADDR_PRESENT_POSITION,
    FeetechRawBus,
    INST_READ,
    INST_WRITE,
)
from so101_ronin_autotune import read_homing_offsets_6
from so101_sp041_sync import angle_to_raw_tick, joint_angle, profile_valid

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "mcp_server" / "config.json"

JOINT_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]

# STS3215 EEPROM registers (only touched when --unlock-eeprom-limits is explicitly requested)
ADDR_MIN_ANGLE_LIMIT = 9   # 2 bytes LE
ADDR_MAX_ANGLE_LIMIT = 11  # 2 bytes LE
ADDR_EEPROM_LOCK = 55      # 1 byte (0=unlock EEPROM write, 1=lock EEPROM)

DEFAULT_FOLLOWER_PORT = "COM13"
MAX_AVG_SPEED_DPS = 90.0   # --duration quá ngắn sẽ được kéo dài để tay không giật


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: dict[str, Any]) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_PATH.parent, delete=False) as f:
        pending = Path(f.name)
        try:
            json.dump(cfg, f, indent=2)
            f.close()
            pending.replace(CONFIG_PATH)
        finally:
            pending.unlink(missing_ok=True)


def default_follower_port() -> str:
    try:
        port = str(load_config()["pair"]["follower"]["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_FOLLOWER_PORT
    return port if port and not port.startswith("COM_REPLACE") else DEFAULT_FOLLOWER_PORT


def _follower_profile(
    cfg: dict[str, Any], usb_sn: str | None, port: str, offsets: list[int]
) -> dict[str, Any] | None:
    """Same SP041 lookup order as Web Studio, with `zero` reconciled to the current Homing_Offset."""
    profiles = cfg.get("sp041_profiles") or {}
    for key in (f"sn:{usb_sn}" if usb_sn else "", f"port:{port.upper()}", "follower"):
        prof = profiles.get(key)
        if profile_valid(prof):
            mag = prof.get("magnet_zero")
            if isinstance(mag, list) and len(mag) == 6:
                return {**prof, "zero": [(int(mag[i]) - offsets[i]) % 4096 for i in range(6)]}
            return prof
    return None


def _studio_invert(cfg: dict[str, Any], joint: str, deg: float) -> float:
    """Web Studio stores inverted joints reflected inside their working limits."""
    if not ((cfg.get("joint_invert") or {}).get("follower") or {}).get(joint, False):
        return deg
    lo, hi = cfg["joint_limits_deg"][joint]
    return float(lo) + float(hi) - deg


def _saved_goal_ticks(
    cfg: dict[str, Any], saved: dict[str, Any], usb_sn: str | None, port: str, offsets: list[int]
) -> dict[str, int]:
    """Start Pose in the current tick frame (Homing_Offset may have changed since it was recorded)."""
    if saved.get("magnet_ticks"):
        return {j: (int(saved["magnet_ticks"][j]) - offsets[i]) % 4096 for i, j in enumerate(JOINT_NAMES)}
    if saved.get("ticks"):
        return {j: int(saved["ticks"][j]) for j in JOINT_NAMES}
    prof = _follower_profile(cfg, usb_sn, port, offsets)
    if prof is None:
        raise RuntimeError("Điểm Start chi luu theo do nhung chua co ho so Sync SP041. Hay chay voi --set mot lan truoc.")
    return {
        j: angle_to_raw_tick(
            _studio_invert(cfg, j, float(saved["degrees"][j])),
            int(prof["zero"][i]),
            int(prof["sign"][i]),
            float(prof["reference"][i]),
            joint_index=i,
        )
        for i, j in enumerate(JOINT_NAMES)
    }


def _require_torque(bus: FeetechRawBus, enabled: bool) -> None:
    bad = [i for i in range(1, 7) if bus.read_torque_enabled(i) is not enabled]
    if bad:
        raise RuntimeError(f"Servo ID {bad} tren {bus.port} chua {'khoa' if enabled else 'nha'} Torque hoac khong tra loi!")


def _require_single_turn(ticks: dict[str, int]) -> None:
    bad = {j: t for j, t in ticks.items() if not 0 <= t <= 4095}
    if bad:
        raise RuntimeError(f"Vi tri ngoai 1 vong 0..4095: {bad}. Hay tat/bat lai nguon servo truoc khi khoa!")


def get_usb_serial(port_name: str) -> str | None:
    for p in serial.tools.list_ports.comports():
        if p.device.upper() == port_name.upper():
            return p.serial_number
    return None


def read_all_ticks(bus: FeetechRawBus) -> dict[str, dict[str, Any]]:
    states: dict[str, dict[str, Any]] = {}
    for idx, name in enumerate(JOINT_NAMES, start=1):
        st = bus.read_servo_state(idx)
        if st is None:
            raise RuntimeError(f"Khong doc duoc servo J{idx} ({name}) tren {bus.port}!")
        states[name] = st
    return states


def set_and_lock_start_pose(port: str) -> dict[str, Any]:
    usb_sn = get_usb_serial(port)
    bus = FeetechRawBus(port)
    bus.connect()
    try:
        states = read_all_ticks(bus)
        # Check voltage safety: never lock torque on a 5V Leader arm by mistake!
        volts = [float(s["voltage_v"]) for s in states.values()]
        avg_v = sum(volts) / len(volts)
        if avg_v < 9.0:
            raise RuntimeError(
                f"Dien ap tren {port} chi co {avg_v:.1f}V (nghi la tay Leader 5V). "
                "Chi khoa cứng Điểm Start tren tay Follower 12V!"
            )

        ticks = {j: int(states[j]["pos_ticks"]) for j in JOINT_NAMES}
        _require_single_turn(ticks)
        cfg = load_config()
        offsets = read_homing_offsets_6(bus)
        # Web Studio reads "degrees" as SP041/URDF angles, not as (tick - 2048)
        prof = _follower_profile(cfg, usb_sn, port, offsets)
        degrees = {j: float(states[j]["position_deg"]) for j in JOINT_NAMES}
        if prof is not None:
            degrees = {
                j: round(
                    _studio_invert(
                        cfg,
                        j,
                        joint_angle(
                            ticks[j], int(prof["zero"][i]), int(prof["sign"][i]), float(prof["reference"][i])
                        ),
                    ),
                    2,
                )
                for i, j in enumerate(JOINT_NAMES)
            }

        # Lock all 6 servos strictly at their exact current ticks
        for idx, j in enumerate(JOINT_NAMES, start=1):
            bus.write_goal_position_ticks(idx, ticks[j])
        _require_torque(bus, True)

        record = {
            "usb_serial_number": usb_sn,
            "port_recorded": port,
            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ticks": ticks,
            "magnet_ticks": {j: (ticks[j] + offsets[i]) % 4096 for i, j in enumerate(JOINT_NAMES)},
            "degrees": degrees,
        }
        cfg["master_start_pose"] = record
        save_config(cfg)
        return record
    finally:
        bus.disconnect()


def go_and_lock_start_pose(port: str, duration_s: float = 2.0, hz: int = 40, max_load: int = 480) -> dict[str, int]:
    cfg = load_config()
    saved = cfg.get("master_start_pose")
    if not saved or not (saved.get("ticks") or saved.get("degrees")):
        raise RuntimeError("Chua co Điểm Start! Hay chay voi --set mot lan truoc.")

    usb_sn = get_usb_serial(port)
    if saved.get("usb_serial_number") and usb_sn and saved["usb_serial_number"] != usb_sn:
        raise RuntimeError(
            f"Sai canh tay! Điểm Start duoc luu cho chip USB {saved['usb_serial_number']}, "
            f"nhung {port} hien tai la {usb_sn}."
        )

    bus = FeetechRawBus(port)
    bus.connect()
    try:
        states0 = read_all_ticks(bus)
        avg_v = sum(float(s["voltage_v"]) for s in states0.values()) / len(states0)
        if avg_v < 9.0:
            raise RuntimeError(f"Dien ap {avg_v:.1f}V tren {port} < 9V — khong phai Follower 12V!")

        start_ticks = {j: int(states0[j]["pos_ticks"]) for j in JOINT_NAMES}
        _require_single_turn(start_ticks)
        goal_ticks = _saved_goal_ticks(cfg, saved, usb_sn, port, read_homing_offsets_6(bus))
        # Safety check against half-turn wraparound (>2048 ticks apart)
        for j in JOINT_NAMES:
            if abs(goal_ticks[j] - start_ticks[j]) > 2048:
                raise RuntimeError(
                    f"Khop {j} lech > 180 deg ({start_ticks[j]} vs {goal_ticks[j]} tick). "
                    "Hay xoay tay gan Điểm Start hon truoc khi khoa!"
                )

        max_delta_deg = max(abs(goal_ticks[j] - start_ticks[j]) for j in JOINT_NAMES) * 360.0 / 4096.0
        duration_s = max(duration_s, max_delta_deg / MAX_AVG_SPEED_DPS, 0.1)
        steps = max(4, int(duration_s * hz))
        dt = duration_s / steps
        t0 = time.perf_counter()
        missed = dict.fromkeys(JOINT_NAMES, 0)

        for step in range(1, steps + 1):
            u = step / steps
            s = u * u * (3.0 - 2.0 * u)  # smoothstep
            for idx, j in enumerate(JOINT_NAMES, start=1):
                cmd_t = int(round(start_ticks[j] + s * (goal_ticks[j] - start_ticks[j])))
                bus.write_goal_position_ticks(idx, cmd_t)

            if step % 4 == 0:
                for idx, j in enumerate(JOINT_NAMES, start=1):
                    st = bus.read_servo_state(idx)
                    missed[j] = 0 if st else missed[j] + 1
                    if missed[j] >= 3:
                        raise RuntimeError(f"Mat tin hieu J{idx} ({j}) khi dang di chuyen — khong con giam sat duoc va cham!")
                    if st and abs(int(st["load"])) > max_load:
                        bus.write_goal_position_ticks(idx, int(st["pos_ticks"]))
                        raise RuntimeError(f"Phat hien vat can tai J{idx} ({j}): |load|={abs(int(st['load']))} > {max_load}!")

            rem = (t0 + step * dt) - time.perf_counter()
            if rem > 0:
                time.sleep(rem)

        final_states = read_all_ticks(bus)
        _require_torque(bus, True)
        return {j: int(final_states[j]["pos_ticks"]) for j in JOINT_NAMES}
    finally:
        bus.disconnect()


def unlock_eeprom_limits(port: str) -> None:
    """Restores full 0..4095 position limits in servo EEPROM if a partial calibration clamped them."""
    bus = FeetechRawBus(port)
    bus.connect()
    try:
        bus.disable_all_torque()
        full_range = struct.pack("<HH", 0, 4095)
        failed: list[int] = []
        for servo_id in range(1, 7):
            try:
                bus._transact(servo_id, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 0]))
                time.sleep(0.01)
                bus._transact(servo_id, INST_WRITE, bytes([ADDR_MIN_ANGLE_LIMIT]) + full_range)
                time.sleep(0.015)
            finally:
                bus._transact(servo_id, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 1]))
                time.sleep(0.01)
            if bus._transact(servo_id, INST_READ, bytes([ADDR_MIN_ANGLE_LIMIT, 4]), expect_len=4) != full_range:
                failed.append(servo_id)
        if failed:
            raise RuntimeError(f"Khong ghi duoc gioi han 0..4095 vao EEPROM cua servo ID {failed} tren {port}!")
    finally:
        bus.disconnect()


def main() -> None:
    ap = argparse.ArgumentParser(description="SO-ARM101 Pro — Chot & Khoa ve Diem Start chuan")
    ap.add_argument("--port", default=None, help="Cong COM cua Follower 12V (mac dinh: pair.follower.port trong config.json)")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--set", action="store_true", help="Chot vi tri hien tai lam Diem Start va khoa Torque")
    grp.add_argument("--go", action="store_true", help="Dua tay muot ve Diem Start da luu va khoa Torque")
    grp.add_argument("--release", action="store_true", help="Nha mem Torque de cam tay dat vi tri")
    grp.add_argument("--unlock-eeprom-limits", action="store_true", help="Mo khoa gioi han 0..4095 trong EEPROM")
    ap.add_argument("--duration", type=float, default=2.0, help="Thoi gian di chuyen ve Diem Start (giay)")
    args = ap.parse_args()
    args.port = args.port or default_follower_port()

    if args.release:
        bus = FeetechRawBus(args.port)
        bus.connect()
        try:
            bus.disable_all_torque()
            _require_torque(bus, False)
            print(f"[OK] Da nha mem Torque tren {args.port}. Hay dat tay vao vi tri Start mong muon roi chay --set.")
        finally:
            bus.disconnect()
    elif args.unlock_eeprom_limits:
        unlock_eeprom_limits(args.port)
        print(f"[OK] Da mo khoa gioi han goc EEPROM (0..4095) cho ca 6 servo tren {args.port}.")
    elif args.set:
        rec = set_and_lock_start_pose(args.port)
        print(f"[OK] Da CHOT & KHOA CUNG Diem Start tren {args.port} (SN={rec['usb_serial_number']}):")
        print("  Ticks  :", rec["ticks"])
        print("  Degrees:", rec["degrees"])
    else:
        final_ticks = go_and_lock_start_pose(args.port, duration_s=args.duration)
        print(f"[OK] Da dua & KHOA CUNG tay {args.port} tai Diem Start:", final_ticks)


if __name__ == "__main__":
    main()

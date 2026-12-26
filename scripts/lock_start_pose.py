r"""Master Start Pose Locker for SO-ARM101 Pro (Standalone CLI + Automation Helper).

Lets you define ONE single canonical physical Start Pose for your Follower arm,
lock torque right at that coordinate, and smoothly return & lock to that exact
Start Pose before every future workflow.

Usage (when Web Studio is not holding the COM port):
  1. Nhả mềm tay để đặt bằng tay tới vị trí bạn muốn chọn làm Điểm Start:
       .\.venv\Scripts\python.exe .\scripts\lock_start_pose.py --port COM11 --release

  2. Chốt & khóa cứng tọa độ hiện tại làm Điểm Start chuẩn duy nhất:
       .\.venv\Scripts\python.exe .\scripts\lock_start_pose.py --port COM11 --set

  3. Bất cứ lúc nào sau này — đưa & khóa cứng tay từ mọi vị trí về Điểm Start:
       .\.venv\Scripts\python.exe .\scripts\lock_start_pose.py --port COM11 --go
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
    INST_WRITE,
)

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
        degrees = {j: float(states[j]["position_deg"]) for j in JOINT_NAMES}

        # Lock all 6 servos strictly at their exact current ticks
        for idx, j in enumerate(JOINT_NAMES, start=1):
            bus.write_goal_position_ticks(idx, ticks[j])

        cfg = load_config()
        record = {
            "usb_serial_number": usb_sn,
            "port_recorded": port,
            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ticks": ticks,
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
    if not saved or "ticks" not in saved:
        raise RuntimeError("Chua co Điểm Start! Hay chay voi --set mot lan truoc.")

    usb_sn = get_usb_serial(port)
    if saved.get("usb_serial_number") and usb_sn and saved["usb_serial_number"] != usb_sn:
        raise RuntimeError(
            f"Sai canh tay! Điểm Start duoc luu cho chip USB {saved['usb_serial_number']}, "
            f"nhung {port} hien tai la {usb_sn}."
        )

    goal_ticks: dict[str, int] = {j: int(saved["ticks"][j]) for j in JOINT_NAMES}
    bus = FeetechRawBus(port)
    bus.connect()
    try:
        states0 = read_all_ticks(bus)
        avg_v = sum(float(s["voltage_v"]) for s in states0.values()) / len(states0)
        if avg_v < 9.0:
            raise RuntimeError(f"Dien ap {avg_v:.1f}V tren {port} < 9V — khong phai Follower 12V!")

        start_ticks = {j: int(states0[j]["pos_ticks"]) for j in JOINT_NAMES}
        # Safety check against half-turn wraparound (>2048 ticks apart)
        for j in JOINT_NAMES:
            if abs(goal_ticks[j] - start_ticks[j]) > 2048:
                raise RuntimeError(
                    f"Khop {j} lech > 180 deg ({start_ticks[j]} vs {goal_ticks[j]} tick). "
                    "Hay xoay tay gan Điểm Start hon truoc khi khoa!"
                )

        steps = max(4, int(duration_s * hz))
        dt = duration_s / steps
        t0 = time.perf_counter()

        for step in range(1, steps + 1):
            u = step / steps
            s = u * u * (3.0 - 2.0 * u)  # smoothstep
            for idx, j in enumerate(JOINT_NAMES, start=1):
                cmd_t = int(round(start_ticks[j] + s * (goal_ticks[j] - start_ticks[j])))
                bus.write_goal_position_ticks(idx, cmd_t)

            if step % 4 == 0:
                for idx, j in enumerate(JOINT_NAMES, start=1):
                    st = bus.read_servo_state(idx)
                    if st and abs(int(st["load"])) > max_load:
                        bus.write_goal_position_ticks(idx, int(st["pos_ticks"]))
                        raise RuntimeError(f"Phat hien vat can tai J{idx} ({j}): |load|={abs(int(st['load']))} > {max_load}!")

            rem = (t0 + step * dt) - time.perf_counter()
            if rem > 0:
                time.sleep(rem)

        final_states = read_all_ticks(bus)
        return {j: int(final_states[j]["pos_ticks"]) for j in JOINT_NAMES}
    finally:
        bus.disconnect()


def unlock_eeprom_limits(port: str) -> None:
    """Restores full 0..4095 position limits in servo EEPROM if a partial calibration clamped them."""
    bus = FeetechRawBus(port)
    bus.connect()
    try:
        bus.disable_all_torque()
        for servo_id in range(1, 7):
            bus._transact(servo_id, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 0]))
            time.sleep(0.01)
            bus._transact(servo_id, INST_WRITE, bytes([ADDR_MIN_ANGLE_LIMIT]) + struct.pack("<HH", 0, 4095))
            time.sleep(0.015)
            bus._transact(servo_id, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 1]))
            time.sleep(0.01)
    finally:
        bus.disconnect()


def main() -> None:
    ap = argparse.ArgumentParser(description="SO-ARM101 Pro — Chot & Khoa ve Diem Start chuan")
    ap.add_argument("--port", default="COM11", help="Cong COM cua Follower 12V")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--set", action="store_true", help="Chot vi tri hien tai lam Diem Start va khoa Torque")
    grp.add_argument("--go", action="store_true", help="Dua tay muot ve Diem Start da luu va khoa Torque")
    grp.add_argument("--release", action="store_true", help="Nha mem Torque de cam tay dat vi tri")
    grp.add_argument("--unlock-eeprom-limits", action="store_true", help="Mo khoa gioi han 0..4095 trong EEPROM")
    ap.add_argument("--duration", type=float, default=2.0, help="Thoi gian di chuyen ve Diem Start (giay)")
    args = ap.parse_args()

    if args.release:
        bus = FeetechRawBus(args.port)
        bus.connect()
        try:
            bus.disable_all_torque()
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

"""Standalone Feetech STS3215 serial driver (NO LeRobot dependency — only pyserial).

Provides an independent fallback communication backend so you can ALWAYS:
- Ping servo IDs (1..6) and verify bus wiring
- Read Present_Position, Speed, Load, Voltage, Temperature, Current
- Write Goal_Position (0..4095 ticks)
- Enable / disable torque (including Emergency Stop)

Protocol reference: Feetech SCS/STS half-duplex UART (1,000,000 baud default).
"""

from __future__ import annotations

import struct
import threading
from typing import Any

import serial

HEADER = b"\xff\xff"
INST_PING = 0x01
INST_READ = 0x02
INST_WRITE = 0x03

# STS3215 control table addresses (SRAM)
ADDR_TORQUE_ENABLE = 40       # 1 byte (0=off, 1=on)
ADDR_GOAL_POSITION = 42       # 2 bytes little-endian (0..4095)
ADDR_PRESENT_POSITION = 56    # 2 bytes LE
ADDR_PRESENT_SPEED = 58       # 2 bytes LE (signed mag bit 15)
ADDR_PRESENT_LOAD = 60        # 2 bytes LE (signed mag bit 10)
ADDR_PRESENT_VOLTAGE = 62     # 1 byte (0.1 V unit)
ADDR_PRESENT_TEMPERATURE = 63 # 1 byte (deg C)
ADDR_PRESENT_CURRENT = 69     # 2 bytes LE (6.5 mA unit)


def _checksum(body: bytes) -> int:
    return (~sum(body)) & 0xFF


def _decode_signed_mag(val: int, sign_bit: int) -> int:
    mask = (1 << sign_bit) - 1
    mag = val & mask
    return -mag if (val & (1 << sign_bit)) else mag


class FeetechRawBus:
    """Thread-safe minimal direct serial client for STS3215 servos."""

    def __init__(self, port: str, baudrate: int = 1_000_000, timeout: float = 0.04) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self._ser: serial.Serial | None = None
        self._lock = threading.Lock()

    def connect(self) -> None:
        if self._ser and self._ser.is_open:
            return
        self._ser = serial.Serial(self.port, baudrate=self.baudrate, timeout=self.timeout)

    def disconnect(self) -> None:
        with self._lock:
            if self._ser and self._ser.is_open:
                self._ser.close()
            self._ser = None

    def _transact(self, servo_id: int, inst: int, params: bytes = b"", expect_len: int = 0) -> bytes | None:
        length = len(params) + 2
        body = bytes([servo_id, length, inst]) + params
        pkt = HEADER + body + bytes([_checksum(body)])

        with self._lock:
            # Checked under the lock: another thread may disconnect() while this one waits
            if not self._ser or not self._ser.is_open:
                raise RuntimeError(f"Serial port {self.port} is not open")
            self._ser.reset_input_buffer()
            self._ser.write(pkt)
            self._ser.flush()
            if servo_id == 0xFE:  # broadcast: no status packet
                return b""
            # Skip late replies that belong to an earlier (timed-out) request
            for _ in range(4):
                status = self._read_status_packet()
                if status is None:
                    return None
                resp_id, payload = status
                if resp_id == servo_id and (not expect_len or len(payload) == expect_len):
                    return payload
            return None

    def _read_status_packet(self) -> tuple[int, bytes] | None:
        """Reads one status packet: resyncs on the header, then verifies length and checksum."""
        hdr = self._ser.read(4)
        skipped = 0
        while len(hdr) == 4 and (hdr[:2] != HEADER or hdr[2] == 0xFF):
            skipped += 1
            if skipped > 64:
                return None
            hdr = hdr[1:] + self._ser.read(1)
        if len(hdr) < 4:
            return None
        resp_len = hdr[3]
        rest = self._ser.read(resp_len)
        if len(rest) < resp_len or resp_len < 2:
            return None
        if _checksum(hdr[2:] + rest[:-1]) != rest[-1]:
            return None
        return hdr[2], rest[1:-1]  # strip error byte and checksum

    def ping(self, servo_id: int) -> bool:
        return self._transact(servo_id, INST_PING) is not None

    def scan_ids(self, ids: range = range(1, 7)) -> dict[int, bool]:
        return {i: self.ping(i) for i in ids}

    def set_torque(self, servo_id: int, enabled: bool) -> None:
        self._transact(servo_id, INST_WRITE, bytes([ADDR_TORQUE_ENABLE, 1 if enabled else 0]))

    def disable_all_torque(self) -> None:
        self.set_torque(0xFE, False)

    def read_torque_enabled(self, servo_id: int) -> bool | None:
        data = self._transact(servo_id, INST_READ, bytes([ADDR_TORQUE_ENABLE, 1]), expect_len=1)
        return bool(data[0]) if data else None

    def read_servo_state(self, servo_id: int) -> dict[str, Any] | None:
        # Read 15 bytes from ADDR_PRESENT_POSITION (56..70) in a SINGLE USB round-trip!
        data = self._transact(servo_id, INST_READ, bytes([ADDR_PRESENT_POSITION, 15]), expect_len=15)
        if data is None:
            return None
        pos_raw, spd_raw, load_raw = struct.unpack_from("<HHH", data, 0)
        pos_raw = _decode_signed_mag(pos_raw, 15)  # negative only in multi-turn mode
        voltage_raw = data[6]
        temp_c = data[7]
        current_raw = struct.unpack_from("<H", data, 13)[0]
        return {
            "id": servo_id,
            "pos_ticks": pos_raw,
            "position_deg": round((pos_raw - 2048) * (360.0 / 4096.0), 2),
            "velocity": _decode_signed_mag(spd_raw, 15),
            "load": _decode_signed_mag(load_raw, 10),
            "voltage_v": round(voltage_raw * 0.1, 1),
            "temperature_c": temp_c,
            "current": round(current_raw * 6.5, 1),
        }

    def write_goal_position_ticks(self, servo_id: int, ticks: int) -> None:
        t = max(0, min(4095, int(ticks)))
        goal = struct.pack("<H", t)
        # Goal first, torque second: enabling torque on a stale Goal_Position makes the joint jump
        if self._transact(servo_id, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + goal) is None:
            if self._transact(servo_id, INST_READ, bytes([ADDR_GOAL_POSITION, 2]), expect_len=2) != goal:
                return
        self.set_torque(servo_id, True)

    def write_goal_position_deg(self, servo_id: int, deg: float) -> None:
        ticks = int(round(2048 + deg * (4096.0 / 360.0)))
        self.write_goal_position_ticks(servo_id, ticks)


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Direct STS3215 Raw Serial Diagnostic (no LeRobot)")
    ap.add_argument("--port", required=True, help="COM port (e.g. COM11)")
    ap.add_argument("--baud", type=int, default=1_000_000)
    args = ap.parse_args()

    bus = FeetechRawBus(args.port, args.baud)
    bus.connect()
    try:
        found = bus.scan_ids(range(1, 7))
        states = {str(i): bus.read_servo_state(i) for i, ok in found.items() if ok}
        print(json.dumps({"port": args.port, "ping": found, "states": states}, indent=2))
    finally:
        bus.disconnect()

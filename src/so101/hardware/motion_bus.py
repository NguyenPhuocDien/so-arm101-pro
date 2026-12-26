"""Bus servo có thể bị E-STOP cắt ngang."""

from __future__ import annotations

from typing import Any

from so101.hardware.feetech import ADDR_GOAL_POSITION, ADDR_TORQUE_ENABLE, INST_WRITE, FeetechRawBus


class MotionCancelled(RuntimeError):
    """E-STOP arrived after this motion was requested."""


class MotionBus(FeetechRawBus):
    """View of an open bus for one motion: goal / torque-on writes are refused once it is cancelled.

    Check and write happen under `gate`, and E-STOP cancels under the same gate before it broadcasts
    torque OFF, so no goal or torque-on packet can follow that broadcast.
    """

    def __init__(self, bus: FeetechRawBus, gate: Any, cancelled: Any) -> None:
        super().__init__(bus.port, bus.baudrate, bus.timeout)
        self._bus, self._gate, self._cancelled = bus, gate, cancelled

    def _transact(self, servo_id: int, inst: int, params: bytes = b"", expect_len: int = 0) -> bytes | None:
        if inst == INST_WRITE:
            covers = range(params[0], params[0] + len(params) - 1)
            torque_on = ADDR_TORQUE_ENABLE in covers and params[1 + ADDR_TORQUE_ENABLE - params[0]] != 0
            if not torque_on and ADDR_GOAL_POSITION not in covers:
                # Torque OFF, torque limits and EEPROM lock sequences must still complete
                return self._bus._transact(servo_id, inst, params, expect_len)
        with self._gate:
            if self._cancelled():
                raise MotionCancelled("Đã dừng theo lệnh E-STOP.")
            return self._bus._transact(servo_id, inst, params, expect_len)

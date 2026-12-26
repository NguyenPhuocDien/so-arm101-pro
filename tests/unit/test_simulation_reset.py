"""Ở mô phỏng, Reset Gốc chỉ đổi trạng thái ảo: không mở COM, không gửi lệnh chuyển động."""

import unittest
from unittest import mock

from so101.control import controller
from so101.hardware import feetech


class SimulationResetTest(unittest.TestCase):
    def setUp(self) -> None:
        for patcher in (
            mock.patch.object(controller, "save_config"),
            mock.patch.object(feetech.serial, "Serial", side_effect=AssertionError("mở COM trong mô phỏng")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.state = controller.ControllerState()

    def test_mock_reset_opens_no_port_and_sends_no_motion(self) -> None:
        with (
            mock.patch.object(controller, "quintic_reset_follower_to_origin") as reset,
            mock.patch.object(self.state, "discover_hardware") as discover,
            mock.patch.object(self.state, "auto_connect") as connect,
        ):
            status = self.state.one_click_reset_and_sync(simulation=True)
        self.assertEqual(status["backend"], "mock")
        self.assertTrue(status["teleop_active"])
        for spy in (reset, discover, connect, feetech.serial.Serial):
            spy.assert_not_called()

    def test_page_in_simulation_cannot_move_real_arm(self) -> None:
        self.state.backend = "feetech_raw"  # tab khác vừa chọn tay thật
        with mock.patch.object(self.state, "discover_hardware") as discover:
            for call in (
                lambda: self.state.one_click_reset_and_sync(simulation=True),
                lambda: self.state.set_teleop(True, simulation=True),
            ):
                with self.assertRaisesRegex(RuntimeError, "vừa thay đổi"):
                    call()
        discover.assert_not_called()
        self.assertFalse(self.state.teleop_active)


if __name__ == "__main__":
    unittest.main()

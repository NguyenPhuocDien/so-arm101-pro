"""Teleop không được tự bật sau khi đã có yêu cầu tắt (rời trang thiết bị giữa lúc Reset Gốc)."""

import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from so101.control import controller
from so101.hardware.motion_bus import MotionCancelled


class TeleopOffTest(unittest.TestCase):
    def setUp(self) -> None:
        saved = mock.patch.object(controller, "save_config")
        saved.start()
        self.addCleanup(saved.stop)
        self.state = controller.ControllerState()

    def run_one_click(self, during_reset) -> mock.Mock:
        """Chạy _one_click_worker với phần chuyển động giả; during_reset chạy giữa lúc tay đang về gốc."""
        state = self.state
        state._motion_bus = lambda bus, epoch, worker: bus
        state._port_serial = lambda port: None
        state.cfg["gripper_bounds"] = {"follower": {}, "x": 1}
        state.cfg["gripper_bounds"]["follower"] = {"done": True}
        state.set_teleop = mock.Mock(wraps=lambda *a, **k: None)
        off = state._teleop_off_count

        def reset(*args, **kwargs):
            during_reset()
            return {"duration_s": 1.0}

        with (
            mock.patch.object(controller, "quintic_reset_follower_to_origin", reset),
            mock.patch.object(controller, "ronin_autotune_stiffness", lambda *a, **k: {}),
        ):
            worker = threading.Thread(
                target=state._one_click_worker,
                args=(SimpleNamespace(port="COMX"), None, {}, {}, "clutch", True, state._stop_epoch, off),
            )
            state._setup_thread = worker
            worker.start()
            worker.join(10)
        return state.set_teleop

    def test_turns_on_when_nobody_objects(self) -> None:
        self.run_one_click(lambda: None).assert_called_once()

    def test_stays_off_after_off_request_during_reset(self) -> None:
        real_off = self.state.set_teleop
        self.run_one_click(lambda: real_off(False)).assert_not_called()

    def test_queued_enable_is_dropped(self) -> None:
        state = self.state
        errors = []

        def enable() -> None:
            try:
                state.set_teleop(True)
            except MotionCancelled as error:
                errors.append(error)

        with state.lock:
            waiting = threading.Thread(target=enable)
            waiting.start()
            waiting.join(0.3)  # đã vào hàm và đang chờ khóa
            state.set_teleop(False)
        waiting.join(5)
        self.assertEqual(len(errors), 1)
        self.assertFalse(state.teleop_active)

    def test_normal_toggle_still_works(self) -> None:
        self.assertTrue(self.state.set_teleop(True)["teleop_active"])
        self.assertFalse(self.state.set_teleop(False)["teleop_active"])
        self.assertTrue(self.state.set_teleop(True)["teleop_active"])


if __name__ == "__main__":
    unittest.main()

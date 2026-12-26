"""Cánh tay và camera mô phỏng: tập dùng trạm thu và chạy test khi chưa có thiết bị."""

from __future__ import annotations

import math
import threading
import time

import numpy as np

from so101.collection.common import JOINTS


class SimBus:
    def __init__(self) -> None:
        self.torque = True

    def disable_torque(self, num_retry: int = 0) -> None:
        self.torque = False

    def enable_torque(self, num_retry: int = 0) -> None:
        self.torque = True


class SimCamera:
    def __init__(self, name: str, robot: SimFollower, width: int = 640, height: int = 480) -> None:
        self.name, self.robot, self.width, self.height = name, robot, width, height
        self.frame_lock = threading.Lock()
        self.latest_timestamp = 0.0
        noise = np.random.default_rng(len(name)).integers(60, 190, (height // 20, width // 20, 3), dtype=np.uint8)
        self.background = np.kron(noise, np.ones((20, 20, 1), dtype=np.uint8))

    def read_latest(self) -> np.ndarray:
        with self.frame_lock:
            self.latest_timestamp = time.perf_counter()
        image = self.background.copy()
        x = int(self.width / 2 + self.robot.position["shoulder_pan"] / 60 * self.width / 2.5)
        y = int(self.height / 2 + self.robot.position["shoulder_lift"] / 60 * self.height / 2.5)
        image[max(0, y - 25) : y + 25, max(0, x - 25) : x + 25] = (220, 40, 40)
        return image


class SimFollower:
    robot_type = "so_follower"

    def __init__(self, cameras: list[str]) -> None:
        self.bus = SimBus()
        self.position = dict.fromkeys(JOINTS, 0.0) | {"gripper": 50.0}
        self.cameras = {name: SimCamera(name, self) for name in cameras}
        self.calibration = {}

    @property
    def action_features(self) -> dict:
        return {f"{joint}.pos": float for joint in JOINTS}

    @property
    def observation_features(self) -> dict:
        return self.action_features | {name: (c.height, c.width, 3) for name, c in self.cameras.items()}

    def get_observation(self) -> dict:
        return {f"{j}.pos": v for j, v in self.position.items()} | {
            name: camera.read_latest() for name, camera in self.cameras.items()
        }

    def send_action(self, action: dict[str, float]) -> dict[str, float]:
        if self.bus.torque:
            for joint in JOINTS:
                self.position[joint] += 0.5 * (action[f"{joint}.pos"] - self.position[joint])
        return action

    def disconnect(self) -> None:
        pass


class SimLeader:
    """Lặp lại một động tác gắp và thả, chu kỳ 6 giây."""

    def __init__(self) -> None:
        self.started = time.perf_counter()

    def get_action(self) -> dict[str, float]:
        phase = (time.perf_counter() - self.started) / 6 * 2 * math.pi
        return {
            "shoulder_pan.pos": 40 * math.sin(phase),
            "shoulder_lift.pos": 25 * math.sin(2 * phase),
            "elbow_flex.pos": -20 * math.sin(2 * phase),
            "wrist_flex.pos": 15 * math.cos(phase),
            "wrist_roll.pos": 0.0,
            "gripper.pos": 50 + 40 * math.cos(phase),
        }

    def disconnect(self) -> None:
        pass

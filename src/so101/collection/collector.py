"""Trạm thu data: chương trình DUY NHẤT giữ cánh tay và camera trong lúc thu.

Leader và agent MCP đều đi qua đây, nên mọi data có cùng định dạng, cùng đơn vị và cùng cách gắn nhãn.

    .\\.venv-ai\\Scripts\\python.exe -m so101.collection.collector          thiết bị thật
    .\\.venv-ai\\Scripts\\python.exe -m so101.collection.collector --sim    tập dùng, không cần thiết bị

Mỗi buổi thu nằm trong data/raw/<việc>/<ngày_giờ>/:
    lerobot/        dataset LeRobot v3 (ảnh, khớp, hành động)
    keyframes/      ảnh PNG không nén mất dữ liệu, 1 ảnh/giây/camera, để gán nhãn hoặc train thị giác
    labels.jsonl    nhãn từng lượt: thành công, vị trí vật, nguồn điều khiển, lỗi chất lượng
    session.json    hồ sơ thiết bị, calib và phiên bản phần mềm của buổi thu
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from so101.collection import station as station_module
from so101.collection.check_dataset import check_motion
from so101.collection.common import JOINTS, RAW_DIR, ROLES, ROOT, SIM_RAW_DIR, TASKS_FILE, read_json, use_utf8_console, write_json
from so101.collection.sim import SimFollower, SimLeader
from so101.collection.station import StationError

PORT = 8790
KEYFRAME_SECONDS = 1.0
# Tốc độ tối đa (độ/giây; riêng kẹp là %/giây). "Bắt kịp" dùng lúc Follower đang chạy tới tư thế của Leader.
CATCH_UP_SPEED = 45.0
MAX_SPEED = 240.0
AGENT_SPEED = 90.0
SYNCED_WITHIN = 3.0
SOURCES = ("leader", "agent")


def load_libraries() -> None:
    """Nạp phần nặng của LeRobot. Mất từ vài giây tới cả phút khi máy bận, nên trạm nạp sẵn ngay lúc mở."""
    import lerobot.datasets
    import lerobot.robots.so_follower
    import lerobot.teleoperators.so_leader  # noqa: F401


def step_towards(current: dict[str, float], target: dict[str, float], max_step: float) -> dict[str, float]:
    return {j: current[j] + min(max_step, max(-max_step, target[j] - current[j])) for j in JOINTS}


def joint_limits(calibration: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Giới hạn khớp theo calib, chừa 2° mỗi đầu để agent không ép tay vào chặn cơ khí."""
    limits = {}
    for joint in JOINTS:
        if joint == "gripper":
            limits[joint] = (0.0, 100.0)
        elif joint in calibration:
            half = (calibration[joint].range_max - calibration[joint].range_min) * 180 / 4095
            limits[joint] = (-half + 2, half - 2)
        else:
            limits[joint] = (-90.0, 90.0)
    return limits


class Collector:
    def __init__(self, sim: bool) -> None:
        self.sim = sim
        self.raw_dir = SIM_RAW_DIR if sim else RAW_DIR
        self.lock = threading.RLock()  # trạng thái và dataset
        self.bus_lock = threading.Lock()  # đường truyền tới motor; dừng khẩn chỉ cần khóa này
        self.follower: Any = None
        self.leader: Any = None
        self.station: dict[str, Any] = {}
        self.fps = 30
        self.state = "offline"  # offline, connecting, ready, recording, labeling, saving
        self.message = ""
        self.warnings: list[str] = []
        self.source: str | None = None  # nguồn đang điều khiển; None = Follower giữ nguyên tư thế
        self.synced = False
        self.estopped = False
        self.command: dict[str, float] = {}
        self.agent_target: dict[str, float] | None = None
        self.measured: dict[str, float] = {}
        self.images: dict[str, np.ndarray] = {}
        self.dataset: Any = None
        self.session: dict[str, Any] | None = None
        self.session_dir: Path | None = None
        self.episode: dict[str, Any] | None = None
        self.running = False
        self.thread: threading.Thread | None = None
        self.keyframe_pool = ThreadPoolExecutor(max_workers=1)

    # ------------------------------------------------------------ thiết bị

    def connect(self) -> None:
        with self.lock:
            if self.state != "offline":
                raise StationError("Trạm đang kết nối rồi")
            self.state, self.message = "connecting", "Đang nhận thiết bị..."
        try:
            load_libraries()
            if self.sim:
                self.station = {"version": 0, "fps": 30, "record_motor_current": False, "cameras": {}, "arms": {}}
                self.follower, self.leader = SimFollower(["front", "wrist"]), SimLeader()
            else:
                self.station = station_module.load_station()
                self.follower, self.leader = station_module.connect_arms(self.station)
            self.fps = self.station["fps"]
            observation = self.follower.get_observation()
            self._remember(observation)
            self.command = dict(self.measured)
            self.warnings = [] if self.sim else station_module.view_warnings(self.station, self.images)
        except Exception as error:
            self._close_devices()
            with self.lock:
                self.state, self.message = "offline", str(error)
            raise StationError(str(error)) from error
        with self.lock:
            self.source, self.synced, self.estopped, self.agent_target = None, False, False, None
            self.state, self.message = "ready", ""
            self.running = True
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def disconnect(self) -> None:
        with self.lock:
            if self.state in ("recording", "labeling", "saving"):
                raise StationError("Hoàn tất lượt đang thu trước khi ngắt kết nối")
            self.end_session()
            self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        self._close_devices()
        with self.lock:
            self.state, self.message = "offline", ""

    def _close_devices(self) -> None:
        with self.bus_lock:
            if self.sim:
                self.follower = self.leader = None
                return
            station_module.close_devices(self.leader, self.follower)
            self.follower = self.leader = None

    # ------------------------------------------------------------ điều khiển

    def engage(self, source: str) -> None:
        if source not in SOURCES:
            raise StationError(f"Nguồn điều khiển phải là một trong {', '.join(SOURCES)}")
        with self.lock:
            self._require("ready")
            if self.estopped:
                raise StationError("Đang dừng khẩn. Bấm Mở lại sau khi kiểm tra xung quanh")
            self.command, self.agent_target = dict(self.measured), None
            self.source, self.synced = source, False

    def release(self) -> None:
        with self.lock:
            self._require("ready")
            self.source, self.synced, self.agent_target = None, False, None

    def agent_move(self, targets: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.source != "agent":
                raise StationError("Nguồn điều khiển chưa phải là agent")
            limits = joint_limits(self.follower.calibration)
            checked = {}
            for joint, value in targets.items():
                if joint not in JOINTS:
                    raise StationError(f"Không có khớp '{joint}'. Các khớp: {', '.join(JOINTS)}")
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise StationError(f"{joint}: giá trị phải là số")
                low, high = limits[joint]
                if not low <= value <= high:
                    raise StationError(f"{joint}: {value:.1f} nằm ngoài giới hạn {low:.0f} đến {high:.0f}")
                checked[joint] = float(value)
            self.agent_target = (self.agent_target or dict(self.command)) | checked
            distance = max(abs(self.agent_target[j] - self.command[j]) for j in JOINTS)
            return {"target": self.agent_target, "seconds": round(distance / AGENT_SPEED, 2)}

    def emergency_stop(self) -> None:
        # Đặt cờ trước rồi mới chờ khóa: vòng điều khiển kiểm tra cờ này bên trong bus_lock ngay trước khi gửi lệnh,
        # nên sau khi nhả lực sẽ không còn lệnh nào được gửi.
        self.estopped = True
        try:
            with self.bus_lock:
                if self.follower is not None:
                    self.follower.bus.disable_torque(num_retry=5)
        except Exception as error:
            raise StationError(f"KHÔNG xác nhận được tay đã nhả lực. RÚT NGUỒN NGAY. ({error})") from error
        finally:
            with self.lock:
                self.source, self.synced, self.agent_target = None, False, None
                if self.state == "recording":
                    self._finish_episode("dừng khẩn giữa lượt")

    def reset_emergency_stop(self) -> None:
        with self.lock:
            if not self.estopped:
                return
            if self.follower is None:
                raise StationError("Chưa kết nối thiết bị")
            with self.bus_lock:
                if not self.sim:
                    # Đặt mục tiêu bằng vị trí hiện tại trước khi bật lực, để tay không giật về chỗ cũ.
                    bus = self.follower.bus
                    bus.sync_write("Goal_Position", bus.sync_read("Present_Position", num_retry=3))
                self.follower.bus.enable_torque(num_retry=3)
                self.estopped = False
            self.message = ""

    def _next_command(self) -> dict[str, float]:
        if self.source is None or self.estopped:
            return self.command
        if self.source == "leader":
            action = self.leader.get_action()
            target, top_speed = {j: float(action[f"{j}.pos"]) for j in JOINTS}, MAX_SPEED
        else:
            target, top_speed = self.agent_target or self.command, AGENT_SPEED
        if not all(math.isfinite(value) for value in target.values()):
            raise StationError("Vị trí đọc từ tay điều khiển không hợp lệ")
        if not self.synced and max(abs(target[j] - self.command[j]) for j in JOINTS) <= SYNCED_WITHIN:
            self.synced = True
        speed = top_speed if self.synced else min(top_speed, CATCH_UP_SPEED)
        return step_towards(self.command, target, speed / self.fps)

    def _remember(self, observation: dict[str, Any]) -> None:
        self.measured = {j: float(observation[f"{j}.pos"]) for j in JOINTS}
        self.images = {name: observation[name] for name in self.follower.cameras}

    def _loop(self) -> None:
        period, next_tick, failures = 1 / self.fps, time.perf_counter(), 0
        while self.running:
            now = time.perf_counter()
            try:
                with self.bus_lock:
                    observation = self.follower.get_observation()
                    current = (
                        self.follower.bus.sync_read("Present_Current", num_retry=1)
                        if self.station["record_motor_current"]
                        else None
                    )
                with self.lock:
                    self._remember(observation)
                    with self.bus_lock:
                        command = self._next_command()
                        if self.source is not None and not self.estopped:
                            self.follower.send_action({f"{j}.pos": command[j] for j in JOINTS})
                            self.command = command
                    if self.state == "recording":
                        self._record_frame(observation, current, now)
                failures = 0
            except Exception as error:
                failures += 1
                if failures >= 3:  # một gói tin hỏng là bình thường, 3 lần liền là mất thiết bị
                    self._device_lost(error)
                    return
            next_tick += period
            delay = next_tick - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.perf_counter()

    def _device_lost(self, error: Exception) -> None:
        with self.lock:
            self.running = False
            if self.state in ("recording", "labeling"):
                self._drop_episode()
            self.end_session()
            self.source = None
        self._close_devices()
        with self.lock:
            self.state = "offline"
            self.message = f"Mất kết nối thiết bị, lượt đang thu đã bị bỏ. Kiểm tra cáp rồi kết nối lại. ({error})"

    # ------------------------------------------------------------ buổi thu

    def start_session(self, task_id: str, operator: str) -> None:
        tasks = read_json(TASKS_FILE)
        if task_id not in tasks:
            raise StationError(f"Không có việc '{task_id}' trong tasks.json")
        operator = operator.strip()[:40]
        if not operator:
            raise StationError("Nhập tên người thu")
        with self.lock:
            self._require("ready")
            self.end_session()
            started = datetime.now()
            directory = self.raw_dir / task_id / f"{started:%Y%m%d_%H%M%S}"
            commit = subprocess.run(
                ["git", "-C", str(ROOT / "lerobot"), "rev-parse", "HEAD"], capture_output=True, text=True
            ).stdout.strip()
            calibration = {
                role: read_json(station_module.calibration_file(role, self.station["arms"][role]["id"]))
                for role in ROLES if not self.sim
            }
            self.session = {
                "task_id": task_id,
                "task": tasks[task_id],
                "operator": operator,
                "started_at": started.isoformat(timespec="seconds"),
                "simulated": self.sim,
                "calibration_id": "sim" if self.sim else station_module.calibration_id(self.station),
                "calibration": calibration,
                "station": self.station,
                "warnings_at_start": self.warnings,
                "lerobot_commit": commit,
            }
            directory.mkdir(parents=True)
            self.session_dir = directory
            write_json(directory / "session.json", self.session)
            for name, image in self.images.items():
                station_module.save_image(directory / "views" / f"{name}.png", image)

    def end_session(self) -> None:
        with self.lock:
            if self.session is None:
                return
            if self.episode is not None:
                raise StationError("Gắn nhãn hoặc bỏ lượt vừa thu trước khi kết thúc")
            if self.dataset is not None:
                self.dataset.finalize()
            elif self.session_dir and not (self.session_dir / "labels.jsonl").exists():
                shutil.rmtree(self.session_dir)  # chưa lưu lượt nào
            self.dataset = self.session = self.session_dir = None

    def _features(self) -> dict[str, Any]:
        """Phần model học, cộng các cột info.* chỉ để kiểm tra. LeRobot không đưa cột info.* vào model."""
        names = list(JOINTS)
        features: dict[str, Any] = {
            "observation.state": {"dtype": "float32", "shape": (6,), "names": [f"{j}.pos" for j in names]},
            "action": {"dtype": "float32", "shape": (6,), "names": [f"{j}.pos" for j in names]},
            "info.episode_uid": {"dtype": "int64", "shape": (1,), "names": None},
            "info.capture_time": {"dtype": "float64", "shape": (1,), "names": None},
        }
        for name, image in self.images.items():
            features[f"observation.images.{name}"] = {
                "dtype": "video", "shape": image.shape, "names": ["height", "width", "channels"]
            }
            features[f"info.camera_age_ms.{name}"] = {"dtype": "float32", "shape": (1,), "names": None}
        if self.station["record_motor_current"]:
            features["info.motor_current"] = {"dtype": "float32", "shape": (6,), "names": names}
        return features

    def _open_dataset(self) -> None:
        from lerobot.datasets import LeRobotDataset

        root = self.session_dir / "lerobot"
        options = {"root": root, "streaming_encoding": True, "encoder_threads": 2, "encoder_queue_maxsize": 90}
        repo_id = f"local/{self.session['task_id']}"
        if root.exists():
            self.dataset = LeRobotDataset.resume(repo_id, **options)
        else:
            self.dataset = LeRobotDataset.create(
                repo_id, fps=self.fps, features=self._features(), robot_type=self.follower.robot_type, **options
            )

    # ------------------------------------------------------------ một lượt

    def start_episode(self, position: int) -> None:
        with self.lock:
            self._require("ready")
            if self.session is None:
                raise StationError("Bắt đầu buổi thu trước")
            if self.source is None:
                raise StationError("Bật điều khiển trước")
            if not self.synced:
                raise StationError("Chờ Follower chạy tới đúng tư thế của tay điều khiển")
            if not 1 <= position <= self.session["task"]["positions"]:
                raise StationError("Vị trí đặt vật không hợp lệ")
            if self.dataset is None:
                self._open_dataset()
            self.episode = {
                "uid": time.time_ns() // 1_000_000,
                "position": position,
                "source": self.source,
                "times": [], "states": [], "actions": [], "brightness": [], "ages": [],
                "last_keyframe": -math.inf,
                "problems": [],
            }
            self.state = "recording"

    def _record_frame(self, observation: dict[str, Any], current: dict[str, float] | None, now: float) -> None:
        episode = self.episode
        if not episode["times"]:
            episode["start"] = now
        elapsed = now - episode["start"]
        state = np.array([self.measured[j] for j in JOINTS], dtype=np.float32)
        action = np.array([self.command[j] for j in JOINTS], dtype=np.float32)
        frame: dict[str, Any] = {
            "observation.state": state,
            "action": action,
            "info.episode_uid": np.array([episode["uid"]], dtype=np.int64),
            "info.capture_time": np.array([elapsed], dtype=np.float64),
            "task": self.session["task"]["instruction"],
        }
        ages = []
        for name, camera in self.follower.cameras.items():
            stamp = camera.latest_timestamp
            age = max(0.0, (now - stamp) * 1000) if stamp else 0.0
            ages.append(age)
            frame[f"observation.images.{name}"] = observation[name]
            frame[f"info.camera_age_ms.{name}"] = np.array([age], dtype=np.float32)
        if current is not None:
            frame["info.motor_current"] = np.array([current[j] for j in JOINTS], dtype=np.float32)
        self.dataset.add_frame(frame)

        episode["times"].append(elapsed)
        episode["states"].append(state)
        episode["actions"].append(action)
        episode["ages"].append(ages)
        episode["brightness"].append([float(image[::16, ::16].mean()) for image in self.images.values()])
        if elapsed - episode["last_keyframe"] >= KEYFRAME_SECONDS:
            episode["last_keyframe"] = elapsed
            folder = self.session_dir / "keyframes" / str(episode["uid"])
            for name, image in self.images.items():
                path = folder / f"{name}_{len(episode['times']) - 1:06d}.png"
                self.keyframe_pool.submit(station_module.save_image, path, image.copy())
        if elapsed >= self.session["task"]["max_seconds"]:
            self._finish_episode("chạm giới hạn thời gian")

    def stop_episode(self) -> None:
        with self.lock:
            self._require("recording")
            self._finish_episode(None)

    def _finish_episode(self, reason: str | None) -> None:
        episode = self.episode
        if not episode["times"]:
            self._drop_episode()
            return
        times = np.array(episode["times"])
        problems, _ = check_motion(np.stack(episode["actions"]), np.stack(episode["states"]), self.fps)
        gaps = np.diff(times)
        late = int((gaps > 1.5 / self.fps).sum())
        if len(gaps) and late > 0.05 * len(gaps):
            problems.append(f"lỡ nhịp {late}/{len(gaps)} khung hình")
        for name, brightness, age in zip(
            self.images, np.mean(episode["brightness"], axis=0), np.max(episode["ages"], axis=0), strict=True
        ):
            if not 40 <= brightness <= 215:
                problems.append(f"camera {name} quá tối hoặc quá sáng")
            if age > 150:
                problems.append(f"camera {name} có lúc trễ {age:.0f} ms")
        episode["problems"] = problems + ([reason] if reason else [])
        self.state = "labeling"

    def label_episode(self, success: bool, note: str) -> None:
        with self.lock:
            self._require("labeling")
            self.state = "saving"
            episode, times = self.episode, self.episode["times"]
        try:
            index = self.dataset.num_episodes
            self.dataset.save_episode()
            # Đóng file sau từng lượt: nếu mất điện, các lượt đã lưu vẫn đọc được.
            self.dataset.finalize()
            label = {
                "uid": episode["uid"],
                "episode_index": index,
                "success": success,
                "position": episode["position"],
                "source": episode["source"],
                "operator": self.session["operator"],
                "note": note.strip()[:300],
                "problems": episode["problems"],
                "frames": len(times),
                "seconds": round(times[-1], 2),
                "real_fps": round((len(times) - 1) / times[-1], 2) if times[-1] else 0.0,
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
            with (self.session_dir / "labels.jsonl").open("a", encoding="utf-8") as file:
                file.write(json.dumps(label, ensure_ascii=False) + "\n")
            self._open_dataset()
        except Exception as error:
            with self.lock:
                self.message = f"Không lưu được lượt vừa thu: {error}"
                self.dataset, self.episode, self.state = None, None, "ready"
            raise
        with self.lock:
            self.episode, self.state = None, "ready"

    def discard_episode(self) -> None:
        with self.lock:
            self._require("recording", "labeling")
            self._drop_episode()

    def _drop_episode(self) -> None:
        if self.dataset is not None and self.dataset.has_pending_frames():
            self.dataset.clear_episode_buffer()
        folder = self.session_dir / "keyframes" / str(self.episode["uid"])
        self.keyframe_pool.submit(shutil.rmtree, folder, True)
        self.episode, self.state = None, "ready"

    # ------------------------------------------------------------ thông tin cho giao diện

    def _require(self, *states: str) -> None:
        if self.state not in states:
            raise StationError(
                {
                    "offline": "Chưa kết nối thiết bị",
                    "connecting": "Đang kết nối, chờ một chút",
                    "ready": "Chưa có lượt nào đang thu",
                    "recording": "Đang thu, hãy kết thúc lượt trước",
                    "labeling": "Gắn nhãn lượt vừa thu trước",
                    "saving": "Đang lưu, chờ một chút",
                }[self.state]
            )

    def progress(self, task_id: str) -> dict[str, int]:
        """Số lượt thành công đã có ở từng vị trí, tính trên mọi buổi thu của việc này."""
        counts: dict[str, int] = {}
        for path in (self.raw_dir / task_id).glob("*/labels.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                label = json.loads(line)
                if label["success"]:
                    counts[str(label["position"])] = counts.get(str(label["position"]), 0) + 1
        return counts

    def status(self) -> dict[str, Any]:
        with self.lock:
            tasks = read_json(TASKS_FILE)
            session = self.session and {k: self.session[k] for k in ("task_id", "task", "operator", "started_at")}
            counts = self.progress(self.session["task_id"]) if self.session else {}
            position = None
            if self.session:
                # Gợi ý vị trí đang ít lượt nhất, nên data tự cân bằng giữa các vị trí.
                position = min(range(1, self.session["task"]["positions"] + 1), key=lambda p: counts.get(str(p), 0))
            limits = joint_limits(self.follower.calibration) if self.follower else {}
            return {
                "state": self.state,
                "simulated": self.sim,
                "message": self.message,
                "warnings": self.warnings,
                "source": self.source,
                "synced": self.synced,
                "estopped": self.estopped,
                "cameras": list(self.images),
                "joints": {j: round(v, 1) for j, v in self.measured.items()},
                "joint_limits": {j: [round(v, 1) for v in limit] for j, limit in limits.items()},
                "tasks": tasks,
                "session": session,
                "progress": counts,
                "suggested_position": position,
                "episode": self.episode
                and {
                    "position": self.episode["position"],
                    "seconds": round(self.episode["times"][-1], 1) if self.episode["times"] else 0.0,
                    "problems": self.episode["problems"],
                },
            }

    def preview(self, name: str) -> bytes | None:
        image = self.images.get(name)
        if image is None:
            return None
        return cv2.imencode(".jpg", cv2.cvtColor(image, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


class Handler(BaseHTTPRequestHandler):
    collector: Collector
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: Any) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _local(self) -> bool:
        """Chỉ nhận yêu cầu từ chính trang này, để một trang web lạ đang mở không điều khiển được tay."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin.removeprefix("http://") in hosts)

    def do_GET(self) -> None:
        if not self._local():
            self._json(403, {"error": "Chỉ dùng được trên máy này"})
        elif self.path == "/":
            self._send(200, Path(__file__).with_name("collector.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self._json(200, self.collector.status())
        elif self.path.startswith("/camera/"):
            image = self.collector.preview(self.path.removeprefix("/camera/").split("?")[0])
            if image is None:
                self._json(404, {"error": "Chưa có hình"})
            else:
                self._send(200, image, "image/jpeg")
        else:
            self._json(404, {"error": "Không có trang này"})

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "0")
        body = self.rfile.read(int(length)) if length.isdigit() and int(length) <= 65536 else None
        if body is None:
            self.close_connection = True
            return self._json(400, {"error": "Yêu cầu không hợp lệ"})
        if not self._local():
            return self._json(403, {"error": "Chỉ dùng được trên máy này"})
        c = self.collector
        try:
            data = json.loads(body or b"{}")
            if not isinstance(data, dict):
                raise StationError("Dữ liệu gửi lên phải là một object JSON")
            actions = {
                "/api/connect": lambda: c.connect(),
                "/api/disconnect": lambda: c.disconnect(),
                "/api/session/start": lambda: c.start_session(str(data["task_id"]), str(data["operator"])),
                "/api/session/end": lambda: c.end_session(),
                "/api/engage": lambda: c.engage(str(data["source"])),
                "/api/release": lambda: c.release(),
                "/api/episode/start": lambda: c.start_episode(int(data["position"])),
                "/api/episode/stop": lambda: c.stop_episode(),
                "/api/episode/label": lambda: c.label_episode(data["success"] is True, str(data.get("note", ""))),
                "/api/episode/discard": lambda: c.discard_episode(),
                "/api/agent/move": lambda: c.agent_move(data["joints"]),
                "/api/estop": lambda: c.emergency_stop(),
                "/api/estop/reset": lambda: c.reset_emergency_stop(),
            }
            if self.path not in actions:
                return self._json(404, {"error": "Không có lệnh này"})
            result = actions[self.path]()
            self._json(200, {"ok": True, "result": result})
        except KeyError as error:
            self._json(400, {"error": f"Thiếu thông tin {error}"})
        except (StationError, ValueError, TypeError, AttributeError) as error:
            self._json(400, {"error": str(error)})
        except Exception as error:
            self._json(500, {"error": f"{type(error).__name__}: {error}"})


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # trên Windows, True cho phép 2 trạm cùng chiếm một cổng
    request_queue_size = 128  # mặc định 5: máy bận thì Windows từ chối kết nối, kể cả lệnh dừng khẩn


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Trạm thu data SO-ARM101")
    parser.add_argument("--sim", action="store_true", help="dùng tay và camera mô phỏng")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()

    collector = Collector(options.sim)
    Handler.collector = collector
    url = f"http://127.0.0.1:{options.port}/"
    try:
        server = Server(("127.0.0.1", options.port), Handler)
    except OSError:
        print(f"Trạm thu đã chạy sẵn ở {url}")
        if not options.no_browser:
            webbrowser.open(url)
        return 1
    if sys.platform == "win32":  # ưu tiên hơn chương trình khác, để máy bận không làm lỡ nhịp ghi hình
        above_normal = 0x8000
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), above_normal)
    threading.Thread(target=load_libraries, daemon=True).start()
    print(f"Trạm thu data: {url}\nĐóng cửa sổ này hoặc nhấn Ctrl+C để tắt.")
    if not options.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if collector.state in ("recording", "labeling"):
            collector.discard_episode()
        if collector.state != "offline":
            collector.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

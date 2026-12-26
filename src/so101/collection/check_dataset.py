"""Kiểm tra chất lượng dataset trong data/ready trước khi huấn luyện. Không sửa dữ liệu.

    .\\.venv-ai\\Scripts\\python.exe -m so101.collection.check_dataset TEN_DATASET
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from so101.collection.common import JOINTS, READY_DIR, use_utf8_console

MIN_SECONDS = 3.0
MAX_JUMP_DEG = 25.0  # thay đổi action giữa 2 frame liên tiếp
MAX_OFFSET_DEG = 8.0  # lệch action - state lúc tay đứng yên
MAX_IDLE_SECONDS = 2.0
MAX_LAG_FRAMES = 15
STILL_DEG = 0.5  # dao động dưới mức này trong 1 frame coi như đứng yên


def estimate_lag(action: np.ndarray, state: np.ndarray) -> int:
    """Số frame mà state chạy sau action, chọn theo sai số nhỏ nhất."""
    limit = min(MAX_LAG_FRAMES, len(action) // 4)
    errors = [np.abs(action[: len(action) - k] - state[k:]).mean() for k in range(limit + 1)]
    return int(np.argmin(errors))


def longest_idle_edge(action: np.ndarray) -> int:
    """Số frame đứng yên ở đầu hoặc cuối lượt, lấy phần dài hơn."""
    moving = np.flatnonzero(np.abs(np.diff(action, axis=0)).max(axis=1) > STILL_DEG)
    if len(moving) == 0:
        return len(action)
    return int(max(moving[0], len(action) - 2 - moving[-1]))


def check_motion(action: np.ndarray, state: np.ndarray, fps: int) -> tuple[list[str], int]:
    if not (np.isfinite(action).all() and np.isfinite(state).all()):
        return ["có giá trị NaN/inf"], 0
    problems = []
    if len(action) < MIN_SECONDS * fps:
        problems.append(f"quá ngắn ({len(action) / fps:.1f}s)")
    if len(action) < 8:
        return problems, 0

    # Khớp kẹp tính theo 0..100 nên không áp ngưỡng độ cho nó.
    jumps = np.abs(np.diff(action[:, :5], axis=0)).max(axis=0)
    if jumps.max() > MAX_JUMP_DEG:
        problems.append(f"action nhảy {jumps.max():.0f}° trong 1 frame ở {JOINTS[int(jumps.argmax())]}")

    still = np.abs(np.diff(action[:, :5], axis=0)).max(axis=1) <= STILL_DEG
    settled = np.flatnonzero(np.convolve(still, np.ones(5), mode="valid") == 5) + 5
    if len(settled):
        offset = np.median(action[settled, :5] - state[settled, :5], axis=0)
        worst = int(np.abs(offset).argmax())
        if abs(offset[worst]) > MAX_OFFSET_DEG:
            problems.append(f"Leader và Follower lệch cố định {offset[worst]:+.0f}° ở {JOINTS[worst]} (calib sai hoặc quá tải)")

    idle = longest_idle_edge(action) / fps
    if idle > MAX_IDLE_SECONDS:
        problems.append(f"đứng yên {idle:.1f}s ở đầu hoặc cuối")
    if np.ptp(action[:, 5]) < 10:
        problems.append("kẹp không đóng/mở")
    return problems, estimate_lag(action[:, :5], state[:, :5])


def check_images(dataset, camera: str, start: int, length: int) -> list[str]:
    picks = np.linspace(start, start + length - 1, 5).astype(int)
    images = np.stack([dataset[int(i)][camera].numpy() for i in picks])
    name = camera.removeprefix("observation.images.")
    problems = []
    brightness = images.mean() * 255
    if not 40 <= brightness <= 215:
        problems.append(f"camera {name} quá tối/sáng ({brightness:.0f}/255)")
    if np.abs(np.diff(images, axis=0)).max(axis=(1, 2, 3)).max() * 255 < 8:
        problems.append(f"camera {name} bị đứng hình")
    return problems


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Kiểm tra dataset LeRobot của SO-ARM101")
    parser.add_argument("dataset", help="tên trong data/ready, hoặc đường dẫn")
    options = parser.parse_args()
    root = READY_DIR / options.dataset
    if not root.is_dir():
        root = Path(options.dataset)
    if not (root / "meta" / "info.json").is_file():
        parser.error(f"Không thấy dataset {options.dataset}")

    from lerobot.datasets import LeRobotDataset

    dataset = LeRobotDataset(f"local/{root.name}", root=root)
    columns = dataset.hf_dataset.with_format("numpy")
    actions, states = np.stack(columns["action"][:]), np.stack(columns["observation.state"][:])
    episodes = np.asarray(columns["episode_index"][:])
    cameras = list(dataset.meta.camera_keys)

    print(f"{root.name}: {dataset.num_episodes} lượt, {dataset.num_frames} frame, {dataset.fps} fps")
    print(f"Camera: {', '.join(cameras) or 'KHÔNG CÓ'}")
    print(f"Task: {' | '.join(dataset.meta.tasks.index)}\n")

    bad, lags = [], []
    for episode in range(dataset.num_episodes):
        rows = np.flatnonzero(episodes == episode)
        problems, lag = check_motion(actions[rows], states[rows], dataset.fps)
        lags.append(lag)
        for camera in cameras:
            problems += check_images(dataset, camera, int(rows[0]), len(rows))
        if problems:
            bad.append(episode)
        print(f"  lượt {episode:3d}  {len(rows) / dataset.fps:5.1f}s  {'; '.join(problems) or 'ok'}")

    print("\nVùng khớp đã phủ (state):")
    for index, joint in enumerate(JOINTS):
        unit = "%" if joint == "gripper" else "°"
        print(f"  {joint:14s} {states[:, index].min():7.1f} .. {states[:, index].max():7.1f} {unit}")
    print(f"Follower trễ sau lệnh khoảng {np.median(lags) / dataset.fps * 1000:.0f} ms")

    if bad:
        print(f"\nXem lại {len(bad)} lượt: {bad}")
        print("Xem hình: .\\.venv-ai\\Scripts\\lerobot-dataset-viz.exe "
              f'--repo-id local/{root.name} --root "{root}" --episode-index {bad[0]}')
        print("Muốn loại lượt nào thì sửa success thành false trong labels.jsonl của buổi thu, rồi chạy lại build_dataset.py")
        return 1
    print("\nKhông phát hiện lỗi. Vẫn nên xem lại video vài lượt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Đường dẫn, tên khớp và phần kiểm tra calib dùng chung cho trạm thu data."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ARM_CONFIG = ROOT / "mcp_server" / "config.json"  # chỉ đọc
TASKS_FILE = HERE / "tasks.json"
STATION_DIR = HERE / "station"  # kết quả setup: hồ sơ thiết bị, calib, ảnh mốc camera
RAW_DIR = HERE / "raw"  # data gốc, mỗi buổi thu một thư mục, không sửa
SIM_RAW_DIR = HERE / "raw_sim"  # data mô phỏng, tách hẳn để không lẫn vào data thật
READY_DIR = HERE / "ready"  # dataset đã lọc và gộp, dùng để train
MODELS_DIR = HERE / "models"

JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper")
ROLES = ("follower", "leader")
# Hành trình tối thiểu (độ) mà một lần calib đúng phải ghi được, khoảng 75% hành trình trong URDF SO-101.
# wrist_roll không có trong bảng vì LeRobot luôn ghi trọn vòng 0..4095 cho khớp này.
MIN_SPAN_DEG = {
    "shoulder_pan": 165.0,
    "shoulder_lift": 150.0,
    "elbow_flex": 145.0,
    "wrist_flex": 140.0,
    "gripper": 60.0,
}


def use_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    """Ghi qua file tạm để mất điện giữa chừng không làm hỏng file cũ."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    pending.replace(path)


def span_deg(joint_calibration: dict[str, int]) -> float:
    return (joint_calibration["range_max"] - joint_calibration["range_min"]) * 360 / 4095


def calibration_problems(role: str, path: Path) -> list[str]:
    if not path.is_file():
        return [f"{role}: chưa calib"]
    calibration = read_json(path)
    problems = []
    for joint in JOINTS:
        if joint not in calibration:
            problems.append(f"{role}.{joint}: thiếu trong file calib")
        elif joint in MIN_SPAN_DEG and span_deg(calibration[joint]) < MIN_SPAN_DEG[joint]:
            problems.append(
                f"{role}.{joint}: chỉ ghi được {span_deg(calibration[joint]):.0f}° hành trình, "
                f"cần ít nhất {MIN_SPAN_DEG[joint]:.0f}°"
            )
    return problems

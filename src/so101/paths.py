"""Vị trí các thư mục của dự án. Mọi module lấy đường dẫn ở đây."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ARM_CONFIG = ROOT / "config" / "arms.json"  # cổng COM, giới hạn khớp, hồ sơ hiệu chuẩn
TASKS_FILE = ROOT / "config" / "tasks.json"  # các việc thu dữ liệu

DATA_DIR = ROOT / "data"
DIAGNOSTICS_DIR = DATA_DIR / "diagnostics"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"
STATION_DIR = DATA_DIR / "station"  # kết quả setup: hồ sơ thiết bị, calib, ảnh mốc camera
RAW_DIR = DATA_DIR / "raw"  # data gốc, mỗi buổi thu một thư mục, không sửa
SIM_RAW_DIR = DATA_DIR / "raw_sim"  # data mô phỏng, tách hẳn để không lẫn vào data thật
READY_DIR = DATA_DIR / "ready"  # dataset đã lọc và gộp, dùng để train
MODELS_DIR = DATA_DIR / "models"

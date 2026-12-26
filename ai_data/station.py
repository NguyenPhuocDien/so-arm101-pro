"""Hồ sơ thiết bị của trạm thu data. Kỹ thuật viên setup một lần, người thu data không phải chỉnh gì nữa.

    .\\.venv-ai\\Scripts\\python.exe .\\ai_data\\station.py setup    nhận tay, calib, nhận camera, khóa hồ sơ
    .\\.venv-ai\\Scripts\\python.exe .\\ai_data\\station.py check    kiểm tra thiết bị có khớp hồ sơ không

Thiết bị được nhận bằng mã cố định (serial của mạch USB, đường dẫn thiết bị của camera), không theo số COM hay
số thứ tự camera, vì Windows có thể đổi các số đó sau mỗi lần cắm.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from common import (
    ARM_CONFIG,
    JOINTS,
    ROLES,
    ROOT,
    STATION_DIR,
    calibration_problems,
    read_json,
    span_deg,
    use_utf8_console,
    write_json,
)

STATION_FILE = STATION_DIR / "station.json"
CALIBRATION_DIR = STATION_DIR / "calibration"
VIEWS_DIR = STATION_DIR / "views"
DSHOW = 700  # backend OpenCV; thứ tự camera chỉ có nghĩa trong cùng một backend
VOLTAGE_RANGE = {"follower": (10.0, 13.5), "leader": (4.4, 6.0)}
MIN_FPS_RATIO = 0.9
MAX_VIEW_SHIFT_PX = 12
MAX_BRIGHTNESS_CHANGE = 40


class StationError(RuntimeError):
    """Lỗi có câu giải thích để hiện thẳng cho người dùng."""


# ---------------------------------------------------------------- hồ sơ


def load_station() -> dict[str, Any]:
    if not STATION_FILE.is_file():
        raise StationError("Trạm chưa được setup. Nhờ kỹ thuật viên chạy SETUP_THIET_BI.bat")
    return read_json(STATION_FILE)


def calibration_file(role: str, arm_id: str) -> Path:
    return CALIBRATION_DIR / role / f"{arm_id}.json"


def calibration_id(station: dict[str, Any]) -> str:
    """Mã của bộ calib. Data khác mã thì góc khớp mang nghĩa khác nên không được gộp."""
    content = b"".join(calibration_file(role, station["arms"][role]["id"]).read_bytes() for role in ROLES)
    return hashlib.sha256(content).hexdigest()[:12]


# ---------------------------------------------------------------- tìm thiết bị


def usb_serial_ports() -> dict[str, str]:
    from serial.tools import list_ports

    return {port.serial_number: port.device for port in list_ports.comports() if port.serial_number}


def find_arm_ports(arms: dict[str, dict[str, Any]]) -> dict[str, str]:
    ports = usb_serial_ports()
    missing = [role for role in ROLES if arms[role]["usb_serial_number"] not in ports]
    if missing:
        raise StationError(f"Không thấy tay {' và '.join(missing)}. Kiểm tra cáp USB và nguồn điện")
    return {role: ports[arms[role]["usb_serial_number"]] for role in ROLES}


def list_usb_cameras() -> list[dict[str, Any]]:
    from cv2_enumerate_cameras import enumerate_cameras

    return [
        {"index": camera.index, "name": camera.name, "vid": camera.vid, "pid": camera.pid, "path": camera.path}
        for camera in enumerate_cameras(DSHOW)
    ]


def resolve_usb_cameras(cameras: dict[str, dict[str, Any]], found: list[dict[str, Any]]) -> dict[str, int]:
    """Trả về số thứ tự hiện tại của từng camera USB trong hồ sơ."""
    wanted = {name: camera for name, camera in cameras.items() if camera["type"] == "usb"}
    by_path = {camera["path"]: camera["index"] for camera in found}
    result = {name: by_path[camera["path"]] for name, camera in wanted.items() if camera["path"] in by_path}
    missing = [name for name in wanted if name not in result]
    # Cắm sang cổng USB khác thì path đổi. Chỉ tự nhận lại khi không thể nhầm: thiếu đúng 1 camera
    # và còn đúng 1 camera cùng loại chưa được dùng.
    if len(missing) == 1:
        camera = wanted[missing[0]]
        spare = [
            c for c in found
            if c["index"] not in result.values() and (c["vid"], c["pid"]) == (camera["vid"], camera["pid"])
        ]
        if len(spare) == 1:
            result[missing[0]] = spare[0]["index"]
            missing = []
    if missing:
        raise StationError(f"Không thấy camera {', '.join(missing)}. Cắm lại đúng cổng USB đã dán nhãn")
    return result


def camera_configs(cameras: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Đổi mô tả camera trong hồ sơ thành cấu hình camera của LeRobot."""
    indexes = resolve_usb_cameras(cameras, list_usb_cameras()) if any(
        camera["type"] == "usb" for camera in cameras.values()
    ) else {}
    configs: dict[str, Any] = {}
    for name, camera in cameras.items():
        size = {key: camera[key] for key in ("width", "height", "fps")}
        if camera["type"] == "usb":
            from lerobot.cameras.opencv import OpenCVCameraConfig

            configs[name] = OpenCVCameraConfig(
                index_or_path=indexes[name], fourcc=camera["fourcc"], backend=DSHOW, **size
            )
        elif camera["type"] == "network":
            from lerobot.cameras.zmq import ZMQCameraConfig

            configs[name] = ZMQCameraConfig(
                server_address=camera["address"], port=camera["port"], camera_name=camera["camera_name"], **size
            )
        else:
            raise StationError(f"Camera {name}: không hỗ trợ loại '{camera['type']}'")
    return configs


# ---------------------------------------------------------------- kết nối


def connect_arms(station: dict[str, Any]) -> tuple[Any, Any]:
    """Mở Follower (kèm camera) và Leader theo hồ sơ, tự nạp lại calib nếu motor bị chương trình khác đổi."""
    from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
    from lerobot.teleoperators.so_leader import SO101Leader, SO101LeaderConfig

    arms = station["arms"]
    problems = [p for role in ROLES for p in calibration_problems(role, calibration_file(role, arms[role]["id"]))]
    if problems:
        raise StationError("Calib trong hồ sơ không dùng được: " + "; ".join(problems))
    ports = find_arm_ports(arms)
    for role in ROLES:
        check_voltage(role, ports[role])

    follower = SO101Follower(
        SO101FollowerConfig(
            port=ports["follower"],
            id=arms["follower"]["id"],
            calibration_dir=CALIBRATION_DIR / "follower",
            cameras=camera_configs(station["cameras"]),
        )
    )
    leader = SO101Leader(
        SO101LeaderConfig(
            port=ports["leader"], id=arms["leader"]["id"], calibration_dir=CALIBRATION_DIR / "leader"
        )
    )
    try:
        # Không dùng connect() của LeRobot: khi calib lệch nó hỏi qua bàn phím, và nó bật lực theo mục tiêu cũ
        # còn trong motor nên tay có thể giật.
        for device in (leader, follower):
            device.bus.connect()
            if not device.is_calibrated:
                device.bus.disable_torque(num_retry=3)
                device.bus.write_calibration(device.calibration)
                if not device.is_calibrated:
                    raise StationError("Không nạp được calib vào motor. Tắt nguồn tay, bật lại rồi thử lần nữa")
        leader.configure()
        for camera in follower.cameras.values():
            camera.connect()
        follower.bus.sync_write("Goal_Position", follower.bus.sync_read("Present_Position", num_retry=3))
        follower.configure()
    except BaseException:
        close_devices(leader, follower)
        raise
    return follower, leader


def close_devices(*devices: Any) -> None:
    """Đóng từng phần một: robot.disconnect() của LeRobot từ chối chạy khi chỉ một phần đã mở."""
    for device in devices:
        if device is None:
            continue
        for part in (device.bus, *getattr(device, "cameras", {}).values()):
            if part.is_connected:
                try:
                    part.disconnect()
                except Exception as error:
                    print(f"Không đóng được {part}: {error}", file=sys.stderr)


def read_voltage(port: str) -> float | None:
    """Đọc điện áp motor. Chỉ đọc, không bật lực và không ghi gì."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from feetech_raw_driver import FeetechRawBus

    bus = FeetechRawBus(port)
    bus.connect()
    try:
        readings = [state["voltage_v"] for i in range(1, 7) if (state := bus.read_servo_state(i))]
    finally:
        bus.disconnect()
    return float(np.median(readings)) if readings else None


def check_voltage(role: str, port: str) -> None:
    low, high = VOLTAGE_RANGE[role]
    voltage = read_voltage(port)
    if voltage is None:
        raise StationError(f"Tay {role} ({port}) không trả lời. Kiểm tra nguồn điện của tay này")
    if not low <= voltage <= high:
        raise StationError(
            f"Tay {role} đang có {voltage:.1f}V, phải trong khoảng {low} đến {high}V. "
            "RÚT NGUỒN NGAY và kiểm tra lại adapter: Follower 12V, Leader 5V"
        )


# ---------------------------------------------------------------- kiểm tra góc nhìn


def compare_view(reference: np.ndarray, current: np.ndarray) -> tuple[float | None, float]:
    """So ảnh hiện tại với ảnh mốc: (độ lệch khung hình theo pixel hoặc None nếu không so được, chênh độ sáng)."""
    import cv2

    brightness = float(current.mean() - reference.mean())
    if reference.shape != current.shape:
        return None, brightness
    orb = cv2.ORB_create(1000)
    points_a, features_a = orb.detectAndCompute(cv2.cvtColor(reference, cv2.COLOR_RGB2GRAY), None)
    points_b, features_b = orb.detectAndCompute(cv2.cvtColor(current, cv2.COLOR_RGB2GRAY), None)
    if features_a is None or features_b is None:
        return None, brightness
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(features_a, features_b)
    if len(matches) < 20:
        return None, brightness
    source = np.float32([points_a[m.queryIdx].pt for m in matches])
    target = np.float32([points_b[m.trainIdx].pt for m in matches])
    # RANSAC bỏ qua phần chuyển động (tay, vật) và lấy chuyển động của nền, tức là của camera.
    transform, inliers = cv2.estimateAffinePartial2D(source, target, ransacReprojThreshold=3.0)
    if transform is None or int(inliers.sum()) < 15:
        return None, brightness
    height, width = reference.shape[:2]
    corners = np.array([[0, 0, 1], [width, 0, 1], [0, height, 1], [width, height, 1]], dtype=float)
    shift = np.linalg.norm(corners @ transform.T - corners[:, :2], axis=1).max()
    return float(shift), brightness


def save_image(path: Path, image: np.ndarray) -> None:
    import cv2

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cv2.imencode(path.suffix, cv2.cvtColor(image, cv2.COLOR_RGB2BGR))[1].tobytes())


def load_image(path: Path) -> np.ndarray:
    import cv2

    return cv2.cvtColor(cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def view_warnings(station: dict[str, Any], images: dict[str, np.ndarray]) -> list[str]:
    warnings = []
    for name, image in images.items():
        reference_path = VIEWS_DIR / f"{name}.png"
        if not reference_path.is_file():
            continue
        shift, brightness = compare_view(load_image(reference_path), image)
        # Camera cổ tay di chuyển theo tay nên chỉ so góc nhìn với camera cố định.
        if station["cameras"][name]["fixed"] and shift is not None and shift > MAX_VIEW_SHIFT_PX:
            warnings.append(f"Camera {name} bị xê dịch khoảng {shift:.0f} pixel so với lúc setup")
        if abs(brightness) > MAX_BRIGHTNESS_CHANGE:
            warnings.append(f"Camera {name} {'sáng' if brightness > 0 else 'tối'} hơn hẳn lúc setup")
    return warnings


# ---------------------------------------------------------------- setup (kỹ thuật viên)


def ask(question: str, choices: tuple[str, ...]) -> str:
    while True:
        answer = input(f"{question} [{'/'.join(choices)}]: ").strip().lower()
        if answer in choices:
            return answer


def setup_arms() -> dict[str, dict[str, Any]]:
    print("\n1/4  NHẬN CÁNH TAY")
    found: dict[str, dict[str, Any]] = {}
    known_ids = {role: arm["id"] for role, arm in read_json(ARM_CONFIG)["pair"].items()}
    for serial_number, port in usb_serial_ports().items():
        voltage = read_voltage(port)
        role = next((r for r, (low, high) in VOLTAGE_RANGE.items() if voltage and low <= voltage <= high), None)
        print(f"  {port}  SN {serial_number}  {f'{voltage:.1f}V' if voltage else 'không trả lời'}  -> {role or 'bỏ qua'}")
        if role is None:
            continue
        if role in found:
            raise StationError(f"Có 2 tay cùng là {role}. Rút bớt tay không dùng rồi chạy lại")
        found[role] = {
            "usb_serial_number": serial_number,
            "id": known_ids[role],
            "nominal_voltage_v": 12.0 if role == "follower" else 5.0,
        }
    missing = [role for role in ROLES if role not in found]
    if missing:
        raise StationError(f"Chưa thấy tay {' và '.join(missing)}. Kiểm tra cáp USB, nguồn điện, rồi ngắt kết nối trên Web UI")
    if ask("  Vai trò trên có đúng với nhãn dán trên từng tay không?", ("y", "n")) == "n":
        raise StationError("Dừng lại. Vai trò được suy từ điện áp, nên có thể adapter đang cắm nhầm tay")
    return found


def setup_calibration(arms: dict[str, dict[str, Any]]) -> None:
    print("\n2/4  CALIB")
    for role in ROLES:
        path = calibration_file(role, arms[role]["id"])
        if not calibration_problems(role, path) and ask(f"  {role} đã có calib tốt. Giữ lại?", ("y", "n")) == "y":
            continue
        backup = path.with_suffix(".old")
        if path.is_file():
            path.replace(backup)
        kind, device_type = ("robot", "so101_follower") if role == "follower" else ("teleop", "so101_leader")
        while True:
            print(f"\n  Calib {role}: đặt các khớp ở giữa, Enter, rồi xoay TỪNG khớp hết cỡ về cả 2 phía.")
            subprocess.run(
                [
                    sys.executable, "-m", "lerobot.scripts.lerobot_calibrate",
                    f"--{kind}.type={device_type}",
                    f"--{kind}.port={find_arm_ports(arms)[role]}",
                    f"--{kind}.id={arms[role]['id']}",
                    f"--{kind}.calibration_dir={path.parent}",
                ],
                check=False,
            )
            problems = calibration_problems(role, path)
            if not problems:
                break
            print("  Chưa đạt:\n    " + "\n    ".join(problems))
            path.unlink(missing_ok=True)
            if ask("  Calib lại?", ("y", "n")) == "n":
                if backup.is_file():
                    backup.replace(path)
                raise StationError(f"Chưa calib xong {role}")
    follower, leader = (read_json(calibration_file(role, arms[role]["id"])) for role in ROLES)
    for joint in JOINTS[:4]:
        difference = abs(span_deg(follower[joint]) - span_deg(leader[joint]))
        if difference > 20:
            print(f"  [CHÚ Ý] {joint}: hành trình 2 tay lệch nhau {difference:.0f}°, có thể 1 tay chưa xoay hết")


def grab_frame(config: Any) -> np.ndarray:
    from lerobot.cameras.utils import make_cameras_from_configs

    camera = make_cameras_from_configs({"camera": config})["camera"]
    camera.connect()
    try:
        return camera.read_latest()
    finally:
        camera.disconnect()


def setup_cameras() -> dict[str, dict[str, Any]]:
    print("\n3/4  NHẬN CAMERA")
    size = {"width": 640, "height": 480, "fps": 30}
    cameras: dict[str, dict[str, Any]] = {}
    for info in list_usb_cameras():
        entry = {
            "type": "usb", "name": info["name"], "vid": info["vid"], "pid": info["pid"], "path": info["path"],
            "fourcc": "MJPG", **size,
        }
        preview = STATION_DIR / "preview.jpg"
        try:
            save_image(preview, grab_frame(camera_configs({"camera": entry})["camera"]))
        except Exception as error:
            print(f"  {info['name']}: không mở được ({error}), bỏ qua")
            continue
        os.startfile(preview)
        role = ask(f"  Ảnh vừa mở là của '{info['name']}'. Camera này là", ("front", "wrist", "side", "bo"))
        if role != "bo":
            cameras[role] = entry | {"fixed": role != "wrist"}
    while ask("  Thêm camera qua mạng (máy khác chạy image_server của LeRobot)?", ("y", "n")) == "y":
        role = ask("  Vai trò", ("front", "wrist", "side"))
        entry = {
            "type": "network", "address": input("  Địa chỉ IP: ").strip(), "port": int(input("  Cổng [5555]: ") or 5555),
            "camera_name": input("  Tên camera trên máy đó: ").strip(), **size,
        }
        save_image(STATION_DIR / "preview.jpg", grab_frame(camera_configs({"camera": entry})["camera"]))
        cameras[role] = entry | {"fixed": role != "wrist"}
    (STATION_DIR / "preview.jpg").unlink(missing_ok=True)
    if "front" not in cameras:
        raise StationError("Cần ít nhất camera front nhìn toàn cảnh bàn")
    if "wrist" not in cameras:
        print("  [CHÚ Ý] Chưa có camera wrist: gắp chính xác sẽ khó hơn nhiều")
    return cameras


def measure_cameras(cameras: dict[str, dict[str, Any]], seconds: float = 3.0) -> tuple[dict[str, np.ndarray], list[str]]:
    """Mở mọi camera cùng lúc như khi thu, để lộ lỗi thiếu băng thông USB."""
    from lerobot.cameras.utils import make_cameras_from_configs

    devices = make_cameras_from_configs(camera_configs(cameras))
    try:
        for device in devices.values():
            device.connect()
        frames, last = dict.fromkeys(devices, 0), dict.fromkeys(devices)
        start = time.perf_counter()
        while (elapsed := time.perf_counter() - start) < seconds:
            for name, device in devices.items():
                stamp = device.latest_timestamp
                if stamp != last[name]:
                    last[name] = stamp
                    frames[name] += 1
            time.sleep(0.002)
        images = {name: device.read_latest() for name, device in devices.items()}
    finally:
        for device in devices.values():
            if device.is_connected:
                device.disconnect()
    problems = []
    for name, count in frames.items():
        fps, target, brightness = count / elapsed, cameras[name]["fps"], images[name].mean()
        print(f"  camera {name}: {fps:.1f} hình/giây, độ sáng {brightness:.0f}/255")
        if fps < MIN_FPS_RATIO * target:
            problems.append(f"camera {name} chỉ đạt {fps:.0f}/{target} hình/giây: cắm thẳng vào máy, không qua hub")
        if not 40 <= brightness <= 215:
            problems.append(f"camera {name} quá tối hoặc quá sáng: chỉnh đèn")
    return images, problems


def setup() -> None:
    STATION_DIR.mkdir(exist_ok=True)
    arms = setup_arms()
    setup_calibration(arms)
    cameras = setup_cameras()
    print("\n4/4  KIỂM TRA VÀ KHÓA HỒ SƠ")
    images, problems = measure_cameras(cameras)
    if problems:
        raise StationError("; ".join(problems))
    version = read_json(STATION_FILE)["version"] + 1 if STATION_FILE.is_file() else 1
    shutil.rmtree(VIEWS_DIR, ignore_errors=True)
    for name, image in images.items():
        save_image(VIEWS_DIR / f"{name}.png", image)
    station = {
        "version": version,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "fps": 30,
        "record_motor_current": True,
        "arms": arms,
        "cameras": cameras,
    }
    write_json(STATION_FILE, station)
    print(f"\nXONG. Hồ sơ trạm phiên bản {version}, mã calib {calibration_id(station)}.")
    print("Người thu data chỉ cần mở THU_DATA.bat")


def check() -> None:
    station = load_station()
    for role, port in find_arm_ports(station["arms"]).items():
        check_voltage(role, port)
        print(f"  {role}: {port}, điện áp đúng")
    problems = [
        p for role in ROLES for p in calibration_problems(role, calibration_file(role, station["arms"][role]["id"]))
    ]
    images, camera_problems = measure_cameras(station["cameras"])
    problems += camera_problems + view_warnings(station, images)
    if problems:
        raise StationError("; ".join(problems))
    print("Thiết bị khớp hồ sơ, sẵn sàng thu data")


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Setup và kiểm tra trạm thu data")
    parser.add_argument("command", choices=("setup", "check"))
    try:
        {"setup": setup, "check": check}[parser.parse_args().command]()
    except (StationError, OSError, json.JSONDecodeError) as error:
        print(f"\n[LỖI] {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

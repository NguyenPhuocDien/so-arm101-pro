"""Local zero-dependency Web Control UI server for SO-ARM101 Pro (1 Leader 5V + 1 Follower 12V).

Runs on http://127.0.0.1:8787 using Python stdlib only.
Supports 3 switchable connection backends:
- mock         : Safe simulation (default before hardware is plugged in)
- lerobot      : Official LeRobot SOFollower (12V) + SOLeader (5V, torque OFF)
- feetech_raw  : Independent direct pyserial STS3215 protocol (fallback backend!)

Includes an integrated 60 Hz smoothed Teleop loop (Leader -> Follower) that can be
toggled live from the UI and stops immediately on E-STOP.
"""

from __future__ import annotations

import base64
import json
import math
import struct
import sys
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import serial.tools.list_ports
from feetech_raw_driver import ADDR_GOAL_POSITION, INST_WRITE, FeetechRawBus
from so101_boundary_sync import build_reference, plan_boundary_sync, run_boundary_sync
from so101_ronin_autotune import (
    CANONICAL_ORIGIN_DEG,
    auto_calibrate_follower_gripper_bounds,
    ensure_bus_unlocked_single_turn,
    map_leader_gripper_to_follower_deg,
    quintic_reset_follower_to_origin,
    quintic_smoothstep,
    read_homing_offsets_6,
    ronin_autotune_stiffness,
    sync_profile_with_magnet_invariant,
)
from so101_rs4_check import JOINT_LABELS_VI, run_gimbal_check_on_bus, run_gimbal_check_port
from so101_sp041_sync import (
    STS3215_MODEL_NUMBER,
    URDF_AXES,
    angle_to_raw_tick,
    check_single_turn_span,
    collect_burst_samples,
    detect_directions,
    endpoint_degrees,
    joint_angle,
    paired_frames,
    profile_valid,
    read_raw_positions_6,
    recenter_follower_single_turn,
    solve_so101_ik_meters,
    sync_endpoints,
    verify_sts3215_models,
)

UI_HTML_PATH = Path(__file__).parent / "index.html"
STATIC_DIR = (Path(__file__).parent / "static").resolve()
CONFIG_PATH = ROOT / "mcp_server" / "config.json"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".urdf": "application/xml; charset=utf-8",
    ".stl": "application/octet-stream",
    ".gz": "application/gzip",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

JOINT_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]
ROLES = ("follower", "leader")


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    if "pair" not in cfg:
        cfg["pair"] = {
            "follower": {"port": "COM_REPLACE_FOLLOWER", "id": "so101_follower", "nominal_voltage_v": 12.0},
            "leader": {"port": "COM_REPLACE_LEADER", "id": "so101_leader", "nominal_voltage_v": 5.0},
        }
    inv = cfg.setdefault("joint_invert", {})
    for r in ("follower", "leader"):
        r_map = inv.setdefault(r, {})
        for j in JOINT_NAMES:
            r_map.setdefault(j, False)
    # Ensure gripper software limit never blocks true mechanical jaw closure (~ -33 deg on SO-101 Follower)
    g_lim = cfg.setdefault("joint_limits_deg", {}).get("gripper", [-36.0, 105.0])
    cfg["joint_limits_deg"]["gripper"] = [min(-36.0, float(g_lim[0])), max(105.0, float(g_lim[1]))]
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_PATH.parent, delete=False) as f:
        pending = Path(f.name)
        try:
            json.dump(cfg, f, indent=2)
            f.close()
            pending.replace(CONFIG_PATH)
        finally:
            pending.unlink(missing_ok=True)


def scan_usb_ports() -> dict[str, Any]:
    ports = sorted(serial.tools.list_ports.comports(), key=lambda p: p.device)
    usb, bt = [], []
    for p in ports:
        hwid = (p.hwid or "").upper()
        desc = (p.description or "").upper()
        if "BTHENUM" in hwid or "BLUETOOTH" in desc:
            bt.append(p.device)
        else:
            usb.append(
                {
                    "device": p.device,
                    "vid_pid": f"{p.vid:04X}:{p.pid is not None and p.pid or 0:04X}"
                    if p.vid is not None and p.pid is not None
                    else "N/A",
                    "serial_number": p.serial_number or "N/A",
                    "manufacturer": p.manufacturer or "N/A",
                    "description": p.description or "",
                }
            )
    return {"usb_ports": usb, "hidden_bluetooth": bt}


class ControllerState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.cfg = load_config()
        self.backend = "mock"
        self.connected = {"follower": True, "leader": True}
        self.mock_pos = {
            "follower": dict(self.cfg["safe_poses"]["home"]),
            "leader": dict(self.cfg["safe_poses"]["home"]),
        }
        self.lerobot_devs: dict[str, Any] = {}
        self.raw_buses: dict[str, FeetechRawBus] = {}
        self.sse_buses: dict[str, dict[str, Any]] = {}
        self._observe_scan_at = 0.0
        self.teleop_active = False
        self._teleop_thread: threading.Thread | None = None
        self._setup_thread: threading.Thread | None = None
        self.boundary_last: dict[str, Any] | None = None
        self.boundary_progress = ""
        self.autotest_summary: dict[str, dict[str, Any]] = {}
        self.calib_session: dict[str, Any] | None = None
        self.sp041_pending: dict[str, dict[str, Any]] = {}
        self.teleop_sync_mode = "auto_1to1"  # "auto_1to1" | "clutch"
        self._reclutch_requested = False
        self.one_click_progress = ""
        self.ronin_last_report: list[dict[str, Any]] | None = None
        self.mock_setup_pose = dict(self.cfg["safe_poses"]["home"])
        self.event_log: list[dict[str, str]] = []
        self.log("UI khoi dong o che do MOCK (1 Follower 12V + 1 Leader 5V).")

    def log(self, msg: str, level: str = "info") -> None:
        ts = time.strftime("%H:%M:%S")
        self.event_log.append({"time": ts, "level": level, "message": msg})
        if len(self.event_log) > 60:
            self.event_log = self.event_log[-60:]

    def stop_teleop(self, reason: str = "") -> None:
        was = self.teleop_active
        self.teleop_active = False
        if was and reason:
            self.log(f"Da tat Teleop ({reason}).")

    def disconnect_all(self) -> None:
        self.stop_teleop()
        self._setup_thread = None
        self._close_calib_session()
        for role, dev in list(self.lerobot_devs.items()):
            try:
                dev.disconnect()
            except Exception as e:
                self.log(f"Warn disconnect LeRobot {role}: {e}", "warn")
        self.lerobot_devs.clear()
        for role, bus in list(self.raw_buses.items()):
            try:
                bus.disconnect()
            except Exception as e:
                self.log(f"Warn disconnect Raw {role}: {e}", "warn")
        self.raw_buses.clear()
        for key, entry in list(self.sse_buses.items()):
            try:
                entry["bus"].disconnect()
            except Exception:
                pass
        self.sse_buses.clear()
        self.connected = {"follower": False, "leader": False}

    def acquire_sse_bus(self, port_name: str) -> tuple[FeetechRawBus, bool]:
        """Thread-safe shared FeetechRawBus for 50 Hz SSE streaming (never drops Follower holding torque!)."""
        key = port_name.upper()
        with self.lock:
            for role, bus in self.raw_buses.items():
                if bus.port.upper() == key:
                    if role == "leader":
                        try:
                            bus.disable_all_torque()
                        except Exception:
                            pass
                    return bus, True
            if key in self.sse_buses:
                self.sse_buses[key]["refs"] += 1
                return self.sse_buses[key]["bus"], False
            bus = FeetechRawBus(port_name, timeout=0.05)
            bus.connect()
            # Only disable torque automatically if voltage is 5V Leader (< 9V)
            st1 = bus.read_servo_state(1)
            if not st1 or float(st1["voltage_v"]) < 9.0:
                bus.disable_all_torque()
            self.sse_buses[key] = {"bus": bus, "refs": 1}
            return bus, False

    def release_sse_bus(self, port_name: str, was_shared_raw: bool) -> None:
        if was_shared_raw:
            return
        key = port_name.upper()
        with self.lock:
            entry = self.sse_buses.get(key)
            if not entry:
                return
            entry["refs"] -= 1
            if entry["refs"] <= 0:
                self.sse_buses.pop(key, None)
                try:
                    entry["bus"].disconnect()
                except Exception:
                    pass

    def set_backend(self, backend: str) -> dict[str, Any]:
        if backend not in ("mock", "lerobot", "feetech_raw", "observe"):
            raise ValueError("Backend khong hop le")
        with self.lock:
            if backend == "observe" and self.backend == "observe":
                return self.get_status()
            if backend == "observe" and self.backend in ("lerobot", "feetech_raw") and any(self.connected.values()):
                self.disconnect_all()
            self.disconnect_all()
            self.backend = backend
            if backend == "mock":
                self.connected = {"follower": True, "leader": True}
                self.log("Da chuyen sang backend: MOCK (gia lap 1 Follower 12V + 1 Leader 5V).")
            elif backend == "observe":
                self._observe_scan_at = 0.0
                self.log("Theo dõi tay thật qua USB. Chỉ đọc vị trí khớp.")
            else:
                self.log(f"Da chuyen sang backend: {backend.upper()}. Hay bam Ket noi Follower / Leader.")
            return self.get_status()

    @staticmethod
    def _role_from_voltage(volts: float) -> str | None:
        """12V arm = Follower, 5V arm = Leader. Voltage is the source of truth, not the COM port."""
        if volts >= 9.0:
            return "follower"
        if 3.5 <= volts < 8.0:
            return "leader"
        return None

    def _probe_role(self, port: str) -> str | None:
        probe = FeetechRawBus(port, timeout=0.035)
        try:
            probe.connect()
            st = probe.read_servo_state(1)
        except OSError:
            return None
        finally:
            probe.disconnect()
        return self._role_from_voltage(float(st["voltage_v"])) if st else None

    def _raw_bus_by_voltage(self, role: str) -> FeetechRawBus | None:
        for bus in self.raw_buses.values():
            try:
                st = bus.read_servo_state(1)
            except OSError:
                continue
            if st and self._role_from_voltage(float(st["voltage_v"])) == role:
                return bus
        return None

    def _refresh_observed_ports(self) -> None:
        now = time.monotonic()
        if now < self._observe_scan_at:
            return
        self._observe_scan_at = now + 2.0
        present = {p["device"] for p in scan_usb_ports()["usb_ports"]}
        for role in list(self.raw_buses):
            if self.raw_buses[role].port not in present:
                self._drop_observed_port(role)
        held = {bus.port for bus in self.raw_buses.values()} | {e["bus"].port for e in self.sse_buses.values()}
        for device in sorted(present - held):
            if all(role in self.raw_buses for role in ROLES):
                break
            role = self._probe_role(device)
            if role is None or role in self.raw_buses:
                continue
            bus = FeetechRawBus(device)
            try:
                bus.connect()
            except OSError:
                continue
            self.raw_buses[role] = bus
            self.connected[role] = True
            label = "Follower 12V" if role == "follower" else "Leader 5V"
            self.log(f"Theo dõi {label} qua {device} (nhận theo điện áp thực tế).")

    def _drop_observed_port(self, role: str) -> None:
        self.connected[role] = False
        bus = self.raw_buses.pop(role, None)
        if bus:
            bus.disconnect()

    def connect_arm(self, side: str) -> dict[str, Any]:
        role = self._norm_role(side)
        with self.lock:
            if self._setup_thread is not None:
                raise RuntimeError("Follower đang về tư thế đã lưu.")
            if self.backend == "observe":
                self._observe_scan_at = 0.0
                return self.get_status()
            if self.backend == "mock":
                self.connected[role] = True
                self.log(f"[MOCK] Connected {role.upper()}.")
                return self.get_status()
            info = self.cfg["pair"][role]
            port = info["port"]
            if port.startswith("COM_REPLACE_") or self._probe_role(port) != role:
                port = self._auto_find_hardware_port(role)
                serial_number = next((p.serial_number for p in serial.tools.list_ports.comports() if p.device == port), None)
                info["port"] = port
                info["usb_serial_number"] = serial_number
                if role == "follower":
                    self.cfg["arms"]["follower"]["port"] = port
                save_config(self.cfg)
                label = "Follower 12V" if role == "follower" else "Leader 5V"
                self.log(f"Tự gán {label} = {port} theo điện áp đo được (cổng cũ trong cấu hình không đúng vai trò).")
            if self.backend == "lerobot":
                if role == "follower":
                    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

                    dev = SOFollower(
                        SOFollowerRobotConfig(
                            id=info["id"],
                            port=port,
                            disable_torque_on_disconnect=True,
                            use_degrees=True,
                            num_read_retries=2,
                        )
                    )
                else:
                    from lerobot.teleoperators.so_leader import SOLeader, SOLeaderTeleopConfig

                    dev = SOLeader(
                        SOLeaderTeleopConfig(
                            id=info["id"],
                            port=port,
                            use_degrees=True,
                            num_read_retries=2,
                        )
                    )
                dev.connect(calibrate=False)
                if not dev.is_calibrated:
                    dev.disconnect()
                    raise RuntimeError(
                        f"Tay {role.upper()} ({port}) chưa khớp file hiệu chuẩn LeRobot. "
                        "Hãy bấm nút 'Hiệu chuẩn trực quan' trên thanh công cụ để hiệu chuẩn 30 giây bằng giao diện!"
                    )
                if role == "leader":
                    try:
                        dev.bus.disable_torque()
                    except Exception:
                        pass
                self.lerobot_devs[role] = dev
                self.connected[role] = True
                self.log(f"[LeRobot] Connected {role.upper()} ({port}, id={info['id']}).")
            elif self.backend == "feetech_raw":
                sse_entry = self.sse_buses.pop(port.upper(), None)
                if sse_entry:
                    bus = sse_entry["bus"]
                else:
                    bus = FeetechRawBus(port)
                    bus.connect()
                if role == "leader":
                    bus.disable_all_torque()
                # Reconcile persistent 12-bit magnet invariant (`magnet_zero`) across power cycles & offset edits!
                prof = self.get_sp041_profile(role, port)
                if prof is not None:
                    try:
                        if sync_profile_with_magnet_invariant(bus, prof, auto_recenter_follower=(role == "follower")):
                            save_config(self.cfg)
                    except Exception:
                        pass
                self.raw_buses[role] = bus
                self.connected[role] = True
                self.log(
                    f"[Raw Serial] Connected {role.upper()} ({port} @ 1Mbaud"
                    + (", torque OFF" if role == "leader" else "")
                    + ")."
                )
            return self.get_status()

    @staticmethod
    def _norm_role(side: str) -> str:
        s = side.lower()
        if s in ("follower", "left"):
            return "follower"
        if s in ("leader", "right"):
            return "leader"
        raise ValueError(f"Vai tro khong hop le: {side} (dung follower hoac leader)")

    def is_joint_inverted(self, role: str, joint: str) -> bool:
        return bool(((self.cfg.get("joint_invert") or {}).get(role) or {}).get(joint, False))

    def _port_serial(self, port: str) -> str | None:
        if not port:
            return None
        key = port.upper()
        cache = self.__dict__.setdefault("_serial_cache", {})
        hit = cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < 5.0:
            return hit[1]
        sn = next((p.serial_number for p in serial.tools.list_ports.comports() if p.device.upper() == key), None)
        cache[key] = (now, sn)
        return sn

    def get_sp041_profile(self, role: str, port: str | None = None) -> dict[str, Any] | None:
        profiles = self.cfg.get("sp041_profiles") or {}
        if port:
            sn = self._port_serial(port)
            if sn and profile_valid(profiles.get(f"sn:{sn}")):
                return profiles[f"sn:{sn}"]
            if profile_valid(profiles.get(f"port:{port.upper()}")):
                return profiles[f"port:{port.upper()}"]
        if profile_valid(profiles.get(role)):
            return profiles[role]
        return None

    def _effective_sp041_sign(self, role: str, joint_idx: int, base_sign: int) -> int:
        inv = self.is_joint_inverted(role, JOINT_NAMES[joint_idx])
        return -int(base_sign) if inv else int(base_sign)

    def sp041_sync_action(self, action: str, sides: list[str] | None = None) -> dict[str, Any]:
        """Implements lephuoctai/Garbage-classification-Play-with-ARM101-leader 2-step SP041 Sync."""
        with self.lock:
            if self.backend == "mock":
                raise RuntimeError("Môi trường Mô phỏng không cần Sync phần cứng. Hãy chọn chế độ Thực tế!")
            if self.teleop_active:
                self.stop_teleop("chạy Sync khớp SP041")
            if self._setup_thread is not None:
                raise RuntimeError("Hãy chờ cánh tay dừng chuyển động trước khi Sync.")

            norm_sides = [self._norm_role(s) for s in (sides or ["follower"])]
            norm_sides = list(dict.fromkeys(norm_sides))

            if action == "clear":
                profiles = self.cfg.setdefault("sp041_profiles", {})
                for r in norm_sides:
                    self.sp041_pending.pop(r, None)
                    profiles.pop(r, None)
                    bus = self.raw_buses.get(r)
                    if bus:
                        profiles.pop(f"port:{bus.port.upper()}", None)
                        sn = self._port_serial(bus.port)
                        if sn:
                            profiles.pop(f"sn:{sn}", None)
                save_config(self.cfg)
                self.log("Đã xóa hồ sơ Sync SP041 của: " + ", ".join(s.upper() for s in norm_sides))
                return self.get_status()

            if self.backend == "lerobot":
                # Switch cleanly to direct serial so ADDR 3 / ADDR 56 can be read directly without LeRobot offset distortion
                self.auto_connect(target_backend="feetech_raw")

            # Ensure open FeetechRawBus handles for requested sides
            buses: dict[str, FeetechRawBus] = {}
            opened_temp: list[FeetechRawBus] = []
            try:
                for r in norm_sides:
                    bus = self._raw_bus_by_voltage(r)
                    if bus is None:
                        port = self._auto_find_hardware_port(r)
                        if self.backend == "feetech_raw":
                            self.cfg["pair"][r]["port"] = port
                            self.connect_arm(r)
                            bus = self.raw_buses[r]
                        else:
                            bus = FeetechRawBus(port)
                            bus.connect()
                            opened_temp.append(bus)
                    bus.disable_all_torque()
                    buses[r] = bus

                if action == "release_torque":
                    self.log("Đã nhả lực động cơ cho: " + ", ".join(f"{r.upper()} ({buses[r].port})" for r in norm_sides))
                    return self.get_status()

                # Verify STS3215 Model Number == 777 (exact protocol.ps1 / reader.ps1 check)
                for r, bus in buses.items():
                    models = verify_sts3215_models(bus)
                    bad = [f"ID {sid}={m}" for sid, m in models.items() if m != STS3215_MODEL_NUMBER]
                    if bad:
                        raise RuntimeError(f"{r.upper()} ({bus.port}) không xác minh đủ 6 servo STS3215 (model 777): {', '.join(bad)}")

                histories, now_ms = collect_burst_samples(buses, samples=5, interval_s=0.02)
                if len(norm_sides) == 2:
                    r0, r1 = norm_sides[0], norm_sides[1]
                    if not paired_frames(histories[r0][-1], histories[r1][-1], now_ms):
                        raise RuntimeError("Hai tay chưa có mẫu đồng bộ (lệch > 75 ms). Hãy giữ yên và bấm lại.")

                if action == "sync":
                    for r in norm_sides:
                        try:
                            first = sync_endpoints(histories[r], now_ms)
                        except Exception as exc:
                            raise RuntimeError(f"{r.upper()} ({buses[r].port}): {exc}") from exc
                        first["port"] = buses[r].port
                        first["usb_serial_number"] = self._port_serial(buses[r].port)
                        self.sp041_pending[r] = first
                    self.log(
                        "Bước 1 Sync mốc SP041 thành công ("
                        + ", ".join(f"{r.upper()} {buses[r].port}" for r in norm_sides)
                        + "). Giờ đưa cả 6 khớp rời mốc 2–90° rồi bấm '2. Nhận chiều'!"
                    )
                    return self.get_status()

                if action == "directions":
                    profiles = self.cfg.setdefault("sp041_profiles", {})
                    inv_cfg = self.cfg.setdefault("joint_invert", {})
                    for r in norm_sides:
                        first = self.sp041_pending.get(r)
                        if not first:
                            raise RuntimeError(f"{r.upper()}: Hãy thực hiện '1. Sync mốc' ở cuối hành trình trước khi Nhận chiều.")
                        try:
                            cal = detect_directions(histories[r], now_ms, first)
                        except Exception as exc:
                            raise RuntimeError(f"{r.upper()} ({buses[r].port}): {exc}") from exc

                        adjusted_ids: list[int] = []
                        if r == "follower":
                            adjusted_ids = recenter_follower_single_turn(buses[r], cal)

                        sn = self._port_serial(buses[r].port)
                        offsets = read_homing_offsets_6(buses[r])
                        record = {
                            **cal,
                            "magnet_zero": [(int(cal["zero"][i]) + offsets[i]) % 4096 for i in range(6)],
                            "recorded_offsets": offsets,
                            "role": r,
                            "port": buses[r].port,
                            "usb_serial_number": sn,
                            "synced_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "recentered_ids": adjusted_ids,
                        }
                        profiles[r] = record
                        profiles[f"port:{buses[r].port.upper()}"] = record
                        if sn:
                            profiles[f"sn:{sn}"] = record
                        # Reset manual per-ID invert flags since auto-direction just detected true signs
                        inv_cfg[r] = {j: False for j in JOINT_NAMES}
                        self.sp041_pending.pop(r, None)
                        adj_note = f" (đã căn giữa chống nhảy vòng 0/4095 cho ID {adjusted_ids})" if adjusted_ids else ""
                        self.log(
                            f"Bước 2 Nhận chiều SP041 hoàn tất cho {r.upper()} ({buses[r].port}): "
                            f"chiều ID 1–6 = {cal['sign']}{adj_note}!"
                        )
                    save_config(self.cfg)
                    return self.get_status()

                raise ValueError(f"Thao tác Sync SP041 không hợp lệ: {action}")
            finally:
                for b_tmp in opened_temp:
                    b_tmp.disconnect()

    def _invert_value(self, joint: str, val: float, *, lerobot_norm: bool = False, mock_range: bool = False) -> float:
        if lerobot_norm and joint == "gripper":
            return round(100.0 - float(val), 2)
        if mock_range:
            lo, hi = self.cfg["joint_limits_deg"][joint]
            return round(float(lo) + float(hi) - float(val), 2)
        return round(-float(val), 2)

    def set_joint_invert(self, side: str, joint: str | None = None, inverted: bool | None = None, reset_all: bool = False) -> dict[str, Any]:
        role = self._norm_role(side)
        with self.lock:
            if self.teleop_active:
                self.stop_teleop("đổi chiều ID khớp — hãy bật lại Teleop để bám mượt an toàn")
            inv = self.cfg.setdefault("joint_invert", {}).setdefault(role, {})
            if reset_all:
                for j in JOINT_NAMES:
                    inv[j] = False
                save_config(self.cfg)
                self.log(f"Đã đặt lại chiều mặc định cho toàn bộ ID 1–6 của {role.upper()}.")
                return self.get_status()
            if joint not in JOINT_NAMES:
                raise ValueError(f"Khớp không hợp lệ: {joint}")
            next_val = (not bool(inv.get(joint, False))) if inverted is None else bool(inverted)
            inv[joint] = next_val
            if self.backend == "mock":
                self.mock_pos[role][joint] = self._invert_value(joint, self.mock_pos[role][joint], mock_range=True)
            save_config(self.cfg)
            sid = JOINT_NAMES.index(joint) + 1
            state_txt = "ĐẢO CHIỀU (⇄)" if next_val else "THUẬN (mặc định)"
            self.log(f"Đã đặt ID {sid} ({JOINT_LABELS_VI[joint]}) trên {role.upper()} -> {state_txt}.")
            return self.get_status()

    def set_boundary_direction(self, joint: str, direction: int) -> dict[str, Any]:
        if joint not in JOINT_NAMES:
            raise ValueError(f"Khớp không hợp lệ: {joint}")
        d = 1 if int(direction) > 0 else (-1 if int(direction) < 0 else 0)
        with self.lock:
            bs = self.cfg.setdefault("boundary_sync", {})
            dirs = bs.setdefault("directions", {})
            dirs[joint] = d
            save_config(self.cfg)
            sid = JOINT_NAMES.index(joint) + 1
            txt = "↑ tăng tick" if d > 0 else ("↓ giảm tick" if d < 0 else "bỏ qua")
            self.log(f"Hướng tìm biên ID {sid} ({JOINT_LABELS_VI[joint]}) -> {txt}.")
            return self.get_status()

    def move_joints(self, side: str, targets: dict[str, float], from_teleop: bool = False) -> dict[str, Any]:
        role = self._norm_role(side)
        limits = self.cfg["joint_limits_deg"]
        clamped: dict[str, float] = {}
        for j, v in targets.items():
            if j not in JOINT_NAMES:
                continue
            lo, hi = limits[j]
            if from_teleop and self.backend == "lerobot" and j == "gripper":
                lo, hi = 0.0, 100.0
            clamped[j] = round(max(lo, min(hi, float(v))), 2)

        with self.lock:
            if self.backend == "observe":
                raise RuntimeError("Theo dõi tay thật chỉ đọc góc. Hãy di chuyển tay bằng tay.")
            if self._setup_thread is not None:
                raise RuntimeError("Follower đang về tư thế đã lưu. Dùng E-STOP nếu cần dừng.")
            if role == "leader" and self.backend != "mock":
                raise RuntimeError("Tay Leader (5V) la tay cam dieu khien — khong gui lenh quay motor len Leader!")
            if role == "follower" and not from_teleop and self.teleop_active:
                self.stop_teleop("chinh tay tren giao dien")

            if self.backend == "mock":
                self.mock_pos[role].update(clamped)
                if role == "leader" and self.teleop_active:
                    mapped = {}
                    for j, v in clamped.items():
                        net_inv = self.is_joint_inverted("leader", j) ^ self.is_joint_inverted("follower", j)
                        mapped[j] = self._invert_value(j, v, mock_range=True) if net_inv else v
                    self.mock_pos["follower"].update(mapped)
            elif self.backend == "lerobot":
                arm = self.lerobot_devs.get("follower")
                if not arm:
                    raise RuntimeError("Follower chua ket noi (LeRobot)")
                hw_cmd = {
                    j: (self._invert_value(j, v, lerobot_norm=True) if self.is_joint_inverted("follower", j) else v)
                    for j, v in clamped.items()
                }
                arm.bus.sync_write("Goal_Position", hw_cmd)
            elif self.backend == "feetech_raw":
                bus = self.raw_buses.get("follower")
                if not bus:
                    raise RuntimeError("Follower chua ket noi (Raw Serial)")
                prof = self.get_sp041_profile("follower", bus.port)
                for j, val in clamped.items():
                    idx = JOINT_NAMES.index(j)
                    servo_id = idx + 1
                    if prof is not None:
                        # Reflect within working limits [lo, hi] when ID is inverted (so Open <-> Close swaps cleanly without going past the hard stop!)
                        q_hw = self._invert_value(j, val, mock_range=True) if self.is_joint_inverted("follower", j) else val
                        cur_st = bus.read_servo_state(servo_id)
                        cur_raw = int(cur_st["pos_ticks"]) if cur_st else None
                        goal_tick = angle_to_raw_tick(
                            q_hw,
                            int(prof["zero"][idx]),
                            int(prof["sign"][idx]),
                            float(prof["reference"][idx]),
                            current_raw=cur_raw,
                            joint_index=idx,
                        )
                        bus.write_goal_position_ticks(servo_id, goal_tick)
                    else:
                        hw_val = self._invert_value(j, val) if self.is_joint_inverted("follower", j) else val
                        bus.write_goal_position_deg(servo_id, hw_val)
            return self.get_status()

    def set_teleop(
        self,
        enabled: bool,
        *,
        expected_backend: str | None = None,
        sync_mode: str | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            status = self.get_status if expected_backend is None else self.teleop_status
            if expected_backend is not None and self.backend != expected_backend:
                raise RuntimeError(f"Teleop requires Studio backend '{expected_backend}' (current: '{self.backend}').")
            if not enabled:
                self.stop_teleop("nguoi dung tat")
                return status()
            if self.backend == "observe":
                raise RuntimeError("Theo dõi tay thật không bật Teleop.")
            if self._setup_thread is not None:
                raise RuntimeError("Follower đang di chuyển về vị trí gốc.")
            if not (self.connected["follower"] and self.connected["leader"]):
                raise RuntimeError("Cần kết nối cả Follower (12V) và Leader (5V) trước khi bật Teleop!")
            if sync_mode in ("auto_1to1", "clutch"):
                self.teleop_sync_mode = sync_mode
            if self.teleop_active:
                if sync_mode == "clutch":
                    self._reclutch_requested = True
                return status()

            start_pose = None
            effective_mode = self.teleop_sync_mode
            if self.backend == "feetech_raw":
                fb, lb = self.raw_buses["follower"], self.raw_buses["leader"]
                fp = self.get_sp041_profile("follower", fb.port)
                lp = self.get_sp041_profile("leader", lb.port)
                # If Leader has never been synced (e.g. spare Leader COM12), seamlessly fall back to Clutch mode!
                if lp is None or fp is None:
                    effective_mode = "clutch"
                elif effective_mode == "auto_1to1":
                    # Only guard against grossly corrupted sync (>55 deg outside mechanical travel), NEVER block on >25 deg pose difference!
                    for r in ROLES:
                        for jn, st_j in self.read_arm_telemetry(r).items():
                            lo_j, hi_j = self.cfg["joint_limits_deg"][jn]
                            tol_j = 85.0 if jn == "wrist_roll" else 55.0
                            if not (lo_j - tol_j <= float(st_j["position_deg"]) <= hi_j + tol_j):
                                effective_mode = "clutch"
                                self.log(
                                    f"Mốc {r.upper()} {jn} ({st_j['position_deg']}°) lệch biên nên tự chuyển sang Đồng bộ Clutch an toàn.",
                                    "warn",
                                )
                                break
            if self.backend != "mock":
                if expected_backend == "lerobot" and not all(
                    self.lerobot_devs[role].is_calibrated for role in ROLES
                ):
                    raise RuntimeError("Calibrate both arms in LeRobot before starting MCP teleop.")
                start_pose = self._teleop_positions("follower")
                if expected_backend == "lerobot":
                    leader_pose = self._teleop_positions("leader")
                    for joint, current in start_pose.items():
                        bounds = (0.0, 100.0) if joint == "gripper" else self.cfg["joint_limits_deg"][joint]
                        goal = leader_pose[joint]
                        if not all(bounds[0] <= value <= bounds[1] for value in (current, goal)):
                            raise RuntimeError(f"Move both arms inside the Studio limits for {joint}.")
                        if abs(goal - current) > 10.0:
                            unit = "percentage points" if joint == "gripper" else "degrees"
                            raise RuntimeError(f"Align {joint} within 10 {unit} before starting MCP teleop.")
            self.teleop_sync_mode = effective_mode
            self.teleop_active = True
            if self.backend == "mock":
                self.mock_pos["follower"] = {
                    j: (
                        self._invert_value(j, self.mock_pos["leader"][j], mock_range=True)
                        if (self.is_joint_inverted("leader", j) ^ self.is_joint_inverted("follower", j))
                        else self.mock_pos["leader"][j]
                    )
                    for j in JOINT_NAMES
                }
                self.log("[MOCK] Da bat Teleop: keo thanh truot Leader (5V) de Follower (12V) bam theo.")
            else:
                self._teleop_thread = threading.Thread(
                    target=self._teleop_worker, args=(start_pose, effective_mode), daemon=True
                )
                self._teleop_thread.start()
                mode_vi = "Tương đối Clutch (tâm tay cầm hiện tại)" if effective_mode == "clutch" else "Tuyệt đối 1:1 Tự Hòa Nhập"
                self.log(f"Đã bật Teleop 60 Hz [{mode_vi}] + Khuếch đại kín ngàm kẹp!")
            return status()

    def get_gripper_bounds_deg(self, role: str, port: str | None = None) -> tuple[float, float]:
        gb = self.cfg.get("gripper_bounds") or {}
        entry = None
        if port:
            sn = self._port_serial(port)
            if sn and isinstance(gb.get(f"sn:{sn}"), dict):
                entry = gb[f"sn:{sn}"]
        if entry is None and isinstance(gb.get(role), dict):
            entry = gb[role]
        if entry and "closed_deg" in entry and "open_deg" in entry:
            return (float(entry["closed_deg"]), float(entry["open_deg"]))
        # Empirically verified physical defaults on SO-ARM101 Pro:
        # Leader trigger spans ~[-4.2 .. +99.5 deg], Follower jaw spans ~[-30.0 .. +99.5 deg]
        return (-4.2, 99.5) if role == "leader" else (-30.0, 99.5)

    def calibrate_gripper_bounds(self) -> dict[str, Any]:
        """Automatically feels Follower ID 6 mechanical Closed & Open stops (21% soft torque) and syncs with Leader!"""
        with self.lock:
            if self.backend == "mock":
                raise RuntimeError("Chỉ dò biên ngàm kẹp ở môi trường Thực tế!")
            was_teleop = self.teleop_active
            was_mode = self.teleop_sync_mode
            if was_teleop:
                self.stop_teleop("dò biên ngàm kẹp 2 giây")
            if self.backend != "feetech_raw" or not self.connected.get("follower"):
                self.auto_connect(target_backend="feetech_raw")
            fb = self.raw_buses.get("follower")
            if fb is None:
                raise RuntimeError("Chưa kết nối được tay Follower 12V để dò biên ngàm kẹp.")
            fp = self.get_sp041_profile("follower", fb.port)
            res = auto_calibrate_follower_gripper_bounds(fb, fp, lock=self.lock)
            f_sn = self._port_serial(fb.port)
            gb = self.cfg.setdefault("gripper_bounds", {})
            rec = {**res, "port": fb.port, "usb_serial_number": f_sn, "calibrated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
            gb["follower"] = rec
            if f_sn:
                gb[f"sn:{f_sn}"] = rec

            # Also snapshot Leader's current closed trigger resting angle if currently near closed (< 25 deg),
            # while preserving its SP041 open reference (~99.5 deg)
            lb = self.raw_buses.get("leader")
            if lb is not None and self.connected.get("leader"):
                lp = self.get_sp041_profile("leader", lb.port)
                st_l = lb.read_servo_state(6)
                if lp is not None and st_l is not None:
                    q_l = round(joint_angle(int(st_l["pos_ticks"]), int(lp["zero"][5]), int(lp["sign"][5]), float(lp["reference"][5])), 2)
                    l_sn = self._port_serial(lb.port)
                    prev_l = (gb.get(f"sn:{l_sn}") if l_sn else None) or gb.get("leader") or {}
                    l_close = q_l if q_l < 25.0 else float(prev_l.get("closed_deg", -4.2))
                    l_open = max(75.0, float(prev_l.get("open_deg", 99.5)), q_l if q_l > 75.0 else 99.5)
                    l_rec = {"closed_deg": l_close, "open_deg": l_open, "port": lb.port, "usb_serial_number": l_sn}
                    gb["leader"] = l_rec
                    if l_sn:
                        gb[f"sn:{l_sn}"] = l_rec

            save_config(self.cfg)
            self.log(
                f"Đã tự khớp biên Ngàm Kẹp Follower ({fb.port}): Đóng khít {res['closed_deg']}° (tick {res['closed_tick']}) ↔ "
                f"Mở hết {res['open_deg']}° (tick {res['open_tick']}, hành trình {res['span_deg']}°)."
            )
            if was_teleop and self.connected.get("leader"):
                self.set_teleop(True, sync_mode=was_mode)
            return self.get_status()

    def reclutch_leader(self) -> dict[str, Any]:
        """Da Vinci surgical clutch re-indexing: sets current Leader pose as new zero-offset anchor."""
        with self.lock:
            self.teleop_sync_mode = "clutch"
            if self.teleop_active:
                self._reclutch_requested = True
                self.log("Đã đặt lại tâm tay cầm Leader (Clutch Re-Index) ngay tại vị trí hiện tại!")
            return self.get_status()

    def _teleop_positions(self, role: str) -> dict[str, float]:
        telemetry = self.read_arm_telemetry(role)
        positions = {joint: float(state["position_deg"]) for joint, state in telemetry.items()}
        if any(joint not in positions or not math.isfinite(positions[joint]) for joint in JOINT_NAMES):
            raise RuntimeError(f"Incomplete joint positions from {role}.")
        return {joint: positions[joint] for joint in JOINT_NAMES}

    def _teleop_worker_raw(self, start_pose: dict[str, float], sync_mode: str = "auto_1to1") -> None:
        """60 Hz low-latency Teleop supporting both Auto-Blend 1:1 and Da Vinci Clutch modes + Full-Pinch Gripper."""
        alpha, max_step_deg, period = 0.72, 3.8, 1.0 / 60.0
        worker = threading.current_thread()
        lb, fb = self.raw_buses["leader"], self.raw_buses["follower"]
        lp = self.get_sp041_profile("leader", lb.port)
        fp = self.get_sp041_profile("follower", fb.port)
        lim = self.cfg["joint_limits_deg"]
        l_inv = [self.is_joint_inverted("leader", j) for j in JOINT_NAMES]
        f_inv = [self.is_joint_inverted("follower", j) for j in JOINT_NAMES]
        l_bounds = list(self.get_gripper_bounds_deg("leader", lb.port))
        f_bounds = self.get_gripper_bounds_deg("follower", fb.port)

        def map_grip_live(raw_q_leader: float) -> float:
            # Gently auto-expand Leader window if user squeezes tighter or opens slightly past nominal bounds
            if -35.0 <= raw_q_leader < l_bounds[0]:
                l_bounds[0] = raw_q_leader
            elif l_bounds[1] < raw_q_leader <= 112.0:
                l_bounds[1] = raw_q_leader
            return map_leader_gripper_to_follower_deg(
                raw_q_leader,
                leader_bounds_deg=(l_bounds[0], l_bounds[1]),
                follower_bounds_deg=f_bounds,
            )

        def leader_abs_q(raw: list[int]) -> dict[str, float]:
            out = {}
            for i, j in enumerate(JOINT_NAMES):
                q = joint_angle(raw[i], int(lp["zero"][i]), int(lp["sign"][i]), float(lp["reference"][i]))
                if l_inv[i]:
                    q = self._invert_value(j, q, mock_range=True)
                if j == "gripper":
                    q = map_grip_live(q)
                out[j] = q
            return out

        filtered = dict(start_pose)
        anchor_follower = dict(start_pose)
        stats = {"n": 0, "slow": 0, "max_ms": 0.0}
        try:
            with self.lock:
                l_origin_raw = read_raw_positions_6(lb)
                fraw = read_raw_positions_6(fb)
                for sid in range(1, 7):
                    fb._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", fraw[sid - 1]))
                    fb.set_torque(sid, True)

            # Adaptive minimum-jerk rendezvous duration based on initial angular gap (never jerks, never errors!)
            if sync_mode == "auto_1to1" and lp is not None and fp is not None:
                init_lq = leader_abs_q(l_origin_raw)
                max_gap = max(abs(init_lq[j] - start_pose[j]) for j in JOINT_NAMES[:5])
                soft_start_s = max(1.2, min(3.2, 0.9 + max_gap / 55.0))
            else:
                soft_start_s = 0.35

            t_boot = time.perf_counter()
            self._reclutch_requested = False

            while self.teleop_active:
                t0 = time.perf_counter()
                with self.lock:
                    if not self.teleop_active or self._teleop_thread is not worker:
                        break
                    lraw = read_raw_positions_6(lb)
                    fraw = read_raw_positions_6(fb)

                    if self._reclutch_requested:
                        l_origin_raw = list(lraw)
                        anchor_follower = dict(filtered)
                        self._reclutch_requested = False

                    if sync_mode == "auto_1to1" and lp is not None and fp is not None:
                        lq = leader_abs_q(lraw)
                        s = quintic_smoothstep((t0 - t_boot) / soft_start_s)
                        target_map = {j: start_pose[j] + s * (lq[j] - start_pose[j]) for j in JOINT_NAMES}
                    else:
                        # Da Vinci Clutch Mode: relative delta from Leader's initial hand posture -> Follower Origin!
                        target_map = {}
                        for i, j in enumerate(JOINT_NAMES):
                            l_sign = (int(lp["sign"][i]) if lp is not None else 1) * (-1 if l_inv[i] else 1)
                            d_ticks = ((lraw[i] - l_origin_raw[i] + 6144) % 4096) - 2048
                            if j == "gripper":
                                if lp is not None:
                                    q_g = joint_angle(lraw[5], int(lp["zero"][5]), int(lp["sign"][5]), float(lp["reference"][5]))
                                    if l_inv[5]:
                                        q_g = self._invert_value("gripper", q_g, mock_range=True)
                                    target_map[j] = map_grip_live(q_g)
                                else:
                                    squeeze = min(1.0, abs(d_ticks) / 1150.0)
                                    target_map[j] = f_bounds[1] - squeeze * (f_bounds[1] - f_bounds[0])
                            else:
                                d_deg = l_sign * d_ticks * (360.0 / 4096.0)
                                target_map[j] = anchor_follower[j] + d_deg

                    for i, j in enumerate(JOINT_NAMES):
                        lo, hi = lim[j]
                        if j == "gripper":
                            lo, hi = min(lo, f_bounds[0]), max(hi, f_bounds[1])
                        goal = max(lo, min(hi, target_map[j]))
                        prev = filtered[j]
                        val = prev + alpha * (goal - prev)
                        d = val - prev
                        if abs(d) > max_step_deg:
                            val = prev + (max_step_deg if d > 0 else -max_step_deg)
                        filtered[j] = val
                        q_hw = self._invert_value(j, val, mock_range=True) if f_inv[i] else val
                        if fp is not None:
                            tick = angle_to_raw_tick(
                                q_hw,
                                int(fp["zero"][i]),
                                int(fp["sign"][i]),
                                float(fp["reference"][i]),
                                current_raw=fraw[i],
                                joint_index=i,
                            )
                        else:
                            tick = max(20, min(4075, int(round(2048 + q_hw * (4096.0 / 360.0)))))
                        fb._transact(i + 1, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", tick))
                dt_ms = (time.perf_counter() - t0) * 1000.0
                stats["n"] += 1
                stats["max_ms"] = max(stats["max_ms"], dt_ms)
                if dt_ms > 25.0:
                    stats["slow"] += 1
                rem = period - (time.perf_counter() - t0)
                if rem > 0:
                    time.sleep(rem)
        except Exception as e:
            with self.lock:
                if self._teleop_thread is worker:
                    self.log(f"Teleop dừng do lỗi: {e}", "error")
                    self.stop_teleop()
        finally:
            self.teleop_stats = stats

    def _teleop_worker(self, start_pose: dict[str, float], sync_mode: str = "auto_1to1") -> None:
        if self.backend == "feetech_raw":
            return self._teleop_worker_raw(start_pose, sync_mode=sync_mode)
        alpha = 0.72
        max_step_deg = 3.5
        soft_start_s = 1.8
        period = 1.0 / 60.0

        filtered = dict(start_pose)
        t_boot = time.perf_counter()
        worker = threading.current_thread()

        while self.teleop_active:
            t0 = time.perf_counter()
            try:
                with self.lock:
                    if not self.teleop_active or self._teleop_thread is not worker:
                        break
                    leader_pose = self._teleop_positions("leader")
                    elapsed = t0 - t_boot
                    blend = min(1.0, elapsed / soft_start_s)
                    s = blend * blend * (3.0 - 2.0 * blend)  # smoothstep 0..1
                    cmd: dict[str, float] = {}
                    for j in JOINT_NAMES:
                        raw_leader = leader_pose[j]
                        goal = start_pose[j] + s * (raw_leader - start_pose[j])
                        prev = filtered[j]
                        val = prev + alpha * (goal - prev)
                        delta = val - prev
                        if abs(delta) > max_step_deg:
                            val = prev + (max_step_deg if delta > 0 else -max_step_deg)
                        filtered[j] = val
                        cmd[j] = val
                    self.move_joints("follower", cmd, from_teleop=True)
            except Exception as e:
                with self.lock:
                    if self._teleop_thread is worker:
                        self.log(f"Teleop dung do loi: {e}", "error")
                        self.stop_teleop()
                break
            rem = period - (time.perf_counter() - t0)
            if rem > 0:
                time.sleep(rem)

    def _setup_follower(self) -> tuple[Any, dict[str, Any]]:
        arm = self.lerobot_devs.get("follower")
        if self.backend != "lerobot" or arm is None or not self.connected["follower"]:
            raise RuntimeError("Kết nối Follower bằng LeRobot để dùng tư thế đã lưu.")
        if not arm.is_calibrated or any(joint not in arm.calibration for joint in JOINT_NAMES):
            raise RuntimeError("Hiệu chuẩn đủ sáu khớp Follower trước khi lưu hoặc gọi tư thế.")
        serial_number = next((p.serial_number for p in serial.tools.list_ports.comports() if p.device == arm.config.port), None)
        if not serial_number:
            raise RuntimeError("Không xác minh được số serial USB của Follower.")
        return arm, {
            "usb_serial_number": serial_number,
            "calibration": {joint: asdict(arm.calibration[joint]) for joint in JOINT_NAMES},
        }

    @staticmethod
    def _validate_setup_ticks(arm: Any, ticks: dict[str, int]) -> None:
        for joint in JOINT_NAMES:
            calibration = arm.calibration[joint]
            value = ticks.get(joint)
            if not isinstance(value, int) or not calibration.range_min <= value <= calibration.range_max:
                raise RuntimeError(f"Follower {joint} nằm ngoài hành trình đã hiệu chuẩn hoặc thiếu dữ liệu.")

    def setup_pose(self, action: str) -> dict[str, Any]:
        with self.lock:
            if action not in ("save", "return"):
                raise ValueError("Thao tác tư thế không hợp lệ.")
            if self.teleop_active or self._setup_thread is not None:
                raise RuntimeError("Tắt Teleop và chờ Follower dừng trước khi dùng tư thế đã lưu.")
            if self.backend == "mock":
                if action == "save":
                    self.mock_setup_pose = dict(self.mock_pos["follower"])
                else:
                    self.mock_pos["follower"] = dict(self.mock_setup_pose)
            elif self.backend == "feetech_raw":
                bus = self.raw_buses.get("follower")
                if bus is None or not self.connected["follower"]:
                    raise RuntimeError("Hãy kết nối Follower (12V) trước khi chốt hoặc khóa về Điểm Start.")
                serial_number = next(
                    (p.serial_number for p in serial.tools.list_ports.comports() if p.device == bus.port), None
                )
                states = {j: bus.read_servo_state(idx) for idx, j in enumerate(JOINT_NAMES, start=1)}
                if any(s is None for s in states.values()):
                    raise RuntimeError("Không đọc đủ 6 servo trên Follower.")
                avg_v = sum(float(s["voltage_v"]) for s in states.values() if s) / 6.0
                if avg_v < 9.0:
                    raise RuntimeError(f"Điện áp {avg_v:.1f}V < 9V — chỉ khóa Điểm Start trên tay Follower 12V!")
                current = {j: int(states[j]["pos_ticks"]) for j in JOINT_NAMES}
                telemetry = self.read_arm_telemetry("follower")
                offsets = read_homing_offsets_6(bus)
                if action == "save":
                    for idx, j in enumerate(JOINT_NAMES, start=1):
                        bus.write_goal_position_ticks(idx, current[j])
                    config = {
                        **self.cfg,
                        "master_start_pose": {
                            "usb_serial_number": serial_number,
                            "port_recorded": bus.port,
                            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "ticks": current,
                            "magnet_ticks": {
                                j: (current[j] + offsets[idx]) % 4096 for idx, j in enumerate(JOINT_NAMES)
                            },
                            "degrees": {j: float(telemetry[j]["position_deg"]) for j in JOINT_NAMES},
                        },
                    }
                    save_config(config)
                    self.cfg = config
                else:
                    saved = self.cfg.get("master_start_pose") or {}
                    saved_deg = saved.get("degrees") or {}
                    prof = self.get_sp041_profile("follower", bus.port)
                    lim = self.cfg["joint_limits_deg"]
                    valid_deg = (
                        bool(saved_deg)
                        and all(j in saved_deg and (lim[j][0] - 5 <= float(saved_deg[j]) <= lim[j][1] + 5) for j in JOINT_NAMES)
                    )
                    target_deg = (
                        {j: max(lim[j][0], min(lim[j][1], float(saved_deg[j]))) for j in JOINT_NAMES}
                        if valid_deg
                        else dict(CANONICAL_ORIGIN_DEG)
                    )
                    f_inv = {j: self.is_joint_inverted("follower", j) for j in JOINT_NAMES}
                    worker = threading.Thread(
                        target=self._quintic_start_worker,
                        args=(bus, prof, target_deg, f_inv),
                        daemon=True,
                    )
                    self._setup_thread = worker
                    worker.start()
            else:
                arm, profile = self._setup_follower()
                current = arm.bus.sync_read("Present_Position", normalize=False, num_retry=1)
                self._validate_setup_ticks(arm, current)
                if action == "save":
                    config = {**self.cfg, "follower_setup_pose": {**profile, "ticks": current}}
                    save_config(config)
                    self.cfg = config
                else:
                    saved = self.cfg.get("follower_setup_pose") or {}
                    if any(saved.get(key) != value for key, value in profile.items()):
                        raise RuntimeError("Hãy lưu tư thế cho Follower và bộ hiệu chuẩn hiện tại.")
                    goal = saved.get("ticks", {})
                    self._validate_setup_ticks(arm, goal)
                    wrist_model = arm.bus.motors["wrist_roll"].model
                    if abs(goal["wrist_roll"] - current["wrist_roll"]) >= arm.bus.resolution(wrist_model) / 2:
                        raise RuntimeError("Cổ tay đang ở phía bên kia vòng xoay. Căn gần tư thế đã lưu trước.")
                    torque = arm.bus.sync_read("Torque_Enable", normalize=False, num_retry=1)
                    if any(torque.get(joint) != 1 for joint in JOINT_NAMES):
                        raise RuntimeError("Follower chưa bật lực giữ ở đủ sáu khớp. Kiểm tra lại kết nối LeRobot.")
                    self._setup_thread = threading.Thread(target=self._return_to_setup, args=(arm, current, goal), daemon=True)
                    self._setup_thread.start()
            self.log("Đã lưu tư thế Follower." if action == "save" else "Đã nhận lệnh về tư thế đã lưu.")
            return self.get_status()

    def _return_to_setup(self, arm: Any, commanded: dict[str, int], goal: dict[str, int]) -> None:
        worker = threading.current_thread()
        deadline = time.monotonic() + 45
        try:
            while time.monotonic() < deadline:
                with self.lock:
                    if self._setup_thread is not worker:
                        return
                    current = arm.bus.sync_read("Present_Position", normalize=False, num_retry=1)
                    self._validate_setup_ticks(arm, current)
                    if all(abs(goal[j] - current[j]) <= 4 for j in JOINT_NAMES):
                        self.log("Follower đã về tư thế đã lưu.")
                        return
                    if any(abs(commanded[j] - current[j]) > 18 for j in JOINT_NAMES):
                        raise RuntimeError("Follower không theo kịp lệnh. Kiểm tra vật cản hoặc lực giữ.")
                    commanded = {j: commanded[j] + max(-6, min(6, goal[j] - commanded[j])) for j in JOINT_NAMES}
                    arm.bus.sync_write("Goal_Position", commanded, normalize=False)
                time.sleep(0.05)
            raise RuntimeError("Hết thời gian quay về tư thế đã lưu.")
        except Exception as exc:
            with self.lock:
                if self._setup_thread is worker:
                    self.log(f"Dừng quay về tư thế: {exc}", "error")
        finally:
            with self.lock:
                if self._setup_thread is worker:
                    self._setup_thread = None

    def _quintic_start_worker(
        self,
        bus: FeetechRawBus,
        prof: dict[str, Any] | None,
        target_deg: dict[str, float],
        f_inv: dict[str, bool],
    ) -> None:
        worker = threading.current_thread()
        try:
            res = quintic_reset_follower_to_origin(
                bus,
                prof,
                target_deg,
                follower_invert=f_inv,
                invert_fn=lambda j, v: self._invert_value(j, v, mock_range=True),
                lock=self.lock,
                abort=lambda: self._setup_thread is not worker,
            )
            if not res.get("aborted"):
                ronin_autotune_stiffness(bus, lock=self.lock)
                with self.lock:
                    self.log("Đã đưa Follower 12V về Điểm Start / Gốc êm và khóa lực cân bằng!")
        except Exception as exc:
            with self.lock:
                if self._setup_thread is worker:
                    self.log(f"Dừng về Điểm Start: {exc}", "error")
        finally:
            with self.lock:
                if self._setup_thread is worker:
                    self._setup_thread = None

    def one_click_reset_and_sync(
        self,
        leader_port: str | None = None,
        sync_mode: str = "auto_1to1",
        enable_teleop: bool = True,
    ) -> dict[str, Any]:
        """1-Button DJI Ronin-style Hardware Auto-Connect, Origin Reset, Stiffness Auto-Tune & Leader Sync!"""
        if sync_mode not in ("auto_1to1", "clutch"):
            sync_mode = "auto_1to1"
        with self.lock:
            self.stop_teleop("bắt đầu Auto-Reset & Đồng bộ 1 chạm")
            if self._setup_thread is not None:
                raise RuntimeError("Cánh tay đang thực hiện quy trình chuyển động khác. Nhấn Esc nếu cần dừng.")

            if self.backend == "mock":
                self.mock_pos["follower"] = dict(CANONICAL_ORIGIN_DEG)
                self.mock_pos["leader"] = dict(CANONICAL_ORIGIN_DEG)
                if enable_teleop:
                    self.teleop_active = True
                self.log("[Mô phỏng] Đã Reset Gốc & bật Đồng bộ 1 chạm.")
                return self.get_status()

            self.one_click_progress = "Pha 1/4: Đang quét USB, kiểm tra điện áp 12V/5V & khôi phục mốc từ tính…"
            hw = self.discover_hardware()
            if not hw["followers"]:
                leaders_found = ", ".join(f"{x['device']} ({x['voltage_v']}V)" for x in hw["leaders"]) or "không có"
                self.one_click_progress = ""
                raise RuntimeError(
                    f"Chưa thấy tay Follower nguồn 12V trên cổng USB (hiện thấy tay 5V: {leaders_found}). "
                    "Hãy cắm cáp USB & bật nguồn 12V cho tay Follower rồi bấm lại nút này!"
                )
            if enable_teleop and not hw["leaders"]:
                self.one_click_progress = ""
                raise RuntimeError(
                    "Đã thấy Follower 12V nhưng chưa thấy tay cầm Leader 5V. Hãy cắm cáp USB & nguồn 5V cho tay Leader!"
                )

            self.auto_connect(target_backend="feetech_raw", leader_port=leader_port)
            fb = self.raw_buses.get("follower")
            if fb is None or not self.connected["follower"]:
                self.one_click_progress = ""
                raise RuntimeError("Không mở được kết nối Serial tới tay Follower 12V.")

            # Ensure full 0..4095 single-turn window on Follower & Leader + reconcile magnet_zero
            ensure_bus_unlocked_single_turn(fb)
            fp = self.get_sp041_profile("follower", fb.port)
            changed_cfg = False
            if fp is not None and sync_profile_with_magnet_invariant(fb, fp, auto_recenter_follower=True):
                changed_cfg = True

            lb = self.raw_buses.get("leader")
            lp = None
            if lb is not None and self.connected["leader"]:
                ensure_bus_unlocked_single_turn(lb)
                lb.disable_all_torque()
                lp = self.get_sp041_profile("leader", lb.port)
                if lp is not None and sync_profile_with_magnet_invariant(lb, lp):
                    changed_cfg = True
            if changed_cfg:
                save_config(self.cfg)

            # Determine target Origin pose (saved valid Start Pose or Canonical Upright Origin)
            saved = (self.cfg.get("master_start_pose") or {}).get("degrees") or {}
            lim = self.cfg["joint_limits_deg"]
            valid_saved = bool(saved) and all(
                j in saved and (lim[j][0] - 5 <= float(saved[j]) <= lim[j][1] + 5) for j in JOINT_NAMES
            )
            origin_deg = (
                {j: max(lim[j][0], min(lim[j][1], float(saved[j]))) for j in JOINT_NAMES}
                if valid_saved
                else dict(CANONICAL_ORIGIN_DEG)
            )
            f_inv = {j: self.is_joint_inverted("follower", j) for j in JOINT_NAMES}

            worker = threading.Thread(
                target=self._one_click_worker,
                args=(fb, fp, origin_deg, f_inv, sync_mode, enable_teleop and lb is not None),
                daemon=True,
            )
            self._setup_thread = worker
            worker.start()
            return self.get_status()

    def _one_click_worker(
        self,
        fb: FeetechRawBus,
        fp: dict[str, Any] | None,
        origin_deg: dict[str, float],
        f_inv: dict[str, bool],
        sync_mode: str,
        start_teleop_after: bool,
    ) -> None:
        worker = threading.current_thread()

        def set_prog(msg: str) -> None:
            self.one_click_progress = msg

        try:
            res = quintic_reset_follower_to_origin(
                fb,
                fp,
                origin_deg,
                follower_invert=f_inv,
                invert_fn=lambda j, v: self._invert_value(j, v, mock_range=True),
                lock=self.lock,
                abort=lambda: self._setup_thread is not worker,
                progress=set_prog,
            )
            if res.get("aborted"):
                with self.lock:
                    self.log("Đã hủy Auto-Reset theo lệnh Dừng khẩn cấp (E-STOP).", "warn")
                return

            # Auto-calibrate Follower gripper bounds once per hardware serial if not yet recorded!
            f_sn = self._port_serial(fb.port)
            has_gb = bool((self.cfg.get("gripper_bounds") or {}).get(f"sn:{f_sn}" if f_sn else "follower"))
            if not has_gb:
                set_prog("Pha 3/4: Đang tự dò biên Đóng/Mở thật của Ngàm Kẹp (lực mềm 21%)…")
                gb_res = auto_calibrate_follower_gripper_bounds(fb, fp, lock=self.lock)
                with self.lock:
                    gb = self.cfg.setdefault("gripper_bounds", {})
                    rec = {**gb_res, "port": fb.port, "usb_serial_number": f_sn, "calibrated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
                    gb["follower"] = rec
                    if f_sn:
                        gb[f"sn:{f_sn}"] = rec
                    save_config(self.cfg)

            tune_report = ronin_autotune_stiffness(fb, lock=self.lock, progress=set_prog)
            with self.lock:
                self.ronin_last_report = tune_report
                if self._setup_thread is not worker:
                    return
                # Clear _setup_thread right before engaging Teleop so set_teleop sees reset is complete!
                self._setup_thread = None
                if start_teleop_after and self.connected.get("leader"):
                    set_prog("Pha 4/4: Đang khóa đồng bộ mượt với tay Leader 5V…")
                    self.set_teleop(True, sync_mode=sync_mode)
                    self.log(
                        f"⚡ Auto-Reset & Ronin Auto-Tune hoàn tất ({res['duration_s']}s) — Đã đồng bộ sẵn sàng điều khiển!"
                    )
                else:
                    self.log(f"⚡ Auto-Reset & Ronin Auto-Tune hoàn tất ({res['duration_s']}s) — Đã giữ cứng tại Vị trí Gốc.")
        except Exception as exc:
            with self.lock:
                self.log(f"Auto-Reset dừng an toàn: {exc}", "error")
        finally:
            with self.lock:
                self.one_click_progress = ""
                if self._setup_thread is worker:
                    self._setup_thread = None

    def boundary_sync(self, action: str, rebase: bool = False) -> dict[str, Any]:
        with self.lock:
            if action not in ("plan", "run"):
                raise ValueError("Thao tác đồng bộ biên không hợp lệ.")
            if self.backend not in ("feetech_raw", "observe"):
                raise RuntimeError("Đồng bộ về biên chỉ dùng ở môi trường Thực tế (Serial trực tiếp hoặc Theo dõi tay thật).")
            if action == "run" and self.backend != "feetech_raw":
                raise RuntimeError("Chạy tìm biên cần chế độ Serial trực tiếp và đã kết nối Follower.")
            if self.teleop_active or self._setup_thread is not None:
                raise RuntimeError("Hãy tắt Teleop và chờ tay dừng hẳn trước khi đồng bộ về biên.")
            bus = self._raw_bus_by_voltage("follower")
            if bus is None:
                raise RuntimeError("Không thấy Follower 12V đang kết nối.")
            previous = self.cfg.get("boundary_reference")
            directions = (self.cfg.get("boundary_sync") or {}).get("directions")
            if action == "plan":
                return plan_boundary_sync(bus, directions, previous)
            serial_number = next(
                (p.serial_number for p in serial.tools.list_ports.comports() if p.device == bus.port), None
            )
            self.boundary_last = None
            self.boundary_progress = "Đang chuẩn bị tìm biên…"
            worker = threading.Thread(
                target=self._boundary_worker, args=(bus, directions, previous, serial_number, rebase), daemon=True
            )
            self._setup_thread = worker
            worker.start()
            self.log("Bắt đầu đồng bộ về biên: từng khớp chạm cữ chặn với lực mềm. E-STOP dừng ngay.")
            return self.get_status()

    def _boundary_worker(
        self, bus: FeetechRawBus, directions: dict[str, int] | None, previous: dict[str, Any] | None,
        serial_number: str | None, rebase: bool,
    ) -> None:
        worker = threading.current_thread()

        def progress(text: str) -> None:
            self.boundary_progress = text

        try:
            result = run_boundary_sync(
                bus, directions, previous, lock=self.lock,
                abort=lambda: self._setup_thread is not worker, progress=progress,
            )
            with self.lock:
                self.boundary_last = result
                if result["aborted"]:
                    self.log("Đã dừng đồng bộ về biên (E-STOP).", "error")
                else:
                    note = ""
                    if result["overall"] in ("pass", "warn") and (rebase or not previous):
                        config = {**self.cfg, "boundary_reference": build_reference(result, serial_number)}
                        save_config(config)
                        self.cfg = config
                        note = " Đã lưu mốc biên mới."
                    elif previous:
                        note = " Giữ nguyên mốc biên cũ."
                    self.log(f"Đồng bộ về biên xong: {result['overall'].upper()}.{note}")
        except Exception as exc:
            with self.lock:
                self.log(f"Đồng bộ về biên dừng: {exc}", "error")
        finally:
            with self.lock:
                self.boundary_progress = ""
                if self._setup_thread is worker:
                    self._setup_thread = None

    def emergency_stop(self) -> dict[str, Any]:
        with self.lock:
            self.stop_teleop("E-STOP")
            self._setup_thread = None
            self._close_calib_session()
            if self.backend == "observe":
                return self.get_status()
            for dev in self.lerobot_devs.values():
                try:
                    dev.bus.disable_torque()
                except Exception:
                    pass
            for bus in self.raw_buses.values():
                try:
                    bus.disable_all_torque()
                except Exception:
                    pass
            self.log("EMERGENCY STOP: Da dung Teleop va nha torque tat ca dong co!", "error")
            return self.get_status()

    def _auto_find_hardware_port(self, role: str) -> str:
        """Finds the actual plugged-in USB COM port matching Follower (12V) or Leader (5V)."""
        busy_ports = {b.port.upper() for b in self.raw_buses.values()}
        candidates = [p["device"] for p in scan_usb_ports()["usb_ports"] if p["device"].upper() not in busy_ports]
        # Prefer configured port first if present
        cfg_port = self.cfg["pair"][role]["port"]
        if cfg_port in candidates:
            candidates.remove(cfg_port)
            candidates.insert(0, cfg_port)

        for dev in candidates:
            probe = FeetechRawBus(dev, timeout=0.035)
            try:
                probe.connect()
                st = probe.read_servo_state(1)
                if not st:
                    continue
                v = float(st["voltage_v"])
                if role == "follower" and v >= 9.0:
                    return dev
                if role == "leader" and 3.5 <= v < 8.0:
                    return dev
            except OSError:
                continue
            finally:
                probe.disconnect()

        label = "Follower (nguồn 12V)" if role == "follower" else "Leader (nguồn 5V)"
        raise RuntimeError(f"Không tìm thấy cánh tay {label} nào đang cắm thực tế trên cổng USB!")

    def run_autotest(self, side: str = "follower", active_sweep: bool = True, unlock_eeprom: bool = False) -> dict[str, Any]:
        role = self._norm_role(side)
        with self.lock:
            if self.backend == "mock":
                raise RuntimeError("Môi trường Mô phỏng không cần kiểm tra khớp. Chỉ kiểm tra khi ở chế độ Thực tế!")
            if self.teleop_active or self._setup_thread is not None:
                raise RuntimeError("Hãy tắt Teleop và chờ tay dừng hẳn trước khi chạy Tự kiểm tra 6 khớp.")
            if self.backend == "lerobot" and self.connected.get(role):
                raise RuntimeError("Đang giữ cổng bằng LeRobot SDK — hãy chuyển sang 'Serial trực tiếp' để kiểm tra thanh ghi 6 khớp.")

            allow_active = bool(active_sweep and self.backend == "feetech_raw" and role == "follower")
            allow_unlock = bool(unlock_eeprom and self.backend in ("feetech_raw", "observe"))

            bus = self._raw_bus_by_voltage(role)
            if bus is not None:
                st1 = bus.read_servo_state(1)
                if st1:
                    v1 = float(st1["voltage_v"])
                    if role == "follower" and v1 < 9.0:
                        raise RuntimeError(f"Cổng {bus.port} đang có điện áp {v1}V (tay 5V), không phải Follower 12V!")
                    if role == "leader" and v1 >= 9.0:
                        raise RuntimeError(f"Cổng {bus.port} đang có điện áp {v1}V (tay 12V), không phải Leader 5V!")
                res = run_gimbal_check_on_bus(
                    bus,
                    active_sweep=allow_active,
                    unlock_clamped_eeprom=allow_unlock,
                )
            else:
                real_port = self._auto_find_hardware_port(role)
                res = run_gimbal_check_port(
                    real_port,
                    active_sweep=allow_active,
                    unlock_clamped_eeprom=allow_unlock,
                )
            ok_cnt = sum(1 for j in res["joints"] if j.get("grade") == "pass")
            self.autotest_summary[role] = {
                "port": res["port"],
                "overall": res["overall"],
                "ok_count": ok_cnt,
                "avg_voltage_v": res["avg_voltage_v"],
                "timestamp": res["timestamp"],
            }
            self.log(f"Tự kiểm tra thực tế {res['port']}: {ok_cnt}/6 khớp ĐẠT (tổng thể: {res['overall'].upper()}).")
            return res

    def discover_hardware(self) -> dict[str, Any]:
        """Non-intrusive scan of plugged-in USB arms with live voltage & role classification."""
        with self.lock:
            usb_ports = scan_usb_ports()["usb_ports"]
            open_raw = {bus.port.upper(): (role, bus) for role, bus in self.raw_buses.items()}
            open_lr = {
                getattr(dev.config, "port", "").upper(): role for role, dev in self.lerobot_devs.items()
            }
            calib_port = (self.calib_session or {}).get("port", "").upper()
            items: list[dict[str, Any]] = []
            for p in usb_ports:
                dev_name = p["device"]
                key = dev_name.upper()
                voltage_v: float | None = None
                detected_role: str | None = None
                busy_by: str | None = None
                if key == calib_port and self.calib_session:
                    voltage_v = self.calib_session.get("voltage_v")
                    detected_role = self.calib_session.get("role")
                    busy_by = "calibrating"
                elif key in open_raw:
                    r_name, bus = open_raw[key]
                    st = bus.read_servo_state(1)
                    if st:
                        voltage_v = float(st["voltage_v"])
                        detected_role = self._role_from_voltage(voltage_v)
                    busy_by = f"raw:{r_name}"
                elif key in self.sse_buses:
                    bus = self.sse_buses[key]["bus"]
                    st = bus.read_servo_state(1)
                    if st:
                        voltage_v = float(st["voltage_v"])
                        detected_role = self._role_from_voltage(voltage_v)
                    busy_by = "sse:sort_duo"
                elif key in open_lr:
                    r_name = open_lr[key]
                    detected_role = r_name
                    voltage_v = 12.0 if r_name == "follower" else 5.0
                    busy_by = f"lerobot:{r_name}"
                else:
                    probe = FeetechRawBus(dev_name, timeout=0.035)
                    try:
                        probe.connect()
                        st = probe.read_servo_state(1)
                        if st:
                            voltage_v = float(st["voltage_v"])
                            detected_role = self._role_from_voltage(voltage_v)
                    except OSError:
                        busy_by = "external"
                    finally:
                        probe.disconnect()
                items.append(
                    {
                        **p,
                        "voltage_v": voltage_v,
                        "detected_role": detected_role,
                        "busy_by": busy_by,
                        "is_configured_follower": dev_name.upper() == self.cfg["pair"]["follower"]["port"].upper(),
                        "is_configured_leader": dev_name.upper() == self.cfg["pair"]["leader"]["port"].upper(),
                    }
                )
            return {
                "arms": items,
                "followers": [x for x in items if x["detected_role"] == "follower"],
                "leaders": [x for x in items if x["detected_role"] == "leader"],
            }

    def auto_connect(
        self,
        target_backend: str | None = None,
        follower_port: str | None = None,
        leader_port: str | None = None,
    ) -> dict[str, Any]:
        """One-click real-hardware setup: detects 12V Follower & 5V Leader, saves ports, and connects."""
        with self.lock:
            backend = target_backend or (self.backend if self.backend in ("feetech_raw", "lerobot") else "feetech_raw")
            if backend not in ("feetech_raw", "lerobot", "observe"):
                backend = "feetech_raw"
            self.disconnect_all()
            self.backend = backend
            hw = self.discover_hardware()

            chosen_f = follower_port
            if not chosen_f and hw["followers"]:
                pref = next((x["device"] for x in hw["followers"] if x["is_configured_follower"]), None)
                chosen_f = pref or hw["followers"][0]["device"]

            chosen_l = leader_port
            if not chosen_l and hw["leaders"]:
                pref = next((x["device"] for x in hw["leaders"] if x["is_configured_leader"]), None)
                chosen_l = pref or hw["leaders"][0]["device"]

            changed = False
            if chosen_f:
                sn = next((x["serial_number"] for x in hw["arms"] if x["device"] == chosen_f), None)
                self.cfg["pair"]["follower"]["port"] = chosen_f
                if sn and sn != "N/A":
                    self.cfg["pair"]["follower"]["usb_serial_number"] = sn
                self.cfg["arms"]["follower"]["port"] = chosen_f
                changed = True
            if chosen_l:
                sn = next((x["serial_number"] for x in hw["arms"] if x["device"] == chosen_l), None)
                self.cfg["pair"]["leader"]["port"] = chosen_l
                if sn and sn != "N/A":
                    self.cfg["pair"]["leader"]["usb_serial_number"] = sn
                changed = True
            if changed:
                save_config(self.cfg)

            if backend == "observe":
                self._observe_scan_at = 0.0
                return self.get_status()

            errors: list[str] = []
            for role, port_val in (("follower", chosen_f), ("leader", chosen_l)):
                if not port_val:
                    continue
                try:
                    self.connect_arm(role)
                except Exception as exc:
                    errors.append(f"{role.upper()} ({port_val}): {exc}")
            if errors and not any(self.connected.values()):
                raise RuntimeError(" | ".join(errors))
            if errors:
                self.log("Kết nối một phần: " + " | ".join(errors), "warn")
            return self.get_status()

    # ---------------- Visual Step-by-Step LeRobot Calibration Wizard ----------------
    def _close_calib_session(self) -> None:
        sess = self.calib_session
        self.calib_session = None
        if sess and sess.get("bus") is not None:
            try:
                sess["bus"].disconnect(disable_torque=True)
            except Exception:
                pass

    @staticmethod
    def _calib_min_target_deg(joint: str) -> float:
        if joint == "wrist_roll":
            return 0.0  # full-turn 0..4095 automatically
        if joint == "gripper":
            return 40.0
        return 75.0

    def _format_calib_snapshot(self) -> dict[str, Any] | None:
        sess = self.calib_session
        if not sess:
            return None
        joints_ui = []
        all_ready = sess["step"] == "sweep"
        for idx, j in enumerate(JOINT_NAMES, start=1):
            cur = int(sess["current"].get(j, 2047))
            is_full = j == "wrist_roll"
            lo = 0 if is_full else int(sess["mins"].get(j, cur))
            hi = 4095 if is_full else int(sess["maxes"].get(j, cur))
            span_deg = 359.9 if is_full else round(max(0, hi - lo) * 360.0 / 4096.0, 1)
            target_deg = self._calib_min_target_deg(j)
            ready = True if is_full else (sess["step"] == "sweep" and span_deg >= target_deg)
            hard_min_ok = True if is_full else (sess["step"] == "sweep" and span_deg >= (22.0 if j == "gripper" else 35.0))
            if not hard_min_ok:
                all_ready = False
            joints_ui.append(
                {
                    "id": idx,
                    "joint": j,
                    "label": JOINT_LABELS_VI[j],
                    "current_tick": cur,
                    "min_tick": lo,
                    "max_tick": hi,
                    "span_deg": span_deg,
                    "target_deg": target_deg,
                    "is_full_turn": is_full,
                    "inverted": self.is_joint_inverted(sess["role"], j),
                    "ready": ready,
                    "can_save": hard_min_ok,
                }
            )
        return {
            "active": True,
            "role": sess["role"],
            "port": sess["port"],
            "arm_id": sess["arm_id"],
            "voltage_v": sess["voltage_v"],
            "step": sess["step"],
            "can_save_all": all_ready,
            "joints": joints_ui,
        }

    def calibrate_wizard(self, action: str, side: str = "follower", port: str | None = None) -> dict[str, Any]:
        with self.lock:
            if self.backend == "mock":
                raise RuntimeError("Môi trường Mô phỏng không dùng hiệu chuẩn phần cứng. Hãy chọn chế độ Thực tế!")
            if action == "cancel":
                self._close_calib_session()
                self.log("Đã hủy phiên hiệu chuẩn trực quan (động cơ đã nhả lực an toàn).")
                return {"calib": None, "status": self.get_status()}

            if action == "start":
                role = self._norm_role(side)
                self.stop_teleop("bắt đầu hiệu chuẩn")
                if self._setup_thread is not None:
                    raise RuntimeError("Hãy chờ cánh tay dừng chuyển động trước khi hiệu chuẩn.")
                self._close_calib_session()

                # Temporarily release existing handle on that role/port so SerialMotorsBus can open it cleanly
                if role in self.lerobot_devs:
                    try:
                        self.lerobot_devs.pop(role).disconnect()
                    except Exception:
                        pass
                    self.connected[role] = False
                if role in self.raw_buses:
                    try:
                        self.raw_buses.pop(role).disconnect()
                    except Exception:
                        pass
                    self.connected[role] = False

                target_port = (port or "").strip() or self._auto_find_hardware_port(role)
                # Also release if the other role was holding target_port
                for r_key, b_obj in list(self.raw_buses.items()):
                    if b_obj.port.upper() == target_port.upper():
                        b_obj.disconnect()
                        self.raw_buses.pop(r_key, None)
                        self.connected[r_key] = False

                # Verify live voltage before opening calibration bus
                probe = FeetechRawBus(target_port, timeout=0.04)
                probe.connect()
                try:
                    st1 = probe.read_servo_state(1)
                    if not st1:
                        raise RuntimeError(f"Không đọc được servo J1 trên cổng {target_port}.")
                    volts = float(st1["voltage_v"])
                finally:
                    probe.disconnect()

                detected = self._role_from_voltage(volts)
                if detected != role:
                    exp = "12V (Follower)" if role == "follower" else "5V (Leader)"
                    raise RuntimeError(f"Cổng {target_port} đang đo được {volts}V — không khớp với tay {exp}!")

                from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

                bus = SerialMotorsBus(
                    port=target_port,
                    motors={
                        "shoulder_pan": Motor(1, "sts3215", MotorNormMode.DEGREES),
                        "shoulder_lift": Motor(2, "sts3215", MotorNormMode.DEGREES),
                        "elbow_flex": Motor(3, "sts3215", MotorNormMode.DEGREES),
                        "wrist_flex": Motor(4, "sts3215", MotorNormMode.DEGREES),
                        "wrist_roll": Motor(5, "sts3215", MotorNormMode.DEGREES),
                        "gripper": Motor(6, "sts3215", MotorNormMode.RANGE_0_100),
                    },
                )
                bus.connect()
                bus.disable_torque()
                bus.configure_motors()
                bus.set_operating_mode("position")
                if role == "follower":
                    bus.write("Max_Torque_Limit", "gripper", 500)
                    bus.write("Protection_Current", "gripper", 250)
                    bus.write("Overload_Torque", "gripper", 25)
                bus.reset_calibration()
                pos = bus.sync_read("Present_Position", normalize=False, num_retry=3)
                arm_id = self.cfg["pair"][role]["id"]
                self.calib_session = {
                    "role": role,
                    "port": target_port,
                    "arm_id": arm_id,
                    "voltage_v": volts,
                    "step": "midpoint",
                    "bus": bus,
                    "homing_offsets": None,
                    "current": {k: int(v) for k, v in pos.items()},
                    "mins": {k: int(v) for k, v in pos.items()},
                    "maxes": {k: int(v) for k, v in pos.items()},
                }
                self.log(
                    f"Bắt đầu hiệu chuẩn {role.upper()} trên {target_port} ({volts}V): "
                    "đã nhả lực & mở khóa EEPROM 0..4095. Hãy đặt tay ở tư thế giữa."
                )
                return {"calib": self._format_calib_snapshot(), "status": self.get_status()}

            sess = self.calib_session
            if not sess:
                raise RuntimeError("Chưa có phiên hiệu chuẩn nào đang mở. Hãy bấm Bắt đầu trước.")
            bus = sess["bus"]

            if action == "set_midpoint":
                bus.disable_torque()
                homing_offsets = bus.set_half_turn_homings()
                pos = bus.sync_read("Present_Position", normalize=False, num_retry=3)
                sess["homing_offsets"] = {k: int(v) for k, v in homing_offsets.items()}
                sess["current"] = {k: int(v) for k, v in pos.items()}
                sess["mins"] = {k: int(v) for k, v in pos.items()}
                sess["maxes"] = {k: int(v) for k, v in pos.items()}
                sess["step"] = "sweep"
                self.log(f"Đã chốt điểm giữa (2047 tick) cho {sess['role'].upper()}. Giờ hãy xoay từng khớp đi hết hành trình!")
                return {"calib": self._format_calib_snapshot(), "status": self.get_status()}

            if action == "poll":
                pos = bus.sync_read("Present_Position", normalize=False, num_retry=2)
                for k, v in pos.items():
                    iv = int(v)
                    sess["current"][k] = iv
                    if sess["step"] == "sweep" and k != "wrist_roll":
                        sess["mins"][k] = min(sess["mins"][k], iv)
                        sess["maxes"][k] = max(sess["maxes"][k], iv)
                return {"calib": self._format_calib_snapshot()}

            if action == "reset_sweep":
                pos = bus.sync_read("Present_Position", normalize=False, num_retry=3)
                sess["current"] = {k: int(v) for k, v in pos.items()}
                sess["mins"] = {k: int(v) for k, v in pos.items()}
                sess["maxes"] = {k: int(v) for k, v in pos.items()}
                return {"calib": self._format_calib_snapshot()}

            if action == "save":
                if sess["step"] != "sweep" or not sess.get("homing_offsets"):
                    raise RuntimeError("Hãy bấm 'Chốt điểm giữa' và xoay các khớp trước khi Lưu.")
                pos = bus.sync_read("Present_Position", normalize=False, num_retry=2)
                for k, v in pos.items():
                    iv = int(v)
                    sess["current"][k] = iv
                    if k != "wrist_roll":
                        sess["mins"][k] = min(sess["mins"][k], iv)
                        sess["maxes"][k] = max(sess["maxes"][k], iv)

                narrow: list[str] = []
                for j in JOINT_NAMES:
                    if j == "wrist_roll":
                        continue
                    span_deg = (sess["maxes"][j] - sess["mins"][j]) * 360.0 / 4096.0
                    min_req = 22.0 if j == "gripper" else 35.0
                    if span_deg < min_req:
                        narrow.append(f"{JOINT_LABELS_VI[j]} (mới quét {span_deg:.1f}°, cần >= {min_req:.0f}°)")
                if narrow:
                    raise RuntimeError(
                        "Các khớp sau chưa được xoay đủ biên độ nên chưa lưu để tránh kẹp hẹp EEPROM: "
                        + ", ".join(narrow)
                    )

                from lerobot.motors import MotorCalibration
                from lerobot.utils.constants import HF_LEROBOT_CALIBRATION, ROBOTS, TELEOPERATORS

                cal_objs: dict[str, Any] = {}
                cal_json: dict[str, Any] = {}
                for idx, j in enumerate(JOINT_NAMES, start=1):
                    if j == "wrist_roll":
                        r_min, r_max = 0, 4095
                    else:
                        # Small 12-tick (~1 deg) margin at mechanical ends prevents tight-stop clipping
                        r_min = max(0, int(sess["mins"][j]) - 12)
                        r_max = min(4095, int(sess["maxes"][j]) + 12)
                    h_off = int(sess["homing_offsets"][j])
                    drv_mode = 1 if self.is_joint_inverted(sess["role"], j) else 0
                    cal_objs[j] = MotorCalibration(
                        id=idx,
                        drive_mode=drv_mode,
                        homing_offset=h_off,
                        range_min=r_min,
                        range_max=r_max,
                    )
                    cal_json[j] = {
                        "id": idx,
                        "drive_mode": drv_mode,
                        "homing_offset": h_off,
                        "range_min": r_min,
                        "range_max": r_max,
                    }

                bus.write_calibration(cal_objs)
                role = sess["role"]
                arm_id = sess["arm_id"]
                saved_port = sess["port"]
                cal_dir = (
                    HF_LEROBOT_CALIBRATION / ROBOTS / "so_follower"
                    if role == "follower"
                    else HF_LEROBOT_CALIBRATION / TELEOPERATORS / "so_leader"
                )
                cal_dir.mkdir(parents=True, exist_ok=True)
                cal_file = cal_dir / f"{arm_id}.json"
                cal_file.write_text(json.dumps(cal_json, indent=4) + "\n", encoding="utf-8")

                self._close_calib_session()

                # Persist confirmed port into config.json
                sn = next((p.serial_number for p in serial.tools.list_ports.comports() if p.device == saved_port), None)
                self.cfg["pair"][role]["port"] = saved_port
                if sn:
                    self.cfg["pair"][role]["usb_serial_number"] = sn
                if role == "follower":
                    self.cfg["arms"]["follower"]["port"] = saved_port
                save_config(self.cfg)

                self.log(f"Đã lưu hiệu chuẩn chuẩn LeRobot cho {role.upper()} ({saved_port}) vào {cal_file.name}!")
                if self.backend in ("feetech_raw", "lerobot"):
                    try:
                        self.connect_arm(role)
                    except Exception as exc:
                        self.log(f"Lưu hiệu chuẩn xong nhưng chưa tự kết nối lại {role}: {exc}", "warn")
                elif self.backend == "observe":
                    self._observe_scan_at = 0.0
                return {"calib": None, "saved_file": str(cal_file), "status": self.get_status()}

            raise ValueError(f"Hành động hiệu chuẩn không hợp lệ: {action}")

    def import_sp041_profile(self, port: str, profile: dict[str, Any]) -> dict[str, Any]:
        """Imports a Sync profile captured inside Sort Duo 3D (`localStorage['six:*:COM*']`) without clobbering offline metadata."""
        with self.lock:
            if not profile_valid(profile):
                raise ValueError("Hồ sơ Sync SP041 không hợp lệ.")
            p_key = f"port:{port.upper()}"
            profiles = self.cfg.setdefault("sp041_profiles", {})
            existing = profiles.get(p_key) or {}
            new_zero = [int(x) for x in profile["zero"]]
            new_sign = [int(x) for x in profile["sign"]]
            new_ref = [round(float(x), 2) for x in profile["reference"]]

            # No-op if identical zero & sign already stored (prevents duplicate disk writes & log spam!)
            if existing.get("zero") == new_zero and existing.get("sign") == new_sign:
                return self.get_status()

            live_role = next(
                (r for r, b in self.raw_buses.items() if b.port.upper() == port.upper()),
                None,
            ) or self._probe_role(port)
            role = live_role or existing.get("role")
            sn = self._port_serial(port) or existing.get("usb_serial_number")
            record = {
                **existing,
                "zero": new_zero,
                "reference": new_ref,
                "sign": new_sign,
                "directions_confirmed": True,
                "role": role,
                "port": port.upper(),
                "usb_serial_number": sn,
                "synced_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            profiles[p_key] = record
            if sn:
                profiles[f"sn:{sn}"] = record
            if role in ("follower", "leader"):
                profiles[role] = record
            save_config(self.cfg)
            self.log(f"Đã cập nhật hồ sơ Sync SP041 mới cho cổng {port.upper()}.")
            return self.get_status()

    def move_ik(
        self,
        forward_m: float,
        lateral_m: float = 0.0,
        z_tip_m: float | None = None,
        roll_deg: float = 0.0,
        holding: bool = False,
        gripper_deg: float | None = None,
        side: str = "follower",
    ) -> dict[str, Any]:
        """Moves arm using exact SO-101 analytic Inverse Kinematics (`stage.mjs` `reach()`)."""
        targets = solve_so101_ik_meters(
            forward_m=float(forward_m),
            lateral_m=float(lateral_m),
            z_tip_m=float(z_tip_m) if z_tip_m is not None else None,
            roll_deg=float(roll_deg),
            holding=bool(holding),
            gripper_deg=float(gripper_deg) if gripper_deg is not None else None,
        )
        res = self.move_joints(side, targets)
        return {**res, "ik_targets_deg": targets}

    def ping_raw(self, side: str) -> dict[str, Any]:
        role = self._norm_role(side)
        with self.lock:
            if self.backend == "mock":
                raise RuntimeError("Môi trường Mô phỏng không dùng Ping phần cứng.")
            if self.backend == "lerobot":
                dev = self.lerobot_devs.get(role)
                if not dev:
                    raise RuntimeError(f"Hay ket noi {role} truoc khi Ping.")
                pos = dev.bus.sync_read("Present_Position", num_retry=1)
                res = {str(idx): (j in pos) for idx, j in enumerate(JOINT_NAMES, start=1)}
                ok_cnt = sum(1 for v in res.values() if v)
                self.log(f"[LeRobot] Ping {role.upper()}: {ok_cnt}/6 servo phan hoi.")
                return {"side": role, "ping": res}
            bus = self.raw_buses.get(role)
            if not bus:
                raise RuntimeError(f"Hay ket noi {role} truoc khi Ping.")
            res = {str(k): v for k, v in bus.scan_ids(range(1, 7)).items()}
            ok_cnt = sum(1 for v in res.values() if v)
            self.log(f"[Raw] Ping {role.upper()}: {ok_cnt}/6 servo phan hoi.")
            return {"side": role, "ping": res}

    def read_arm_telemetry(self, side: str) -> dict[str, dict[str, Any]]:
        role = self._norm_role(side)
        nominal_v = 12.0 if role == "follower" else 5.0
        if self.backend == "mock":
            return {
                j: {
                    "id": idx,
                    "inverted": self.is_joint_inverted(role, j),
                    "position_deg": round(self.mock_pos[role][j], 2),
                    "velocity": 0,
                    "load": (14 if j == "gripper" and self.mock_pos[role][j] < 30 else 3) if role == "follower" else 0,
                    "current": (38 if j == "gripper" and self.mock_pos[role][j] < 30 else 11)
                    if role == "follower"
                    else 6,
                    "voltage_v": nominal_v,
                    "temperature_c": 31 if role == "follower" else 28,
                }
                for idx, j in enumerate(JOINT_NAMES, start=1)
            }
        if self.backend == "lerobot":
            dev = self.lerobot_devs.get(role)
            if not dev:
                return {}
            pos = dev.bus.sync_read("Present_Position", num_retry=1)
            out_lr: dict[str, dict[str, Any]] = {}
            for idx, j in enumerate(JOINT_NAMES, start=1):
                if j not in pos:
                    continue
                inv = self.is_joint_inverted(role, j)
                raw_v = float(pos[j])
                val_v = self._invert_value(j, raw_v, lerobot_norm=True) if inv else round(raw_v, 2)
                out_lr[j] = {"id": idx, "inverted": inv, "position_deg": val_v}
            return out_lr
        if self.backend in ("feetech_raw", "observe"):
            bus = self.raw_buses.get(role)
            if not bus:
                return {}
            prof = self.get_sp041_profile(role, bus.port)
            out = {}
            try:
                for idx, j in enumerate(JOINT_NAMES, start=1):
                    st = bus.read_servo_state(idx)
                    if st:
                        j_idx = idx - 1
                        inv = self.is_joint_inverted(role, j)
                        if prof is not None:
                            q_raw = round(
                                joint_angle(
                                    int(st["pos_ticks"]),
                                    int(prof["zero"][j_idx]),
                                    int(prof["sign"][j_idx]),
                                    float(prof["reference"][j_idx]),
                                ),
                                2,
                            )
                            q_deg = self._invert_value(j, q_raw, mock_range=True) if inv else q_raw
                            eff_sign = -int(prof["sign"][j_idx]) if inv else int(prof["sign"][j_idx])
                            st = {
                                **st,
                                "raw_position_deg": q_raw,
                                "position_deg": q_deg,
                                "inverted": inv,
                                "sp041_synced": True,
                                "sp041_sign": eff_sign,
                            }
                        elif inv:
                            st = {
                                **st,
                                "raw_position_deg": st["position_deg"],
                                "position_deg": self._invert_value(j, float(st["position_deg"])),
                                "velocity": -int(st["velocity"]),
                                "load": -int(st["load"]),
                                "inverted": True,
                                "sp041_synced": False,
                            }
                        else:
                            st["inverted"] = False
                            st["sp041_synced"] = False
                        out[j] = st
            except (OSError, RuntimeError) as exc:
                # USB unplugged / re-enumerated / power-cycled: never crash /api/status
                self.log(f"Mất cổng {bus.port} của {role.upper()}: {exc}. Hãy bấm Tự nhận & Kết nối.", "error")
                self.teleop_active = False
                self._drop_observed_port(role)
                return {}
            if self.backend == "observe" and not out:
                self._drop_observed_port(role)
            return out
        return {}

    def teleop_status(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "teleop_active": self.teleop_active,
            "connected": dict(self.connected) if self.backend != "mock" else dict.fromkeys(ROLES, True),
        }

    def get_status(self) -> dict[str, Any]:
        with self.lock:
            if self.backend == "observe":
                self._refresh_observed_ports()
            arms = {role: self.read_arm_telemetry(role) for role in ROLES}
            return {
                **self.teleop_status(),
                "observed_ports": {role: bus.port for role, bus in self.raw_buses.items()} if self.backend == "observe" else {},
                "active_ports": {
                    role: (
                        self.raw_buses[role].port
                        if role in self.raw_buses
                        else getattr(self.lerobot_devs[role].config, "port", "")
                        if role in self.lerobot_devs
                        else ""
                    )
                    for role in ROLES
                },
                "autotest_summary": self.autotest_summary,
                "sp041_axes": URDF_AXES,
                "sp041_reference": endpoint_degrees(),
                "sp041_state": {
                    role: {
                        "pending_zero": self.sp041_pending[role]["zero"] if role in self.sp041_pending else None,
                        "synced": self.get_sp041_profile(
                            role,
                            self.raw_buses[role].port if role in self.raw_buses else self.cfg["pair"][role]["port"],
                        )
                        is not None,
                        "profile": self.get_sp041_profile(
                            role,
                            self.raw_buses[role].port if role in self.raw_buses else self.cfg["pair"][role]["port"],
                        ),
                    }
                    for role in ROLES
                },
                "calib_active": self.calib_session is not None,
                "teleop_sync_mode": self.teleop_sync_mode,
                "one_click_progress": self.one_click_progress,
                "ronin_last_report": self.ronin_last_report,
                "setup_pose_active": self._setup_thread is not None,
                "boundary_progress": self.boundary_progress,
                "boundary_last": self.boundary_last,
                "boundary_saved": bool(self.cfg.get("boundary_reference")),
                "setup_pose_saved": (
                    self.backend == "mock"
                    or (self.backend == "feetech_raw" and bool(self.cfg.get("master_start_pose")))
                    or (self.backend == "lerobot" and bool(self.cfg.get("follower_setup_pose")))
                ),
                "config": self.cfg,
                "arms": arms,
                "logs": self.event_log[-15:],
            }


STATE = ControllerState()
CAMERA_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> dict[str, Any]:
        ln = int(self.headers.get("Content-Length", "0"))
        if ln <= 0:
            return {}
        return json.loads(self.rfile.read(ln).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html = UI_HTML_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html)
            return
        if parsed.path == "/fishing":
            self.send_response(302)
            self.send_header("Location", "/fishing/")
            self.end_headers()
            return
        if parsed.path == "/fishing/" or parsed.path.startswith("/fishing/"):
            rel = parsed.path[len("/fishing/") :] or "index.html"
            fish_root = (STATIC_DIR / "fishing").resolve()
            target = (fish_root / rel).resolve()
            if (target != fish_root and fish_root not in target.parents) or not target.is_file():
                self._send_json({"error": "Not found"}, 404)
                return
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/sort-duo":
            self.send_response(302)
            self.send_header("Location", "/sort-duo/")
            self.end_headers()
            return
        if parsed.path == "/sort-duo/" or parsed.path.startswith("/sort-duo/"):
            rel = parsed.path[len("/sort-duo/") :] or "index.html"
            sd_root = (STATIC_DIR / "sort_duo").resolve()
            target = (sd_root / rel).resolve()
            if (target != sd_root and sd_root not in target.parents) or not target.is_file():
                self._send_json({"error": "Not found"}, 404)
                return
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/ports":
            usb_names = [p["device"] for p in scan_usb_ports()["usb_ports"]]
            payload = f"retry: 1500\n\ndata: {','.join(usb_names)}\n\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if len(parsed.path) >= 5 and parsed.path.startswith("/COM") and parsed.path[4:].isdigit():
            port_name = parsed.path[1:].upper()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            bus: FeetechRawBus | None = None
            shared = False
            try:
                self.wfile.write(b"retry: 1500\n\n")
                self.wfile.flush()
                bus, shared = STATE.acquire_sse_bus(port_name)
                models = verify_sts3215_models(bus)
                if any(models.get(sid) != STS3215_MODEL_NUMBER for sid in range(1, 7)):
                    self.wfile.write(b"data: offline\n\n")
                    self.wfile.flush()
                    return
                while True:
                    t0 = time.perf_counter()
                    frame = read_raw_positions_6(bus)
                    line = f"data: {','.join(str(x) for x in frame)}\n\n".encode("ascii")
                    self.wfile.write(line)
                    self.wfile.flush()
                    rem = 0.020 - (time.perf_counter() - t0)
                    if rem > 0:
                        time.sleep(rem)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except Exception:
                try:
                    self.wfile.write(b"data: offline\n\n")
                    self.wfile.flush()
                except Exception:
                    pass
            finally:
                if bus is not None:
                    STATE.release_sse_bus(port_name, shared)
            return
        if parsed.path.startswith("/static/"):
            target = (STATIC_DIR / parsed.path[len("/static/") :]).resolve()
            if STATIC_DIR not in target.parents or not target.is_file():
                self._send_json({"error": "Not found"}, 404)
                return
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/status":
            try:
                self._send_json(STATE.get_status())
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        if parsed.path == "/api/ports":
            self._send_json(scan_usb_ports())
            return
        if parsed.path == "/api/hardware":
            try:
                self._send_json(STATE.discover_hardware())
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        if parsed.path == "/api/camera":
            qs = parse_qs(parsed.query)
            cam_name = qs.get("name", ["overview"])[0]
            cameras = STATE.cfg["cameras"]
            if cam_name not in cameras:
                self._send_json({"error": f"Không có camera tên {cam_name}."}, 404)
                return
            try:
                import cv2

                idx = cameras[cam_name]
                with CAMERA_LOCK:
                    cap = cv2.VideoCapture(idx)
                    try:
                        if not cap.isOpened():
                            raise RuntimeError(f"Không mở được camera {cam_name} (USB {idx}).")
                        for _ in range(3):
                            if not cap.grab():
                                break
                        ok, frame = cap.read()
                        if not ok or frame is None:
                            raise RuntimeError(f"Không đọc được khung hình từ camera {cam_name}.")
                    finally:
                        cap.release()
                encoded, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if not encoded:
                    raise RuntimeError(f"Không mã hóa được JPEG từ camera {cam_name}.")
                height, width = frame.shape[:2]
                self._send_json({"camera": cam_name, "width": width, "height": height, "image": base64.b64encode(buf.tobytes()).decode("ascii")})
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return
        self._send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        try:
            body = self._read_body()
            if self.path == "/api/backend":
                self._send_json(STATE.set_backend(body.get("backend", "mock")))
            elif self.path == "/api/connect":
                self._send_json(STATE.connect_arm(body["side"]))
            elif self.path == "/api/move":
                self._send_json(STATE.move_joints(body["side"], body["targets"]))
            elif self.path == "/api/pose":
                pose = STATE.cfg["safe_poses"][body["pose"]]
                self._send_json(STATE.move_joints(body.get("side", "follower"), pose))
            elif self.path == "/api/setup_pose":
                self._send_json(STATE.setup_pose(body["action"]))
            elif self.path == "/api/teleop":
                self._send_json(
                    STATE.set_teleop(
                        bool(body.get("enabled", False)),
                        sync_mode=body.get("sync_mode"),
                    )
                )
            elif self.path == "/api/one_click_ready":
                self._send_json(
                    STATE.one_click_reset_and_sync(
                        leader_port=body.get("leader_port"),
                        sync_mode=body.get("sync_mode", "auto_1to1"),
                        enable_teleop=bool(body.get("enable_teleop", True)),
                    )
                )
            elif self.path == "/api/reclutch":
                self._send_json(STATE.reclutch_leader())
            elif self.path == "/api/calibrate_gripper":
                self._send_json(STATE.calibrate_gripper_bounds())
            elif self.path == "/api/mcp/teleop":
                enabled, hardware = body.get("enabled"), body.get("hardware")
                if not isinstance(enabled, bool) or not isinstance(hardware, bool):
                    raise ValueError("'enabled' and 'hardware' must be booleans.")
                self._send_json(STATE.set_teleop(enabled, expected_backend="lerobot" if hardware else "mock"))
            elif self.path == "/api/estop":
                self._send_json(STATE.emergency_stop())
            elif self.path == "/api/ping":
                self._send_json(STATE.ping_raw(body["side"]))
            elif self.path == "/api/invert":
                self._send_json(
                    STATE.set_joint_invert(
                        side=body.get("side", "follower"),
                        joint=body.get("joint"),
                        inverted=body.get("inverted"),
                        reset_all=bool(body.get("reset_all", False)),
                    )
                )
            elif self.path == "/api/boundary_dir":
                self._send_json(
                    STATE.set_boundary_direction(
                        joint=body["joint"],
                        direction=int(body["direction"]),
                    )
                )
            elif self.path == "/api/auto_connect":
                self._send_json(
                    STATE.auto_connect(
                        target_backend=body.get("backend"),
                        follower_port=body.get("follower_port"),
                        leader_port=body.get("leader_port"),
                    )
                )
            elif self.path == "/api/calibrate":
                self._send_json(
                    STATE.calibrate_wizard(
                        action=body.get("action", "poll"),
                        side=body.get("side", "follower"),
                        port=body.get("port"),
                    )
                )
            elif self.path == "/api/sp041_sync":
                self._send_json(
                    STATE.sp041_sync_action(
                        action=body.get("action", "sync"),
                        sides=body.get("sides"),
                    )
                )
            elif self.path == "/api/sp041_import":
                self._send_json(
                    STATE.import_sp041_profile(
                        port=body["port"],
                        profile=body["profile"],
                    )
                )
            elif self.path == "/api/ik_move":
                self._send_json(
                    STATE.move_ik(
                        forward_m=body.get("forward_m", 0.22),
                        lateral_m=body.get("lateral_m", 0.0),
                        z_tip_m=body.get("z_tip_m"),
                        roll_deg=body.get("roll_deg", 0.0),
                        holding=bool(body.get("holding", False)),
                        gripper_deg=body.get("gripper_deg"),
                        side=body.get("side", "follower"),
                    )
                )
            elif self.path == "/api/boundary_sync":
                self._send_json(STATE.boundary_sync(body.get("action", "plan"), bool(body.get("rebase", False))))
            elif self.path == "/api/autotest":
                self._send_json(
                    STATE.run_autotest(
                        side=body.get("side", "follower"),
                        active_sweep=bool(body.get("active_sweep", True)),
                        unlock_eeprom=bool(body.get("unlock_eeprom", False)),
                    )
                )
            elif self.path == "/api/config":
                f_port = body.get("follower_port") or body.get("left_port", "")
                l_port = body.get("leader_port") or body.get("right_port", "")
                STATE.cfg["pair"]["follower"]["port"] = f_port
                STATE.cfg["pair"]["leader"]["port"] = l_port
                STATE.cfg["arms"]["follower"]["port"] = f_port
                save_config(STATE.cfg)
                STATE.log(f"Da luu cong COM: Follower(12V)={f_port}, Leader(5V)={l_port}.")
                self._send_json(STATE.get_status())
            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as e:
            STATE.log(str(e), "error")
            self._send_json({"error": str(e)}, 400)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"[SO-ARM101 Pro UI] Running at http://127.0.0.1:{port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STATE.disconnect_all()
        server.server_close()


if __name__ == "__main__":
    main()

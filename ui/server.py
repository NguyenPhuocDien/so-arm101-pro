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
sys.path.insert(0, str(Path(__file__).resolve().parent))

import serial.tools.list_ports
import vla_model
from feetech_raw_driver import ADDR_GOAL_POSITION, ADDR_TORQUE_ENABLE, INST_READ, INST_WRITE, FeetechRawBus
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
from so101_rs4_check import JOINT_LABELS_VI, _set_sram_torque_limit, run_gimbal_check_on_bus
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

# Ba khu vực của Web UI, mỗi khu một trang riêng nên rời trang là dọn sạch vòng lặp và listener
PAGES = {
    "/": "home.html",
    "/device": "index.html", "/device/": "index.html",
    "/vla": "vla.html", "/vla/": "vla.html",
    "/games": "games.html", "/games/": "games.html",
}
GAMES = {"/games/fishing": "fishing", "/games/sort-duo": "sort_duo"}
MOVED = {"/fishing": "/games/fishing", "/sort-duo": "/games/sort-duo"}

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
MAX_BODY_BYTES = 1_000_000
RAMP_DIRECT_DEG = 8.0    # Bước nhỏ (kéo thanh trượt, luồng lệnh 30 Hz) gửi thẳng, bước lớn hơn đi theo dốc tốc độ
RAMP_SPEED_DPS = 90.0    # Bằng MAX_AVG_SPEED_DPS của scripts/lock_start_pose.py
RAMP_ACCEL_DPS2 = 360.0
FOLLOWER_VOLTS_OK = (9.0, 14.0)
FOLLOWER_MAX_TEMP_C = 65  # STS3215 tự ngắt ở khoảng 70°C
TELEOP_MAX_MISSES = 3     # Số khung đọc lỗi liên tiếp được phép giữ nguyên lệnh cũ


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
    cfg.setdefault("arms", {}).setdefault(
        "follower", {"port": cfg["pair"]["follower"]["port"], "id": cfg["pair"]["follower"]["id"]}
    )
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


def _finite(value: Any, name: str) -> float:
    """max()/min() silently turn NaN into the joint limit, so reject it before clamping."""
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError(f"Giá trị {name} không hợp lệ: {value}")
    return float(value)


def _port_name(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"Tên cổng COM không hợp lệ: {value}")
    return value.strip() if value else value


class MotionCancelled(RuntimeError):
    """E-STOP arrived after this motion was requested."""


class _MotionBus(FeetechRawBus):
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


class ControllerState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._motion_gate = threading.Lock()
        self._teleop_off_count = 0  # +1 mỗi lần có yêu cầu tắt Teleop: lệnh bật được yêu cầu trước đó phải bỏ
        self._stop_epoch = 0  # +1 at every E-STOP; a motion requested under an older epoch must not run
        self._estop_pending = False  # Status reads step aside while E-STOP waits for the serial line
        self._estop_waiting = False  # E-STOP waits for self.lock: scans and connects must give it back at once
        self._estop_latched = False  # Refuses /api/move until the operator re-enables the arm on purpose
        self._temp_bus: FeetechRawBus | None = None
        self._left_follower_port: str | None = None  # Closed without releasing torque: E-STOP must still reach it
        self._ramp: dict[str, dict[str, float]] = {}  # joint -> cur / goal / v, in ticks (raw) or deg, % (LeRobot)
        self._ramp_thread: threading.Thread | None = None
        self._lerobot_health_at = 0.0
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

    def _check_epoch(self, epoch: int) -> None:
        if epoch != self._stop_epoch:
            raise MotionCancelled("Đã hủy lệnh vì E-STOP vừa được nhấn.")

    def _yield_to_estop(self) -> None:
        if self._estop_waiting:
            raise MotionCancelled("Đã hủy thao tác vì E-STOP vừa được nhấn.")

    def _motion_bus(self, bus: FeetechRawBus, epoch: int, worker: threading.Thread | None = None) -> _MotionBus:
        return _MotionBus(
            bus,
            self._motion_gate,
            lambda: epoch != self._stop_epoch or (worker is not None and self._setup_thread is not worker),
        )

    def _restore_torque_limits(self, bus: FeetechRawBus) -> None:
        """A cancelled soft-torque routine leaves its low RAM limit behind (1000 body / 500 gripper is normal)."""
        with self.lock:
            if self._setup_thread not in (None, threading.current_thread()):
                return  # A newer routine already set its own soft limits
            for sid in range(1, 7):
                try:
                    _set_sram_torque_limit(bus, sid, 500 if sid == 6 else 1000)
                except Exception:
                    return

    def acknowledge_estop(self, epoch: int, status: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Lifts the E-STOP latch after a deliberate operator action, unless E-STOP was pressed again meanwhile."""
        with self.lock:
            if self._estop_latched and epoch == self._stop_epoch:
                self._estop_latched = False
                self.log("Đã mở khóa E-STOP theo thao tác của người dùng.", "warn")
            if status is None:
                return self.get_status()
            status["estop_latched"] = self._estop_latched
            return status

    def _stop_ramp(self) -> None:
        self._ramp_thread = None
        self._ramp.clear()

    def disconnect_all(self) -> None:
        self.stop_teleop()
        self._stop_ramp()
        self._setup_thread = None
        self._close_calib_session()
        for role, dev in list(self.lerobot_devs.items()):
            try:
                dev.disconnect()
            except Exception as e:
                self.log(f"Warn disconnect LeRobot {role}: {e}", "warn")
        self.lerobot_devs.clear()
        for role, bus in list(self.raw_buses.items()):
            if role == "follower":
                self._left_follower_port = bus.port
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
            try:
                # Only disable torque automatically if voltage is 5V Leader (< 9V); a lost packet is not proof of 5V
                if self._voltage_role(bus) == "leader":
                    bus.disable_all_torque()
            except Exception:
                bus.disconnect()
                raise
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

    @staticmethod
    def _read_j1(bus: FeetechRawBus) -> dict[str, Any] | None:
        """One lost packet must not make an arm look absent (that used to swap in the spare Leader)."""
        for _ in range(3):
            st = bus.read_servo_state(1)
            if st:
                return st
        return None

    def _voltage_role(self, bus: FeetechRawBus) -> str | None:
        st = self._read_j1(bus)
        return self._role_from_voltage(float(st["voltage_v"])) if st else None

    def _probe_role(self, port: str) -> str | None:
        self._yield_to_estop()
        sse_entry = self.sse_buses.get(port.upper())
        probe = sse_entry["bus"] if sse_entry else FeetechRawBus(port, timeout=0.035)
        try:
            if not sse_entry:
                probe.connect()
            return self._voltage_role(probe)
        except (OSError, RuntimeError):
            return None
        finally:
            if not sse_entry:
                probe.disconnect()

    def _release_sse_port(self, port: str) -> None:
        """Windows opens a COM port exclusively: free it from the SSE stream (the browser reconnects by itself)."""
        entry = self.sse_buses.pop(port.upper(), None)
        if entry:
            entry["bus"].disconnect()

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
        epoch = self._stop_epoch
        with self.lock:
            if self._setup_thread is not None:
                raise RuntimeError("Follower đang về tư thế đã lưu.")
            if self.calib_session and self.calib_session["role"] == role:
                raise RuntimeError("Tay này đang hiệu chuẩn. Hãy lưu hoặc hủy hiệu chuẩn trước khi kết nối.")
            if self.backend == "observe":
                self._observe_scan_at = 0.0
                return self.get_status()
            if self.backend == "mock":
                self.connected[role] = True
                self.log(f"[MOCK] Connected {role.upper()}.")
                return self.get_status()
            info = self.cfg["pair"][role]
            port = info["port"]
            held_raw, held_lr = self.raw_buses.get(role), self.lerobot_devs.get(role)
            if held_raw is not None or held_lr is not None:
                held_port = held_raw.port if held_raw is not None else held_lr.config.port
                if self.connected[role] and held_port.upper() == port.upper():
                    # Already open: probing our own port fails and would pick another arm
                    try:
                        status = self.get_status()
                        if self.connected[role]:
                            return status
                    except Exception:
                        pass  # Dead handle (USB replugged): reopen below
                self.stop_teleop("đổi cổng kết nối")
                self._stop_ramp()
                self.raw_buses.pop(role, None)
                self.lerobot_devs.pop(role, None)
                self.connected[role] = False
                try:
                    (held_raw or held_lr).disconnect()
                except Exception as exc:
                    self.log(f"Warn disconnect {role}: {exc}", "warn")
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
                self._release_sse_port(port)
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
                try:
                    dev.connect(calibrate=False)
                    calibrated = dev.is_calibrated
                    self._check_epoch(epoch)  # connect() turns Follower torque on
                except Exception:
                    if dev.bus.is_connected:
                        dev.disconnect()
                    raise
                if not calibrated:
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
                if role == "follower":
                    self._left_follower_port = None
                self.log(f"[LeRobot] Connected {role.upper()} ({port}, id={info['id']}).")
            elif self.backend == "feetech_raw":
                sse_entry = self.sse_buses.pop(port.upper(), None)
                if sse_entry:
                    bus = sse_entry["bus"]
                else:
                    bus = FeetechRawBus(port)
                    bus.connect()
                if role == "leader":
                    try:
                        bus.disable_all_torque()
                    except Exception:
                        bus.disconnect()
                        raise
                if self._estop_waiting:
                    bus.disconnect()
                    self._yield_to_estop()
                # Reconcile persistent 12-bit magnet invariant (`magnet_zero`) across power cycles & offset edits!
                prof = self.get_sp041_profile(role, port)
                if prof is not None:
                    try:
                        if sync_profile_with_magnet_invariant(bus, prof, auto_recenter_follower=(role == "follower")):
                            save_config(self.cfg)
                    except Exception as exc:
                        # Unverified zero ticks would send absolute angles to the wrong place
                        bus.disconnect()
                        raise RuntimeError(
                            f"Chưa đối chiếu được mốc từ tính của {role.upper()} ({port}), hãy kết nối lại: {exc}"
                        ) from exc
                self.raw_buses[role] = bus
                self.connected[role] = True
                if role == "follower":
                    self._left_follower_port = None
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
        sn = None
        if port:
            sn = self._port_serial(port)
            if sn and profile_valid(profiles.get(f"sn:{sn}")):
                return profiles[f"sn:{sn}"]
            by_port = profiles.get(f"port:{port.upper()}")
            if profile_valid(by_port) and not self._other_arm(by_port, sn):
                return by_port
        if profile_valid(profiles.get(role)) and not self._other_arm(profiles[role], sn):
            return profiles[role]
        return None

    @staticmethod
    def _other_arm(record: dict[str, Any], sn: str | None) -> bool:
        """True when a record belongs to a different USB serial (e.g. Leader COM11 vs spare COM12)."""
        owner = record.get("usb_serial_number")
        return bool(sn and owner and owner != sn)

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
            self._stop_ramp()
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
                            self._release_sse_port(port)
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
                    # Check every arm first: a failure on arm 2 must not leave arm 1 re-centered but unsaved
                    cals: dict[str, dict[str, Any]] = {}
                    for r in norm_sides:
                        first = self.sp041_pending.get(r)
                        if not first:
                            raise RuntimeError(f"{r.upper()}: Hãy thực hiện '1. Sync mốc' ở cuối hành trình trước khi Nhận chiều.")
                        try:
                            cals[r] = detect_directions(histories[r], now_ms, first)
                        except Exception as exc:
                            raise RuntimeError(f"{r.upper()} ({buses[r].port}): {exc}") from exc

                    for r in norm_sides:
                        cal = cals[r]
                        adjusted_ids: list[int] = []
                        try:
                            if r == "follower":
                                adjusted_ids = recenter_follower_single_turn(buses[r], cal)
                            offsets = read_homing_offsets_6(buses[r])
                        except Exception as exc:
                            # Homing_Offset may already have changed, so the ticks captured in step 1 are void
                            self.sp041_pending.pop(r, None)
                            raise RuntimeError(f"{r.upper()} ({buses[r].port}): {exc} Hãy làm lại từ '1. Sync mốc'.") from exc

                        sn = self._port_serial(buses[r].port)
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
                        save_config(self.cfg)
                        adj_note = f" (đã căn giữa chống nhảy vòng 0/4095 cho ID {adjusted_ids})" if adjusted_ids else ""
                        self.log(
                            f"Bước 2 Nhận chiều SP041 hoàn tất cho {r.upper()} ({buses[r].port}): "
                            f"chiều ID 1–6 = {cal['sign']}{adj_note}!"
                        )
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

    def _lerobot_inverted(self, dev: Any, role: str, joint: str) -> bool:
        """LeRobot already flips a 0..100 gripper whose calibration has drive_mode=1: do not flip it twice."""
        inv = self.is_joint_inverted(role, joint)
        cal = (getattr(dev, "calibration", None) or {}).get(joint) if joint == "gripper" else None
        return inv != bool(cal is not None and cal.drive_mode)

    def set_joint_invert(self, side: str, joint: str | None = None, inverted: bool | None = None, reset_all: bool = False) -> dict[str, Any]:
        role = self._norm_role(side)
        with self.lock:
            if self.teleop_active:
                self.stop_teleop("đổi chiều ID khớp — hãy bật lại Teleop để bám mượt an toàn")
            self._stop_ramp()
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
        epoch = self._stop_epoch
        limits = self.cfg["joint_limits_deg"]
        clamped: dict[str, float] = {}
        for j, v in targets.items():
            if j not in JOINT_NAMES:
                raise ValueError(f"Khớp không hợp lệ: {j}")
            lo, hi = limits[j]
            if from_teleop and self.backend == "lerobot" and j == "gripper":
                lo, hi = 0.0, 100.0
            clamped[j] = round(max(lo, min(hi, _finite(v, j))), 2)

        with self.lock:
            self._check_epoch(epoch)
            if self.backend != "mock" and not from_teleop and self._estop_latched:
                # A script still streaming /api/move must not re-energise the arm after E-STOP
                raise MotionCancelled(
                    "Đang khóa sau E-STOP. Kiểm tra an toàn rồi bấm Kết nối Follower, bật Teleop hoặc nút 1 chạm để mở khóa."
                )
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
                    j: (self._invert_value(j, v, lerobot_norm=True) if self._lerobot_inverted(arm, "follower", j) else v)
                    for j, v in clamped.items()
                }
                if from_teleop:
                    arm.bus.sync_write("Goal_Position", hw_cmd)
                else:
                    self._require_healthy_lerobot(arm)
                    present = arm.bus.sync_read("Present_Position", num_retry=1)
                    direct: dict[str, float] = {}
                    for j, goal in hw_cmd.items():
                        if j in self._ramp:
                            self._ramp[j]["goal"] = goal
                        elif abs(goal - float(present[j])) <= RAMP_DIRECT_DEG:
                            direct[j] = goal
                        else:
                            self._ramp[j] = {"cur": float(present[j]), "goal": goal, "v": 0.0}
                    if direct:
                        arm.bus.sync_write("Goal_Position", direct)
                    self._start_ramp(None, epoch)
            elif self.backend == "feetech_raw":
                bus = self.raw_buses.get("follower")
                if not bus:
                    raise RuntimeError("Follower chua ket noi (Raw Serial)")
                bus = self._motion_bus(bus, epoch)
                prof = self.get_sp041_profile("follower", bus.port)
                # Read and check every joint before the first write: a refused command must not move half the arm
                goals: dict[str, tuple[int, int]] = {}
                for j, val in clamped.items():
                    idx = JOINT_NAMES.index(j)
                    servo_id = idx + 1
                    cur_st = bus.read_servo_state(servo_id)
                    if cur_st is None:
                        raise RuntimeError(f"Không đọc được vị trí servo ID {servo_id} — không gửi lệnh quay.")
                    cur_raw = int(cur_st["pos_ticks"])
                    if not 0 <= cur_raw <= 4095:
                        raise RuntimeError(f"Servo ID {servo_id} báo vị trí ngoài 1 vòng ({cur_raw}) — tắt/bật lại nguồn servo.")
                    self._require_healthy(j, cur_st["voltage_v"], cur_st["temperature_c"])
                    if prof is not None:
                        # Reflect within working limits [lo, hi] when ID is inverted (so Open <-> Close swaps cleanly without going past the hard stop!)
                        q_hw = self._invert_value(j, val, mock_range=True) if self.is_joint_inverted("follower", j) else val
                        goal_tick = angle_to_raw_tick(
                            q_hw,
                            int(prof["zero"][idx]),
                            int(prof["sign"][idx]),
                            float(prof["reference"][idx]),
                            current_raw=cur_raw,
                            joint_index=idx,
                        )
                    else:
                        hw_val = self._invert_value(j, val) if self.is_joint_inverted("follower", j) else val
                        goal_tick = max(0, min(4095, int(round(2048 + hw_val * (4096.0 / 360.0)))))
                    goals[j] = (cur_raw, goal_tick)
                for j, (cur_raw, goal_tick) in goals.items():
                    servo_id = JOINT_NAMES.index(j) + 1
                    if j in self._ramp:
                        self._ramp[j]["goal"] = float(goal_tick)
                    elif abs(goal_tick - cur_raw) <= RAMP_DIRECT_DEG * 4096.0 / 360.0:
                        bus.write_goal_position_ticks(servo_id, goal_tick)
                    else:
                        start = self._ramp_start_tick(bus, servo_id, cur_raw)
                        bus.write_goal_position_ticks(servo_id, start)
                        self._ramp[j] = {"cur": float(start), "goal": float(goal_tick), "v": 0.0}
                self._start_ramp(bus, epoch)
            return self.get_status()

    @staticmethod
    def _require_healthy(joint: str, volts: float, temp_c: float) -> None:
        lo, hi = FOLLOWER_VOLTS_OK
        if not lo <= float(volts) <= hi:
            raise RuntimeError(f"Điện áp {joint} = {volts}V ngoài khoảng {lo:.0f}–{hi:.0f}V của Follower 12V — không cho chạy. Kiểm tra nguồn.")
        if float(temp_c) >= FOLLOWER_MAX_TEMP_C:
            raise RuntimeError(f"Servo {joint} đang {temp_c}°C (ngưỡng {FOLLOWER_MAX_TEMP_C}°C) — không cho chạy. Hãy để nguội.")

    def _require_healthy_raw(self, bus: FeetechRawBus) -> None:
        for sid, joint in enumerate(JOINT_NAMES, start=1):
            if self._estop_pending:
                time.sleep(0.01)
            st = bus.read_servo_state(sid)
            if st:
                self._require_healthy(joint, st["voltage_v"], st["temperature_c"])

    def _require_healthy_lerobot(self, arm: Any) -> None:
        now = time.monotonic()
        if now < self._lerobot_health_at:  # Two extra bus reads: at most every 2 s, not per slider event
            return
        volts = arm.bus.sync_read("Present_Voltage", normalize=False, num_retry=1)
        temps = arm.bus.sync_read("Present_Temperature", normalize=False, num_retry=1)
        for j in volts:
            self._require_healthy(j, float(volts[j]) / 10.0, float(temps[j]))
        self._lerobot_health_at = now + 2.0

    @staticmethod
    def _ramp_start_tick(bus: FeetechRawBus, servo_id: int, cur_raw: int) -> int:
        """Start from the goal a servo is already holding, so gravity sag does not make the arm dip first."""
        d = bus._transact(servo_id, INST_READ, bytes([ADDR_TORQUE_ENABLE, 4]), expect_len=4)
        if d and d[0]:
            held = struct.unpack_from("<H", d, ADDR_GOAL_POSITION - ADDR_TORQUE_ENABLE)[0]
            if abs(held - cur_raw) <= RAMP_DIRECT_DEG * 4096.0 / 360.0:
                return held
        return cur_raw

    def _start_ramp(self, bus: FeetechRawBus | None, epoch: int) -> None:
        if self._ramp and self._ramp_thread is None:
            self._ramp_thread = threading.Thread(target=self._ramp_worker, args=(bus, epoch), daemon=True)
            self._ramp_thread.start()

    def _ramp_worker(self, bus: FeetechRawBus | None, epoch: int) -> None:
        """Moves each joint in `_ramp` to its goal at a bounded speed. bus=None means the LeRobot Follower."""
        worker = threading.current_thread()
        unit = 4096.0 / 360.0 if bus is not None else 1.0
        v_max, accel = RAMP_SPEED_DPS * unit, RAMP_ACCEL_DPS2 * unit
        last = time.perf_counter()
        try:
            while True:
                t0 = time.perf_counter()
                with self.lock:
                    if self._ramp_thread is not worker:
                        return
                    self._check_epoch(epoch)
                    if not self._ramp:
                        self._ramp_thread = None
                        return
                    dt, last = min(0.05, t0 - last), t0
                    cmd: dict[str, float] = {}
                    for j, r in self._ramp.items():
                        left = r["goal"] - r["cur"]
                        r["v"] = min(v_max, r["v"] + accel * dt, math.sqrt(2.0 * accel * abs(left)))
                        step = min(abs(left), max(r["v"] * dt, 0.1 * unit))
                        r["cur"] += step if left > 0 else -step
                        cmd[j] = r["cur"]
                    done = [j for j, r in self._ramp.items() if r["cur"] == r["goal"]]
                    if bus is None:
                        self.lerobot_devs["follower"].bus.sync_write("Goal_Position", cmd)
                    else:
                        for j, tick in cmd.items():
                            sid, t = JOINT_NAMES.index(j) + 1, int(round(tick))
                            if j in done:
                                bus.write_goal_position_ticks(sid, t)
                            else:
                                bus._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", t))
                    for j in done:
                        self._ramp.pop(j)
                rem = 0.02 - (time.perf_counter() - t0)
                if rem > 0:
                    time.sleep(rem)
        except Exception as exc:
            with self.lock:
                if self._ramp_thread is worker:
                    self._stop_ramp()
                    self.log(f"Dừng di chuyển: {exc}", "error")

    def set_teleop(
        self,
        enabled: bool,
        *,
        expected_backend: str | None = None,
        sync_mode: str | None = None,
        epoch: int | None = None,
        off_count: int | None = None,
    ) -> dict[str, Any]:
        epoch = self._stop_epoch if epoch is None else epoch
        if not enabled:
            self._teleop_off_count += 1  # Trước khi chờ khóa, để lệnh bật đang xếp hàng cũng bị bỏ
        off_count = self._teleop_off_count if off_count is None else off_count
        with self.lock:
            status = self.get_status if expected_backend is None else self.teleop_status
            if expected_backend is not None and self.backend != expected_backend:
                raise RuntimeError(f"Teleop requires Studio backend '{expected_backend}' (current: '{self.backend}').")
            if not enabled:
                self.stop_teleop("nguoi dung tat")
                return status()
            self._check_epoch(epoch)
            if off_count != self._teleop_off_count:
                raise MotionCancelled("Không bật Teleop vì vừa có yêu cầu tắt.")
            if self.backend == "observe":
                raise RuntimeError("Theo dõi tay thật không bật Teleop.")
            if expected_backend == "lerobot" and self._estop_latched:
                raise RuntimeError("E-STOP is latched: the operator must re-enable the arm in Studio first.")
            if self._setup_thread is not None:
                raise RuntimeError("Follower đang di chuyển về vị trí gốc.")
            if not (self.connected["follower"] and self.connected["leader"]):
                raise RuntimeError("Cần kết nối cả Follower (12V) và Leader (5V) trước khi bật Teleop!")
            if self.teleop_active:
                if sync_mode == "clutch":
                    self.teleop_sync_mode = "clutch"
                    self._reclutch_requested = True
                return status()
            if sync_mode in ("auto_1to1", "clutch"):
                self.teleop_sync_mode = sync_mode

            self._yield_to_estop()
            self._stop_ramp()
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
                if self.backend == "lerobot":
                    self._require_healthy_lerobot(self.lerobot_devs["follower"])
                else:
                    self._require_healthy_raw(self.raw_buses["follower"])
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
            self._reclutch_requested = False
            self._check_epoch(epoch)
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
                    target=self._teleop_worker, args=(start_pose, effective_mode, epoch), daemon=True
                )
                self._teleop_thread.start()
                mode_vi = "Tương đối Clutch (tâm tay cầm hiện tại)" if effective_mode == "clutch" else "Tuyệt đối 1:1 Tự Hòa Nhập"
                self.log(f"Đã bật Teleop 60 Hz [{mode_vi}] + Khuếch đại kín ngàm kẹp!")
            return status()

    def get_gripper_bounds_deg(self, role: str, port: str | None = None) -> tuple[float, float]:
        gb = self.cfg.get("gripper_bounds") or {}
        entry = None
        sn = None
        if port:
            sn = self._port_serial(port)
            if sn and isinstance(gb.get(f"sn:{sn}"), dict):
                entry = gb[f"sn:{sn}"]
        if entry is None and isinstance(gb.get(role), dict) and not self._other_arm(gb[role], sn):
            entry = gb[role]
        if entry and "closed_deg" in entry and "open_deg" in entry:
            return (float(entry["closed_deg"]), float(entry["open_deg"]))
        # Empirically verified physical defaults on SO-ARM101 Pro:
        # Leader trigger spans ~[-4.2 .. +99.5 deg], Follower jaw spans ~[-30.0 .. +99.5 deg]
        return (-4.2, 99.5) if role == "leader" else (-30.0, 99.5)

    def calibrate_gripper_bounds(self) -> dict[str, Any]:
        """Automatically feels Follower ID 6 mechanical Closed & Open stops (21% soft torque) and syncs with Leader!"""
        epoch = self._stop_epoch
        with self.lock:
            self._check_epoch(epoch)
            if self.backend == "mock":
                raise RuntimeError("Chỉ dò biên ngàm kẹp ở môi trường Thực tế!")
            if self._setup_thread is not None:
                raise RuntimeError("Hãy chờ cánh tay dừng chuyển động trước khi dò biên ngàm kẹp.")
            self._stop_ramp()
            was_teleop = self.teleop_active
            was_mode = self.teleop_sync_mode
            if was_teleop:
                self.stop_teleop("dò biên ngàm kẹp 2 giây")
            if self.backend != "feetech_raw" or not self.connected.get("follower"):
                self.auto_connect(target_backend="feetech_raw")
            fb = self.raw_buses.get("follower")
            if fb is None:
                raise RuntimeError("Chưa kết nối được tay Follower 12V để dò biên ngàm kẹp.")
            self._require_healthy_raw(fb)
            fp = self.get_sp041_profile("follower", fb.port)
            res = auto_calibrate_follower_gripper_bounds(self._motion_bus(fb, epoch), fp, lock=self.lock)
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
                self.set_teleop(True, sync_mode=was_mode, epoch=epoch)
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

    @staticmethod
    def _read_frame(bus: FeetechRawBus) -> list[int]:
        for _ in range(TELEOP_MAX_MISSES):
            try:
                return read_raw_positions_6(bus)
            except MotionCancelled:
                raise
            except RuntimeError:
                continue
        return read_raw_positions_6(bus)

    def _teleop_worker_raw(self, start_pose: dict[str, float], sync_mode: str, epoch: int) -> None:
        """60 Hz low-latency Teleop supporting both Auto-Blend 1:1 and Da Vinci Clutch modes + Full-Pinch Gripper."""
        alpha, max_step_deg, period = 0.72, 3.8, 1.0 / 60.0
        worker = threading.current_thread()
        with self.lock:
            if not self.teleop_active or self._teleop_thread is not worker:
                return
            lb, fb = self.raw_buses["leader"], self._motion_bus(self.raw_buses["follower"], epoch)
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
                if not self.teleop_active or self._teleop_thread is not worker:
                    return
                l_origin_raw = self._read_frame(lb)
                fraw = self._read_frame(fb)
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
            misses = 0

            while self.teleop_active:
                t0 = time.perf_counter()
                with self.lock:
                    if not self.teleop_active or self._teleop_thread is not worker:
                        break
                    try:
                        lraw = read_raw_positions_6(lb)
                        fraw = read_raw_positions_6(fb)
                        misses = 0
                    except MotionCancelled:
                        raise
                    except RuntimeError:
                        misses += 1
                        if misses > TELEOP_MAX_MISSES:
                            raise
                        continue  # The Follower keeps holding its last goal

                    if self._reclutch_requested:
                        sync_mode = "clutch"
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

    def _teleop_worker(self, start_pose: dict[str, float], sync_mode: str, epoch: int) -> None:
        if self.backend == "feetech_raw":
            return self._teleop_worker_raw(start_pose, sync_mode, epoch)
        alpha = 0.72
        max_step_deg = 3.5
        soft_start_s = 1.8
        period = 1.0 / 60.0

        filtered = dict(start_pose)
        t_boot = time.perf_counter()
        worker = threading.current_thread()
        misses = 0

        while self.teleop_active:
            t0 = time.perf_counter()
            try:
                with self.lock:
                    if not self.teleop_active or self._teleop_thread is not worker:
                        break
                    try:
                        leader_pose = self._teleop_positions("leader")
                        misses = 0
                    except (ConnectionError, RuntimeError):
                        misses += 1
                        if misses > TELEOP_MAX_MISSES:
                            raise
                        continue  # The Follower keeps holding its last goal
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
        epoch = self._stop_epoch
        with self.lock:
            self._check_epoch(epoch)
            if action not in ("save", "return"):
                raise ValueError("Thao tác tư thế không hợp lệ.")
            if self.teleop_active or self._setup_thread is not None:
                raise RuntimeError("Tắt Teleop và chờ Follower dừng trước khi dùng tư thế đã lưu.")
            self._stop_ramp()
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
                if action == "return":
                    for j, st in states.items():
                        self._require_healthy(j, st["voltage_v"], st["temperature_c"])
                current = {j: int(states[j]["pos_ticks"]) for j in JOINT_NAMES}
                telemetry = self.read_arm_telemetry("follower")
                offsets = read_homing_offsets_6(bus)
                if action == "save":
                    hold_bus = self._motion_bus(bus, epoch)
                    for idx, j in enumerate(JOINT_NAMES, start=1):
                        hold_bus.write_goal_position_ticks(idx, current[j])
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
                        args=(bus, prof, target_deg, f_inv, epoch),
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
        epoch: int,
    ) -> None:
        worker = threading.current_thread()
        raw_bus, bus = bus, self._motion_bus(bus, epoch, worker)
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
            if res.get("aborted"):
                self._restore_torque_limits(raw_bus)
            else:
                ronin_autotune_stiffness(bus, lock=self.lock)
                with self.lock:
                    self.log("Đã đưa Follower 12V về Điểm Start / Gốc êm và khóa lực cân bằng!")
        except Exception as exc:
            if isinstance(exc, MotionCancelled):
                self._restore_torque_limits(raw_bus)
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
        epoch = self._stop_epoch
        off_count = self._teleop_off_count
        with self.lock:
            self._check_epoch(epoch)
            self.stop_teleop("bắt đầu Auto-Reset & Đồng bộ 1 chạm")
            if self._setup_thread is not None:
                raise RuntimeError("Cánh tay đang thực hiện quy trình chuyển động khác. Nhấn Esc nếu cần dừng.")
            self._stop_ramp()

            if self.backend == "mock":
                self.mock_pos["follower"] = dict(CANONICAL_ORIGIN_DEG)
                self.mock_pos["leader"] = dict(CANONICAL_ORIGIN_DEG)
                if enable_teleop and off_count == self._teleop_off_count:
                    self.teleop_active = True
                self.log("[Mô phỏng] Đã Reset Gốc & bật Đồng bộ 1 chạm.")
                return self.get_status()

            self.one_click_progress = "Pha 1/4: Đang quét USB, kiểm tra điện áp 12V/5V & khôi phục mốc từ tính…"
            try:
                hw = self.discover_hardware()
                if not hw["followers"]:
                    leaders_found = ", ".join(f"{x['device']} ({x['voltage_v']}V)" for x in hw["leaders"]) or "không có"
                    raise RuntimeError(
                        f"Chưa thấy tay Follower nguồn 12V trên cổng USB (hiện thấy tay 5V: {leaders_found}). "
                        "Hãy cắm cáp USB & bật nguồn 12V cho tay Follower rồi bấm lại nút này!"
                    )
                if enable_teleop and not hw["leaders"]:
                    raise RuntimeError(
                        "Đã thấy Follower 12V nhưng chưa thấy tay cầm Leader 5V. Hãy cắm cáp USB & nguồn 5V cho tay Leader!"
                    )

                self.auto_connect(target_backend="feetech_raw", leader_port=leader_port)
                fb = self.raw_buses.get("follower")
                if fb is None or not self.connected["follower"]:
                    raise RuntimeError("Không mở được kết nối Serial tới tay Follower 12V.")
                self._require_healthy_raw(fb)
                self._yield_to_estop()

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
                    args=(fb, fp, origin_deg, f_inv, sync_mode, enable_teleop and lb is not None, epoch, off_count),
                    daemon=True,
                )
                self._check_epoch(epoch)
                self._setup_thread = worker
                worker.start()
                return self.get_status()
            except Exception:
                self.one_click_progress = ""
                raise

    def _one_click_worker(
        self,
        fb: FeetechRawBus,
        fp: dict[str, Any] | None,
        origin_deg: dict[str, float],
        f_inv: dict[str, bool],
        sync_mode: str,
        start_teleop_after: bool,
        epoch: int,
        off_count: int,
    ) -> None:
        worker = threading.current_thread()
        raw_bus, fb = fb, self._motion_bus(fb, epoch, worker)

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
                raise MotionCancelled("Đã hủy Auto-Reset.")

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
                if start_teleop_after and off_count != self._teleop_off_count:
                    self.log("Đã về Vị trí Gốc và giữ cứng. Không bật Teleop vì vừa có yêu cầu tắt.", "warn")
                elif start_teleop_after and self.connected.get("leader"):
                    set_prog("Pha 4/4: Đang khóa đồng bộ mượt với tay Leader 5V…")
                    self.set_teleop(True, sync_mode=sync_mode, epoch=epoch, off_count=off_count)
                    self.log(
                        f"⚡ Auto-Reset & Ronin Auto-Tune hoàn tất ({res['duration_s']}s) — Đã đồng bộ sẵn sàng điều khiển!"
                    )
                else:
                    self.log(f"⚡ Auto-Reset & Ronin Auto-Tune hoàn tất ({res['duration_s']}s) — Đã giữ cứng tại Vị trí Gốc.")
        except MotionCancelled:
            self._restore_torque_limits(raw_bus)
            with self.lock:
                self.log("Đã hủy Auto-Reset theo lệnh Dừng khẩn cấp (E-STOP).", "warn")
        except Exception as exc:
            with self.lock:
                self.log(f"Auto-Reset dừng an toàn: {exc}", "error")
        finally:
            with self.lock:
                self.one_click_progress = ""
                if self._setup_thread is worker:
                    self._setup_thread = None

    def boundary_sync(self, action: str, rebase: bool = False) -> dict[str, Any]:
        epoch = self._stop_epoch
        with self.lock:
            self._check_epoch(epoch)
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
            self._require_healthy_raw(bus)
            self._stop_ramp()
            serial_number = next(
                (p.serial_number for p in serial.tools.list_ports.comports() if p.device == bus.port), None
            )
            self.boundary_last = None
            self.boundary_progress = "Đang chuẩn bị tìm biên…"
            worker = threading.Thread(
                target=self._boundary_worker, args=(bus, directions, previous, serial_number, rebase, epoch), daemon=True
            )
            self._setup_thread = worker
            worker.start()
            self.log("Bắt đầu đồng bộ về biên: từng khớp chạm cữ chặn với lực mềm. E-STOP dừng ngay.")
            return self.get_status()

    def _boundary_worker(
        self, bus: FeetechRawBus, directions: dict[str, int] | None, previous: dict[str, Any] | None,
        serial_number: str | None, rebase: bool, epoch: int,
    ) -> None:
        worker = threading.current_thread()
        raw_bus, bus = bus, self._motion_bus(bus, epoch, worker)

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
            if isinstance(exc, MotionCancelled):
                self._restore_torque_limits(raw_bus)
            with self.lock:
                self.log(f"Đồng bộ về biên dừng: {exc}", "error")
        finally:
            with self.lock:
                self.boundary_progress = ""
                if self._setup_thread is worker:
                    self._setup_thread = None

    @staticmethod
    def _raw_torque_off(bus: FeetechRawBus) -> bool:
        """The broadcast has no reply, so read torque back and retry per servo. True = all 6 confirmed off."""
        for _ in range(3):
            try:
                bus.disable_all_torque()
                pending = [sid for sid in range(1, 7) if bus.read_torque_enabled(sid) is not False]
                for sid in pending:
                    bus.set_torque(sid, False)
                if not pending:
                    return True
            except Exception:
                continue
        return False

    def emergency_stop(self) -> dict[str, Any]:
        # Phase 1, WITHOUT self.lock: autotest / gripper probing hold that lock for many seconds
        self._estop_pending = self._estop_waiting = True
        self._stop_epoch += 1  # Before taking the gate, so a busy worker cannot keep re-taking it
        self._estop_latched = True
        self._ramp_thread = None
        with self._motion_gate:
            pass  # Wait out the one packet that may be in flight
        was_teleop = self.teleop_active
        self.teleop_active = False
        self._setup_thread = None
        buses = [*list(self.raw_buses.values()), *(e["bus"] for e in list(self.sse_buses.values())), self._temp_bus]
        for bus in buses:
            if bus is None:
                continue
            try:
                bus.disable_all_torque()
            except Exception:
                pass
        self._estop_pending = False

        # Phase 2: running motions now abort at their next packet and give the lock back
        with self.lock:
            self._estop_waiting = False
            if was_teleop:
                self.log("Da tat Teleop (E-STOP).")
            self.stop_teleop("E-STOP")
            self._setup_thread = None
            self._stop_ramp()
            self._close_calib_session()
            failed: list[str] = []
            for role, dev in self.lerobot_devs.items():
                try:
                    dev.bus.disable_torque(num_retry=3)
                except Exception:
                    failed.append(role.upper())
            for role, bus in self.raw_buses.items():
                if not self._raw_torque_off(bus):
                    failed.append(f"{role.upper()} ({bus.port})")
            for entry in self.sse_buses.values():
                self._raw_torque_off(entry["bus"])
            left_port, self._left_follower_port = self._left_follower_port, None
            if left_port and "follower" not in self.raw_buses and left_port.upper() not in self.sse_buses:
                left_bus = FeetechRawBus(left_port)
                try:
                    left_bus.connect()
                    released = self._raw_torque_off(left_bus)
                except OSError:
                    released = False
                finally:
                    left_bus.disconnect()
                if not released:
                    failed.append(f"FOLLOWER ({left_port}, đã ngắt kết nối trước đó)")
            if failed:
                raise RuntimeError(
                    f"E-STOP: CHƯA xác nhận được đã nhả lực {', '.join(failed)} — hãy NGẮT NGUỒN cánh tay ngay!"
                )
            self.log("EMERGENCY STOP: Da dung Teleop va nha torque tat ca dong co!", "error")
            return self.get_status()

    def _auto_find_hardware_port(self, role: str) -> str:
        """Finds the actual plugged-in USB COM port matching Follower (12V) or Leader (5V)."""
        if self.calib_session and self.calib_session["role"] == role:
            raise RuntimeError("Tay này đang hiệu chuẩn. Hãy lưu hoặc hủy hiệu chuẩn trước.")
        busy_ports = {b.port.upper() for b in self.raw_buses.values()}
        candidates = [p["device"] for p in scan_usb_ports()["usb_ports"] if p["device"].upper() not in busy_ports]
        # Prefer configured port first if present
        cfg_port = self.cfg["pair"][role]["port"]
        if cfg_port in candidates:
            candidates.remove(cfg_port)
            candidates.insert(0, cfg_port)

        for dev in candidates:
            if self._probe_role(dev) == role:
                return dev

        label = "Follower (nguồn 12V)" if role == "follower" else "Leader (nguồn 5V)"
        raise RuntimeError(f"Không tìm thấy cánh tay {label} nào đang cắm thực tế trên cổng USB!")

    def _run_gimbal_check(self, bus: FeetechRawBus, epoch: int, active: bool, unlock: bool) -> dict[str, Any]:
        if active:
            try:
                self._require_healthy_raw(bus)
            except RuntimeError as exc:
                self.log(f"Chỉ kiểm tra tĩnh, bỏ qua nhích khớp: {exc}", "warn")
                active = False
        try:
            return run_gimbal_check_on_bus(
                self._motion_bus(bus, epoch),
                active_sweep=active,
                unlock_clamped_eeprom=unlock,
            )
        except MotionCancelled:
            self._restore_torque_limits(bus)
            raise

    def run_autotest(self, side: str = "follower", active_sweep: bool = True, unlock_eeprom: bool = False) -> dict[str, Any]:
        role = self._norm_role(side)
        epoch = self._stop_epoch
        with self.lock:
            self._check_epoch(epoch)
            if self.backend == "mock":
                raise RuntimeError("Môi trường Mô phỏng không cần kiểm tra khớp. Chỉ kiểm tra khi ở chế độ Thực tế!")
            if self.teleop_active or self._setup_thread is not None:
                raise RuntimeError("Hãy tắt Teleop và chờ tay dừng hẳn trước khi chạy Tự kiểm tra 6 khớp.")
            if self.backend == "lerobot" and self.connected.get(role):
                raise RuntimeError("Đang giữ cổng bằng LeRobot SDK — hãy chuyển sang 'Serial trực tiếp' để kiểm tra thanh ghi 6 khớp.")

            self._stop_ramp()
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
                res = self._run_gimbal_check(bus, epoch, allow_active, allow_unlock)
            else:
                real_port = self._auto_find_hardware_port(role)
                self._release_sse_port(real_port)
                bus = FeetechRawBus(real_port)
                bus.connect()
                self._temp_bus = bus  # E-STOP must reach this port too
                try:
                    was_off = [sid for sid in range(1, 7) if bus.read_torque_enabled(sid) is False]
                    try:
                        res = self._run_gimbal_check(bus, epoch, allow_active, allow_unlock)
                    finally:
                        # The port closes now: do not leave servos energised that E-STOP can no longer reach
                        for sid in was_off if epoch == self._stop_epoch else range(1, 7):
                            bus.set_torque(sid, False)
                finally:
                    self._temp_bus = None
                    bus.disconnect()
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
                self._yield_to_estop()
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
                        st = self._read_j1(probe)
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
        follower_port, leader_port = _port_name(follower_port), _port_name(leader_port)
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
                except MotionCancelled:
                    raise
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
                self._stop_ramp()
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

                self._release_sse_port(target_port)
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
                try:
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
                except Exception:
                    # Otherwise the COM port stays locked until the server restarts
                    try:
                        bus.disconnect(disable_torque=True)
                    except Exception:
                        pass
                    raise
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
            # Old magnet marks would pull `zero` back to the previous Sync at the next connect
            record.pop("magnet_zero", None)
            record.pop("recorded_offsets", None)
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
        for name, value in (
            ("forward_m", forward_m), ("lateral_m", lateral_m), ("z_tip_m", z_tip_m),
            ("roll_deg", roll_deg), ("gripper_deg", gripper_deg),
        ):
            if value is not None or name in ("forward_m", "lateral_m", "roll_deg"):
                _finite(value if value is not None else math.nan, name)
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
                val_v = self._invert_value(j, raw_v, lerobot_norm=True) if self._lerobot_inverted(dev, role, j) else round(raw_v, 2)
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
                    if self._estop_pending:
                        time.sleep(0.01)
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
                "estop_latched": self._estop_latched and self.backend != "mock",
                "move_active": bool(self._ramp),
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


def _flag(body: dict[str, Any], key: str, default: bool) -> bool:
    """bool("false") is True: accept only real JSON booleans for switches that move the arm."""
    value = body.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ValueError(f"'{key}' phải là true hoặc false.")
    return value


def _static_file(root: Path, rel: str) -> Path | None:
    # A leading "/", a backslash or a drive would replace `root` (and "//host/share" would even open SMB)
    if rel.startswith("/") or "\\" in rel or ":" in rel or "\0" in rel:
        return None
    root = root.resolve()
    target = (root / rel).resolve()
    return target if root in target.parents and target.is_file() else None


class StudioServer(ThreadingHTTPServer):
    """On Windows SO_REUSEADDR lets two Studio servers share one port, so E-STOP could reach the wrong one."""

    allow_reuse_address = sys.platform != "win32"
    request_queue_size = 128  # The default 5 makes Windows refuse connections, E-STOP included, when the PC is busy


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # A client that never sends its body must not hold a thread forever

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _read_body(self) -> dict[str, Any]:
        ln = int(self.headers.get("Content-Length", "0"))
        if not 0 <= ln <= MAX_BODY_BYTES:
            raise ValueError("Content-Length không hợp lệ.")
        if ln == 0:
            return {}
        body = json.loads(self.rfile.read(ln).decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("Nội dung gửi lên phải là một đối tượng JSON.")
        return body

    def _is_foreign(self) -> bool:
        """Another web page (or a DNS-rebound host) must not be able to drive the arm through localhost."""
        host = self.headers.get("Host", "")
        if host and urlparse(f"//{host}").hostname not in ("127.0.0.1", "localhost", "::1"):
            return True
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            return True
        return self.headers.get("Sec-Fetch-Site") == "cross-site" and self.headers.get("Sec-Fetch-Mode") != "navigate"

    def do_GET(self) -> None:
        try:
            if self._is_foreign():
                self._send_json({"error": "Yêu cầu từ trang web khác bị từ chối."}, 403)
                return
            self._handle_get()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _handle_get(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in PAGES:
            self._send_file(UI_HTML_PATH.parent / PAGES[parsed.path], "text/html; charset=utf-8")
            return
        if parsed.path == "/index.html":
            self._redirect("/device")
            return
        for old, new in MOVED.items():  # Đường dẫn cũ: chuyển sang vị trí mới, giữ phần đuôi và query
            if parsed.path == old or parsed.path.startswith(old + "/"):
                rest = parsed.path[len(old) :] or "/"
                self._redirect(new + rest + (f"?{parsed.query}" if parsed.query else ""))
                return
        for prefix, folder in GAMES.items():
            if parsed.path == prefix:
                self._redirect(prefix + "/")  # Game dùng đường dẫn tương đối nên cần dấu / cuối
                return
            if parsed.path.startswith(prefix + "/"):
                target = _static_file(STATIC_DIR / folder, parsed.path[len(prefix) + 1 :] or "index.html")
                if target is None:
                    self._send_json({"error": "Not found"}, 404)
                    return
                self._send_file(target, CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))
                return
        if parsed.path == "/api/vla/config":
            self._send_json(vla_model.config())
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
            target = _static_file(STATIC_DIR, parsed.path[len("/static/") :])
            if target is None:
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
        epoch = STATE._stop_epoch
        try:
            if self._is_foreign():
                self._send_json({"error": "Yêu cầu từ trang web khác bị từ chối."}, 403)
                return
            if self.path == "/api/estop":  # Before the body is parsed: a bad body must not block E-STOP
                self._send_json(STATE.emergency_stop())
                return
            body = self._read_body()
            if self.path == "/api/vla/act":  # Chỉ hỏi model, không đụng tới STATE hay cổng COM
                try:
                    self._send_json(vla_model.act(body))
                except vla_model.VlaError as e:
                    self._send_json({"error": str(e)}, e.status)
                return
            if self.path == "/api/backend":
                self._send_json(STATE.set_backend(body.get("backend", "mock")))
            elif self.path == "/api/connect":
                res = STATE.connect_arm(body["side"])
                if STATE._norm_role(body["side"]) == "follower":
                    res = STATE.acknowledge_estop(epoch, res)
                self._send_json(res)
            elif self.path == "/api/estop_reset":
                self._send_json(STATE.acknowledge_estop(epoch))
            elif self.path == "/api/move":
                self._send_json(STATE.move_joints(body["side"], body["targets"]))
            elif self.path == "/api/pose":
                pose = STATE.cfg["safe_poses"][body["pose"]]
                self._send_json(STATE.move_joints(body.get("side", "follower"), pose))
            elif self.path == "/api/setup_pose":
                self._send_json(STATE.acknowledge_estop(epoch, STATE.setup_pose(body["action"])))
            elif self.path == "/api/teleop":
                enabled = _flag(body, "enabled", False)
                res = STATE.set_teleop(enabled, sync_mode=body.get("sync_mode"))
                self._send_json(STATE.acknowledge_estop(epoch, res) if enabled else res)
            elif self.path == "/api/one_click_ready":
                res = STATE.one_click_reset_and_sync(
                    leader_port=body.get("leader_port"),
                    sync_mode=body.get("sync_mode", "auto_1to1"),
                    enable_teleop=_flag(body, "enable_teleop", True),
                )
                self._send_json(STATE.acknowledge_estop(epoch, res))
            elif self.path == "/api/reclutch":
                self._send_json(STATE.reclutch_leader())
            elif self.path == "/api/calibrate_gripper":
                self._send_json(STATE.calibrate_gripper_bounds())
            elif self.path == "/api/mcp/teleop":
                enabled, hardware = body.get("enabled"), body.get("hardware")
                if not isinstance(enabled, bool) or not isinstance(hardware, bool):
                    raise ValueError("'enabled' and 'hardware' must be booleans.")
                self._send_json(STATE.set_teleop(enabled, expected_backend="lerobot" if hardware else "mock"))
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
                res = STATE.auto_connect(
                    target_backend=body.get("backend"),
                    follower_port=body.get("follower_port"),
                    leader_port=body.get("leader_port"),
                )
                self._send_json(STATE.acknowledge_estop(epoch, res) if res["connected"]["follower"] else res)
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
                self._send_json(STATE.boundary_sync(body.get("action", "plan"), _flag(body, "rebase", False)))
            elif self.path == "/api/autotest":
                self._send_json(
                    STATE.run_autotest(
                        side=body.get("side", "follower"),
                        active_sweep=_flag(body, "active_sweep", True),
                        unlock_eeprom=_flag(body, "unlock_eeprom", False),
                    )
                )
            elif self.path == "/api/config":
                f_port = _port_name(body.get("follower_port") or body.get("left_port"))
                l_port = _port_name(body.get("leader_port") or body.get("right_port"))
                if f_port and l_port and f_port.upper() == l_port.upper():
                    raise ValueError("Follower và Leader không thể dùng chung một cổng COM.")
                with STATE.lock:
                    pair = STATE.cfg["pair"]
                    # A field left out keeps the saved port
                    f_port, l_port = f_port or pair["follower"]["port"], l_port or pair["leader"]["port"]
                    pair["follower"]["port"] = f_port
                    pair["leader"]["port"] = l_port
                    STATE.cfg["arms"]["follower"]["port"] = f_port
                    save_config(STATE.cfg)
                STATE.log(f"Da luu cong COM: Follower(12V)={f_port}, Leader(5V)={l_port}.")
                self._send_json(STATE.get_status())
            else:
                self._send_json({"error": "Not found"}, 404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError) as e:
            STATE.log(f"Trình duyệt ngắt kết nối giữa chừng: {e}", "warn")
        except Exception as e:
            STATE.log(str(e), "error")
            self._send_json({"error": str(e)}, 400)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    try:
        server = StudioServer(("127.0.0.1", port), Handler)
    except OSError as e:
        sys.exit(f"[SO-ARM101 Pro UI] Cong {port} dang duoc mot server khac dung. Hay tat server cu truoc. ({e})")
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

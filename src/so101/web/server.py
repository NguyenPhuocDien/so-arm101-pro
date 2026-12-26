"""Web UI tại http://127.0.0.1:8787, chỉ dùng thư viện chuẩn của Python.

    python -m so101.web.server [cổng]
"""

from __future__ import annotations

import base64
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from so101.control.config import save_config
from so101.control.controller import ControllerState, parse_port_name
from so101.hardware.feetech import FeetechRawBus
from so101.hardware.ports import scan_usb_ports
from so101.motion.sp041_sync import (
    STS3215_MODEL_NUMBER,
    read_raw_positions_6,
    verify_sts3215_models,
)
from so101.web import vla_model

PAGES_DIR = Path(__file__).parent / "pages"
STATIC_DIR = (Path(__file__).parent / "static").resolve()
MAX_BODY_BYTES = 1_000_000

# Ba khu vực của Web UI, mỗi khu một trang riêng nên rời trang là dọn sạch vòng lặp và listener
PAGES = {
    "/": "home.html",
    "/device": "device.html", "/device/": "device.html",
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
            self._send_file(PAGES_DIR / PAGES[parsed.path], "text/html; charset=utf-8")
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
                res = STATE.set_teleop(
                    enabled, sync_mode=body.get("sync_mode"), simulation=body.get("simulation")
                )
                self._send_json(STATE.acknowledge_estop(epoch, res) if enabled else res)
            elif self.path == "/api/one_click_ready":
                res = STATE.one_click_reset_and_sync(
                    leader_port=body.get("leader_port"),
                    sync_mode=body.get("sync_mode", "auto_1to1"),
                    enable_teleop=_flag(body, "enable_teleop", True),
                    simulation=body.get("simulation"),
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
                f_port = parse_port_name(body.get("follower_port") or body.get("left_port"))
                l_port = parse_port_name(body.get("leader_port") or body.get("right_port"))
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

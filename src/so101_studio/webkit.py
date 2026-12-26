"""Lớp HTTP chung của các khu vực web SO-ARM101: server, chống trang lạ, file tĩnh, ghép khu vực.

File này giống hệt nhau trong mọi repo có web. Bản gốc do repo tích hợp so-arm101-pro quản lý:
sửa ở đó rồi chép sang, test của repo tích hợp sẽ báo nếu có bản nào lệch.

Một khu vực ("area", hợp đồng v1) là một module có:
    NAME: str                      tên trong /api/areas
    PAGE: str | None               trang chính của khu vực, None nếu không có trang
    get(h, url) -> bool            nhận yêu cầu GET; True nếu đã trả lời
    post(h, url) -> bool           như trên cho POST; tự gọi h.read_body()
`h` là Handler bên dưới, `url` là kết quả urlparse của đường dẫn.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import ParseResult, urlparse

MAX_BODY_BYTES = 1_000_000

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

MISSING_PAGE = """<!DOCTYPE html><html lang="vi"><meta charset="utf-8"><title>Không có trong bản này</title>
<body style="font:16px/1.6 'Segoe UI',sans-serif;max-width:40em;margin:10vh auto;padding:0 16px">
<h1>Phần này không có trong bản đang chạy</h1><p>Khu vực đang có: {links}</p></body></html>"""


def flag(body: dict[str, Any], key: str, default: bool) -> bool:
    """bool("false") là True: công tắc làm tay chuyển động chỉ nhận đúng kiểu boolean của JSON."""
    value = body.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ValueError(f"'{key}' phải là true hoặc false.")
    return value


def static_file(root: Path, rel: str) -> Path | None:
    # "/" ở đầu, dấu "\\" hoặc tên ổ đĩa sẽ thay thế `root` (và "//host/share" còn mở cả SMB)
    if rel.startswith("/") or "\\" in rel or ":" in rel or "\0" in rel:
        return None
    root = root.resolve()
    target = (root / rel).resolve()
    return target if root in target.parents and target.is_file() else None


class WebServer(ThreadingHTTPServer):
    """Trên Windows, SO_REUSEADDR cho hai server dùng chung một cổng, khi đó E-STOP có thể tới nhầm server."""

    allow_reuse_address = sys.platform != "win32"
    request_queue_size = 128  # Mặc định 5: máy bận thì Windows từ chối kết nối, kể cả E-STOP
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    areas: tuple[Any, ...] = ()
    timeout = 30  # Client không gửi hết body thì không được giữ luồng mãi

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, data: Any, status: int = 200) -> None:
        self.send_bytes(json.dumps(data).encode("utf-8"), "application/json; charset=utf-8", status)

    def send_bytes(self, data: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_static(self, root: Path, rel: str) -> None:
        target = static_file(root, rel)
        if target is None:
            self.send_json({"error": "Not found"}, 404)
        else:
            self.send_bytes(target.read_bytes(), CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))

    def redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def start_stream(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= MAX_BODY_BYTES:
            raise ValueError("Content-Length không hợp lệ.")
        if length == 0:
            return {}
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("Nội dung gửi lên phải là một đối tượng JSON.")
        return body

    def _is_foreign(self) -> bool:
        """Trang web khác (hoặc tên miền trỏ về localhost) không được điều khiển tay qua server này."""
        host = self.headers.get("Host", "")
        if host and urlparse(f"//{host}").hostname not in ("127.0.0.1", "localhost", "::1"):
            return True
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            return True
        return self.headers.get("Sec-Fetch-Site") == "cross-site" and self.headers.get("Sec-Fetch-Mode") != "navigate"

    def do_GET(self) -> None:
        self._dispatch("get", 500)

    def do_POST(self) -> None:
        self._dispatch("post", 400)

    def _dispatch(self, method: str, error_status: int) -> None:
        url = urlparse(self.path)
        try:
            if self._is_foreign():
                self.send_json({"error": "Yêu cầu từ trang web khác bị từ chối."}, 403)
            elif method == "get" and url.path == "/api/areas":
                self.send_json({"areas": [area.NAME for area in self.areas]})
            elif not any(getattr(area, method)(self, url) for area in self.areas):
                self._not_found(url)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as error:
            self.send_json({"error": str(error)}, error_status)

    def _not_found(self, url: ParseResult) -> None:
        if self.headers.get("Sec-Fetch-Mode") != "navigate":
            self.send_json({"error": "Not found"}, 404)
            return
        links = " · ".join(f'<a href="{area.PAGE}">{area.PAGE}</a>' for area in self.areas if area.PAGE)
        self.send_bytes(MISSING_PAGE.format(links=links).encode("utf-8"), CONTENT_TYPES[".html"], 404)


def make_server(port: int, *areas: Any) -> WebServer:
    return WebServer(("127.0.0.1", port), type("AreaHandler", (Handler,), {"areas": areas}))


def serve(name: str, port: int, *areas: Any) -> None:
    """Chạy tới khi Ctrl+C."""
    try:
        server = make_server(port, *areas)
    except OSError as error:
        sys.exit(f"[{name}] Cong {port} dang duoc mot server khac dung. Hay tat server cu truoc. ({error})")
    print(f"[{name}] Running at http://127.0.0.1:{port} (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

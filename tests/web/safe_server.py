"""Chạy Web UI đầy đủ để test: backend mô phỏng, cấu hình tạm, cổng COM giả.

    python tests/web/safe_server.py <cổng> <file ghi các lần mở COM> [--stream]

serial.Serial bị chặn nên không đụng được phần cứng; mỗi lần có code thử mở cổng thì ghi một dòng vào file.
COM11 / COM13 được liệt kê giả, nên một lần dò tự động cũng lộ ra trong file đó.
--stream: /COM<n> phát góc giả liên tục như khi tay thật đang được đọc.
"""

import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

port, attempts = int(sys.argv[1]), Path(sys.argv[2])
sys.dont_write_bytecode = True
attempts.write_text("", encoding="utf-8")

import serial  # noqa: E402
import serial.tools.list_ports  # noqa: E402


def blocked(*args, **kwargs):
    with attempts.open("a", encoding="utf-8") as log:
        log.write(f"{kwargs.get('port') or (args[0] if args else '?')}\n")
    raise serial.SerialException("Cổng COM bị chặn trong lúc test")


class FakePort:
    def __init__(self, device: str) -> None:
        self.device, self.description, self.hwid = device, "USB-Serial (test)", "USB VID:PID=1A86:55D3"
        self.vid, self.pid, self.serial_number, self.manufacturer = 0x1A86, 0x55D3, device, "test"
        self.product, self.interface, self.location, self.name = "test", None, None, device


serial.Serial = blocked
serial.tools.list_ports.comports = lambda *a, **k: [FakePort("COM11"), FakePort("COM13")]
cv2 = types.ModuleType("cv2")
cv2.VideoCapture = blocked
sys.modules["cv2"] = cv2

home = Path(tempfile.mkdtemp(prefix="so101_test_"))
shutil.copytree(Path(__file__).resolve().parents[2] / "config", home / "config")
os.environ["SO101_HOME"] = str(home)

from so101_studio.__main__ import AREAS, device  # noqa: E402
from so101_studio.webkit import make_server  # noqa: E402


def stream(h, url):
    if not url.path.startswith("/COM"):
        return False
    h.start_stream()
    while True:
        h.wfile.write(b"data: 2048,2048,2048,2048,2048,2048\n\n")
        h.wfile.flush()
        time.sleep(0.02)


areas = AREAS
if "--stream" in sys.argv:
    areas = (types.SimpleNamespace(NAME="stream", PAGE=None, get=stream, post=lambda h, url: False), *AREAS)
assert device.STATE.backend == "mock"
httpd = make_server(port, *areas)
print("ready", flush=True)
httpd.serve_forever()

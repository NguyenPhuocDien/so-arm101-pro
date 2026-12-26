"""Chạy ui/server.py thật để test: mock backend, config tạm, cổng COM giả.

    python tests_web/safe_server.py <cổng> <file ghi các lần mở COM>

serial.Serial bị chặn nên không đụng được phần cứng; mỗi lần có code thử mở cổng thì ghi một dòng vào file.
COM11 / COM13 được liệt kê giả, nên một lần dò tự động cũng lộ ra trong file đó.
"""

import runpy
import shutil
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
port, attempts = int(sys.argv[1]), Path(sys.argv[2])
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "ui")]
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

config = Path(tempfile.mkdtemp(prefix="so101_test_")) / "config.json"
shutil.copyfile(ROOT / "mcp_server" / "config.json", config)
server = runpy.run_path(str(ROOT / "ui" / "server.py"), run_name="ui_server_test")
server["load_config"].__globals__["CONFIG_PATH"] = config
assert server["STATE"].backend == "mock"
httpd = server["StudioServer"](("127.0.0.1", port), server["Handler"])
httpd.daemon_threads = True
print("ready", flush=True)
httpd.serve_forever()

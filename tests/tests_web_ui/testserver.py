"""Test server: ui/server.py on the mock backend, scratch config, serial + camera blocked."""
import sys, types, shutil
from pathlib import Path
A4 = Path(__file__).resolve().parent
PORT = int(sys.argv[1]); UI = Path(sys.argv[2]); SRC = Path("Q:/SO-ARM101_Pro/ui/server.py")
sys.dont_write_bytecode = True
sys.path.insert(0, "Q:/SO-ARM101_Pro/scripts")
import serial, serial.tools.list_ports as lp
def blocked(*a, **k): raise serial.SerialException("serial blocked in test")
serial.Serial = blocked
lp.comports = lambda *a, **k: []
cv2 = types.ModuleType("cv2"); cv2.VideoCapture = blocked; sys.modules["cv2"] = cv2
cfg = A4 / f"config_{PORT}.json"
shutil.copyfile("Q:/SO-ARM101_Pro/mcp_server/config.json", cfg)
src = SRC.read_text(encoding="utf-8"); line = 'CONFIG_PATH = ROOT / "mcp_server" / "config.json"'
assert src.count(line) == 1, "CONFIG_PATH line changed"
mod = types.ModuleType("ui_server_under_test"); mod.__file__ = str(SRC); sys.modules[mod.__name__] = mod
exec(compile(src.replace(line, f"CONFIG_PATH = Path({str(cfg)!r})"), str(SRC), "exec"), mod.__dict__)
assert mod.CONFIG_PATH == cfg
mod.UI_HTML_PATH = UI / "index.html"; mod.STATIC_DIR = (UI / "static").resolve()
assert mod.STATE.backend == "mock"
print("ready", PORT, flush=True)
s = getattr(mod, "StudioServer", mod.ThreadingHTTPServer)(("127.0.0.1", PORT), mod.Handler); s.daemon_threads = True; s.serve_forever()

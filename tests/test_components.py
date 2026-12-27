"""Các phần ghép với nhau đúng hợp đồng: file dùng chung giống nhau, đường dẫn cũ còn chạy, VLA tách khỏi tay thật."""

import ast
import json
import subprocess
import sys
import threading
import unittest
import urllib.request
from pathlib import Path

from so101_studio import __main__ as studio
from so101_studio.webkit import make_server

ROOT = Path(__file__).resolve().parents[1]
PARTS = ROOT / "components"
STUDIO = ROOT / "src" / "so101_studio"
WEB = {
    "device": PARTS / "device/src/so101_device/web",
    "games": PARTS / "games/src/so101_games",
    "vla": PARTS / "vla/src/so101_vla",
    "data": PARTS / "data/src/so101_data/web",
}


class SharedFiles(unittest.TestCase):
    def test_copies_match_the_originals_here(self):
        for name, folder in WEB.items():
            for shared in ("webkit.py", "static/nav.css"):
                self.assertEqual((folder / shared).read_bytes(), (STUDIO / shared).read_bytes(), f"{name}/{shared} lệch bản gốc")
        self.assertEqual((WEB["games"] / "static/estop.js").read_bytes(), (STUDIO / "static/estop.js").read_bytes())

    def test_games_and_device_agree_on_arm_input(self):
        device, games = (json.loads((PARTS / part / "docs/arm_input_samples.json").read_text("utf-8")) for part in ("device", "games"))
        self.assertEqual(device, games)


class Boundaries(unittest.TestCase):
    def test_components_do_not_import_each_other(self):
        packages = {"device": "so101_device", "games": "so101_games", "vla": "so101_vla", "data": "so101_data"}
        for part, own in packages.items():
            others = set(packages.values()) - {own} | {"so101_studio"}
            for file in (PARTS / part / "src").rglob("*.py"):
                for node in ast.walk(ast.parse(file.read_text("utf-8"))):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                    self.assertFalse({n.split(".")[0] for n in names} & others, f"{file} import {names}")

    def test_vla_games_and_data_never_load_serial(self):
        code = "import sys, so101_vla.area, so101_vla.claude, so101_vla.remote, so101_games.area, so101_data.web.area; print('serial' in sys.modules)"
        self.assertEqual(subprocess.check_output([sys.executable, "-c", code], text=True).strip(), "False")


class Site(unittest.TestCase):
    def test_every_area_is_mounted_and_serves_its_page(self):
        server = make_server(0, *studio.AREAS)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        with urllib.request.urlopen(base + "/api/areas") as reply:
            self.assertEqual(json.load(reply)["areas"], ["home", "games", "vla", "data", "device"])
        for path in ("/", "/device", "/data", "/vla", "/games", "/games/fishing/", "/games/sort-duo/", "/games/peg/", "/games/hockey/", "/games/kit/app.mjs", "/fishing", "/sort-duo", "/index.html", "/studio/static/nav.css"):
            with urllib.request.urlopen(base + path) as reply:
                self.assertEqual(reply.status, 200, path)


if __name__ == "__main__":
    unittest.main()

"""API Claude giả cho test: kiểm tra request và trả hành động theo từ khóa trong chỉ dẫn. Không gọi ra ngoài.

    python tests/web/fake_claude.py <cổng> <file ghi request>
"""

import hashlib
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

port, log_path = int(sys.argv[1]), Path(sys.argv[2])
log_path.write_text("", encoding="utf-8")
RED = (250, 90, 19)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        image, text = body["messages"][0]["content"]
        prompt = text["text"]
        with log_path.open("a", encoding="utf-8") as log:
            record = {
                "model": body["model"],
                "media_type": image["source"]["media_type"],
                "image": hashlib.sha256(image["source"]["data"].encode()).hexdigest(),
                "format": body["output_config"]["format"]["type"],
                "fallbacks": body.get("fallbacks"),
                "text": prompt,
            }
            log.write(json.dumps(record) + "\n")
        tcp = json.loads(re.search(r"mm: (\[[^\]]*\])", prompt).group(1))
        delta = [max(-25, min(25, goal - now)) for goal, now in zip(RED, tcp)]
        action = dict(zip(("dx_mm", "dy_mm", "dz_mm"), delta), type="move_tcp")
        if "SLOW" in prompt:
            time.sleep(2)
        if "BADRANGE" in prompt:
            action["dx_mm"] = 500
        if "BADTYPE" in prompt:
            action["type"] = "set_servo"
        if "SAYDONE" in prompt:
            action = {"type": "done", "dx_mm": 0, "dy_mm": 0, "dz_mm": 0}
        reply = {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [{"type": "text", "text": json.dumps(action)}],
            "stop_reason": "refusal" if "REFUSE" in prompt else "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        raw = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

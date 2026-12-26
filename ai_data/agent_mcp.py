"""MCP server để AI agent điều khiển tay và thu data QUA trạm thu (collector.py).

Agent không mở cổng COM. Mọi lệnh đi qua trạm, nên data của agent có cùng định dạng với data người làm mẫu.
Người vận hành vẫn mở buổi thu, chọn nguồn "Agent" trên trang trạm thu, và gắn nhãn cuối cùng.

Khai báo trong file cấu hình MCP:
    "so101_collector": {
      "command": "Q:\\\\SO-ARM101_Pro\\\\.venv\\\\Scripts\\\\python.exe",
      "args": ["Q:\\\\SO-ARM101_Pro\\\\ai_data\\\\agent_mcp.py"]
    }
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

URL = os.environ.get("SO101_COLLECTOR_URL", "http://127.0.0.1:8790")
mcp = MCPServer("so101_collector")


def request(path: str, data: dict[str, Any] | None = None) -> bytes:
    body = None if data is None else json.dumps(data).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + path, body), timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise ToolError(json.loads(error.read())["error"]) from error
    except OSError as error:
        raise ToolError(f"The collection station is not running at {URL}. Ask the user to open THU_DATA.bat.") from error


def status() -> dict[str, Any]:
    return json.loads(request("/api/status"))


@mcp.tool()
def get_station_status() -> dict[str, Any]:
    """Station state, current joints (degrees; gripper 0 = closed, 100 = open), joint limits, cameras and task."""
    return status()


@mcp.tool()
def look(camera: str = "front") -> Image:
    """Current image from a station camera ("front", "wrist", ...)."""
    return Image(data=request(f"/camera/{camera}"), format="jpeg")


@mcp.tool()
def move_joints(joints: dict[str, float]) -> dict[str, Any]:
    """Move the follower to joint targets and wait for it to arrive. Unlisted joints keep their target.

    Works only while the operator has selected "agent" as the control source. Speed is capped by the station.
    """
    plan = json.loads(request("/api/agent/move", {"joints": joints}))["result"]
    deadline = time.monotonic() + plan["seconds"] + 2.0
    while True:
        now = status()
        error = max(abs(now["joints"][joint] - target) for joint, target in plan["target"].items())
        if now["estopped"] or now["source"] != "agent":
            raise ToolError("Motion stopped: the operator pressed emergency stop or took control back.")
        # A gripper holding an object never reaches its target, so stop waiting at the deadline without failing.
        if error < 2.0 or time.monotonic() > deadline:
            return {"joints": now["joints"], "largest_error": round(error, 1), "arrived": error < 2.0}
        time.sleep(0.05)


@mcp.tool()
def start_episode(position: int) -> dict[str, Any]:
    """Start recording one attempt. `position` is the marked spot where the object is placed."""
    request("/api/episode/start", {"position": position})
    return status()


@mcp.tool()
def stop_episode() -> dict[str, Any]:
    """Stop recording. The operator then labels the attempt as success or failure on the station page."""
    request("/api/episode/stop", {})
    return status()


@mcp.tool()
def emergency_stop() -> str:
    """Cut follower torque immediately. The arm goes limp and may drop. Only the operator can re-enable it."""
    request("/api/estop", {})
    return "Torque is off."


if __name__ == "__main__":
    mcp.run()

"""Giữ đường dẫn cũ cho các cấu hình MCP đã khai báo. Code nằm ở src/so101/mcp_servers/arm.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from so101.mcp_servers.arm import main  # noqa: E402

main()

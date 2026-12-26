"""Giữ đường dẫn cũ cho các cấu hình MCP đã khai báo. Code nằm ở components/device/src/so101_device/mcp_arm.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "components" / "device" / "src"))

from so101_device.mcp_arm import main  # noqa: E402

main()

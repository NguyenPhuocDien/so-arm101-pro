"""Trang chủ: menu bốn khu vực."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import ParseResult

HERE = Path(__file__).parent
NAME, PAGE = "home", "/"


def get(h: Any, url: ParseResult) -> bool:
    if url.path == "/":
        h.send_static(HERE, "home.html")
    elif url.path.startswith("/studio/static/"):
        h.send_static(HERE / "static", url.path.removeprefix("/studio/static/"))
    else:
        return False
    return True


def post(h: Any, url: ParseResult) -> bool:
    return False

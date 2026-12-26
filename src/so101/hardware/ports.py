"""Liệt kê cổng COM. Không mở cổng nào."""

from __future__ import annotations

from typing import Any

import serial.tools.list_ports


def scan_usb_ports() -> dict[str, Any]:
    ports = sorted(serial.tools.list_ports.comports(), key=lambda p: p.device)
    usb, bt = [], []
    for p in ports:
        hwid = (p.hwid or "").upper()
        desc = (p.description or "").upper()
        if "BTHENUM" in hwid or "BLUETOOTH" in desc:
            bt.append(p.device)
        else:
            usb.append(
                {
                    "device": p.device,
                    "vid_pid": f"{p.vid:04X}:{p.pid is not None and p.pid or 0:04X}"
                    if p.vid is not None and p.pid is not None
                    else "N/A",
                    "serial_number": p.serial_number or "N/A",
                    "manufacturer": p.manufacturer or "N/A",
                    "description": p.description or "",
                }
            )
    return {"usb_ports": usb, "hidden_bluetooth": bt}

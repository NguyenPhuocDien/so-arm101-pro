"""Smart COM port scanner for SO-ARM101 Pro on Windows 11.

Filters out Bluetooth virtual serial links (BTHENUM) so only real USB-Serial
motor bus adapters (e.g. CH340/CH343/FTDI/CP210x/XIAO/USB Serial) stand out.
"""

from __future__ import annotations

import serial.tools.list_ports


def is_bluetooth(port) -> bool:
    hwid = (port.hwid or "").upper()
    desc = (port.description or "").upper()
    return "BTHENUM" in hwid or "BLUETOOTH" in desc


def main() -> None:
    ports = sorted(serial.tools.list_ports.comports(), key=lambda p: p.device)
    usb_ports = [p for p in ports if not is_bluetooth(p)]
    bt_ports = [p for p in ports if is_bluetooth(p)]

    print("=== CONG USB-SERIAL (SO-ARM101 Pro) ===")
    if not usb_ports:
        print("  (Chua phat hien cong USB-Serial nao. Hay cam cap USB cua tay robot vao.)")
    else:
        for p in usb_ports:
            vid_pid = f"{p.vid:04X}:{p.pid:04X}" if p.vid is not None and p.pid is not None else "N/A"
            sn = p.serial_number or "N/A"
            mfg = p.manufacturer or "N/A"
            print(f"  {p.device:<6} | VID:PID={vid_pid} | SN={sn} | MFG={mfg} | {p.description}")

    print(f"\n=== DA AN {len(bt_ports)} CONG BLUETOOTH AO ===")
    if bt_ports:
        names = ", ".join(p.device for p in bt_ports)
        print(f"  ({names})")


if __name__ == "__main__":
    main()

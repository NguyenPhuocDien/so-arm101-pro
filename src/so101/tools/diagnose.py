"""SO-101: tách lỗi phần cứng / phần mềm. CHỈ ĐỌC, không ghi gì vào servo.

Không dùng code web hay LeRobot. Cần: pip install feetech-servo-sdk
Tắt Web Studio trước để nhả cổng COM.

  python -m so101.tools.diagnose COM12 [file_hieu_chuan.json]     kiểm tra cả 6 servo
  python -m so101.tools.diagnose COM12 --khop 3                   thử tay một khớp (1..6)
"""
import json
import sys
import time
from pathlib import Path

from so101.arm import JOINT_NAMES
from so101.paths import DIAGNOSTICS_DIR


def signed(value, bit):
    """Feetech lưu số âm kiểu dấu-độ lớn."""
    return -(value & ((1 << bit) - 1)) if value & (1 << bit) else value


def spread_ticks(values):
    """Độ chênh lớn nhất, coi 4095 -> 0 là 1 tick chứ không phải 4095."""
    rel = [((v - values[0] + 2048) % 4096) - 2048 for v in values]
    return max(rel) - min(rel)


class Bus:
    def __init__(self, port_name):
        import scservo_sdk as scs

        self.ok = scs.COMM_SUCCESS
        self.port = scs.PortHandler(port_name)
        self.packet = scs.PacketHandler(0)
        if not self.port.openPort() or not self.port.setBaudRate(1_000_000):
            raise SystemExit(f"Không mở được {port_name} (Web Studio còn đang chạy?)")

    def read(self, motor, address, size=1):
        fn = self.packet.read1ByteTxRx if size == 1 else self.packet.read2ByteTxRx
        value, result, _ = fn(self.port, motor, address)
        return value if result == self.ok else None

    def position(self, motor):
        value = self.read(motor, 56, 2)
        return None if value is None else signed(value, 15)


def static_test(bus, port_name, calib):
    log = DIAGNOSTICS_DIR / f"chandoan_{port_name.replace('/', '_')}.json"
    previous = json.loads(log.read_text(encoding="utf-8")) if log.exists() else {}
    current = {}
    print("Đừng chạm vào tay trong lúc đo...")
    for motor, name in enumerate(JOINT_NAMES, 1):
        samples, fails = [], 0
        for _ in range(200):
            p = bus.position(motor)
            if p is None:
                fails += 1
            else:
                samples.append(p)
            time.sleep(0.005)
        if not samples:
            print(f"J{motor} {name}: KHÔNG TRẢ LỜI -> PHẦN CỨNG (nguồn, dây, servo, ID)")
            continue
        pos = samples[-1]
        current[name] = pos
        jitter = spread_ticks(samples)
        regs = {k: bus.read(motor, a, s) for k, a, s in [
            ("min", 9, 2), ("max", 11, 2), ("phase", 18, 1), ("offset", 31, 2),
            ("mode", 33, 1), ("torque", 40, 1), ("volt", 62, 1), ("temp", 63, 1), ("status", 65, 1)]}
        if None in regs.values():
            print(f"J{motor} {name}: đọc thanh ghi lỗi -> PHẦN CỨNG (dây, nhiễu)")
            continue
        offset = signed(regs["offset"], 11)
        notes = []
        if fails:
            notes.append(f"PHẦN CỨNG: mất {fails}/200 lần đọc")
        if jitter > 5:
            notes.append(f"PHẦN CỨNG?: đứng yên mà số dao động {jitter} tick")
        if regs["status"]:
            notes.append(f"PHẦN CỨNG: cờ lỗi servo = {regs['status']}")
        if regs["phase"] & 0x10 or not 0 <= pos <= 4095:
            notes.append("CẤU HÌNH: servo đang báo vị trí nhiều vòng")
        if calib:
            c = calib[name]
            if (offset, regs["min"], regs["max"]) != (c["homing_offset"], c["range_min"], c["range_max"]):
                notes.append("PHẦN MỀM: thanh ghi servo KHÁC file hiệu chuẩn")
            if not c["range_min"] - 30 <= pos <= c["range_max"] + 30:
                notes.append("HIỆU CHUẨN: vị trí nằm ngoài hành trình đã ghi")
        if name in previous:
            diff = pos - previous[name]
            if abs(abs(diff) - 4096) < 100:
                notes.append("LỆCH 1 VÒNG so với lần trước")
            else:
                notes.append(f"so lần trước: {diff:+d} tick")
        deg = ""
        if calib and name != "gripper":
            mid = (calib[name]["range_min"] + calib[name]["range_max"]) / 2
            deg = f" góc đúng={(pos - mid) * 360 / 4095:+.1f}°"
        print(f"J{motor} {name:<13} tick={pos}{deg} offset={offset} giới hạn={regs['min']}..{regs['max']} "
              f"{regs['volt'] / 10}V {regs['temp']}°C torque={regs['torque']} mode={regs['mode']}")
        for n in notes:
            print("     ->", n)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps(current), encoding="utf-8")


def steady(bus, motor, prompt):
    input(prompt + " rồi giữ yên và Enter...")
    values = [p for p in (bus.position(motor) for _ in range(20)) if p is not None]
    if not values:
        raise SystemExit("Servo không trả lời -> PHẦN CỨNG")
    return sorted(values)[len(values) // 2]


def joint_test(bus, motor):
    torque = bus.read(motor, 40)
    if torque != 0:
        raise SystemExit("Torque đang bật hoặc không đọc được. Đỡ tay, tắt/bật lại nguồn, đừng bẻ khớp.")

    print(f"\n--- Thử 1: trở về cùng một biên (J{motor}) ---")
    hits = []
    for i in range(3):
        hits.append(steady(bus, motor, f"Lần {i + 1}: rời biên, rồi đẩy nhẹ tới chạm biên"))
    spread = spread_ticks(hits)
    print(f"tick={hits} chênh {spread} ->", "ĐẠT" if spread <= 25 else "PHẦN CỨNG: horn/ốc lỏng, rơ hoặc cảm biến")

    print("\n--- Thử 2: quay đúng 90° (đo bằng ê-ke) ---")
    a = steady(bus, motor, "Đặt ở góc đầu")
    b = steady(bus, motor, "Quay đúng 90°")
    d = abs(b - a)
    if abs(d - 1024) <= 60:
        print(f"{d} tick -> ĐẠT: servo đo đúng")
    elif abs(d - 3072) <= 60:
        print(f"{d} tick -> số nhảy qua 0/4095: hiệu chuẩn lại mốc giữa")
    else:
        print(f"{d} tick -> đo lại; nếu vẫn lệch: PHẦN CỨNG")

    print("\n--- Thử 3: quét chậm hết hành trình trong 10 giây ---")
    input("Enter rồi di chuyển chậm...")
    last, jumps, fails, end = None, [], 0, time.time() + 10
    while time.time() < end:
        p = bus.position(motor)
        if p is None:
            fails += 1
            continue
        if last is not None and abs(p - last) > 200:
            jumps.append((last, p))
        last = p
    print(f"mất đọc: {fails}, nhảy số: {jumps[:5] or 'không'}")
    if fails:
        print("-> PHẦN CỨNG: kiểm tra dây ở khớp này")
    if any(abs(abs(y - x) - 4096) < 250 for x, y in jumps):
        print("-> nhảy vòng 4095/0: hiệu chuẩn lại mốc giữa")
    elif jumps:
        print("-> PHẦN CỨNG?: cảm biến hoặc dây (chạy lại để xác nhận)")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # cp1252 khi chuyển hướng ra file sẽ lỗi giữa chừng
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    bus = Bus(args[0])
    try:
        if len(args) == 3 and args[1] == "--khop":
            joint_test(bus, int(args[2]))
        else:
            calib = json.loads(Path(args[1]).read_text(encoding="utf-8")) if len(args) > 1 else None
            static_test(bus, args[0], calib)
    finally:
        bus.port.closePort()

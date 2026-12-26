"""SP041 2-Step Mechanical Endpoint Sync & Auto-Direction Engine for SO-ARM101 Pro.

Faithful Python port of `bus.mjs` + `sync.mjs` + `protocol.ps1` from:
  https://github.com/lephuoctai/Garbage-classification-Play-with-ARM101-leader-

Core physical law (zero EEPROM writes required):
1. Verify all 6 servos respond at 1,000,000 baud with `Model_Number == 777` (`ADDR 3`, STS3215).
2. `sync_endpoints()` (Step 1 — "Lấy mốc biên SP041"):
   Place arm gently at the 6 canonical URDF endpoints of `so101_new_calib.urdf`:
     - ID 1 `shoulder_pan`  : `max` = `+110.0°`  (clockwise seen from above base)
     - ID 2 `shoulder_lift` : `min` = `-100.0°`  (shoulder lowered fully back)
     - ID 3 `elbow_flex`    : `max` = `+96.83°`  (elbow folded fully)
     - ID 4 `wrist_flex`    : `min` = `-95.0°`   (wrist pitched back/up)
     - ID 5 `wrist_roll`    : `max` = `+162.79°` (clockwise seen from jaw toward wrist)
     - ID 6 `gripper`       : `max` = `+100.0°`  (jaw opened fully)
   Requires >= 5 fresh samples within 500 ms (latest <= 150 ms) with <= 4 ticks jitter on
   every ID (`Giữ yên ID k`), and <= 75 ms inter-arm skew when syncing 2 arms together.
3. `detect_directions()` (Step 2 — "Nhận chiều tự động"):
   Move every joint 2°..90° away from the captured endpoint (any comfortable pose toward
   the middle, no ruler or precision needed) and hold still (<= 4 ticks jitter).
   Since each joint started at a known `max` or `min` bound, moving into the working range
   uniquely determines `sign[i] in {-1, +1}` for all 6 servo IDs!
4. `joint_angle()` & `angle_to_raw_tick()`:
   Wrap-safe modular angle mapping centered on `0°` (the working-range center, not the
   endpoint), preventing 4095 <-> 0 wrap jumps across full multi-hundred-degree spans,
   plus a safe single-turn inverse solver for driving the 12V Follower without wrap-around.
"""

from __future__ import annotations

import math
import struct
import time
from typing import Any

from feetech_raw_driver import ADDR_PRESENT_POSITION, FeetechRawBus, INST_READ, INST_WRITE

ADDR_MODEL_NUMBER = 3   # 2 bytes LE; STS3215 == 777
ADDR_MIN_LIMIT = 9      # 2 bytes LE EEPROM
ADDR_MAX_LIMIT = 11     # 2 bytes LE EEPROM
ADDR_HOMING_OFFSET = 31 # 2 bytes LE EEPROM (sign-magnitude bit 11)
ADDR_EEPROM_LOCK = 55   # 1 byte SRAM
STS3215_MODEL_NUMBER = 777

JOINT_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]

JOINT_LABELS_VI = [
    "Xoay đế",
    "Nâng vai",
    "Gập khuỷu",
    "Gập cổ tay",
    "Xoay cổ tay",
    "Ngàm kẹp",
]

# Exact limits (radians -> degrees) from `so101_new_calib.urdf` / `robot.urdf`
URDF_AXES: list[dict[str, Any]] = [
    {"id": 1, "joint": "shoulder_pan",  "label": "Xoay đế",     "min": round(-1.91986 * 180.0 / math.pi, 2), "max": round(1.91986 * 180.0 / math.pi, 2), "end": "max", "hint": "Nhìn từ trên đế, xoay hết theo chiều kim đồng hồ (+110°)"},
    {"id": 2, "joint": "shoulder_lift", "label": "Nâng vai",    "min": round(-1.74533 * 180.0 / math.pi, 2), "max": round(1.74533 * 180.0 / math.pi, 2), "end": "min", "hint": "Hạ vai hết về phía sau (-100°)"},
    {"id": 3, "joint": "elbow_flex",    "label": "Gập khuỷu",   "min": round(-1.69000 * 180.0 / math.pi, 2), "max": round(1.69000 * 180.0 / math.pi, 2), "end": "max", "hint": "Gập khuỷu tay hết cỡ (+96.8°)"},
    {"id": 4, "joint": "wrist_flex",    "label": "Gập cổ tay",  "min": round(-1.65806 * 180.0 / math.pi, 2), "max": round(1.65806 * 180.0 / math.pi, 2), "end": "min", "hint": "Ngửa cổ tay hết cỡ (-95°)"},
    {"id": 5, "joint": "wrist_roll",    "label": "Xoay cổ tay", "min": round(-2.74385 * 180.0 / math.pi, 2), "max": round(2.84121 * 180.0 / math.pi, 2), "end": "max", "hint": "Nhìn từ kẹp về cổ tay, xoay hết theo chiều kim đồng hồ (+162.8°)"},
    {"id": 6, "joint": "gripper",       "label": "Ngàm kẹp",    "min": -36.0, "max": 105.0, "end": "max", "hint": "Mở hết ngàm kẹp (+100°)"},
]

ENDS: list[str] = [ax["end"] for ax in URDF_AXES]  # ['max', 'min', 'max', 'min', 'max', 'max']


def endpoint_degrees(axes: list[dict[str, Any]] = URDF_AXES) -> list[float]:
    """Canonical SP041 Sync reference angles: [+110.0, -100.0, +96.83, -95.0, +162.79, +100.0]."""
    return [float(ax[side]) for ax, side in zip(axes, ENDS)]


def valid_raw_frame(v: Any) -> bool:
    return (
        isinstance(v, (list, tuple))
        and len(v) == 6
        and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 4095 for x in v)
    )


def angle_delta(raw: int, zero: int, sign: int) -> float:
    """Exact port of `angle(raw, zero, sign)` in `bus.mjs`."""
    return sign * (((int(raw) - int(zero) + 6144) % 4096) - 2048) * 360.0 / 4096.0


def joint_angle(raw: int, zero: int, sign: int, reference: float = 0.0) -> float:
    """Exact port of `jointAngle(raw, zero, sign, reference)` in `bus.mjs`.

    Uses the branch centered on 0° (the joint's working range center), not on the endpoint.
    """
    q = float(reference) + angle_delta(raw, zero, sign)
    center = 0.0
    if q > center + 180.0:
        return q - 360.0
    if q < center - 180.0:
        return q + 360.0
    return q


def profile_valid(p: Any) -> bool:
    return (
        isinstance(p, dict)
        and valid_raw_frame(p.get("zero"))
        and isinstance(p.get("sign"), list)
        and len(p["sign"]) == 6
        and all(x in (1, -1) for x in p["sign"])
        and isinstance(p.get("reference"), list)
        and len(p["reference"]) == 6
        and all(isinstance(x, (int, float)) and math.isfinite(x) for x in p["reference"])
    )


def degrees_from_raw(raw: list[int], profile: dict[str, Any]) -> list[float]:
    """Exact port of `degrees(raw, p)` in `sync.mjs`."""
    if not valid_raw_frame(raw) or not profile_valid(profile):
        raise ValueError("Sai hồ sơ Sync SP041")
    return [
        round(joint_angle(raw[i], profile["zero"][i], profile["sign"][i], profile["reference"][i]), 2)
        for i in range(6)
    ]


def paired_frames(a: dict[str, Any] | None, b: dict[str, Any] | None, now_ms: float) -> bool:
    """Exact port of `paired(a, b, now)` in `sync.mjs` (timestamps in milliseconds)."""
    if not a or not b:
        return False
    for f in (a, b):
        if not valid_raw_frame(f.get("raw")):
            return False
        t = float(f.get("t_ms", -1e18))
        if now_ms < t or (now_ms - t) > 150.0:
            return False
    return abs(float(a["t_ms"]) - float(b["t_ms"])) <= 75.0


def sync_endpoints(
    history: list[dict[str, Any]],
    now_ms: float,
    axes: list[dict[str, Any]] = URDF_AXES,
) -> dict[str, Any]:
    """Exact port of `sync(history, now, axes)` in `sync.mjs`."""
    reference = endpoint_degrees(axes)
    recent = history[-5:]
    if (
        len(recent) < 5
        or any(not valid_raw_frame(f.get("raw")) or (now_ms - float(f["t_ms"])) > 500.0 or now_ms < float(f["t_ms"]) for f in recent)
        or (now_ms - float(recent[-1]["t_ms"])) > 150.0
    ):
        raise RuntimeError("Chờ đủ 5 mẫu ổn định mới (<= 500 ms)")

    zero: list[int] = []
    for i in range(6):
        values = [int(f["raw"][i]) for f in recent]
        # Unwrap around the first sample so an endpoint sitting on the 4095 <-> 0 seam can still be captured
        rel = [((v - values[0] + 6144) % 4096) - 2048 for v in values]
        spread = max(rel) - min(rel)
        if spread > 4:
            raise RuntimeError(f"Giữ yên ID {i + 1} ({JOINT_LABELS_VI[i]} đang dao động {spread} tick)")
        zero.append((values[0] + int(round(sum(rel) / len(rel)))) % 4096)

    return {
        "zero": zero,
        "reference": reference,
        "sign": [1, 1, 1, 1, 1, 1],
        "directions_confirmed": False,
    }


def detect_directions(
    history: list[dict[str, Any]],
    now_ms: float,
    first_profile: dict[str, Any],
    axes: list[dict[str, Any]] = URDF_AXES,
) -> dict[str, Any]:
    """Exact port of `directions(history, t, profile, axes)` in `sync.mjs`."""
    if not first_profile or not valid_raw_frame(first_profile.get("zero")):
        raise RuntimeError("Hãy bấm '1. Sync mốc' ở cuối hành trình trước khi Nhận chiều")
    raw_now = sync_endpoints(history, now_ms, axes)["zero"]
    sign: list[int] = []
    deltas_deg: list[float] = []
    for i, v in enumerate(raw_now):
        d = angle_delta(v, first_profile["zero"][i], 1)
        deltas_deg.append(round(d, 1))
        if abs(d) < 2.0 or abs(d) > 90.0:
            raise RuntimeError(
                f"ID {i + 1} ({JOINT_LABELS_VI[i]}) cần rời mốc 2–90° (hiện lệch {abs(d):.1f}°), không cần canh chính xác"
            )
        s = (1 if d > 0 else -1) * (-1 if ENDS[i] == "max" else 1)
        sign.append(s)

    return {
        "zero": list(first_profile["zero"]),
        "reference": list(first_profile.get("reference") or endpoint_degrees(axes)),
        "sign": sign,
        "deltas_deg": deltas_deg,
        "directions_confirmed": True,
    }


def check_single_turn_span(profile: dict[str, Any], axes: list[dict[str, Any]] = URDF_AXES) -> list[dict[str, Any]]:
    """Checks whether each joint's full URDF working range stays inside [0..4095] without crossing 0/4095.

    Important on the 12V Follower (Position Mode 0): reading across 4095<->0 is wrap-safe,
    but commanding Goal_Position across 4095<->0 in single-turn mode would reverse the long way
    unless clamped or re-centered via Homing_Offset.
    """
    report = []
    for i, ax in enumerate(axes):
        z = int(profile["zero"][i])
        s = int(profile["sign"][i])
        ref = float(profile["reference"][i])
        raw_min = z + s * (float(ax["min"]) - ref) * 4096.0 / 360.0
        raw_max = z + s * (float(ax["max"]) - ref) * 4096.0 / 360.0
        lo_t, hi_t = min(raw_min, raw_max), max(raw_min, raw_max)
        crosses_wrap = lo_t < 0.0 or hi_t > 4095.0
        report.append(
            {
                "id": i + 1,
                "joint": ax["joint"],
                "raw_low": int(round(lo_t)),
                "raw_high": int(round(hi_t)),
                "crosses_wrap": crosses_wrap,
            }
        )
    return report


def angle_to_raw_tick(
    target_deg: float,
    zero: int,
    sign: int,
    reference: float,
    *,
    current_raw: int | None = None,
    joint_index: int | None = None,
) -> int:
    """Inverse of `joint_angle()` for commanding a 12V Follower servo in single-turn [0..4095] mode.

    1. Clamps `target_deg` to the joint's URDF physical limits if `joint_index` is given.
    2. Computes exact modular target tick `mod_tick in [0..4095]`.
    3. If `current_raw` is provided, steps from `current_raw` by `sign * (target_deg - current_q)`
       and clamps to `[12..4083]` so STS3215 Position Mode NEVER wraps 350° backward across 0/4095!
    """
    q = float(target_deg)
    if not math.isfinite(q):  # min/max would silently turn NaN into the joint limit
        raise ValueError(f"Góc đích không hợp lệ: {target_deg}")
    if joint_index is not None and 0 <= joint_index < len(URDF_AXES):
        ax = URDF_AXES[joint_index]
        q = max(float(ax["min"]), min(float(ax["max"]), q))

    if current_raw is not None:
        cur_q = joint_angle(current_raw, zero, sign, reference)
        dq = q - cur_q
        # Shortest working-space step (never > 360 deg)
        unwrapped = int(round(current_raw + sign * dq * 4096.0 / 360.0))
        return max(12, min(4083, unwrapped))

    raw_mod = int(round(zero + sign * (q - float(reference)) * 4096.0 / 360.0)) % 4096
    return max(12, min(4083, raw_mod))


def verify_sts3215_models(bus: FeetechRawBus) -> dict[int, int | None]:
    """Port of `protocol.ps1` / `reader.ps1`: verify `ADDR 3 == 777` on IDs 1..6."""
    models: dict[int, int | None] = {}
    for sid in range(1, 7):
        data = bus._transact(sid, INST_READ, bytes([ADDR_MODEL_NUMBER, 2]), expect_len=2)
        models[sid] = struct.unpack("<H", data)[0] if data else None
    return models


def read_raw_positions_6(bus: FeetechRawBus) -> list[int]:
    """Fast 2-byte read of `ADDR 56` (`Present_Position`) across IDs 1..6, matching `reader.ps1`."""
    frame: list[int] = []
    for sid in range(1, 7):
        data = bus._transact(sid, INST_READ, bytes([ADDR_PRESENT_POSITION, 2]), expect_len=2)
        if not data:
            raise RuntimeError(f"Mất phản hồi vị trí từ servo ID {sid} trên {bus.port}")
        val = struct.unpack("<H", data)[0]
        if not (0 <= val <= 4095):
            raise RuntimeError(f"Giá trị vị trí ID {sid} ngoài chuẩn 0..4095 ({val})")
        frame.append(val)
    return frame


def _decode_s11(val: int) -> int:
    mag = val & 0x07FF
    return -mag if (val & 0x0800) else mag


def _encode_s11(val: int) -> int:
    clamped = max(-2047, min(2047, int(val)))
    mag = abs(clamped) & 0x07FF
    return (mag | 0x0800) if clamped < 0 else mag


def recenter_follower_single_turn(bus: FeetechRawBus, profile: dict[str, Any]) -> list[int]:
    """Ensures all 6 joints of a 12V Follower stay inside [0..4095] without crossing 0/4095.

    Only adjusts servos whose working stroke `[URDF_MIN..URDF_MAX]` crosses `0` or `4095`.
    Shifts `Homing_Offset` (`ADDR 31`) while torque is OFF so `0°` sits near `2048`, then
    re-reads `Homing_Offset` to update `profile['zero'][i]` by the exact register delta
    (not by `Present_Position`: the released arm may be sagging between two position reads).
    """
    spans = check_single_turn_span(profile)
    adjusted_ids: list[int] = []
    bus.disable_all_torque()
    for i, sp in enumerate(spans):
        if not sp["crosses_wrap"]:
            continue
        sid = i + 1
        d_pos = bus._transact(sid, INST_READ, bytes([ADDR_PRESENT_POSITION, 2]), expect_len=2)
        d_ofs = bus._transact(sid, INST_READ, bytes([ADDR_HOMING_OFFSET, 2]), expect_len=2)
        if not d_pos or not d_ofs:
            continue
        pos_before = struct.unpack("<H", d_pos)[0]
        old_ofs = _decode_s11(struct.unpack("<H", d_ofs)[0])

        # Desired raw tick at 0 deg is 2048 -> desired zero at reference is 2048 + sign*ref*4096/360
        sign = int(profile["sign"][i])
        ref = float(profile["reference"][i])
        q_now = joint_angle(pos_before, int(profile["zero"][i]), sign, ref)
        desired_pos_now = int(round(2048 + sign * q_now * 4096.0 / 360.0)) % 4096
        shift = ((desired_pos_now - pos_before + 6144) % 4096) - 2048
        # Present_Position = raw_sensor - Homing_Offset (mod 4096) => new_ofs = old_ofs - shift
        new_ofs = ((old_ofs - shift + 6144) % 4096) - 2048
        new_ofs = max(-2047, min(2047, new_ofs))

        bus.set_torque(sid, False)
        try:
            bus._transact(sid, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 0]))
            time.sleep(0.01)
            bus._transact(sid, INST_WRITE, bytes([ADDR_MIN_LIMIT]) + struct.pack("<HH", 0, 4095))
            time.sleep(0.012)
            bus._transact(sid, INST_WRITE, bytes([ADDR_HOMING_OFFSET]) + struct.pack("<H", _encode_s11(new_ofs)))
            time.sleep(0.015)
        finally:
            bus._transact(sid, INST_WRITE, bytes([ADDR_EEPROM_LOCK, 1]))
            time.sleep(0.01)

        d_after = None
        for _ in range(5):
            d_after = bus._transact(sid, INST_READ, bytes([ADDR_HOMING_OFFSET, 2]), expect_len=2)
            if d_after:
                break
        if not d_after:
            raise RuntimeError(f"Không đọc lại được Homing_Offset ID {sid} sau khi ghi — hãy làm lại '1. Sync mốc'.")
        actual_shift = old_ofs - _decode_s11(struct.unpack("<H", d_after)[0])
        if actual_shift:
            profile["zero"][i] = (int(profile["zero"][i]) + actual_shift) % 4096
            adjusted_ids.append(sid)
    return adjusted_ids


def collect_burst_samples(
    buses: dict[str, FeetechRawBus],
    samples: int = 5,
    interval_s: float = 0.02,
) -> tuple[dict[str, list[dict[str, Any]]], float]:
    """Collects `samples` synchronized 6-joint frames (~20 ms cadence, just like `reader.ps1`)."""
    histories: dict[str, list[dict[str, Any]]] = {k: [] for k in buses}
    for step in range(samples):
        for key, bus in buses.items():
            raw = read_raw_positions_6(bus)
            t_ms = time.perf_counter() * 1000.0
            histories[key].append({"raw": raw, "t_ms": t_ms})
        if step + 1 < samples:
            time.sleep(interval_s)
    now_ms = time.perf_counter() * 1000.0
    return histories, now_ms


# Gripper hysteresis thresholds from `game.mjs` (line 95):
#   closed when gripper_deg < 22.0 (and stays closed until >= 35.0)
GRIPPER_CLOSE_DEG = 22.0
GRIPPER_OPEN_DEG = 35.0


def solve_so101_ik_meters(
    forward_m: float,
    lateral_m: float = 0.0,
    z_tip_m: float | None = None,
    *,
    roll_deg: float = 0.0,
    holding: bool = False,
    gripper_deg: float | None = None,
) -> dict[str, float]:
    """Exact Python port of `reach(p)` analytic Inverse Kinematics from `stage.mjs`!

    SO-101 planar link lengths measured between `so101_new_calib.urdf` joint origins:
      a = 0.1160 m (shoulder_lift -> elbow_flex)
      b = 0.1350 m (elbow_flex -> wrist_flex)
      c = 0.1594 m (wrist_flex -> gripper_frame_link TCP)
      shoulder offset: r0 = 0.0304 m, z0 = 0.1166 m

    Args:
      forward_m : Forward horizontal distance from base axis (metres, e.g. 0.12 .. 0.34).
      lateral_m : Lateral X offset from base (+right / clockwise pan, -left, metres).
      z_tip_m   : Optional desired TCP height above base plane (defaults to 0.084 m holding / 0.058 m free).
      roll_deg  : Desired wrist roll (`-157.2..+162.8°`).
      holding   : Whether holding an object (`10°` closed vs `47°` open default).
      gripper_deg: Explicit gripper angle override (`-10..+100°`).

    Returns:
      Dict of 6 URDF joint angles in degrees matching `so101_new_calib.urdf`.
    """
    given = [forward_m, lateral_m, roll_deg] + [v for v in (z_tip_m, gripper_deg) if v is not None]
    if not all(math.isfinite(float(v)) for v in given):
        raise ValueError("Tọa độ đích IK không hợp lệ (NaN/Inf)")
    rad = math.pi / 180.0
    r = math.hypot(lateral_m, max(1e-4, forward_m))
    a, b, c = 0.116, 0.135, 0.1594
    pitch_deg = max(-73.0, min(-16.0, -73.0 + max(0.0, r - 0.18) * 280.0))
    pitch = pitch_deg * rad
    z_target = (0.084 if holding else 0.058) if z_tip_m is None else float(z_tip_m)
    x = r - 0.0304 - c * math.cos(pitch)
    z = z_target - 0.1166 - c * math.sin(pitch)
    cos_bend = max(-1.0, min(1.0, (x * x + z * z - a * a - b * b) / (2.0 * a * b)))
    bend = math.acos(cos_bend)
    upper = math.atan2(z, x) + math.atan2(b * math.sin(bend), a + b * math.cos(bend))
    pan = math.atan2(lateral_m, max(1e-4, forward_m)) / rad
    shoulder = 76.03 - upper / rad
    elbow = bend / rad - 73.82
    wrist_flex = -2.84 - pitch_deg - shoulder - elbow
    grip = (10.0 if holding else 47.0) if gripper_deg is None else float(gripper_deg)

    raw_vals = [pan, shoulder, elbow, wrist_flex, roll_deg, grip]
    out: dict[str, float] = {}
    for idx, ax in enumerate(URDF_AXES):
        clamped = max(float(ax["min"]), min(float(ax["max"]), raw_vals[idx]))
        out[ax["joint"]] = round(clamped, 2)
    return out

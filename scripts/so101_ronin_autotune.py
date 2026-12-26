"""DJI Ronin-Style 1-Button Auto-Reset, Stiffness Auto-Tune & Zero-Calibration Sync for SO-ARM101 Pro.

Synthesizes 4 multi-disciplinary robotics techniques so the operator NEVER has to manually
re-calibrate or pre-align arms before teleoperation:

1. Magnetic Absolute Encoder Invariant (Industrial Servo Architecture):
   STS3215 uses a contactless 12-bit (4096-tick) 360-deg diametric magnet encoder.
   In single-turn mode (`Mode 0`, `Phase bit 4 = 0`):
     `magnet_zero = (zero_tick + Homing_Offset) mod 4096`
   is a physical hardware constant tied to the arm's `usb_serial_number` that survives
   power cycles, USB re-plugs, and even third-party `Homing_Offset` (`ADDR 31`) edits!

2. Minimum-Jerk Quintic Gimbal Recenter Trajectory (Cobot Motion Planning):
   Moves the 12V Follower from any arbitrary resting posture to the Canonical Origin Pose
   along `s(u) = 10u^3 - 15u^4 + 6u^5` (zero start/end velocity & acceleration), lifting
   the shoulder/wrist slightly mid-trajectory so the gripper never scrapes the table,
   under compliant RAM `Torque_Limit` (`45%` body / `28%` gripper) with lag-based collision stop.

3. DJI Ronin Auto-Tune Stiffness & Gravity Load Profiling (Control System Identification):
   Measures static gravity holding torque (`Present_Load` %) and encoder jitter at Origin,
   then writes load-adapted `P_Coefficient`, `D_Coefficient`, `I_Coefficient`, and
   `Acceleration` registers so gravity-bearing joints (`J2`, `J3`) hold crisply without
   oscillation while wrist/gripper joints stay silky smooth and overload-protected.

4. Surgical Master-Slave Auto-Rendezvous & Clutch Indexing + Gripper Span Amplifier:
   - `auto_1to1`: Smoothly blends Follower from Origin to Leader's 1:1 absolute pose
     (adapting ramp time to initial angular gap — never throws `>25 deg` mismatch errors!).
   - `clutch`: Uses Leader's current comfortable hand pose as the instantaneous zero-offset
     reference mapped onto Follower's Origin pose (works even on an uncalibrated Leader!).
   - Maps Leader's ergonomic `~45 deg` trigger stroke to Follower's full `110 deg` jaw stroke
     so squeezing the handle trigger closes the Follower gripper 100% shut.
"""

from __future__ import annotations

import contextlib
import struct
import time
from typing import Any, Callable

from feetech_raw_driver import (
    ADDR_GOAL_POSITION,
    ADDR_PRESENT_POSITION,
    FeetechRawBus,
    INST_READ,
    INST_WRITE,
)
from so101_rs4_check import (
    ADDR_EEPROM_LOCK,
    ADDR_HOMING_OFFSET,
    ADDR_MAX_LIMIT,
    ADDR_MIN_LIMIT,
    ADDR_PHASE,
    ADDR_TORQUE_LIMIT,
    JOINT_LABELS_VI,
    JOINT_NAMES,
    _read_u8,
    _read_u16,
    _set_sram_torque_limit,
    _unlock_servo_eeprom_limits,
)
from so101_sp041_sync import (
    URDF_AXES,
    angle_to_raw_tick,
    check_single_turn_span,
    joint_angle,
    read_raw_positions_6,
    recenter_follower_single_turn,
)

# STS3215 PID & Acceleration Control Table Addresses
ADDR_P_COEFF = 21       # 1B EEPROM (default 16 or 32)
ADDR_D_COEFF = 22       # 1B EEPROM (default 32)
ADDR_I_COEFF = 23       # 1B EEPROM (default 0)
ADDR_ACCELERATION = 41  # 1B SRAM (0..254; 0 = max instant, 40..120 = smooth ramp)

# Clean, balanced, upright Origin Pose above the table (in canonical URDF degrees)
CANONICAL_ORIGIN_DEG: dict[str, float] = {
    "shoulder_pan": 0.0,
    "shoulder_lift": 12.0,
    "elbow_flex": -12.0,
    "wrist_flex": 15.0,
    "wrist_roll": 0.0,
    "gripper": 50.0,
}

# Base Ronin PID profiles per joint before gravity-load adaptation: (P, D, I, SRAM_Acc)
BASE_RONIN_PID: dict[str, tuple[int, int, int, int]] = {
    "shoulder_pan":  (20, 28, 0, 85),
    "shoulder_lift": (26, 34, 0, 75),
    "elbow_flex":    (24, 32, 0, 80),
    "wrist_flex":    (18, 24, 0, 95),
    "wrist_roll":    (16, 20, 0, 110),
    "gripper":       (16, 20, 0, 120),
}


def _guard(lock: Any):
    return lock if lock is not None else contextlib.nullcontext()


def quintic_smoothstep(u: float) -> float:
    """Minimum-jerk 5th-order polynomial: 10u^3 - 15u^4 + 6u^5 for u in [0, 1]."""
    x = max(0.0, min(1.0, float(u)))
    return x * x * x * (10.0 + x * (-15.0 + 6.0 * x))


def decode_s11(raw_u16: int) -> int:
    mag = int(raw_u16) & 0x07FF
    return -mag if (int(raw_u16) & 0x0800) else mag


def read_homing_offsets_6(bus: FeetechRawBus) -> list[int]:
    out: list[int] = []
    for sid in range(1, 7):
        raw = None
        for _ in range(3):
            raw = _read_u16(bus, sid, ADDR_HOMING_OFFSET)
            if raw is not None:
                break
        if raw is None:
            # Never guess 0 here: it would shift the calibrated zero by up to 180 deg
            raise RuntimeError(f"Không đọc được Homing_Offset từ servo ID {sid} trên {bus.port}")
        out.append(decode_s11(raw))
    return out


def sync_profile_with_magnet_invariant(
    bus: FeetechRawBus,
    profile: dict[str, Any],
    *,
    auto_recenter_follower: bool = False,
) -> bool:
    """Ensures `profile['magnet_zero']` exists, reconciles `profile['zero']`, and auto-recenters 12V Follower if wrap seam shifted."""
    offsets = read_homing_offsets_6(bus)
    changed = False
    zeros = [int(x) for x in profile["zero"]]

    if "magnet_zero" not in profile or not isinstance(profile.get("magnet_zero"), list) or len(profile["magnet_zero"]) != 6:
        profile["magnet_zero"] = [(zeros[i] + offsets[i]) % 4096 for i in range(6)]
        profile["recorded_offsets"] = offsets
        changed = True
    else:
        mag = [int(x) for x in profile["magnet_zero"]]
        reconciled = [(mag[i] - offsets[i]) % 4096 for i in range(6)]
        if reconciled != zeros:
            profile["zero"] = reconciled
            profile["recorded_offsets"] = offsets
            changed = True

    if auto_recenter_follower and any(sp["crosses_wrap"] for sp in check_single_turn_span(profile)):
        adj = recenter_follower_single_turn(bus, profile)
        if adj:
            new_offsets = read_homing_offsets_6(bus)
            profile["recorded_offsets"] = new_offsets
            profile["magnet_zero"] = [(int(profile["zero"][i]) + new_offsets[i]) % 4096 for i in range(6)]
            changed = True
    return changed


def ensure_bus_unlocked_single_turn(bus: FeetechRawBus) -> list[int]:
    """Unlocks any clamped EEPROM limits (< 350 deg) or multi-turn Phase bit 4 in < 40 ms."""
    unlocked_ids: list[int] = []
    for sid in range(1, 7):
        lo = _read_u16(bus, sid, ADDR_MIN_LIMIT)
        hi = _read_u16(bus, sid, ADDR_MAX_LIMIT)
        lo = 0 if lo is None else lo
        hi = 4095 if hi is None else hi  # a real 0 (0/0 = multi-turn) must be unlocked, not hidden
        ph = _read_u8(bus, sid, ADDR_PHASE)
        if (hi - lo) < 4000 or (ph is not None and (ph & 0x10)):
            _unlock_servo_eeprom_limits(bus, sid, phase=ph)
            unlocked_ids.append(sid)
    return unlocked_ids


def map_leader_gripper_to_follower_deg(
    leader_grip_deg: float,
    *,
    leader_bounds_deg: tuple[float, float] = (-4.5, 99.0),
    follower_bounds_deg: tuple[float, float] = (-30.0, 99.5),
) -> float:
    """Linear 0%..100% boundary-to-boundary mapping from Leader trigger `[l_closed, l_open]` to Follower jaw `[f_closed, f_open]`.

    Eliminates both:
    - Deadzones across the Leader trigger stroke (measured COM11 trigger spans `-4.15..+100.0 deg`), and
    - Incomplete closing on Follower (measured COM13 jaw closes tightly around `-28..-31 deg`, `tick ~2005`,
      whereas `-10 deg` stopped 20 deg open!).
    """
    l_close, l_open = float(leader_bounds_deg[0]), float(leader_bounds_deg[1])
    f_close, f_open = float(follower_bounds_deg[0]), float(follower_bounds_deg[1])
    span_l = l_open - l_close
    if abs(span_l) < 12.0:
        return round(float(leader_grip_deg), 2)
    u = max(0.0, min(1.0, (float(leader_grip_deg) - l_close) / span_l))
    return round(f_close + u * (f_open - f_close), 2)


def auto_calibrate_follower_gripper_bounds(
    bus: FeetechRawBus,
    profile: dict[str, Any] | None,
    *,
    lock: Any = None,
    soft_torque: int = 300,
    abort: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Automatically feels BOTH mechanical hard-stops (Closed & Open) of Follower ID 6 (`gripper`)
    using velocity-confirmed stall detection at 30% soft RAM torque, without moving joints J1..J5!
    """
    sid = 6
    sign = int(profile["sign"][5]) if profile is not None else 1
    zero = int(profile["zero"][5]) if profile is not None else 3491
    ref = float(profile["reference"][5]) if profile is not None else 100.0

    def check_abort() -> None:
        if abort is not None and abort():
            raise RuntimeError("Đã dừng dò biên ngàm kẹp (E-STOP).")

    with _guard(lock):
        check_abort()
        st0 = bus.read_servo_state(sid)
        if not st0:
            raise RuntimeError(f"Không đọc được servo ID 6 (Ngàm kẹp) trên {bus.port}.")
        if float(st0["voltage_v"]) < 9.0:
            raise RuntimeError("Chỉ dò biên cơ khí tự động trên ngàm kẹp Follower 12V!")
        origin_tick = int(st0["pos_ticks"])
        offsets = read_homing_offsets_6(bus)

    def sweep_to_stop(direction: int, start_t: int) -> int:
        cmd = float(start_t)
        step = direction * 9.0  # ~33 Hz * 9 ticks = 300 ticks/s (~26 deg/s)
        hits = 0
        last_pos = start_t
        for _ in range(210):  # up to ~1890 ticks (~166 deg) full jaw sweep
            cmd = max(30.0, min(4065.0, cmd + step))
            with _guard(lock):
                check_abort()
                bus._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", int(round(cmd))))
            time.sleep(0.030)
            with _guard(lock):
                st = bus.read_servo_state(sid)
            if st is not None:
                last_pos = int(st["pos_ticks"])
                vel = abs(int(st["velocity"]))
                lag = (cmd - last_pos) * direction
                # True mechanical stall = command leads by >55 ticks (~4.8 deg) AND shaft velocity ~ 0!
                hits = hits + 1 if (lag > 55 and vel < 30) else 0
                if hits >= 3:
                    # Released torque (E-STOP) also looks like "lagging and not moving"
                    with _guard(lock):
                        if not bus.read_torque_enabled(sid):
                            raise RuntimeError("Ngàm kẹp đã nhả lực khi đang dò biên — hủy kết quả.")
                    return last_pos
        raise RuntimeError("Ngàm kẹp đi hết tầm dò mà chưa chạm cữ — kiểm tra horn servo hoặc dây rồi thử lại!")

    finished = False
    try:
        with _guard(lock):
            check_abort()
            _set_sram_torque_limit(bus, sid, soft_torque)
            # Set fast acceleration (254) so servo tracks step command with zero artificial ramp lag
            bus._transact(sid, INST_WRITE, bytes([ADDR_ACCELERATION, 254]))
            bus._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", origin_tick))
            bus.set_torque(sid, True)
        # 1. Feel exact mechanical CLOSED stop (-sign decreases angle toward closed jaws)
        closed_raw = sweep_to_stop(-sign, origin_tick)
        closed_use = max(25, min(4070, closed_raw + sign * 8))

        # 2. Feel exact mechanical OPEN stop (+sign increases angle toward wide-open jaws)
        open_raw = sweep_to_stop(sign, closed_use)
        open_use = max(25, min(4070, open_raw - sign * 12))

        # 3. Return smoothly to initial jaw position
        mid_steps = 14
        for k in range(1, mid_steps + 1):
            u = quintic_smoothstep(k / mid_steps)
            t_cmd = int(round(open_use + u * (origin_tick - open_use)))
            with _guard(lock):
                check_abort()
                bus._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", t_cmd))
            time.sleep(0.025)
        finished = True
    finally:
        with _guard(lock):
            try:
                if not finished and bus.read_torque_enabled(sid):
                    # Stopped mid-sweep: hold the current tick instead of pressing into the stop at higher torque
                    st_now = bus.read_servo_state(sid)
                    if st_now:
                        bus.write_goal_position_ticks(sid, int(st_now["pos_ticks"]))
            finally:
                bus._transact(sid, INST_WRITE, bytes([ADDR_ACCELERATION, 120]))
                _set_sram_torque_limit(bus, sid, 500)

    span_ticks = abs(open_use - closed_use)
    span_deg = round(span_ticks * 360.0 / 4096.0, 1)
    if span_deg < 65.0:
        raise RuntimeError(
            f"Hành trình ngàm kẹp đo được quá hẹp ({span_deg}°, tick {closed_raw}..{open_raw}) — kiểm tra vật cản trong ngàm kẹp rồi thử lại!"
        )
    closed_deg = round(joint_angle(closed_use, zero, sign, ref), 2)
    open_deg = round(joint_angle(open_use, zero, sign, ref), 2)
    if closed_deg > open_deg:
        closed_deg, open_deg = open_deg, closed_deg
    return {
        "closed_stop_raw": closed_raw,
        "open_stop_raw": open_raw,
        "closed_tick": closed_use,
        "open_tick": open_use,
        "magnet_closed": (closed_use + offsets[5]) % 4096,
        "magnet_open": (open_use + offsets[5]) % 4096,
        "closed_deg": closed_deg,
        "open_deg": open_deg,
        "span_ticks": span_ticks,
        "span_deg": span_deg,
    }


def quintic_reset_follower_to_origin(
    bus: FeetechRawBus,
    profile: dict[str, Any] | None,
    target_pose_deg: dict[str, float] | None = None,
    *,
    follower_invert: dict[str, bool] | None = None,
    invert_fn: Callable[[str, float], float] | None = None,
    lock: Any = None,
    abort: Callable[[], bool] | None = None,
    progress: Callable[[str], None] | None = None,
    hz: int = 45,
) -> dict[str, Any]:
    """Smoothly glides 12V Follower from ANY pose to `target_pose_deg` along a collision-safe minimum-jerk curve."""
    say = progress or (lambda _msg: None)
    goal_deg = dict(CANONICAL_ORIGIN_DEG if target_pose_deg is None else target_pose_deg)
    inv_map = follower_invert or {}

    with _guard(lock):
        states = [bus.read_servo_state(sid) for sid in range(1, 7)]
        if any(s is None for s in states):
            raise RuntimeError(f"Không đọc đủ 6 servo trên Follower ({bus.port}).")
        avg_v = sum(float(s["voltage_v"]) for s in states if s) / 6.0
        if avg_v < 9.0:
            raise RuntimeError(f"Cổng {bus.port} đo được {avg_v:.1f}V (< 9V) — không phải tay Follower 12V!")
        start_raw = [int(s["pos_ticks"]) for s in states if s]

    # Compute start & target ticks for all 6 joints
    start_deg: dict[str, float] = {}
    goal_ticks: list[int] = []
    for i, j in enumerate(JOINT_NAMES):
        if profile is not None:
            q0 = joint_angle(start_raw[i], int(profile["zero"][i]), int(profile["sign"][i]), float(profile["reference"][i]))
            start_deg[j] = invert_fn(j, q0) if (inv_map.get(j) and invert_fn) else q0
            q_hw = invert_fn(j, goal_deg[j]) if (inv_map.get(j) and invert_fn) else goal_deg[j]
            gt = angle_to_raw_tick(
                q_hw,
                int(profile["zero"][i]),
                int(profile["sign"][i]),
                float(profile["reference"][i]),
                current_raw=start_raw[i],
                joint_index=i,
            )
        else:
            start_deg[j] = (start_raw[i] - 2048) * (360.0 / 4096.0)
            q_hw = -goal_deg[j] if inv_map.get(j) else goal_deg[j]
            gt = max(20, min(4075, int(round(2048 + q_hw * (4096.0 / 360.0)))))
        goal_ticks.append(gt)

    max_delta_ticks = max(abs(goal_ticks[i] - start_raw[i]) for i in range(6))
    max_delta_deg = max_delta_ticks * 360.0 / 4096.0
    duration_s = max(1.15, min(2.8, 0.9 + max_delta_deg / 75.0))
    steps = max(16, int(round(duration_s * hz)))
    dt = duration_s / steps

    # Engage soft compliant torque during reset (46% body, 28% gripper) so accidental contact yields safely
    with _guard(lock):
        if abort is not None and abort():
            return {"aborted": True}
        for sid in range(1, 7):
            _set_sram_torque_limit(bus, sid, 280 if sid == 6 else 460)
            bus._transact(sid, INST_WRITE, bytes([ADDR_ACCELERATION, 80]))
            bus._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", start_raw[sid - 1]))
            bus.set_torque(sid, True)

    say(f"Pha 2/4: Đang đưa tay Follower 12V về Vị trí Gốc êm ({duration_s:.1f}s)…")
    stall_counts = [0] * 6
    # Mid-arc table-clearance lift on shoulder_lift (14 deg bell curve) when rotating base pan > 20 deg.
    # Positive shoulder_lift tips the arm forward/down (so101_new_calib.urdf), so lifting = decreasing the angle.
    pan_sweep_deg = abs(goal_ticks[0] - start_raw[0]) * 360.0 / 4096.0
    lift_arc_deg = 14.0 if pan_sweep_deg > 20.0 and profile is not None else 0.0

    for step in range(1, steps + 1):
        if abort is not None and abort():
            with _guard(lock):
                bus.disable_all_torque()
            return {"aborted": True}

        t0 = time.perf_counter()
        u = step / steps
        s = quintic_smoothstep(u)
        arc = 4.0 * u * (1.0 - u)  # 0 -> 1 -> 0 parabolic clearance arc

        with _guard(lock):
            # Re-check under the lock: an E-STOP may have released torque while we waited for it
            if abort is not None and abort():
                bus.disable_all_torque()
                return {"aborted": True}
            cur_raw = read_raw_positions_6(bus)
            for i in range(6):
                sid = i + 1
                cmd = int(round(start_raw[i] + s * (goal_ticks[i] - start_raw[i])))
                if i == 1 and lift_arc_deg:
                    sg = int(profile["sign"][1])
                    q_cmd = joint_angle(cmd, int(profile["zero"][1]), sg, float(profile["reference"][1]))
                    room = max(0.0, q_cmd - (float(URDF_AXES[1]["min"]) + 2.0))  # never push into the rear stop
                    cmd = max(20, min(4075, int(round(cmd - sg * min(arc * lift_arc_deg, room) * 4096.0 / 360.0))))
                # Lag-based collision guard (> 240 ticks ~ 21 deg lag for 6 consecutive cycles)
                if abs(cmd - cur_raw[i]) > 240:
                    stall_counts[i] += 1
                    if stall_counts[i] >= 6:
                        # Hold safely right where it is and restore torque limits
                        for k in range(6):
                            bus._transact(k + 1, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", cur_raw[k]))
                        raise RuntimeError(
                            f"Phát hiện vật cản cơ khí tại {JOINT_LABELS_VI[JOINT_NAMES[i]]} — đã dừng an toàn!"
                        )
                else:
                    stall_counts[i] = 0
                bus._transact(sid, INST_WRITE, bytes([ADDR_GOAL_POSITION]) + struct.pack("<H", cmd))

        rem = dt - (time.perf_counter() - t0)
        if rem > 0:
            time.sleep(rem)

    time.sleep(0.14)
    if abort is not None and abort():
        return {"aborted": True}
    return {
        "aborted": False,
        "goal_deg": goal_deg,
        "goal_ticks": goal_ticks,
        "duration_s": round(duration_s, 2),
        "max_travel_deg": round(max_delta_deg, 1),
    }


def ronin_autotune_stiffness(
    bus: FeetechRawBus,
    *,
    lock: Any = None,
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """DJI Ronin-style Stiffness & Gravity Balance Profiler at Origin Pose.

    Samples holding load & encoder stability on all 6 joints, adapts PID stiffness
    to payload/gravity demand (preventing both sag and high-frequency buzz), and
    restores full operational SRAM torque limits (1000 body / 500 gripper).
    """
    say = progress or (lambda _msg: None)
    say("Pha 3/4: Đang cân tải trọng tĩnh & Auto-Tune độ cứng Gimbal 6 khớp…")
    report: list[dict[str, Any]] = []

    with _guard(lock):
        # Take 8 rapid samples per joint (~25 ms total) to measure steady holding load & micro-buzz
        pos_hist: dict[int, list[int]] = {sid: [] for sid in range(1, 7)}
        load_hist: dict[int, list[int]] = {sid: [] for sid in range(1, 7)}
        last_st: dict[int, dict[str, Any]] = {}
        for _ in range(8):
            for sid in range(1, 7):
                st = bus.read_servo_state(sid)
                if st:
                    pos_hist[sid].append(int(st["pos_ticks"]))
                    load_hist[sid].append(abs(int(st["load"])))
                    last_st[sid] = st
            time.sleep(0.003)

        for sid, j in enumerate(JOINT_NAMES, start=1):
            p_base, d_base, i_base, acc_base = BASE_RONIN_PID[j]
            jitter = (max(pos_hist[sid]) - min(pos_hist[sid])) if pos_hist[sid] else 0
            avg_load = (sum(load_hist[sid]) / len(load_hist[sid])) if load_hist[sid] else 0.0
            load_pct = round(avg_load / 10.0, 1)  # 1000 == 100%

            # Adaptive Ronin gain scheduling:
            # - High static gravity load (>18%) -> boost P slightly (+4) & D (+4) to eliminate droop
            # - Micro-vibration detected (jitter >= 3 ticks while holding) -> lower P (-3) & boost D (+6) to damp resonance!
            p_gain, d_gain = p_base, d_base
            tune_mode = "Chuẩn cân bằng"
            if jitter >= 3:
                p_gain = max(12, p_base - 3)
                d_gain = min(48, d_base + 6)
                tune_mode = "Giảm rung cộng hưởng"
            elif load_pct >= 18.0 and j in ("shoulder_lift", "elbow_flex", "wrist_flex"):
                p_gain = min(32, p_base + 4)
                d_gain = min(44, d_base + 4)
                tune_mode = "Bù tải trọng lực cao"

            # Write SRAM Acceleration + operational Torque_Limit (no EEPROM wear needed on every boot;
            # write P/D/I into control table cleanly)
            bus._transact(sid, INST_WRITE, bytes([ADDR_P_COEFF, p_gain, d_gain, i_base]))
            bus._transact(sid, INST_WRITE, bytes([ADDR_ACCELERATION, acc_base]))
            _set_sram_torque_limit(bus, sid, 500 if sid == 6 else 1000)

            report.append(
                {
                    "id": sid,
                    "joint": j,
                    "label": JOINT_LABELS_VI[j],
                    "hold_load_pct": load_pct,
                    "jitter_ticks": jitter,
                    "pid": [p_gain, i_base, d_gain],
                    "acc": acc_base,
                    "tune_mode": tune_mode,
                    "voltage_v": last_st.get(sid, {}).get("voltage_v"),
                    "temperature_c": last_st.get(sid, {}).get("temperature_c"),
                }
            )
    return report

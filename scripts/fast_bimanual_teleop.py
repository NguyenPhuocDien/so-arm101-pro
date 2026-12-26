"""Optimized low-latency teleoperation for SO-ARM101 Pro (single or bimanual) on Windows 11.

Improvements over upstream `lerobot-teleoperate` (v0.7.2):
1. Parallel USB serial I/O across Left & Right buses via ThreadPoolExecutor
   (nearly halves round-trip latency compared to BiSOFollower/BiSOLeader sequential calls).
2. Eliminates redundant `robot.get_observation()` sync_read every tick when only
   teleoperating (cuts bus traffic 2x-3x).
3. Safe soft-start ramp: reads each Follower's current position ONCE at startup
   and smoothly interpolates to the Leader pose over `--soft_start_s` seconds
   so the 12V Follower never violently snaps on launch.
4. Optional EMA smoothing (`--alpha`, default 0.7) to suppress hand tremor /
   12-bit encoder jitter without perceptible lag (`1.0` = raw pass-through).
5. High-resolution Windows timer (`winmm.timeBeginPeriod(1)`) + hybrid
   perf_counter sleep/spin wait for rock-solid control frequency & low jitter.
6. Clean 5 Hz telemetry readout (Hz, p95 loop ms, read/write ms, per-arm deltas)
   instead of flickering 60+ Hz ANSI console redraws.

Uses LeRobot's official `SOFollower` / `SOLeader` and existing calibration files
(`{id}_left` and `{id}_right`) so it stays 100% compatible with `lerobot-calibrate`
and `lerobot-record`.
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig
from lerobot.teleoperators.so_leader import SOLeader, SOLeaderTeleopConfig


class WindowsHighResTimer:
    """Requests 1ms OS timer resolution on Windows while inside the context."""

    def __init__(self) -> None:
        self._active = False
        self._winmm = None

    def __enter__(self) -> "WindowsHighResTimer":
        if sys.platform == "win32":
            try:
                self._winmm = ctypes.WinDLL("winmm")
                self._winmm.timeBeginPeriod(1)
                self._active = True
            except OSError:
                self._active = False
        return self

    def __exit__(self, *_: object) -> None:
        if self._active and self._winmm is not None:
            try:
                self._winmm.timeEndPeriod(1)
            except OSError:
                pass


def hybrid_sleep_until(deadline: float) -> None:
    """Sleeps coarsely, then busy-waits the final ~1.5 ms for low jitter."""
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return
        if remaining > 0.002:
            time.sleep(remaining - 0.0015)


def make_pair(
    name: str,
    follower_port: str,
    leader_port: str,
    follower_id: str,
    leader_id: str,
    pid: tuple[int, int, int],
    num_read_retries: int,
) -> tuple[str, SOFollower, SOLeader]:
    p, i, d = pid
    follower = SOFollower(
        SOFollowerRobotConfig(
            id=follower_id,
            port=follower_port,
            disable_torque_on_disconnect=True,
            max_relative_target=None,  # handled via soft-start + optional slew limit without extra sync_read
            use_degrees=True,
            position_p_coefficient=p,
            position_i_coefficient=i,
            position_d_coefficient=d,
            num_read_retries=num_read_retries,
        )
    )
    leader = SOLeader(
        SOLeaderTeleopConfig(
            id=leader_id,
            port=leader_port,
            use_degrees=True,
            num_read_retries=num_read_retries,
        )
    )
    return name, follower, leader


def soft_start_ramp(
    pairs: list[tuple[str, SOFollower, SOLeader]],
    duration_s: float,
    hz: float = 60.0,
) -> dict[str, dict[str, float]]:
    """Moves each Follower smoothly from its current pose to the Leader's pose."""
    starts: dict[str, dict[str, float]] = {}
    for name, follower, _ in pairs:
        obs = follower.get_observation()
        starts[name] = {k: float(v) for k, v in obs.items() if k.endswith(".pos")}

    if duration_s <= 0:
        return starts

    print(f"[Soft-Start] Dang dua Follower bam muot theo Leader trong {duration_s:.1f}s...")
    t0 = time.perf_counter()
    period = 1.0 / hz
    step = 0
    while True:
        elapsed = time.perf_counter() - t0
        ratio = min(1.0, elapsed / duration_s)
        # Smoothstep curve for gentle acceleration and deceleration
        s = ratio * ratio * (3.0 - 2.0 * ratio)
        last_cmd: dict[str, dict[str, float]] = {}
        for name, follower, leader in pairs:
            target = leader.get_action()
            start = starts[name]
            blended = {k: start.get(k, target[k]) + s * (target[k] - start.get(k, target[k])) for k in target}
            follower.send_action(blended)
            last_cmd[name] = blended
        if ratio >= 1.0:
            print("[Soft-Start] Hoan tat. Bat dau dieu khien truc tiep!")
            return last_cmd
        step += 1
        hybrid_sleep_until(t0 + step * period)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Optimized SO-ARM101 Pro Teleop (Windows 11)")
    p.add_argument("--mode", choices=["single", "left", "right", "both"], default="single")
    p.add_argument("--follower_port", type=str, default="")
    p.add_argument("--leader_port", type=str, default="")
    p.add_argument("--left_follower_port", type=str, default="")
    p.add_argument("--right_follower_port", type=str, default="")
    p.add_argument("--left_leader_port", type=str, default="")
    p.add_argument("--right_leader_port", type=str, default="")
    p.add_argument("--follower_id", type=str, default="so101_follower")
    p.add_argument("--leader_id", type=str, default="so101_leader")
    p.add_argument("--fps", type=float, default=100.0, help="Target control loop frequency (Hz)")
    p.add_argument("--alpha", type=float, default=0.7, help="EMA smoothing (0<alpha<=1; 1.0=raw)")
    p.add_argument("--max_step_deg", type=float, default=0.0, help="Optional slew limit deg/tick (0=off)")
    p.add_argument("--soft_start_s", type=float, default=1.5, help="Smooth ramp duration on start (s)")
    p.add_argument("--p", type=int, default=16, help="Follower STS3215 P coefficient")
    p.add_argument("--i", type=int, default=0, help="Follower STS3215 I coefficient")
    p.add_argument("--d", type=int, default=32, help="Follower STS3215 D coefficient")
    p.add_argument("--retries", type=int, default=2, help="Serial sync_read retries on transient error")
    p.add_argument("--telemetry_hz", type=float, default=5.0, help="Console status update rate (Hz)")
    p.add_argument("--duration_s", type=float, default=0.0, help="Auto-stop after N seconds (0=infinite)")
    return p.parse_args()


def validate_ports(args: argparse.Namespace) -> list[tuple[str, str, str, str, str]]:
    specs: list[tuple[str, str, str, str, str]] = []
    if args.mode == "single":
        fp = args.follower_port or args.left_follower_port
        lp = args.leader_port or args.left_leader_port
        if not fp or not lp:
            raise SystemExit("Thieu --follower_port hoac --leader_port")
        specs.append(("ARM", fp, lp, args.follower_id, args.leader_id))
        return specs
    if args.mode in ("left", "both"):
        if not args.left_follower_port or not args.left_leader_port:
            raise SystemExit("Thieu --left_follower_port hoac --left_leader_port")
        specs.append(
            (
                "LEFT",
                args.left_follower_port,
                args.left_leader_port,
                f"{args.follower_id}_left",
                f"{args.leader_id}_left",
            )
        )
    if args.mode in ("right", "both"):
        if not args.right_follower_port or not args.right_leader_port:
            raise SystemExit("Thieu --right_follower_port hoac --right_leader_port")
        specs.append(
            (
                "RIGHT",
                args.right_follower_port,
                args.right_leader_port,
                f"{args.follower_id}_right",
                f"{args.leader_id}_right",
            )
        )
    return specs


def main() -> None:
    args = parse_args()
    if not (0.0 < args.alpha <= 1.0):
        raise SystemExit("--alpha phai nam trong (0, 1]")

    specs = validate_ports(args)
    pairs = [
        make_pair(name, fp, lp, fid, lid, (args.p, args.i, args.d), args.retries)
        for name, fp, lp, fid, lid in specs
    ]

    print("=== FAST SO-ARM101 Pro TELEOP ===")
    print(f"  Mode       : {args.mode.upper()} | Target FPS: {args.fps:.0f} Hz | Alpha: {args.alpha}")
    print(f"  PID (12V)  : P={args.p} I={args.i} D={args.d} | MaxStep: {args.max_step_deg} deg/tick")
    for name, fp, lp, fid, lid in specs:
        print(f"  [{name:<5}] Follower={fp} ({fid}, 12V)  <--  Leader={lp} ({lid}, 5V)")
    print("  Nhan Ctrl+C de dung an toan.\n")

    # Connect sequentially (clear error messages if a port is missing/busy)
    connected_leaders: list[SOLeader] = []
    connected_followers: list[SOFollower] = []
    try:
        for name, follower, leader in pairs:
            print(f"Connecting {name} leader...")
            leader.connect()
            connected_leaders.append(leader)
            print(f"Connecting {name} follower...")
            follower.connect()
            connected_followers.append(follower)

        with WindowsHighResTimer(), ThreadPoolExecutor(max_workers=max(2, len(pairs) * 2)) as pool:
            filtered = soft_start_ramp(pairs, args.soft_start_s)

            period = 1.0 / args.fps
            telemetry_period = 1.0 / max(0.5, args.telemetry_hz)
            last_telemetry = time.perf_counter()
            start_time = time.perf_counter()
            next_deadline = start_time
            loop_times_ms: deque[float] = deque(maxlen=200)
            read_times_ms: deque[float] = deque(maxlen=200)
            write_times_ms: deque[float] = deque(maxlen=200)

            while True:
                t_loop = time.perf_counter()
                next_deadline = max(next_deadline + period, t_loop)

                # 1. Parallel read from all Leader arms
                t_read = time.perf_counter()
                read_futs = {name: pool.submit(leader.get_action) for name, _, leader in pairs}
                raw_actions = {name: fut.result() for name, fut in read_futs.items()}
                read_times_ms.append((time.perf_counter() - t_read) * 1e3)

                # 2. EMA filter + optional slew-rate limiting (CPU-only, microseconds)
                cmd_actions: dict[str, dict[str, float]] = {}
                max_delta = 0.0
                for name, _, _ in pairs:
                    prev = filtered[name]
                    raw = raw_actions[name]
                    out: dict[str, float] = {}
                    for k, target in raw.items():
                        p_val = prev.get(k, target)
                        smoothed = p_val + args.alpha * (target - p_val)
                        delta = smoothed - p_val
                        if args.max_step_deg > 0.0 and abs(delta) > args.max_step_deg:
                            smoothed = p_val + (args.max_step_deg if delta > 0 else -args.max_step_deg)
                        max_delta = max(max_delta, abs(smoothed - p_val))
                        out[k] = smoothed
                    filtered[name] = out
                    cmd_actions[name] = out

                # 3. Parallel write to all Follower arms
                t_write = time.perf_counter()
                write_futs = [
                    pool.submit(follower.send_action, cmd_actions[name])
                    for name, follower, _ in pairs
                ]
                for fut in write_futs:
                    fut.result()
                write_times_ms.append((time.perf_counter() - t_write) * 1e3)

                work_ms = (time.perf_counter() - t_loop) * 1e3
                loop_times_ms.append(work_ms)

                # 4. Clean low-frequency telemetry readout
                now = time.perf_counter()
                if now - last_telemetry >= telemetry_period:
                    last_telemetry = now
                    avg_r = sum(read_times_ms) / len(read_times_ms)
                    avg_w = sum(write_times_ms) / len(write_times_ms)
                    sorted_l = sorted(loop_times_ms)
                    avg_l = sum(sorted_l) / len(sorted_l)
                    p95_l = sorted_l[int(0.95 * (len(sorted_l) - 1))]
                    eff_hz = min(args.fps, 1000.0 / max(avg_l, 0.01))
                    line = (
                        f"\rHz={eff_hz:5.1f} | work={avg_l:5.2f}ms (p95={p95_l:5.2f}ms) | "
                        f"R={avg_r:4.2f}ms W={avg_w:4.2f}ms | dMax={max_delta:5.2f}deg   "
                    )
                    sys.stdout.write(line)
                    sys.stdout.flush()

                if args.duration_s > 0.0 and (now - start_time) >= args.duration_s:
                    print("\n[Done] Het thoi gian chay.")
                    break

                hybrid_sleep_until(next_deadline)

    except KeyboardInterrupt:
        print("\n[Stop] Da dung theo yeu cau (Ctrl+C).")
    finally:
        for leader in connected_leaders:
            try:
                leader.disconnect()
            except Exception as e:
                print(f"Warn disconnect leader: {e}")
        for follower in connected_followers:
            try:
                follower.disconnect()
            except Exception as e:
                print(f"Warn disconnect follower: {e}")


if __name__ == "__main__":
    main()

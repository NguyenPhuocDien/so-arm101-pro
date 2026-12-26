"""Full STS3215 component telemetry recorder for SO-ARM101 Pro (single or bimanual).

Unlike upstream `lerobot-record` (which only logs `Present_Position`), this script
captures full servo telemetry to Parquet for grasp-force modeling, stall/anomaly
detection, and thermal/health analysis:
- High-rate (every tick): Present_Position, Present_Velocity, Present_Load, Present_Current
  (Follower only: the script owns the COM port, so it cannot run next to teleop or the UI)
- Low-rate (`--slow_hz`, default 1.0 Hz): Present_Voltage, Present_Temperature
  (keeps USB serial loop fast without sacrificing health monitoring)

Supports `--mock` for dry-run verification before hardware is plugged in.
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

JOINT_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]


def mock_sample(side: str, t: float) -> dict[str, float]:
    row: dict[str, float] = {}
    for idx, j in enumerate(JOINT_NAMES):
        p = f"{side}_{j}"
        row[f"{p}.pos_deg"] = round(float(idx * 5.0 + (t % 10.0)), 3)
        row[f"{p}.vel"] = 0.0
        row[f"{p}.load"] = 12.0 if j == "gripper" else 3.0
        row[f"{p}.current"] = 30.0 if j == "gripper" else 10.0
        row[f"{p}.voltage_v"] = 12.0
        row[f"{p}.temp_c"] = 31.0
    return row


def read_bus_safe(bus, reg: str, num_retry: int = 1) -> dict[str, float]:
    try:
        vals = bus.sync_read(reg, num_retry=num_retry)
        return {k: float(v) for k, v in vals.items()}
    except Exception:
        return {}


def main() -> None:
    parser = argparse.ArgumentParser(description="SO-ARM101 Pro Full STS3215 Telemetry Recorder")
    parser.add_argument("--mode", choices=["single", "left", "right", "both"], default="both")
    parser.add_argument("--follower_port", type=str, default="", help="Follower COM port (--mode single)")
    parser.add_argument("--left_follower_port", type=str, default="")
    parser.add_argument("--right_follower_port", type=str, default="")
    parser.add_argument("--follower_id", type=str, default="", help="Default: so101_follower (single), bimanual_follower")
    parser.add_argument("--hz", type=float, default=30.0, help="High-rate logging frequency (Hz)")
    parser.add_argument("--slow_hz", type=float, default=1.0, help="Voltage/temperature polling (Hz)")
    parser.add_argument("--duration_s", type=float, default=30.0, help="Recording duration (seconds)")
    parser.add_argument("--out", type=str, default="", help="Output .parquet path")
    parser.add_argument("--mock", action="store_true", help="Generate simulated telemetry without hardware")
    args = parser.parse_args()

    single = args.mode == "single"
    sides = ["left", "right"] if args.mode == "both" else ["follower"] if single else [args.mode]
    follower_id = args.follower_id or ("so101_follower" if single else "bimanual_follower")
    out_path = (
        Path(args.out)
        if args.out
        else Path("data") / f"telemetry_{args.mode}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.parquet"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)

    followers: dict[str, object] = {}
    if not args.mock:
        from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

        port_map = {
            "follower": args.follower_port,
            "left": args.left_follower_port,
            "right": args.right_follower_port,
        }
        for s in sides:
            if not port_map[s]:
                flag = "--follower_port" if single else f"--{s}_follower_port"
                raise SystemExit(f"Thieu {flag} (hoac dung --mock de test)")
        try:
            for s in sides:
                f = SOFollower(
                    SOFollowerRobotConfig(
                        id=follower_id if single else f"{follower_id}_{s}",
                        port=port_map[s],
                        disable_torque_on_disconnect=True,
                        use_degrees=True,
                    )
                )
                followers[s] = f
                f.connect()
        except BaseException:
            # Mot tay ket noi loi: nha torque ca nhung tay da ket noi truoc do
            for f in followers.values():
                if f.is_connected:  # type: ignore[attr-defined]
                    f.disconnect()  # type: ignore[attr-defined]
            raise

    rows: list[dict[str, float]] = []
    slow_cache: dict[str, dict[str, float]] = {s: {} for s in sides}
    period = 1.0 / max(1.0, args.hz)
    slow_period = 1.0 / max(0.1, args.slow_hz)
    t0 = time.perf_counter()
    last_slow = -1e9
    step = 0

    print(f"=== RECORDING STS3215 TELEMETRY (mock={args.mock}) ===")
    print(f"  Sides: {sides} | Rate: {args.hz:.1f} Hz | Slow(V/T): {args.slow_hz:.1f} Hz | Duration: {args.duration_s:.1f}s")
    print(f"  Output: {out_path}")

    try:
        while True:
            t = time.perf_counter() - t0
            if t >= args.duration_s:
                break

            row: dict[str, float] = {"timestamp_s": round(t, 5), "frame_index": float(step)}
            poll_slow = (t - last_slow) >= slow_period
            if poll_slow:
                last_slow = t

            for s in sides:
                if args.mock:
                    row.update(mock_sample(s, t))
                else:
                    bus = followers[s].bus  # type: ignore[attr-defined]
                    pos = read_bus_safe(bus, "Present_Position", num_retry=2)
                    vel = read_bus_safe(bus, "Present_Velocity")
                    load = read_bus_safe(bus, "Present_Load")
                    curr = read_bus_safe(bus, "Present_Current")
                    if poll_slow:
                        slow_cache[s] = {
                            "v": read_bus_safe(bus, "Present_Voltage"),
                            "t": read_bus_safe(bus, "Present_Temperature"),
                        }
                    v_map = slow_cache[s].get("v", {})
                    t_map = slow_cache[s].get("t", {})
                    for j in JOINT_NAMES:
                        p = f"{s}_{j}"
                        row[f"{p}.pos_deg"] = pos.get(j, float("nan"))
                        row[f"{p}.vel"] = vel.get(j, float("nan"))
                        row[f"{p}.load"] = load.get(j, float("nan"))
                        row[f"{p}.current"] = curr.get(j, float("nan"))
                        row[f"{p}.voltage_v"] = v_map.get(j, float("nan")) * 0.1 if j in v_map else float("nan")
                        row[f"{p}.temp_c"] = t_map.get(j, float("nan"))

            rows.append(row)
            step += 1
            rem = (t0 + step * period) - time.perf_counter()
            if rem > 0:
                time.sleep(rem)
    except KeyboardInterrupt:
        print("\n[Stop] Dung som theo Ctrl+C, dang luu du lieu...")
    finally:
        for f in followers.values():
            try:
                f.disconnect()  # type: ignore[attr-defined]
            except Exception:
                pass

    table = pa.Table.from_pylist(rows)
    pq.write_table(table, out_path, compression="zstd")
    lost = sum(1 for row in rows if any(k.endswith(".pos_deg") and v != v for k, v in row.items()))
    if lost:
        print(f"[WARN] {lost}/{len(rows)} frames khong doc duoc Present_Position (ghi NaN) - kiem tra cap/nguon!")
    print(f"[Saved] {len(rows)} frames -> {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()

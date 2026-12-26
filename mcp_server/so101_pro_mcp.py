"""Unified Bimanual MCP Server for SO-ARM101 Pro (Seeed Studio x LeRobot 0.7.2).

Combines the best ideas from:
- Tibe31/so101-mcp: strict per-joint safety limits, named safe poses, LeRobot calibration reuse
- IliaLarchenko/robot_MCP: live camera snapshot tool for multimodal AI agents

Plus upgrades specifically for SO-ARM101 Pro (2 pairs, Windows 11):
- Native bimanual support (`arm="left" | "right"`)
- Full Feetech STS3215 servo telemetry (Position, Velocity, Load, Current, Voltage, Temperature)
- Smoothstep interpolated motion (no jerky snaps on 12V Followers)
- Mock mode (`--mock`) so AI agents can test every tool before hardware is plugged in
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

CONFIG_PATH = Path(__file__).parent / "config.json"
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
JOINT_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]

mcp = MCPServer("so101_pro")


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


class MockArm:
    """Simulated SO-101 Follower arm for safe dry-run testing without hardware."""

    def __init__(self, name: str, home_pose: dict[str, float]) -> None:
        self.name = name
        self.joints = dict(home_pose)
        self.connected = True

    def get_positions(self) -> dict[str, float]:
        return dict(self.joints)

    def get_telemetry(self) -> dict[str, dict[str, float]]:
        return {
            j: {
                "position_deg": round(self.joints[j], 2),
                "velocity": 0.0,
                "load": 18.0 if j == "gripper" and self.joints[j] < 30.0 else 4.0,
                "current": 45.0 if j == "gripper" and self.joints[j] < 30.0 else 12.0,
                "voltage_v": 12.0,
                "temperature_c": 31.0,
            }
            for j in JOINT_NAMES
        }

    def set_positions(self, targets: dict[str, float]) -> None:
        self.joints.update(targets)

    def emergency_stop(self) -> None:
        pass


class RealArm:
    """Wraps LeRobot SOFollower with smooth motion & STS3215 telemetry."""

    def __init__(self, name: str, port: str, arm_id: str) -> None:
        from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

        self.name = name
        self.port = port
        self.arm_id = arm_id
        self.robot = SOFollower(
            SOFollowerRobotConfig(
                id=arm_id,
                port=port,
                disable_torque_on_disconnect=True,
                use_degrees=True,
                num_read_retries=2,
            )
        )
        self.connected = False

    def ensure_connected(self) -> None:
        if not self.connected:
            self.robot.connect()
            self.connected = True

    def get_positions(self) -> dict[str, float]:
        self.ensure_connected()
        raw = self.robot.bus.sync_read("Present_Position", num_retry=2)
        return {k: round(float(v), 2) for k, v in raw.items()}

    def get_telemetry(self) -> dict[str, dict[str, float]]:
        self.ensure_connected()
        pos = self.robot.bus.sync_read("Present_Position", num_retry=2)
        out: dict[str, dict[str, float]] = {j: {"position_deg": round(float(pos.get(j, 0.0)), 2)} for j in JOINT_NAMES}
        for reg, key, scale in [
            ("Present_Velocity", "velocity", 1.0),
            ("Present_Load", "load", 1.0),
            ("Present_Current", "current", 1.0),
            ("Present_Voltage", "voltage_v", 0.1),
            ("Present_Temperature", "temperature_c", 1.0),
        ]:
            try:
                vals = self.robot.bus.sync_read(reg, num_retry=1)
                for j in JOINT_NAMES:
                    if j in vals:
                        out[j][key] = round(float(vals[j]) * scale, 2)
            except Exception:
                # Some firmware revisions may omit optional registers; keep moving cleanly.
                pass
        return out

    def set_positions(self, targets: dict[str, float]) -> None:
        self.ensure_connected()
        self.robot.bus.sync_write("Goal_Position", targets)

    def emergency_stop(self) -> None:
        if self.connected:
            try:
                self.robot.bus.disable_torque()
            except Exception:
                pass


class ArmManager:
    def __init__(self, mock: bool = False) -> None:
        self.mock = mock
        self.cfg = load_config()
        home = self.cfg["safe_poses"]["home"]
        self.arms: dict[str, MockArm | RealArm] = {}
        for side, info in self.cfg["arms"].items():
            if mock:
                self.arms[side] = MockArm(side, home)
            elif not info["port"].startswith("COM_REPLACE_"):
                self.arms[side] = RealArm(side, info["port"], info["id"])

    def get(self, arm: str) -> MockArm | RealArm:
        key = arm.lower()
        if key not in self.arms:
            info = self.cfg["arms"].get(key)
            if info and not self.mock:
                self.arms[key] = RealArm(key, info["port"], info["id"])
                return self.arms[key]
            raise ValueError(f"Unknown arm '{arm}'. Use 'follower' (or 'left'/'right' for 2-pair).")
        return self.arms[key]

    def validate_targets(self, targets: dict[str, float]) -> dict[str, float]:
        limits = self.cfg["joint_limits_deg"]
        checked: dict[str, float] = {}
        for joint, val in targets.items():
            if joint not in JOINT_NAMES:
                raise ValueError(f"Unknown joint '{joint}'. Valid: {JOINT_NAMES}")
            lo, hi = limits[joint]
            v = float(val)
            if v < lo or v > hi:
                raise ValueError(f"Joint '{joint}' target {v:.1f} deg outside safe limits [{lo}, {hi}]")
            checked[joint] = v
        return checked

    def move_smooth(self, arm: str, targets: dict[str, float], duration_s: float | None = None) -> dict[str, Any]:
        dev = self.get(arm)
        checked = self.validate_targets(targets)
        start = dev.get_positions()
        full_goal = {j: checked.get(j, start[j]) for j in JOINT_NAMES}

        dur = float(duration_s if duration_s is not None else self.cfg["motion"]["default_duration_s"])
        hz = int(self.cfg["motion"]["control_hz"])
        if self.mock or dur <= 0:
            dev.set_positions(full_goal)
        else:
            t0 = time.perf_counter()
            period = 1.0 / hz
            step = 0
            while True:
                ratio = min(1.0, (time.perf_counter() - t0) / dur)
                s = ratio * ratio * (3.0 - 2.0 * ratio)  # smoothstep
                cmd = {j: start[j] + s * (full_goal[j] - start[j]) for j in JOINT_NAMES}
                dev.set_positions(cmd)
                if ratio >= 1.0:
                    break
                step += 1
                rem = (t0 + step * period) - time.perf_counter()
                if rem > 0:
                    time.sleep(rem)
        return {"arm": arm, "mock": self.mock, "final_positions_deg": dev.get_positions()}


MANAGER: ArmManager | None = None
STUDIO_PORT = 8787


def mgr() -> ArmManager:
    assert MANAGER is not None, "Server not initialized"
    return MANAGER


@mcp.tool()
def get_arm_status(arm: str = "follower") -> dict[str, Any]:
    """Read full STS3215 telemetry (position, velocity, load, current, voltage, temperature).

    Args:
        arm: 'follower' (default 1-pair), or 'left', 'right', 'both' (for 2-pair).
    """
    sides = ("left", "right") if arm == "both" else (arm,)
    return {
        "mock": mgr().mock,
        "arms": {s: mgr().get(s).get_telemetry() for s in sides},
    }


@mcp.tool()
def probe_pair() -> dict[str, Any]:
    """Read raw Leader and Follower servo telemetry without enabling torque or moving either arm.

    The real probe briefly opens each serial port exclusively. Run it before
    connecting the pair in Web Studio or opening a motion session.
    """
    manager = mgr()
    if manager.mock:
        return {
            "mock": True,
            "arms": {
                "leader": {"port": manager.cfg["pair"]["leader"]["port"], "joints": {}},
                "follower": {
                    "port": manager.cfg["pair"]["follower"]["port"],
                    "joints": manager.get("follower").get_telemetry(),
                },
            },
        }

    from feetech_raw_driver import FeetechRawBus

    arms: dict[str, Any] = {}
    for role, info in manager.cfg["pair"].items():
        port = info["port"]
        result: dict[str, Any] = {"port": port, "joints": {}}
        arms[role] = result
        bus = FeetechRawBus(port)
        try:
            bus.connect()
            for servo_id, joint in enumerate(JOINT_NAMES, start=1):
                result["joints"][joint] = bus.read_servo_state(servo_id)
        except OSError as exc:
            result["error"] = str(exc)
        finally:
            bus.disconnect()
    return {"mock": False, "position_reference": "raw", "arms": arms}


@mcp.tool()
def prepare_leader_handles() -> dict[str, Any]:
    """Set the configured primary and spare Leaders to manual use with torque off.

    Confirm each USB serial number before writing. Verify torque on all six
    servos and release both serial ports for Studio or LeRobot afterward.
    """
    from feetech_raw_driver import FeetechRawBus
    from serial.tools.list_ports import comports

    manager = mgr()
    leaders = (manager.cfg["pair"]["leader"], manager.cfg["spare_leader"])
    ports = {} if manager.mock else {port.device: port.serial_number for port in comports()}
    results: dict[str, Any] = {}
    for leader in leaders:
        port = leader["port"]
        if manager.mock:
            results[port] = {"torque_off": True, "torque_enabled": dict.fromkeys(JOINT_NAMES, False)}
            continue
        serial_number = leader.get("usb_serial_number")
        if not serial_number or ports.get(port) != serial_number:
            results[port] = {"torque_off": False, "error": "USB serial number does not match the configured Leader."}
            continue

        bus = FeetechRawBus(port)
        try:
            bus.connect()
            bus.disable_all_torque()
            enabled = {joint: bus.read_torque_enabled(servo_id) for servo_id, joint in enumerate(JOINT_NAMES, start=1)}
            results[port] = {"torque_off": all(state is False for state in enabled.values()), "torque_enabled": enabled}
        except OSError as exc:
            results[port] = {"torque_off": False, "error": str(exc)}
        finally:
            bus.disconnect()
    return {"mock": manager.mock, "leaders": results}


@mcp.tool()
def set_pair_teleop(enabled: bool, hardware: bool = False) -> dict[str, Any]:
    """Start or stop Leader-to-Follower teleoperation in the local Web Studio.

    Hardware mode requires both calibrated LeRobot devices already connected
    in Studio and an operator at the Leader. Use hardware=False for simulation.
    This tool leaves Studio in charge of both serial connections.
    """
    if hardware and mgr().mock:
        raise ValueError("Hardware teleop is unavailable when MCP runs with --mock.")
    connection = HTTPConnection("127.0.0.1", STUDIO_PORT, timeout=5)
    try:
        connection.request(
            "POST",
            "/api/mcp/teleop",
            body=json.dumps({"enabled": enabled, "hardware": hardware}),
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        raw = response.read()
    except (OSError, HTTPException) as exc:
        raise RuntimeError(f"Could not reach Web Studio on port {STUDIO_PORT}: {exc}") from exc
    finally:
        connection.close()
    try:
        status = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError(f"Web Studio returned an invalid response (HTTP {response.status}).") from exc
    if response.status != 200:
        raise RuntimeError(status.get("error", f"Web Studio returned HTTP {response.status}."))
    return status


@mcp.tool()
def list_safe_poses() -> dict[str, dict[str, float]]:
    """List predefined named safe poses loaded from config.json."""
    return mgr().cfg["safe_poses"]


@mcp.tool()
def move_to_pose(arm: str, pose_name: str, duration_s: float = 1.2) -> dict[str, Any]:
    """Smoothly move an arm ('left' or 'right') to a named safe pose."""
    poses = mgr().cfg["safe_poses"]
    if pose_name not in poses:
        raise ValueError(f"Unknown pose '{pose_name}'. Available: {list(poses)}")
    return mgr().move_smooth(arm, poses[pose_name], duration_s=duration_s)


@mcp.tool()
def move_joints_smooth(arm: str, targets: dict[str, float], duration_s: float = 1.0) -> dict[str, Any]:
    """Smoothly move specified joints (degrees) on 'left' or 'right' with strict safety limit checks."""
    return mgr().move_smooth(arm, targets, duration_s=duration_s)


@mcp.tool()
def move_joint_by(arm: str, joint: str, delta_degrees: float, duration_s: float = 0.6) -> dict[str, Any]:
    """Adjust a single joint relative to its current position (degrees)."""
    curr = mgr().get(arm).get_positions()
    if joint not in curr:
        raise ValueError(f"Unknown joint '{joint}'. Valid: {JOINT_NAMES}")
    return mgr().move_smooth(arm, {joint: curr[joint] + float(delta_degrees)}, duration_s=duration_s)


@mcp.tool()
def set_gripper(arm: str, open_percent: float, duration_s: float = 0.5) -> dict[str, Any]:
    """Open/close gripper (0=closed, 100=open) and report resulting load/current to verify grasp."""
    pct = max(0.0, min(100.0, float(open_percent)))
    res = mgr().move_smooth(arm, {"gripper": pct}, duration_s=duration_s)
    tel = mgr().get(arm).get_telemetry().get("gripper", {})
    res["gripper_telemetry"] = tel
    return res


@mcp.tool()
def capture_camera(camera_name: str = "overview") -> dict[str, Any]:
    """Capture a live JPEG frame from a configured USB camera for vision-based reasoning."""
    cams = mgr().cfg["cameras"]
    if camera_name not in cams:
        raise ValueError(f"Unknown camera '{camera_name}'. Available: {list(cams)}")
    if mgr().mock:
        return {"camera": camera_name, "mock": True, "note": "Mock mode — plug in camera and run without --mock."}

    import cv2  # imported lazily

    idx = cams[camera_name]
    cap = cv2.VideoCapture(idx)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open camera '{camera_name}' (index {idx})")
    try:
        # Flush stale buffered frame
        for _ in range(3):
            cap.grab()
        ok, frame = cap.read()
        if not ok or frame is None:
            raise RuntimeError(f"Failed to read frame from camera '{camera_name}'")
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            raise RuntimeError("Failed to encode JPEG frame")
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")
        return {
            "camera": camera_name,
            "width": int(frame.shape[1]),
            "height": int(frame.shape[0]),
            "mime_type": "image/jpeg",
            "image_base64": b64,
        }
    finally:
        cap.release()


@mcp.tool()
def emergency_stop(arm: str = "all") -> dict[str, Any]:
    """Immediately disable motor torque on 'follower', 'left', 'right', or 'all' connected arms."""
    sides = tuple(mgr().arms.keys()) if arm in ("all", "both") else (arm,)
    for s in sides:
        mgr().get(s).emergency_stop()
    return {"stopped": list(sides), "mock": mgr().mock}


def main() -> None:
    global MANAGER, STUDIO_PORT
    parser = argparse.ArgumentParser(description="SO-ARM101 Pro Bimanual MCP Server")
    parser.add_argument("--mock", action="store_true", help="Run with simulated arms (no hardware required)")
    parser.add_argument("--studio-port", type=int, default=STUDIO_PORT, help="Local Web Studio port for teleop")
    args = parser.parse_args()
    STUDIO_PORT = args.studio_port
    MANAGER = ArmManager(mock=args.mock)
    print(f"[so101_pro_mcp] Starting (mock={args.mock})...", file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

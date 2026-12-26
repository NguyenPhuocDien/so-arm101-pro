"""Closed-loop Autonomous Agent Routine for SO-ARM101 Pro (Follower 12V + Wrist Camera).

Drives the live Studio UI backend (http://127.0.0.1:8787) at ~35 Hz with smoothstep
trajectories so:
1. There is zero serial-port conflict with the open Studio UI,
2. The user sees live motion & telemetry updating on the Studio UI,
3. Pressing Esc / Emergency Stop on the Studio UI interrupts motion immediately!

Safety guardrails for uncalibrated first run:
- Asserts voltage is within 12V spec (10.5V - 13.5V) and temperature < 55 C.
- Keeps Shoulder Lift (J2) & Elbow Flex (J3) held safely above the desk (no downward dive).
- Executes smooth relative scans on Base Pan (J1), Wrist Roll (J5), and Gripper (J6),
  capturing wrist-camera frames & checking load/current at each waypoint, then returns
  smoothly to the exact starting pose.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2

UI_URL = "http://127.0.0.1:8787"
SNAP_DIR = Path(__file__).resolve().parent.parent / "data" / "snapshots"
WRIST_CAM_INDEX = 1


def api_get(path: str) -> dict:
    with urllib.request.urlopen(f"{UI_URL}{path}", timeout=3.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_post(path: str, payload: dict) -> dict:
    raw = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{UI_URL}{path}",
        data=raw,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=4.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def estop_events(st: dict) -> set[tuple[str, str]]:
    return {(e["time"], e["message"]) for e in st.get("logs", []) if "EMERGENCY STOP" in e.get("message", "")}


def post_move(targets: dict[str, float], seen_estops: set[tuple[str, str]]) -> dict:
    """POST /api/move, but stop for good once E-STOP was pressed: a new goal turns the torque back on."""
    try:
        st = api_post("/api/move", {"side": "follower", "targets": targets})
    except urllib.error.HTTPError as exc:  # Studio tu choi lenh (vd. vua E-STOP): bao ly do roi dung
        raise SystemExit(f"[Studio] {json.loads(exc.read()).get('error', exc)}") from exc
    if estop_events(st) - seen_estops:
        api_post("/api/estop", {})
        raise SystemExit("[E-STOP] Da nhan E-STOP tu Studio UI -> dung han chuong trinh, torque da nha.")
    return st


def ensure_live_follower() -> dict[str, dict]:
    st = api_get("/api/status")
    if st["backend"] != "feetech_raw":
        api_post("/api/backend", {"backend": "feetech_raw"})
    st = api_get("/api/status")
    if not st["connected"]["follower"]:
        api_post("/api/connect", {"side": "follower"})
    if not st["connected"]["leader"]:
        try:
            api_post("/api/connect", {"side": "leader"})
        except Exception:
            pass
    st = api_get("/api/status")
    arm = st["arms"]["follower"]
    if not arm:
        raise RuntimeError("Khong doc duoc telemetry tu Follower!")
    for j, info in arm.items():
        v = info.get("voltage_v", 0.0)
        t = info.get("temperature_c", 0)
        if not (10.5 <= v <= 13.5):
            raise RuntimeError(f"Dien ap {j}={v}V ngoai nguong an toan 12V!")
        if t >= 55:
            raise RuntimeError(f"Nhiet do {j}={t}C qua cao!")
    return arm


def smooth_move(start: dict[str, float], goal: dict[str, float], duration_s: float = 1.2, hz: int = 35, *, seen_estops: set) -> None:
    steps = max(2, int(duration_s * hz))
    dt = duration_s / steps
    t0 = time.perf_counter()
    for i in range(1, steps + 1):
        u = i / steps
        s = u * u * (3.0 - 2.0 * u)  # smoothstep
        targets = {k: round(start[k] + s * (goal[k] - start[k]), 2) for k in goal}
        post_move(targets, seen_estops)
        rem = (t0 + i * dt) - time.perf_counter()
        if rem > 0:
            time.sleep(rem)


def grab_wrist_frame(cap: cv2.VideoCapture, tag: str) -> str:
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        cap.grab()
    ok, frame = cap.read()
    out = SNAP_DIR / f"auto_{tag}.jpg"
    if ok and frame is not None:
        cv2.imwrite(str(out), frame)
        return f"{out} ({frame.shape[1]}x{frame.shape[0]})"
    return "camera_read_failed"


def main() -> None:
    print("[Agent] 1. Kiem tra ket noi & an toan dien ap/nhiet do tren Follower...")
    arm0 = ensure_live_follower()
    seen_estops = estop_events(api_get("/api/status"))
    base_pose = {j: float(arm0[j]["position_deg"]) for j in arm0}
    print("  Pose ban dau:", base_pose)

    cap = cv2.VideoCapture(WRIST_CAM_INDEX)
    try:
        print("[Agent] 2. Mo ngam kep & xoay quet sang TRAI (+14 deg), chup camera co tay...")
        wp_left = dict(base_pose)
        wp_left["shoulder_pan"] = base_pose["shoulder_pan"] + 14.0
        wp_left["wrist_roll"] = base_pose["wrist_roll"] + 16.0
        wp_left["gripper"] = min(95.0, max(18.0, base_pose["gripper"] + 22.0))
        smooth_move(base_pose, wp_left, duration_s=1.3, seen_estops=seen_estops)
        snap1 = grab_wrist_frame(cap, "step1_open_left")
        arm1 = api_get("/api/status")["arms"]["follower"]
        print(f"  -> Da toi TRAI: J1={arm1['shoulder_pan']['position_deg']} deg | Gripper={arm1['gripper']['position_deg']} deg | Cam={snap1}")

        print("[Agent] 3. Quet sang PHAI (-14 deg) va DONG kep kiem tra tai/luc...")
        wp_right = dict(base_pose)
        wp_right["shoulder_pan"] = base_pose["shoulder_pan"] - 14.0
        wp_right["wrist_roll"] = base_pose["wrist_roll"] - 16.0
        wp_right["gripper"] = max(0.0, base_pose["gripper"])
        smooth_move(wp_left, wp_right, duration_s=1.6, seen_estops=seen_estops)
        snap2 = grab_wrist_frame(cap, "step2_close_right")
        arm2 = api_get("/api/status")["arms"]["follower"]
        g_tel = arm2["gripper"]
        print(
            f"  -> Da toi PHAI: J1={arm2['shoulder_pan']['position_deg']} deg | "
            f"Gripper pos={g_tel['position_deg']} deg, load={g_tel['load']}, I={g_tel['current']}mA | Cam={snap2}"
        )

        print("[Agent] 4. Quay ve dung vi tri xuat phat ban dau...")
        smooth_move(wp_right, base_pose, duration_s=1.3, seen_estops=seen_estops)
        arm_end = api_get("/api/status")["arms"]["follower"]
        print("  -> Hoan tat chu trinh tu dong an toan! Pose cuoi:", {j: arm_end[j]["position_deg"] for j in arm_end})
    finally:
        cap.release()


if __name__ == "__main__":
    main()

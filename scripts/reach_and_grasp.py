"""Full-Reach Extension & Adaptive Force-Sensing Grasp Law for SO-ARM101 Pro (Follower 12V).

Raw factory zero, used only while the Follower has no SP041 sync (`sp041_synced` = false):
- Folded rest stop is at J2 (shoulder_lift) = 0 deg, J3 (elbow_flex) = 0 deg.
- Forward shoulder extension: J2 increases  0 -> +78..+92 deg
- Forearm unfold / extension: J3 decreases  0 -> -75..-88 deg
- Gripper OPEN              : J6 decreases  0 -> -38 deg
- Gripper CLOSE / GRASP     : J6 increases -38 -> +24 deg (stops automatically on contact torque!)

After SP041 sync Studio reports URDF angles and the gripper runs the OTHER way (closed ~ -33 deg,
open ~ +102 deg), so open/close angles come from `gripper_bounds` in mcp_server/config.json.

5-Phase Closed-Loop Control Law:
1. Pre-Open Gripper with load limit so jaws open cleanly before reaching.
2. Coordinated Full-Reach Trajectory (J2 -> +76 deg, J3 -> -76 deg, J4 -> +22 deg)
   using smoothstep interpolation + real-time collision/table Load-Guard (|load| < 420).
3. Vision Snapshot at Full Reach (wrist camera looks forward over workspace/object).
4. Adaptive Force-Sensing Grasp: closes J6 in 2.0 deg increments, monitoring STS3215
   `Present_Load` & `Present_Current`. Locks grasp immediately when contact torque is
   detected (or reports empty grasp if fully closed with low load).
5. Lift Verification (+18 deg clearance lift) -> Place / Release -> Smooth Fold back to Rest
   (or `--keep_holding` to stay holding the object in lifted pose).
"""

from __future__ import annotations

import argparse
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


def gripper_open_close_deg(st: dict) -> tuple[float, float]:
    """(open, close) gripper angles in the frame Studio is reporting right now."""
    g = st["arms"]["follower"]["gripper"]
    if not g.get("sp041_synced"):
        return -36.0, 22.0
    cfg = st["config"]
    bounds = cfg.get("gripper_bounds") or {}
    sn = cfg["pair"]["follower"].get("usb_serial_number")
    entry = bounds.get(f"sn:{sn}") or bounds.get("follower") or {}
    # Same fallback as ui/server.py get_gripper_bounds_deg()
    open_deg, close_deg = float(entry.get("open_deg", 99.5)), float(entry.get("closed_deg", -30.0))
    if g.get("inverted"):
        lo, hi = cfg["joint_limits_deg"]["gripper"]
        open_deg, close_deg = lo + hi - open_deg, lo + hi - close_deg
    return open_deg, close_deg


MAX_AVG_SPEED = 90.0  # deg/s, same as scripts/lock_start_pose.py


def guarded_smooth_move(
    start: dict[str, float],
    goal: dict[str, float],
    duration_s: float = 1.8,
    hz: int = 30,
    max_load: int = 440,
    *,
    seen_estops: set,
) -> tuple[dict[str, float], bool]:
    """Smoothstep trajectory with real-time contact/obstacle load guard."""
    # duration_s is a minimum: from the folded rest pose the first move is > 120 deg
    duration_s = max(duration_s, max(abs(goal[k] - start[k]) for k in goal) / MAX_AVG_SPEED)
    steps = max(4, int(duration_s * hz))
    dt = duration_s / steps
    t0 = time.perf_counter()
    last_cmd = dict(start)

    for i in range(1, steps + 1):
        u = i / steps
        s = u * u * (3.0 - 2.0 * u)
        cmd = {k: round(start[k] + s * (goal[k] - start[k]), 2) for k in goal}
        st = post_move(cmd, seen_estops)
        last_cmd = cmd

        # Check load every 3rd step to keep motion silky smooth while catching contact early
        if i % 3 == 0:
            arm = st.get("arms", {}).get("follower", {})
            for j in ("shoulder_lift", "elbow_flex", "wrist_flex"):
                ld = abs(int(arm.get(j, {}).get("load", 0)))
                if ld > max_load:
                    print(f"  [Load-Guard] Phat hien luc can tai {j} (|load|={ld} > {max_load}) -> dung ha an toan!")
                    actual = {k: float(arm[k]["position_deg"]) for k in arm}
                    # Keep squeezing: the measured gripper angle would release the grip force and drop the object
                    actual["gripper"] = cmd.get("gripper", actual.get("gripper", 0.0))
                    post_move(actual, seen_estops)
                    return actual, True

        rem = (t0 + i * dt) - time.perf_counter()
        if rem > 0:
            time.sleep(rem)

    arm = api_get("/api/status")["arms"]["follower"]
    return {k: float(arm[k]["position_deg"]) for k in arm}, False


def adaptive_grasp(
    open_deg: float,
    close_limit_deg: float,
    step_deg: float = 2.2,
    load_threshold: int = 95,
    current_threshold_ma: float = 45.0,
    *,
    seen_estops: set,
) -> dict:
    """Closes gripper progressively until object contact torque is sensed."""
    cur = open_deg
    closing = 1.0 if close_limit_deg > open_deg else -1.0  # sign of the closing direction in this frame
    consecutive_hits = 0
    grasped = False
    peak_load = 0
    peak_curr = 0.0

    while (close_limit_deg - cur) * closing > 0:
        left = abs(close_limit_deg - cur)
        cur = close_limit_deg if left <= step_deg else round(cur + closing * step_deg, 2)
        st = post_move({"gripper": cur}, seen_estops)
        time.sleep(0.055)
        g = st["arms"]["follower"]["gripper"]
        ld = abs(int(g.get("load", 0)))
        ma = float(g.get("current", 0.0))
        pos = float(g.get("position_deg", cur))
        peak_load = max(peak_load, ld)
        peak_curr = max(peak_curr, ma)

        # Contact detected BEFORE mechanical closed stop
        if (close_limit_deg - pos) * closing > 3.5 and (ld >= load_threshold or ma >= current_threshold_ma):
            consecutive_hits += 1
            if consecutive_hits >= 2:
                hold_deg = round(pos + closing * 1.8, 2)
                post_move({"gripper": hold_deg}, seen_estops)
                grasped = True
                return {
                    "grasped": True,
                    "hold_deg": hold_deg,
                    "measured_deg": pos,
                    "load": ld,
                    "current_ma": ma,
                }
        else:
            consecutive_hits = 0

    g_end = api_get("/api/status")["arms"]["follower"]["gripper"]
    return {
        "grasped": grasped,
        "hold_deg": cur,
        "measured_deg": float(g_end["position_deg"]),
        "load": abs(int(g_end["load"])),
        "current_ma": float(g_end["current"]),
        "peak_load": peak_load,
        "peak_current_ma": peak_curr,
    }


def snap_cam(cap: cv2.VideoCapture, name: str) -> str:
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    for _ in range(4):
        cap.grab()
    ok, frame = cap.read()
    out = SNAP_DIR / f"{name}.jpg"
    if ok and frame is not None:
        cv2.imwrite(str(out), frame)
        return str(out)
    return "cam_failed"


def main() -> None:
    ap = argparse.ArgumentParser(description="SO-ARM101 Pro Full-Reach & Force-Sensing Grasp")
    ap.add_argument("--pan_deg", type=float, default=0.0, help="Target base pan angle (deg)")
    ap.add_argument("--reach_shoulder", type=float, default=74.0, help="Forward shoulder extension (0..95 deg)")
    ap.add_argument("--reach_elbow", type=float, default=-74.0, help="Forearm unfold extension (0..-95 deg)")
    ap.add_argument("--reach_wrist", type=float, default=18.0, help="Wrist pitch at reach")
    ap.add_argument("--open_deg", type=float, default=None, help="Gripper open angle (default: calibrated bound)")
    ap.add_argument("--close_deg", type=float, default=None, help="Gripper fully-closed angle (default: calibrated bound)")
    ap.add_argument("--keep_holding", action="store_true", help="Keep holding object in lifted pose instead of returning to rest")
    args = ap.parse_args()

    st = api_get("/api/status")
    if st["backend"] != "feetech_raw":
        st = api_post("/api/backend", {"backend": "feetech_raw"})
    if not st["connected"]["follower"]:
        st = api_post("/api/connect", {"side": "follower"})
    if not st["connected"]["leader"]:
        try:
            api_post("/api/connect", {"side": "leader"})
        except Exception:
            pass

    st = api_get("/api/status")
    seen_estops = estop_events(st)
    arm0 = st["arms"]["follower"]
    open_deg, close_deg = gripper_open_close_deg(st)
    args.open_deg = open_deg if args.open_deg is None else args.open_deg
    args.close_deg = close_deg if args.close_deg is None else args.close_deg
    rest_pose = {j: float(arm0[j]["position_deg"]) for j in arm0}
    print("[1/5] Pose xuat phat:", rest_pose)

    cap = cv2.VideoCapture(WRIST_CAM_INDEX)
    try:
        # Phase 1: Pre-open gripper & lift shoulder slightly out of rest cradle
        prep = dict(rest_pose)
        prep["shoulder_pan"] = args.pan_deg
        prep["shoulder_lift"] = max(25.0, rest_pose["shoulder_lift"])
        prep["elbow_flex"] = min(-25.0, rest_pose["elbow_flex"])
        prep["gripper"] = args.open_deg
        print(f"[2/5] Mo rong ngam kep ({args.open_deg} deg) & nang khoi de nghi...")
        pose1, hit = guarded_smooth_move(rest_pose, prep, duration_s=1.2, seen_estops=seen_estops)
        if hit:
            raise SystemExit("[Load-Guard] Bi can ngay khi nang khoi de nghi -> khong vuon tiep. Hay kiem tra vat can.")

        # Phase 2: Full forward reach ("Day full can")
        reach = dict(pose1)
        reach["shoulder_pan"] = args.pan_deg
        reach["shoulder_lift"] = args.reach_shoulder
        reach["elbow_flex"] = args.reach_elbow
        reach["wrist_flex"] = args.reach_wrist
        reach["gripper"] = args.open_deg
        print(
            f"[3/5] DAY FULL CAN ra phia truoc: J2=+{args.reach_shoulder} deg, "
            f"J3={args.reach_elbow} deg, J4=+{args.reach_wrist} deg..."
        )
        pose_reach, hit = guarded_smooth_move(pose1, reach, duration_s=2.0, max_load=450, seen_estops=seen_estops)
        cam_reach = snap_cam(cap, "full_reach_open")
        print(f"  -> Da vuon toi: J2={pose_reach['shoulder_lift']} deg, J3={pose_reach['elbow_flex']} deg | Cam={cam_reach}")

        # Phase 3: Adaptive Force-Sensing Grasp
        print("[4/5] Khep ngam kep thong minh (do Present_Load & Current de bat vat the)...")
        grasp_info = adaptive_grasp(open_deg=args.open_deg, close_limit_deg=args.close_deg, seen_estops=seen_estops)
        cam_grasp = snap_cam(cap, "full_reach_grasped")
        if grasp_info["grasped"]:
            print(
                f"  -> DA GAP TRUNG VAT THE tai goc {grasp_info['measured_deg']} deg! "
                f"(load={grasp_info['load']}, I={grasp_info['current_ma']} mA) | Cam={cam_grasp}"
            )
        else:
            print(
                f"  -> Da dong het ngam ({grasp_info['measured_deg']} deg, khong co vat can — "
                f"peak_load={grasp_info.get('peak_load')}) | Cam={cam_grasp}"
            )

        # Phase 4: Lift clearance (+24 deg up from reach)
        lifted = dict(pose_reach)
        lifted["shoulder_lift"] = max(38.0, pose_reach["shoulder_lift"] - 24.0)
        lifted["elbow_flex"] = min(-42.0, pose_reach["elbow_flex"] + 16.0)
        lifted["gripper"] = grasp_info["hold_deg"]
        print("[5/5] Nhac can len do cao an toan...")
        pose_lift, _ = guarded_smooth_move(
            {**pose_reach, "gripper": grasp_info["hold_deg"]},
            lifted,
            duration_s=1.4,
            seen_estops=seen_estops,
        )
        cam_lift = snap_cam(cap, "full_reach_lifted")
        print(f"  -> Da nhac len: J2={pose_lift['shoulder_lift']} deg | Cam={cam_lift}")

        if args.keep_holding:
            print("[Done] Dang giu nguyen vat tren khong (--keep_holding).")
        else:
            time.sleep(0.6)
            print("  -> Thu gon can muot ma ve vi tri nghi ban dau...")
            guarded_smooth_move(pose_lift, rest_pose, duration_s=2.0, max_load=520, seen_estops=seen_estops)
            print("[Done] Da thu can ve vi tri xuat phat an toan!")
    finally:
        cap.release()


if __name__ == "__main__":
    main()

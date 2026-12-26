"""Đọc và ghi config/arms.json."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from so101.arm import JOINT_NAMES
from so101.paths import ARM_CONFIG

CONFIG_PATH = ARM_CONFIG


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    if "pair" not in cfg:
        cfg["pair"] = {
            "follower": {"port": "COM_REPLACE_FOLLOWER", "id": "so101_follower", "nominal_voltage_v": 12.0},
            "leader": {"port": "COM_REPLACE_LEADER", "id": "so101_leader", "nominal_voltage_v": 5.0},
        }
    inv = cfg.setdefault("joint_invert", {})
    for r in ("follower", "leader"):
        r_map = inv.setdefault(r, {})
        for j in JOINT_NAMES:
            r_map.setdefault(j, False)
    # Ensure gripper software limit never blocks true mechanical jaw closure (~ -33 deg on SO-101 Follower)
    cfg.setdefault("arms", {}).setdefault(
        "follower", {"port": cfg["pair"]["follower"]["port"], "id": cfg["pair"]["follower"]["id"]}
    )
    g_lim = cfg.setdefault("joint_limits_deg", {}).get("gripper", [-36.0, 105.0])
    cfg["joint_limits_deg"]["gripper"] = [min(-36.0, float(g_lim[0])), max(105.0, float(g_lim[1]))]
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_PATH.parent, delete=False) as f:
        pending = Path(f.name)
        try:
            json.dump(cfg, f, indent=2)
            f.close()
            pending.replace(CONFIG_PATH)
        finally:
            pending.unlink(missing_ok=True)

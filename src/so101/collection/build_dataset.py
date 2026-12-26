"""Lọc và gộp mọi buổi thu của một việc thành MỘT dataset để huấn luyện. Data gốc trong data/raw không bị sửa.

    .\\.venv-ai\\Scripts\\python.exe -m so101.collection.build_dataset pick_cube
    ... --sources leader          chỉ lấy lượt do người điều khiển
    ... --include-flagged         lấy cả lượt bị máy cảnh báo chất lượng

Mặc định chỉ lấy lượt được gắn nhãn thành công và không bị cảnh báo.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from so101.collection.common import RAW_DIR, READY_DIR, SIM_RAW_DIR, read_json, use_utf8_console, write_json


class BuildError(RuntimeError):
    pass


def read_labels(session: Path) -> list[dict[str, Any]]:
    path = session / "labels.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def reject_reason(label: dict[str, Any], sources: list[str], include_flagged: bool) -> str | None:
    if not label["success"]:
        return "thất bại"
    if label["source"] not in sources:
        return f"nguồn {label['source']}"
    if label["problems"] and not include_flagged:
        return "bị cảnh báo chất lượng"
    return None


def build(raw_dir: Path, task_id: str, sources: list[str], include_flagged: bool) -> Path:
    from lerobot.datasets import LeRobotDataset
    from lerobot.datasets.dataset_tools import delete_episodes, merge_datasets

    chosen: list[tuple[Path, list[dict[str, Any]]]] = []
    skipped: Counter[str] = Counter()
    for session in sorted((raw_dir / task_id).glob("*")):
        kept = []
        for label in read_labels(session):
            reason = reject_reason(label, sources, include_flagged)
            if reason:
                skipped[reason] += 1
            else:
                kept.append(label)
        if kept:
            chosen.append((session, kept))
    for reason, count in skipped.items():
        print(f"  bỏ {count} lượt: {reason}")
    if not chosen:
        raise BuildError(f"Không có lượt nào dùng được cho việc '{task_id}'")

    sessions = {path: read_json(path / "session.json") for path, _ in chosen}
    calibrations = {info["calibration_id"] for info in sessions.values()}
    if len(calibrations) > 1:
        detail = "\n".join(f"  {path.name}: calib {info['calibration_id']}" for path, info in sessions.items())
        raise BuildError(
            "Các buổi thu dùng calib khác nhau, cùng một góc khớp mang nghĩa khác nhau nên không gộp được:\n" + detail
        )

    name = f"{task_id}{'_sim' if raw_dir == SIM_RAW_DIR else ''}_{datetime.now():%Y%m%d_%H%M%S}"
    output = READY_DIR / name
    READY_DIR.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="build_", dir=READY_DIR))
    try:
        parts = []
        for number, (session, kept) in enumerate(chosen):
            dataset = LeRobotDataset(f"local/{task_id}", root=session / "lerobot")
            keep = {label["episode_index"] for label in kept}
            drop = [index for index in range(dataset.num_episodes) if index not in keep]
            if drop:
                dataset = delete_episodes(dataset, drop, output_dir=work / str(number), repo_id=f"local/{task_id}")
            parts.append(dataset)
        merged = merge_datasets(parts, f"local/{name}", output_dir=output)

        # Nối nhãn với lượt qua uid nằm trong từng khung hình, vì số thứ tự lượt đã đổi sau khi lọc.
        columns = merged.hf_dataset.with_format("numpy")
        episodes, uids = np.asarray(columns["episode_index"][:]), np.asarray(columns["info.episode_uid"][:])
        by_uid = {label["uid"]: label | {"session": session.name} for session, kept in chosen for label in kept}
        labels = []
        for episode in range(merged.num_episodes):
            found = set(uids[episodes == episode].tolist())
            if len(found) != 1 or (uid := found.pop()) not in by_uid:
                raise BuildError(f"Lượt {episode} trong dataset gộp không khớp nhãn nào")
            labels.append(by_uid.pop(uid) | {"episode_index": episode})
        if by_uid:
            raise BuildError(f"Dataset gộp thiếu {len(by_uid)} lượt")
        (output / "labels.jsonl").write_text(
            "".join(json.dumps(label, ensure_ascii=False) + "\n" for label in labels), encoding="utf-8"
        )
        write_json(
            output / "manifest.json",
            {
                "task_id": task_id,
                "built_at": datetime.now().isoformat(timespec="seconds"),
                "sources": sources,
                "include_flagged": include_flagged,
                "skipped": dict(skipped),
                "calibration_id": calibrations.pop(),
                "sessions": [path.name for path, _ in chosen],
                "episodes_per_position": dict(Counter(str(label["position"]) for label in labels)),
            },
        )
    except BaseException:
        shutil.rmtree(output, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"  {len(labels)} lượt, {merged.num_frames} khung hình từ {len(chosen)} buổi thu")
    return output


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Gộp data thành dataset huấn luyện")
    parser.add_argument("task_id")
    parser.add_argument("--sources", nargs="+", default=["leader", "agent"], choices=["leader", "agent"])
    parser.add_argument("--include-flagged", action="store_true")
    parser.add_argument("--sim", action="store_true", help="dùng data mô phỏng")
    options = parser.parse_args()
    try:
        output = build(SIM_RAW_DIR if options.sim else RAW_DIR, options.task_id, options.sources, options.include_flagged)
    except BuildError as error:
        print(f"[LỖI] {error}")
        return 1
    print(f"Xong: {output}\nBước tiếp:")
    for script in ("check_dataset", "train_act"):
        print(f"  .\\.venv-ai\\Scripts\\python.exe -m so101.collection.{script} {output.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

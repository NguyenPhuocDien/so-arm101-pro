"""Huấn luyện ACT trên dataset trong data/ready, cỡ vừa với GPU 6 GB.

    .\\.venv-ai\\Scripts\\python.exe -m so101.collection.train_act TEN_DATASET [--steps 100000] [--batch-size 8]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime

from so101.collection.common import MODELS_DIR, READY_DIR, use_utf8_console


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Huấn luyện ACT")
    parser.add_argument("dataset", help="tên trong data/ready")
    parser.add_argument("--steps", type=int, default=100_000)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    options = parser.parse_args()
    root = READY_DIR / options.dataset
    if not (root / "meta" / "info.json").is_file():
        parser.error(f"Không có dataset {root}")

    output = MODELS_DIR / f"act_{options.dataset}_{datetime.now():%Y%m%d_%H%M%S}"
    # Giữ lại 10% số lượt (nguyên lượt, không lẫn frame) để đo loss trên dữ liệu mô hình chưa thấy.
    checkpoint_every = max(1, min(10_000, options.steps))
    command = [
        sys.executable, "-m", "lerobot.scripts.lerobot_train",
        f"--dataset.repo_id=local/{options.dataset}",
        f"--dataset.root={root}",
        "--dataset.eval_split=0.1",
        f"--eval_steps={checkpoint_every}",
        "--policy.type=act",
        "--policy.device=cuda",
        "--policy.push_to_hub=false",
        f"--output_dir={output}",
        f"--steps={options.steps}",
        f"--batch_size={options.batch_size}",
        f"--num_workers={options.workers}",
        f"--save_freq={checkpoint_every}",
        "--trackio.enable=false",
    ]
    print(f"Model lưu ở {output}")
    return subprocess.run(command).returncode


if __name__ == "__main__":
    raise SystemExit(main())

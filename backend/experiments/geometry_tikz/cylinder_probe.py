"""원기둥 한 장으로 진행하는 GeoTikzBridge 진단."""
import argparse
import copy
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import common

SAMPLE_ID = "solid_07"
STEPS = 30


def one_sample_manifest():
    manifest = copy.deepcopy(common.read_manifest())
    rows = [
        row for row in manifest["samples"]
        if row["id"] == SAMPLE_ID
    ]
    if len(rows) != 1 or rows[0]["split"] != "train":
        raise ValueError("학습용 solid_07 한 장이 필요합니다.")

    manifest["samples"] = rows
    manifest["smoke_ids"] = [SAMPLE_ID]
    manifest["purpose"] = "One-image memorization diagnostic"
    manifest["split_policy"] = "Existing training sample only"
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "train", "compare"])
    parser.add_argument("--checkpoint", type=Path)
    args = parser.parse_args()

    if args.action == "compare" and args.checkpoint is None:
        parser.error("compare에는 --checkpoint가 필요합니다.")
    if args.action != "compare" and args.checkpoint is not None:
        parser.error("--checkpoint는 compare에서만 사용합니다.")

    manifest = one_sample_manifest()

    if args.action == "check":
        row = manifest["samples"][0]
        print(json.dumps({
            "sample_id": row["id"],
            "image": row["image"],
            "label": row["label"],
            "training_sample_count": 1,
            "planned_steps": STEPS,
            "training_executed": False,
        }, ensure_ascii=False, indent=2))
        return

    if args.action == "train":
        entry = importlib.import_module("train")
        stamp = datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S_%fZ"
        )
        run = (
            common.ROOT / ".venv/geometry-tikz-runs"
            / ("geotikzbridge_cylinder_probe_" + stamp)
        )
        command = [
            "--model", "geotikzbridge",
            "--stage", "pilot",
            "--steps", str(STEPS),
            "--run-dir", str(run),
        ]
    else:
        entry = importlib.import_module("compare")
        command = [
            "--checkpoint", str(args.checkpoint.resolve()),
            "--split", "train",
        ]

    # 기존 파일을 수정하지 않고 실행 중 데이터 목록만 제한합니다.
    entry.read_manifest = one_sample_manifest
    sys.argv = [str(Path(entry.__file__).resolve())] + command
    entry.main()


if __name__ == "__main__":
    main()

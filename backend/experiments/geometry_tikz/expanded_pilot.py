"""Prepare/check the v2 dataset, or explicitly train/compare a bounded pilot."""
import argparse
import copy
import csv
import html
import importlib
import io
import json
import os
import shutil
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import common
from expanded_targets import SOURCES, reference_code

DATA = common.ROOT / "data/finetune/experiments/geometry_tikz_v2"
STEPS = 480
CHECKPOINT_EVERY = 80
DEFAULT_SOURCE = (
    common.ROOT.parents[2] / "Desktop/수업/랭체인/최종프로젝트/data/InputData/파인튜닝 작업"
)


def read_v2_manifest():
    manifest = common.read_manifest(DATA / "manifest.json")
    base = common.read_manifest()
    if common.sha256(common.DATA / "manifest.json") != manifest["base_manifest_sha256"]:
        raise ValueError("The v1 manifest changed. Review the v2 preparation first.")
    old = {r["id"]: r for r in base["samples"]}
    current = {r["id"]: r for r in manifest["samples"]}
    if len(current) != len(manifest["samples"]):
        raise ValueError("Duplicate sample IDs")
    expected = set(old) | {row[0] for row in SOURCES}
    if set(current) != expected:
        raise ValueError("Expected the original 13 and exactly 10 additional samples")
    for sid, row in old.items():
        for key in ("split", "group_id", "image_sha256", "label_sha256"):
            if current[sid][key] != row[key]:
                raise ValueError(f"Original split/group/data changed: {sid}/{key}")
    if Counter(r["split"] for r in current.values()) != {"train": 16, "validation": 3, "test": 4}:
        raise ValueError("Expected train=16, validation=3, test=4")
    by_source = {}
    for row in current.values():
        source = row["source_problem_sha256"]
        previous = by_source.setdefault(source, row["split"])
        if previous != row["split"]:
            raise ValueError("An identical source problem crosses data splits")
    return manifest


def write_gallery(manifest):
    cards = []
    extra_ids = {row[0] for row in SOURCES}
    for row in manifest["samples"]:
        if row["id"] not in extra_ids:
            continue
        sid = row["id"]
        src = os.path.relpath(common.ROOT / row["image"], DATA).replace("\\", "/")
        cards.append(
            f'<section><h2>{html.escape(row["name"])}</h2>'
            f'<p>{html.escape(sid)} · {html.escape(row["focus"])}</p>'
            '<div class="pair"><article><h3>원본 사진의 그림 영역</h3>'
            f'<img src="{html.escape(src, quote=True)}"></article>'
            '<article><h3>TikZ 정답 초안</h3>'
            f'<img src="previews/{sid}.png">'
            f'<p><a href="labels/{sid}.tex">정답 코드</a></p></article></div></section>'
        )
    page = (
        '<!doctype html><html lang="ko"><meta charset="utf-8">'
        '<title>기하 도형 v2 정답 대조</title>'
        '<style>body{font-family:Malgun Gothic,Arial;margin:24px;background:#f4f6fa;max-width:1300px}'
        '.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px}article{background:white;padding:16px}'
        'img{width:100%;height:420px;object-fit:contain}section{margin:30px 0}'
        '@media(max-width:800px){.pair{grid-template-columns:1fr}}</style>'
        '<h1>추가 10장 · 원본 / TikZ 정답 초안</h1>'
        '<p>사람의 최종 검수 완료로 표시하지 않았습니다. 숫자·문자·각의 위치·선 연결·숨은선을 비교하세요.</p>'
        '<p>좌표는 그림 배치 단위입니다. 원본에 없는 정답·풀이·조건을 추가하지 않습니다. '
        '기존 검증 3장과 최종 시험 4장은 학습에서 제외합니다.</p>'
        + "".join(cards) + '</html>'
    )
    (DATA / "targets.html").write_text(page, encoding="utf-8")


def prepare(source_root, assistant_reviewed):
    from PIL import Image, ImageOps
    from compare import render

    versions = common.check_environment()
    base = common.read_manifest()
    rows = copy.deepcopy(base["samples"])
    old_sources = {r["source_problem_sha256"] for r in rows}
    for folder in ("images", "labels", "previews", "audits"):
        (DATA / folder).mkdir(parents=True, exist_ok=True)
    # Existing test previews are copied, never evaluated by the model here.
    for row in rows:
        for suffix in (".png", ".pdf"):
            src = common.DATA / "previews" / (row["id"] + suffix)
            dst = DATA / "previews" / src.name
            if not dst.exists():
                shutil.copyfile(src, dst)
            elif common.sha256(src) != common.sha256(dst):
                raise ValueError(f"Refusing to overwrite a different preview: {dst}")

    tokenizers = {name: common.tokenizer_for(name) for name in common.SPECS}
    source_hashes = set()
    for sid, relative, box, focus in SOURCES:
        source = source_root / relative
        digest = common.sha256(source)
        if digest in old_sources or digest in source_hashes:
            raise ValueError(f"Duplicate original problem: {relative}")
        source_hashes.add(digest)
        with Image.open(source) as raw:
            original = ImageOps.exif_transpose(raw).convert("RGB")
            left, top, right, bottom = box
            if not (0 <= left < right <= original.width and 0 <= top < bottom <= original.height):
                raise ValueError(f"Crop outside source image: {relative}")
            cropped = original.crop(box)
            encoded = io.BytesIO()
            cropped.save(encoded, format="PNG")
        image = DATA / "images" / (sid + ".png")
        image_bytes = encoded.getvalue()
        if image.exists():
            if image.read_bytes() != image_bytes:
                raise ValueError(f"Refusing to overwrite a different image: {image}")
        else:
            image.write_bytes(image_bytes)
        label = DATA / "labels" / (sid + ".tex")
        if not label.exists():
            label.write_text(reference_code(sid), encoding="utf-8")
        code = label.read_text(encoding="utf-8")
        # The existing renderer preserves drawing commands. Only document wrappers are extracted.
        rendered = render(code, DATA / "previews" / (sid + ".tex"))
        if not rendered["compiled"]:
            raise RuntimeError(f"Target did not compile: {sid}; inspect its compile log")
        audit = {}
        for name, tokenizer in tokenizers.items():
            example = common.encode_example(name, tokenizer, code)
            audit[name] = {
                "prefix_tokens": example["prefix_length"],
                "target_tokens": example["target_length"],
                "total_tokens": int(example["input_ids"].numel()),
                "prompt_and_image_masked": True,
            }
        rows.append({
            "id": sid, "name": relative.removesuffix(".jpg"), "focus": focus,
            "group_id": "source_problem_v2_" + sid, "split": "train",
            "image": image.relative_to(common.ROOT).as_posix(),
            "image_sha256": common.sha256(image),
            "label": label.relative_to(common.ROOT).as_posix(),
            "label_sha256": common.sha256(label),
            "source_relative": relative, "source_problem_sha256": digest,
            "source_crop_box": list(box), "source_regions": None,
            "target_source": "assistant_authored_tikz_not_model_prediction",
            "review_status": "assistant_render_reviewed" if assistant_reviewed else "assistant_draft",
            "human_reviewed": False,
            "group_review": "assistant inspected different tasks, not numeric variants; no human approval",
            "token_audit": audit,
        })
        print("PREPARED", sid, audit["geotikzbridge"]["total_tokens"], flush=True)

    manifest = {
        "schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "expanded image-to-TikZ pilot; not an OCR service checkpoint",
        "base_manifest_sha256": common.sha256(common.DATA / "manifest.json"),
        "split_policy": "Preserve v1 train/validation/test. Add 10 different source problems to train only.",
        "model_specs": common.SPECS, "smoke_ids": base["smoke_ids"],
        "pilot_plan": {"training_samples": 16, "exposures_per_sample": 30,
                       "total_steps": STEPS, "checkpoint_every": CHECKPOINT_EVERY,
                       "default_evaluation_split": "validation", "automatic_promotion": False},
        "samples": rows,
    }
    common.write_json(DATA / "manifest.json", manifest)
    read_v2_manifest()
    report = {
        "status": "passed", "versions": versions,
        "split_counts": dict(Counter(r["split"] for r in rows)),
        "added_samples": len(SOURCES), "duplicate_source_files": 0,
        "v1_splits_and_hashes_preserved": True,
        "assistant_render_reviewed": assistant_reviewed, "human_reviewed": False,
        "training_executed": False, "gpu_weights_loaded": False,
        "forward_executed": False, "backward_executed": False,
    }
    common.write_json(DATA / "audits/preparation.json", report)
    review = DATA / "review.csv"
    if not review.exists():
        with review.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["sample_id", "source", "human_reviewed", "notes"])
            writer.writeheader()
            writer.writerows({"sample_id": sid, "source": relative, "human_reviewed": "false"}
                             for sid, relative, _, _ in SOURCES)
    write_gallery(manifest)
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "check", "train", "compare"])
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--assistant-reviewed", action="store_true")
    parser.add_argument("--model", choices=list(common.SPECS), default="geotikzbridge")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--split", choices=["train", "validation", "test"], default="validation")
    parser.add_argument("--final-test", action="store_true")
    args = parser.parse_args()
    if args.action != "compare" and args.checkpoint is not None:
        parser.error("--checkpoint is for compare; use --resume for resumed training")
    if args.action != "train" and args.resume is not None:
        parser.error("--resume is only for train")
    if args.action != "prepare" and args.assistant_reviewed:
        parser.error("--assistant-reviewed is only for preparation after visual inspection")
    if args.action == "prepare":
        prepare(args.source_root.resolve(), args.assistant_reviewed)
        return
    manifest = read_v2_manifest()
    if args.action == "compare":
        if args.checkpoint is None:
            parser.error("compare requires --checkpoint")
        if args.split == "test" and not args.final_test:
            parser.error("The final four images require explicit --final-test")
        entry = importlib.import_module("compare")
        command = ["--checkpoint", str(args.checkpoint.resolve()), "--split", args.split]
        if args.final_test:
            command.append("--final-test")
    else:
        if any(r["review_status"] != "assistant_render_reviewed"
               for r in manifest["samples"] if r["split"] == "train"):
            raise ValueError("Inspect the rendered targets before marking them assistant-reviewed")
        entry = importlib.import_module("train")
        command = ["--model", args.model, "--stage", "pilot", "--steps", str(STEPS)]
        if args.action == "check":
            command.append("--check-only")
        else:
            original_save = entry.save_checkpoint

            def save_sparse(bundle, optimizer, run, step, recipe):
                if step == 0:
                    common.write_json(run / "pilot_policy.json", manifest["pilot_plan"])
                if step == 0 or step % CHECKPOINT_EVERY == 0 or step == STEPS:
                    return original_save(bundle, optimizer, run, step, recipe)
                return None

            entry.save_checkpoint = save_sparse
            if args.resume:
                command.extend(["--resume", str(args.resume.resolve())])
            else:
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
                run = common.ROOT / ".venv/geometry-tikz-runs" / (args.model + "_expanded_v2_" + stamp)
                command.extend(["--run-dir", str(run)])
    # Only this process uses v2; the original training and comparison files stay unchanged.
    entry.read_manifest = read_v2_manifest
    entry.DATA = DATA
    sys.argv = [str(Path(entry.__file__).resolve())] + command
    entry.main()


if __name__ == "__main__":
    main()

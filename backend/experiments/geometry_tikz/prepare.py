"""Create portable pairs, compile targets, and audit masks. Never trains."""

import argparse
import json
import html
import shutil
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from common import ROOT, BASE, DATA, SPECS, check_environment, encode_example, tokenizer_for, sha256, write_json
from reference_labels import BODIES, TRAIN_IDS, VALIDATION_IDS, TEST_IDS, SMOKE_IDS, reference_code, group_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, default=BASE / "batch13_20261203_162033/inputs.json")
    parser.add_argument("--reviewed", action="store_true", help="Record that an assistant has inspected every rendered target")
    args = parser.parse_args()
    versions = check_environment()
    rows = json.loads(args.source_manifest.read_text(encoding="utf-8"))
    if {r["id"] for r in rows} != set(BODIES):
        raise ValueError("Expected the exact 13-image experiment")
    for name in ("images", "labels", "previews", "audits"):
        (DATA / name).mkdir(parents=True, exist_ok=True)
    tokenizers = {key: tokenizer_for(key) for key in SPECS}
    compiled = []
    manifest_rows = []
    for row in rows:
        sid = row["id"]
        source = ROOT / row["input"]
        if sha256(source) != row["input_sha256"]:
            raise ValueError(f"Experiment input was changed: {sid}")
        image = DATA / "images" / (sid + ".png")
        if image.exists() and sha256(image) != sha256(source):
            raise ValueError(f"Refusing to overwrite a different image: {image}")
        if not image.exists():
            shutil.copyfile(source, image)
        label = DATA / "labels" / (sid + ".tex")
        if not label.exists():
            label.write_text(reference_code(sid), encoding="utf-8")
        code = label.read_text(encoding="utf-8")
        if not code.rstrip().endswith(r"\end{document}"):
            raise ValueError(f"Incomplete target: {label}")
        print("COMPILE", sid, flush=True)
        command = [str(BASE / "tools/tectonic/tectonic.exe"), "--untrusted", "--keep-logs",
                   "--outdir", str(DATA / "previews"), str(label)]
        p = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        (DATA / "previews" / (sid + ".compile.log")).write_text(p.stdout + "\n" + p.stderr, encoding="utf-8")
        if p.returncode:
            raise RuntimeError(f"Target compilation failed: {sid}. See its compile.log")
        import pymupdf
        with pymupdf.open(DATA / "previews" / (sid + ".pdf")) as doc:
            page = doc[0]
            scale = min(3, 1800 / max(page.rect.width, page.rect.height))
            page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).save(DATA / "previews" / (sid + ".png"))
        token_audit = {}
        for key, tok in tokenizers.items():
            encoded = encode_example(key, tok, code)
            token_audit[key] = {"prefix_tokens": encoded["prefix_length"], "target_tokens": encoded["target_length"],
                                "total_tokens": encoded["input_ids"].shape[-1], "prompt_and_image_masked": True}
        split = "train" if sid in TRAIN_IDS else "validation" if sid in VALIDATION_IDS else "test"
        manifest_rows.append({
            "id": sid, "name": row["name"], "group_id": group_id(sid), "split": split,
            "image": image.relative_to(ROOT).as_posix(), "image_sha256": sha256(image),
            "label": label.relative_to(ROOT).as_posix(), "label_sha256": sha256(label),
            "source_problem_sha256": row["source_sha256"], "source_crop_box": row["crop_box"],
            "source_regions": row.get("regions"), "target_source": "manually_authored_tikz_not_model_prediction",
            "review_status": "assistant_render_reviewed" if args.reviewed else "assistant_draft",
            "human_reviewed": False, "token_audit": token_audit,
        })
        compiled.append(sid)
    manifest = {
        "schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "small image-to-TikZ feasibility pilot; not a production accuracy benchmark",
        "split_policy": "Unit 05 is final test only. Grouped cylinder samples stay in train.",
        "smoke_ids": SMOKE_IDS, "model_specs": SPECS, "samples": manifest_rows,
    }
    write_json(DATA / "manifest.json", manifest)
    from common import read_manifest
    read_manifest()
    audit = {"status": "passed", "training_executed": False, "compiled_targets": compiled,
             "split_counts": dict(Counter(r["split"] for r in manifest_rows)), "versions": versions,
             "human_reviewed": False, "review_status": manifest_rows[0]["review_status"]}
    write_json(DATA / "audits/preparation.json", audit)
    cards = []
    for row in manifest_rows:
        sid = row["id"]
        cards.append(
            '<h2>' + html.escape(row["name"]) + ' · ' + row["split"] + '</h2><div class="pair">'
            '<article><h3>Original diagram input</h3><img src="images/' + sid + '.png"></article>'
            '<article><h3>Authored target</h3><img src="previews/' + sid + '.png">'
            '<p><a href="labels/' + sid + '.tex">TikZ target code</a></p></article></div>')
    gallery = ('<!doctype html><html lang="ko"><meta charset="utf-8"><title>Geometry targets</title>'
               '<style>body{font-family:Malgun Gothic,Arial;margin:24px;background:#f1f5fa}.pair{display:grid;'
               'grid-template-columns:1fr 1fr;gap:20px}article{background:white;padding:16px}img{width:100%;height:380px;'
               'object-fit:contain}@media(max-width:800px){.pair{grid-template-columns:1fr}}</style>'
               '<h1>Original / authored TikZ targets</h1><p>Assistant-authored and render-reviewed targets. '
               'Not marked as human-approved. Drawing coordinates are layout units, not new physical measurements. '
               'No answer or solution text is included. Unit 05 remains final-test-only.</p>' + ''.join(cards) + '</html>')
    (DATA / "targets.html").write_text(gallery, encoding="utf-8")
    print(json.dumps(audit, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()

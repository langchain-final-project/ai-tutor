"""Compare a completed adapter with its base on the same exact inputs."""

import argparse
import csv
import html
import json
import re
import subprocess
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from common import (ROOT, BASE, DATA, SPECS, PROMPT, check_environment, read_manifest,
                    load_base, attach_lora, preprocess, write_json, tokenizer_fingerprint)
from train import dataset_digest


def render(code, target):
    """Render complete code only; never repair predictions or change drawings."""
    start = code.find(r"\documentclass")
    end = code.find(r"\end{document}")
    if start < 0 or end < start:
        return {"status": "incomplete_code", "compiled": False}
    cleaned = code[start:end + len(r"\end{document}")]
    target.write_text(cleaned, encoding="utf-8")
    p = subprocess.run([str(BASE / "tools/tectonic/tectonic.exe"), "--untrusted", "--keep-logs",
                        "--outdir", str(target.parent), str(target)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    target.with_suffix(".compile.log").write_text(p.stdout + "\n" + p.stderr, encoding="utf-8")
    if p.returncode:
        return {"status": "compile_failed", "compiled": False}
    import pymupdf
    with pymupdf.open(target.with_suffix(".pdf")) as doc:
        page = doc[0]
        scale = min(3, 1800 / max(page.rect.width, page.rect.height))
        page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).save(target.with_suffix(".png"))
    return {"status": "compiled", "compiled": True, "png": str(target.with_suffix(".png"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--split", choices=["train", "validation", "test"], default="validation")
    parser.add_argument("--final-test", action="store_true", help="Explicitly permit final Unit 05 evaluation")
    parser.add_argument("--max-new-tokens", type=int, default=2048)
    args = parser.parse_args()
    if args.split == "test" and not args.final_test:
        parser.error("Unit 05 is final-test-only. Use --final-test only after model/configuration selection.")
    check_environment()
    manifest = read_manifest()
    checkpoint = args.checkpoint.resolve()
    if not (checkpoint / "checkpoint.json").is_file():
        raise ValueError("Expected a complete geometry checkpoint")
    recipe = json.loads((checkpoint / "geometry_recipe.json").read_text(encoding="utf-8"))
    model_name = recipe["model"]
    if recipe["model_spec"] != SPECS[model_name] or recipe["dataset_digest"] != dataset_digest(manifest):
        raise ValueError("Model revision or dataset changed since training")
    import torch
    from PIL import Image
    from transformers import StoppingCriteria, StoppingCriteriaList

    class RepeatedCommandStop(StoppingCriteria):
        def __init__(self, tokenizer):
            self.tokenizer = tokenizer
            self.triggered = False

        def __call__(self, input_ids, scores, **kwargs):
            if input_ids.shape[-1] % 16:
                return False
            text = self.tokenizer.decode(input_ids[0].tolist(), skip_special_tokens=True)
            commands = re.findall(r"\\(?:draw|fill|path|node|coordinate)\b[^;\n]*;", text)
            counts = Counter(re.sub(r"\s+", " ", c).strip() for c in commands)
            self.triggered = bool(counts and max(counts.values()) >= 8)
            return self.triggered

    bundle = load_base(model_name)
    from transformers import AutoTokenizer
    bundle.tokenizer = AutoTokenizer.from_pretrained(
        str(checkpoint / "tokenizer"), local_files_only=True,
        trust_remote_code=True, use_fast=(model_name == "detikzify"))
    if tokenizer_fingerprint(bundle.tokenizer) != recipe["tokenizer_sha256"]:
        raise ValueError("Saved tokenizer does not match the training run")
    attach_lora(bundle, checkpoint=checkpoint, trainable=False)
    bundle.adapter.eval()
    bundle.base.config.use_cache = True
    if model_name == "geotikzbridge":
        bundle.base.language_model.config.use_cache = True
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out = checkpoint.parent / ("comparison_" + args.split + "_" + stamp)
    out.mkdir()
    write_json(out / "settings.json", {"checkpoint": str(checkpoint), "recipe": recipe, "split": args.split,
               "max_new_tokens": args.max_new_tokens, "max_time_seconds": 180,
               "do_sample": False, "repeated_command_threshold": 8, "model_promotion": False})
    results = []
    rows = [r for r in manifest["samples"] if r["split"] == args.split]
    for row in rows:
        image = Image.open(ROOT / row["image"]).convert("RGB")
        image.save(out / (row["id"] + ".input.png"))
        pixels = preprocess(model_name, image).to("cuda", dtype=torch.bfloat16)
        for mode in ("base", "adapter"):
            stopper = RepeatedCommandStop(bundle.tokenizer)
            torch.manual_seed(recipe["seed"])
            t = time.perf_counter()
            record = {"sample_id": row["id"], "mode": mode, "image_sha256": row["image_sha256"]}
            print(row["id"], mode, "START", flush=True)
            try:
                from contextlib import nullcontext
                context = bundle.adapter.disable_adapter() if mode == "base" else nullcontext()
                torch.cuda.reset_peak_memory_stats()
                with context, torch.inference_mode():
                    if model_name == "detikzify":
                        prefix = torch.full((1, 364), 32013, device="cuda", dtype=torch.long)
                        tokens = bundle.base.generate(
                            input_ids=prefix, attention_mask=torch.ones_like(prefix), pixel_values=pixels,
                            do_sample=False, use_cache=True, max_new_tokens=args.max_new_tokens, max_time=180,
                            stopping_criteria=StoppingCriteriaList([stopper]), bad_words_ids=[[32013]],
                            eos_token_id=32014, pad_token_id=bundle.base.config.pad_token_id)
                        code = bundle.tokenizer.decode(tokens[0, 364:], skip_special_tokens=True)
                    else:
                        code = bundle.base.chat(bundle.tokenizer, pixels, PROMPT, {
                            "do_sample": False, "max_new_tokens": args.max_new_tokens, "max_time": 180,
                            "stopping_criteria": StoppingCriteriaList([stopper])})
                raw = out / (row["id"] + "." + mode + ".raw.tex")
                raw.write_text(code, encoding="utf-8")
                record.update(status="generated", seconds=time.perf_counter() - t,
                              repetition_stopped=stopper.triggered, complete_document=r"\end{document}" in code,
                              gpu_peak_allocated_gib=torch.cuda.max_memory_allocated() / 1024**3,
                              raw_code=str(raw))
                try:
                    record["render"] = render(code, out / (row["id"] + "." + mode + ".tex"))
                except Exception as exc:
                    record["render"] = {"status": "render_failed", "compiled": False, "error": str(exc)}
            except Exception as exc:
                record.update(status="inference_failed", error_type=type(exc).__name__, error=str(exc), seconds=time.perf_counter() - t)
            write_json(out / (row["id"] + "." + mode + ".json"), record)
            results.append(record)
        del pixels
        torch.cuda.empty_cache()
    write_json(out / "results.json", results)
    review_fields = ["sample_id", "base_line_connections", "adapter_line_connections", "base_labels_numbers",
                     "adapter_labels_numbers", "base_angle_positions", "adapter_angle_positions",
                     "base_hidden_edges", "adapter_hidden_edges", "decision", "notes"]
    with (out / "manual_review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=review_fields)
        writer.writeheader()
        writer.writerows({"sample_id": r["id"]} for r in rows)
    cards = []
    for row in rows:
        cells = [f'<h2>{html.escape(row["name"])}</h2><div class="row">']
        for title, path in (("Input", out / (row["id"] + ".input.png")),
                            ("Target", DATA / "previews" / (row["id"] + ".png")),
                            ("Base", out / (row["id"] + ".base.png")),
                            ("Adapter", out / (row["id"] + ".adapter.png"))):
            import base64
            pic = '<p>Incomplete or failed to render. Inspect raw code.</p>'
            if path.exists():
                pic = '<img src="data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode() + '">'
            cells.append('<article><h3>' + title + '</h3>' + pic + '</article>')
        cells.append('</div>')
        cards.append(''.join(cells))
    page = ('<!doctype html><meta charset="utf-8"><title>Geometry adapter comparison</title>'
            '<style>body{font-family:Arial,Malgun Gothic;margin:24px}.row{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}'
            'img{width:100%;height:320px;object-fit:contain}article{border:1px solid #ddd;padding:12px}</style>'
            '<h1>Base / adapter comparison</h1><p>Compilation and training loss are not OCR or geometry accuracy scores. '
            'Review numbers, labels, angle locations, connectivity and hidden edges in manual_review.csv.</p>' + ''.join(cards))
    (out / "comparison.html").write_text(page, encoding="utf-8")
    print("COMPARISON SAVED", out, flush=True)


if __name__ == "__main__":
    main()

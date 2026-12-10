"""Replay all four saved OCR rounds without GPU, network or bank mutations.

Predictions and changes are evidence for review, never gold labels. Output must
be a fresh directory. A comparison requires identical OCR and bank hashes.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from experiments.replay_hybrid_classification import read_bank
from app.tutor.unit_type_matcher import VERSION, classify_for_tutoring

ROUNDS = (
    "structured_intent_previous90_20261207_final_v2",
    "new90_hybrid_20261207T104824Z_765a90",
    "remaining30_hybrid_20261207T134723Z_ee40ff",
    "remaining_all_hybrid_20261208",
)


def corpus(base):
    cases, seen = [], set()
    for number, folder in enumerate(ROUNDS, 1):
        path = base / folder / "results.json"
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        for case in payload["cases"]:
            key = case["image_sha256"]
            if key in seen:
                raise ValueError("Repeated photo in evaluation corpus: " + key)
            seen.add(key)
            body = case.get("ocr_text", "")
            cases.append({"round": number, "file": case["file"], "grade": case["grade"],
                          "image_sha256": key, "ocr_text": body,
                          "body_sha256": sha256(body.encode()).hexdigest(),
                          "ocr_status": case.get("ocr_status"),
                          "source": str(path.relative_to(ROOT))})
    return cases


def signature(result):
    return ([c["source_topic_code"] for c in result.get("candidates", [])],
            (result.get("selected_type") or {}).get("source_topic_code"))


def run(output, baseline=None, base=ROOT / ".venv/type-results",
        bank=ROOT / "data/problem_bank/problem_bank.seed.sqlite3"):
    if output.exists():
        raise ValueError("Use a new output directory; existing results are preserved.")
    cases = corpus(base)
    input_digest = sha256(json.dumps(cases, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    matcher = read_bank(bank)
    old = None
    if baseline:
        old = json.loads(baseline.read_text(encoding="utf-8-sig"))
        if old["summary"]["corpus_sha256"] != input_digest or old["summary"]["bank_version"] != matcher.data_version:
            raise ValueError("Baseline OCR corpus or problem bank differs.")
        old = {c["image_sha256"]: c for c in old["cases"]}
    output.mkdir(parents=True)
    code_hashes = {}
    for path in sorted((ROOT / "backend/app/tutor").glob("*.py")):
        code_hashes[path.name] = sha256(path.read_bytes()).hexdigest()
    for name in ("classification_semantics.py", "question_intent.py", "bank_type_matcher.py", "unit_type_matcher.py"):
        (output / name).write_bytes((ROOT / "backend/app/tutor" / name).read_bytes())
    counts, changes = Counter(), []
    for position, case in enumerate(cases, 1):
        body = case["ocr_text"]
        prediction = (classify_for_tutoring(matcher, body, has_visuals=bool(re.search("그림|표|그래프|수직선", body)))
                      if body and case["ocr_status"] != "failed" else
                      {"status": "ocr_failed", "candidates": [], "selected_type": None})
        case["classification"] = prediction
        counts[prediction["status"]] += 1
        if old and signature(prediction) != signature(old[case["image_sha256"]]["classification"]):
            before = old[case["image_sha256"]]["classification"]
            changes.append({"round": case["round"], "file": case["file"], "image_sha256": case["image_sha256"],
                            "before": [c["source_topic_name"] for c in before.get("candidates", [])],
                            "after": [c["source_topic_name"] for c in prediction.get("candidates", [])],
                            "before_selected": before.get("selected_type"),
                            "after_selected": prediction.get("selected_type"), "correctness_reviewed": False})
        # Preserve completed cases if an evaluation is interrupted.
        with (output / "cases.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(case, ensure_ascii=False) + "\n")
        if position % 30 == 0 or position == len(cases):
            print(json.dumps({"completed": position, "total": len(cases)}, ensure_ascii=False), flush=True)
    summary = {"classifier_version": VERSION, "corpus_sha256": input_digest,
               "bank_version": matcher.data_version, "total": len(cases),
               "counts": dict(counts), "changed": len(changes), "code_hashes": code_hashes,
               "accuracy": None, "gold_verified": False,
               "note": "Changes and automatic selection counts are not accuracy measurements.",
               "database_writes": False, "model_inference": False}
    for name, value in (("results.json", {"summary": summary, "cases": cases}),
                        ("summary.json", summary), ("changes.json", changes)):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.output_dir, args.baseline), ensure_ascii=False, indent=2))

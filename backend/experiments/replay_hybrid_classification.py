"""Replay saved OCR locally, audit bank labels, optionally score reviewed gold.

No model loading/training, network, production DB writes or label rewriting.
Folder grades are report metadata only. An unreviewed gold template is not truth.
"""

import argparse
import base64
from collections import Counter, defaultdict
import csv
import hashlib
import html
import json
import re
from pathlib import Path
import sqlite3
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.tutor.bank_type_matcher import BankTypeMatcher
from app.tutor.classification_semantics import reference_label_issues
from app.tutor.unit_type_matcher import VERSION, canonical, classify_for_tutoring


def read_bank(path):
    path = Path(path).resolve(strict=True)
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = [dict(row) for row in connection.execute(
            "SELECT q.id,q.question_text,q.figure_text,q.source_topic_code,t.source_topic_name,"
            "q.grade,q.semester,q.unit_code,u.unit_name FROM questions q "
            "JOIN topics t USING(source_topic_code) JOIN units u USING(grade,semester,unit_code) ORDER BY q.id"
        )]
    return BankTypeMatcher(rows)


def audit_bank(matcher):
    flagged, bodies, names = [], defaultdict(list), defaultdict(list)
    for row in matcher.rows:
        issues = reference_label_issues(row)
        if issues:
            flagged.append({"id": row["id"], "type_code": row["source_topic_code"],
                            "type_name": row["source_topic_name"], "flags": issues})
        body = canonical(row["question_text"])
        if len(body) >= 40:
            bodies[body].append((row["id"], row["source_topic_code"]))
    for code, name in matcher.catalog.items():
        names[name].append(code)
    conflicts = [{"references": [{"id": i, "type_code": c} for i, c in values]}
                 for values in bodies.values() if len({code for _, code in values}) > 1]
    return {"rows": len(matcher.rows), "types": len(matcher.catalog),
            "invalid_scope_metadata_excluded": matcher.invalid_metadata_count,
            "flag_counts": dict(Counter(flag for row in flagged for flag in row["flags"])),
            "flagged_references": flagged, "shared_bodies_with_multiple_labels": conflicts,
            "shared_type_names": [{"name": name, "codes": codes} for name, codes in names.items() if len(codes) > 1],
            "flags_are_not_adjudicated_errors": True, "bank_modified": False}


def load_gold(path, catalog):
    if path is None:
        return {}
    rows = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows = rows["cases"] if isinstance(rows, dict) else rows
    result = {}
    for row in rows:
        if row.get("verified") is not True:
            continue
        key, codes = row.get("image_sha256"), row.get("expected_topic_codes")
        if (not isinstance(key, str) or len(key) != 64 or not isinstance(codes, list)
                or not codes or any(code not in catalog for code in codes) or key in result):
            raise ValueError("검수 정답의 이미지 해시·중복·유형 코드를 확인해 주세요.")
        result[key] = set(codes)
    return result


def accuracy_metrics(cases, gold):
    verified = [c for c in cases if c.get("image_sha256") in gold]
    correct1 = correct3 = correct_auto = automatic = 0
    for c in verified:
        expected = gold[c["image_sha256"]]
        candidates = c["after"].get("candidates", [])
        correct1 += bool(candidates and candidates[0]["source_topic_code"] in expected)
        correct3 += any(t["source_topic_code"] in expected for t in candidates[:3])
        selected = c["after"].get("selected_type")
        automatic += bool(selected)
        correct_auto += bool(selected and selected["source_topic_code"] in expected)
    return {"verified_cases": len(verified), "automatically_selected_verified_cases": automatic,
            "top1_accuracy": correct1 / len(verified) if verified else None,
            "top3_recall": correct3 / len(verified) if verified else None,
            "automatic_precision": correct_auto / automatic if automatic else None,
            "wrong_automatic_selection_rate": (automatic - correct_auto) / automatic if automatic else None,
            "no_gold_means_no_accuracy_claim": True}


def image_data(case):
    source = Path(case.get("path") or case.get("image_path") or "")
    if not source.is_file() or source.suffix.lower() not in {".jpg", ".jpeg", ".png"} or source.stat().st_size > 25 * 1024 * 1024:
        return "", "unavailable"
    content = source.read_bytes()
    expected = case.get("image_sha256")
    if expected and hashlib.sha256(content).hexdigest() != expected:
        return "", "hash_mismatch"
    mime = "image/png" if source.suffix.lower() == ".png" else "image/jpeg"
    return "data:" + mime + ";base64," + base64.b64encode(content).decode(), "embedded"


def evaluate(input_path, bank_path, output, gold_path=None, image_root=None):
    source = Path(input_path).resolve(strict=True)
    payload = json.loads(source.read_text(encoding="utf-8-sig"))
    original = payload["cases"] if isinstance(payload, dict) else payload
    output = Path(output)
    if output.exists():
        raise ValueError("기존 평가 결과를 덮어쓰지 않도록 새 output-dir을 지정해 주세요.")
    matcher = read_bank(bank_path)
    gold = load_gold(gold_path, matcher.catalog)
    image_index = {}
    if image_root:
        for path in Path(image_root).resolve(strict=True).rglob("*"):
            if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                image_index[hashlib.sha256(path.read_bytes()).hexdigest()] = str(path)
    cases, sections = [], []
    for index, case in enumerate(original, 1):
        body = case.get("ocr_text", case.get("text", (case.get("ocr") or {}).get("text", "")))
        ocr_status = case.get("ocr_status", (case.get("ocr") or {}).get("status", "needs_review"))
        before = case.get("classification") or {"status": case.get("classification_status"), "candidates": case.get("candidates", []),
                                               "selected_type": case.get("selected")}
        started = perf_counter()
        after = (classify_for_tutoring(matcher, body, has_visuals=bool(re.search("그림|표|그래프|수직선", body)))
                 if body and ocr_status != "failed" else {"status": "ocr_failed", "candidates": [], "selected_type": None})
        result = {"index": index, "file": case.get("file", str(index)), "grade": case.get("grade"),
                  "image_sha256": case.get("image_sha256"), "ocr_status": ocr_status, "ocr_text": body,
                  "body_sha256": hashlib.sha256(body.encode()).hexdigest(), "before": before, "after": after,
                  "classification_seconds": round(perf_counter() - started, 6),
                  "input_mode": "unedited_ocr_body; model visual descriptions are not human-confirmed"}
        image_case = case
        if not case.get("path") and case.get("image_sha256") in image_index:
            image_case = {**case, "path": image_index[case["image_sha256"]]}
        uri, image_status = image_data(image_case)
        result["image_status"] = image_status
        cases.append(result)
        e = html.escape
        def listing(candidates):
            return "<ol>" + "".join("<li>" + e(t.get("source_topic_name", t.get("type", ""))) +
                " — " + e(str(t.get("score", ""))) + "<br>" + e(" / ".join(t.get("semantic_reasons", []))) + "</li>"
                for t in candidates[:3]) + "</ol>"
        image = '<img loading="lazy" src="' + uri + '">' if uri else "<p>원본 이미지: " + e(image_status) + "</p>"
        sections.append(f'<section><h2>{index}. 중{e(str(result["grade"]))} / {e(result["file"])}</h2>'
                        f'<div class="pair">{image}<div><pre>{e(body)}</pre><h3>기존 후보</h3>{listing(before.get("candidates", []))}'
                        f'<h3>보완 후 후보 · {e(after["status"])}</h3>{listing(after.get("candidates", []))}'
                        f'<p>{e(" / ".join(after.get("reasons", [])))}</p></div></div></section>')
    summary = {"classifier_version": VERSION, "data_version": matcher.data_version,
               "implementation_sha256": hashlib.sha256(b"".join((ROOT / "backend/app/tutor" / name).read_bytes()
                   for name in ("bank_type_matcher.py", "unit_type_matcher.py", "classification_semantics.py", "classification_math.py", "question_intent.py"))).hexdigest(),
               "input_file_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
               "mode": "saved_ocr_replay_not_fresh_inference", "total": len(cases),
               "status_counts": dict(Counter(c["after"]["status"] for c in cases)),
               "groups": [{"grade": g, "count": sum(c["grade"] == g for c in cases),
                           "auto_selected": sum(c["grade"] == g and bool(c["after"].get("selected_type")) for c in cases),
                           "ocr_failed": sum(c["grade"] == g and c["after"]["status"] == "ocr_failed" for c in cases)}
                          for g in sorted({c["grade"] for c in cases}, key=str)],
               "metrics": accuracy_metrics(cases, gold),
               "database_writes": False, "training_executed": False}
    output.mkdir(parents=True)
    def save(name, value):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    save("results.json", {"summary": summary, "cases": cases})
    save("summary.json", summary)
    save("bank_audit.json", audit_bank(matcher))
    save("gold_review_template.json", {"cases": [{"image_sha256": c["image_sha256"], "file": c["file"],
         "expected_topic_codes": [], "verified": False} for c in cases]})
    with (output / "results.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["grade", "file", "status", "before_top1", "after_top1", "after_top2", "after_top3", "auto_selected", "reason"])
        for c in cases:
            old = c["before"].get("candidates", [])
            names = [t["source_topic_name"] for t in c["after"].get("candidates", [])]
            writer.writerow([c["grade"], c["file"], c["after"]["status"], old[0].get("source_topic_name", old[0].get("type", "")) if old else "",
                             *(names + [""] * (3 - len(names))), bool(c["after"].get("selected_type")), " / ".join(c["after"].get("reasons", []))])
    (output / "review.html").write_text('<!doctype html><meta charset="utf-8"><title>유형 분류 비교</title>'
        '<style>body{font:16px system-ui;margin:24px;color:#17284d}section{border:1px solid #ccd7ed;padding:20px;margin:24px 0}'
        '.pair{display:grid;grid-template-columns:1fr 1fr;gap:24px}img{max-width:100%;max-height:800px;object-fit:contain}'
        'pre{white-space:pre-wrap;overflow-wrap:anywhere}@media(max-width:800px){.pair{grid-template-columns:1fr}}</style>'
        '<h1>유형 분류 보완 전후 비교</h1><p>저장된 OCR 재분류입니다. 정답률은 사람이 검수한 유형 정답이 있을 때만 계산합니다. 원본 사진은 파일에 포함했습니다.</p>' + "".join(sections), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--bank", type=Path, default=ROOT / "data/problem_bank/problem_bank.seed.sqlite3")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--gold", type=Path, help="검수 완료 유형 코드와 이미지 해시가 있는 JSON")
    parser.add_argument("--image-root", type=Path, help="옛 결과에 사진 경로가 없을 때 해시로 사진을 찾을 폴더")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.input, args.bank, args.output_dir, args.gold, args.image_root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

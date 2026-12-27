# 검수된 2단원 본문으로 전체 문제은행의 유형 검색 검증

import argparse
import csv
from datetime import datetime
import hashlib
import html
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.tutor.unit_type_matcher import DEFAULT_BANK, classify_for_tutoring, get_unit_matcher


def main():
    parser = argparse.ArgumentParser(description="GPU와 추가 학습 없이 2단원 문제 유형 검색 점검")
    parser.add_argument("--bank", type=Path, default=DEFAULT_BANK)
    parser.add_argument("--labels", type=Path, default=ROOT / "data/finetune/labels/중1")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    labels = sorted(args.labels.glob("02*.txt"))
    if not labels:
        parser.error("2단원 검수 TXT를 찾지 못했습니다.")
    before = hashlib.sha256(args.bank.read_bytes()).hexdigest()
    started = perf_counter()
    matcher = get_unit_matcher(args.bank)
    print(f"문제은행 검색 준비: {len(matcher.rows)}문항 / {len(matcher.catalog)}유형 / {perf_counter()-started:.1f}초", flush=True)
    output = args.output or ROOT / ".venv/type-results" / ("unit02_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    output.mkdir(parents=True, exist_ok=False)
    records = []
    for path in labels:
        original = path.read_text(encoding="utf-8-sig")
        body = original.split("[본문과 선택지]", 1)[1].split("[표]", 1)[0].strip()
        figure = original.split("[그림에 표시된 정보]", 1)[-1].split("[판독 불가]", 1)[0].strip()
        start = perf_counter()
        result = classify_for_tutoring(matcher, body, has_visuals=figure not in {"없음", "없음.", ""})
        record = {"file": path.name, "input_text": body, "input_sha256": hashlib.sha256(body.encode()).hexdigest(),
                  "result": result, "seconds": perf_counter()-start, "type_label_human_reviewed": False}
        records.append(record)
        best = result["selected_type"] or (result["candidates"][0] if result["candidates"] else {})
        print(f"{path.name}: {result['scope']['unit_name']} / {best.get('source_topic_name', '판단 보류')} / {result['status']}", flush=True)
    # 검색 점검에서 원본 문제은행이 변경되지 않았는지 실행 전후 해시 대조
    after = hashlib.sha256(args.bank.read_bytes()).hexdigest()
    if before != after:
        raise RuntimeError("실행 전후 문제은행 파일 해시가 달라졌습니다.")
    document = {"purpose": "type_retrieval_review", "bank_sha256": before, "bank_unchanged": True,
                "data_version": matcher.data_version, "samples": records,
                "note": "폴더의 2단원 정보는 예측 입력에 넣지 않았습니다. 유형 정답 검수가 없어 정확도를 산출하지 않습니다."}
    (output / "results.json").write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output / "review.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["파일", "문제 본문", "학년", "학기", "단원", "분류 상태", "추천 유형 코드", "추천 유형", "검수 결과", "검수 메모"])
        for record in records:
            result = record["result"]
            best = result["selected_type"] or (result["candidates"][0] if result["candidates"] else {})
            scope = result["scope"]
            writer.writerow([record["file"], record["input_text"], scope["grade"], scope["semester"], scope["unit_name"], result["status"],
                             best.get("source_topic_code", ""), best.get("source_topic_name", ""), "", ""])
    parts = ['<!doctype html><html lang="ko"><meta charset="utf-8"><title>2단원 유형 검색 검수</title><style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:30px auto;padding:0 20px;line-height:1.7}section{border:1px solid #ddd;border-radius:12px;margin:20px 0;padding:18px}pre{white-space:pre-wrap}li{margin:10px 0}</style><h1>2단원 문제의 전체 문제은행 유형 검색</h1><p>검색·추천 결과입니다. 유형의 정답 검수나 정확도 측정이 아닙니다. 기존 문제은행과 검수 TXT는 변경하지 않았습니다.</p>']
    for record in records:
        result = record["result"]
        parts.append("<section><h2>" + html.escape(record["file"]) + "</h2><pre>" + html.escape(record["input_text"]) + "</pre>")
        parts.append("<p>분류 상태: " + result["status"] + " / " + html.escape(result["scope"]["unit_name"]) + "</p><ol>")
        for candidate in result["candidates"]:
            parts.append("<li>" + html.escape(candidate["source_topic_code"] + " " + candidate["source_topic_name"]) + "<details><summary>문제은행 참고 문항</summary>" + "".join("<pre>" + html.escape(row["question_text"]) + "</pre>" for row in candidate["reference_questions"]) + "</details></li>")
        parts.append("</ol><p>" + html.escape(" / ".join(result["reasons"])) + "</p></section>")
    parts.append('</html>')
    (output / "review.html").write_text("".join(parts), encoding="utf-8")
    print("검수 화면:", output / "review.html", flush=True)


if __name__ == "__main__":
    main()

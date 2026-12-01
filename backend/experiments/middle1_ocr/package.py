"""Assemble all region images and reader outputs into ONE portable problem."""

import html
import json
from pathlib import Path
from urllib.parse import quote

from . import core, models


def problem_text(primary, regions, warnings):
    parts = ["[본문·보기·선택지]\n"+primary["text"]]
    headings = {"formula": "수식 영역별 판독 후보", "table": "표 영역별 판독", "figure": "그림·그래프 관찰 후보"}
    for kind, heading in headings.items():
        lines = []
        for node in regions:
            if node["kind"] != kind:
                continue
            reading = node["recognition"]
            value = reading.get("text", "") or "[주변 그림·표와 함께 판독할 영역 — 이미지 보존]"
            lines.append(f"{node['id']} / 원본 좌표 {node['bbox']} / 이미지 {node['asset_id']}\n{value}")
        parts.append("["+heading+"]\n"+("\n\n".join(lines) or "검출된 해당 영역 없음. 원본 확인 필요."))
    notes = "\n".join("- "+w.get("message", w["code"]) for w in warnings)
    parts.append("[검수 주의]\n"+(notes or "자동 검사상 경고 없음. 내용은 미검수입니다."))
    return "\n\n".join(parts)+"\n"


def review_page(dest, bundle):
    text = (dest/"problem.txt").read_text(encoding="utf-8")
    sections = ["<p>한 문제의 원본과 모든 영역입니다. 모델 전사는 검수 전 후보입니다.</p>",
                "<p><a href='problem.txt'>problem.txt</a><a href='problem.json'>problem.json</a></p>",
                "<h2>원본 문제</h2><img src='images/source.png'>",
                "<h2>검출 영역</h2><img src='images/layout_preview.png'>",
                "<h2>현재 problem.txt</h2><pre>"+html.escape(text)+"</pre>"]
    assets = {a["id"]: a for a in bundle["assets"]}
    for node in bundle["regions"]:
        reading = node["recognition"]
        sections += ["<h2>"+html.escape(node["id"]+" / "+node["kind"])+"</h2>",
                     "<p>원본 좌표: "+html.escape(str(node["bbox"]))+"</p>",
                     "<img src='"+quote(assets[node["asset_id"]]["path"], safe="/")+"'>",
                     "<pre>"+html.escape(reading.get("text", "") or "주변 시각 자료와 함께 판독하는 영역")+"</pre>"]
        if reading.get("table"):
            sections.append("<pre>"+html.escape(json.dumps(reading["table"], ensure_ascii=False, indent=2))+"</pre>")
    core.write(dest/"review.html", core.display_html(bundle["name"], "\n".join(sections)), replace=True)


def assemble(output, rows, settings, signature):
    for row in rows:
        dest = models.folder(output, row)
        path = dest/"problem.json"
        if path.exists():
            bundle = core.read_json(path)
            if (bundle["id"] != row["id"] or bundle["settings_fingerprint"] != signature
                    or bundle["source_file_sha256"] != row["image_sha256"]):
                raise ValueError("기존 문제 패키지가 다른 문제·설정에 속합니다.")
            core.validate_bundle(dest, bundle)
            if not (dest/"problem.txt").exists():
                core.write(dest/"problem.txt", bundle["problem_text"])
            review_page(dest, bundle)
            continue
        if (dest/"problem.txt").exists():
            raise ValueError("problem.json 없이 TXT만 있습니다. 사용자 파일을 덮어쓰지 않았습니다.")
        plan = models.checked_plan(output, row, signature)
        assets = {a["id"]: a for a in plan["assets"]}
        primary = models.cached(dest/"readings/source_qwen.json", row, assets["source"], signature)
        if primary is None:
            raise ValueError("전체 문제의 본문 판독이 아직 없습니다.")
        warnings = list(plan["warnings"])
        regions = []
        if primary["issues"]:
            warnings.append({"code": "primary_ocr_issue", "message": "전체 본문 판독의 중단·반복·빈 출력을 확인하세요."})
        for node in plan["regions"]:
            node = dict(node, problem_id=row["id"])
            route = node["route"]
            if route == "visual_context":
                reading = {"status": "visual_context", "text": "", "issues": [],
                           "message": "이 수식 후보는 그림·표 안에 있어 해당 시각 자료와 연결했습니다."}
            else:
                reader = "qwen" if route == "table" else route
                reading = models.cached(dest/"readings"/(node["id"]+"_"+reader+".json"), row, assets[node["asset_id"]], signature)
                if reading is None:
                    raise ValueError(f"영역 판독이 아직 없습니다: {node['id']}")
                if reading["issues"]:
                    warnings.append({"code": "region_ocr_issue", "region_id": node["id"],
                                     "message": f"{node['id']} 판독 확인: {', '.join(reading['issues'])}"})
            node["recognition"] = reading
            regions.append(node)
        text = problem_text(primary, regions, warnings)
        bundle = {
            "schema_version": "math-ocr-problem-v1", "id": row["id"], "name": row["name"], "grade": "중1",
            "source_file": row["image"], "source_file_sha256": row["image_sha256"],
            "settings_fingerprint": signature, "created_at": core.now(),
            "review_status": "unreviewed", "training_eligible": False, "solver_called": False,
            "coordinate_space": {"name": "exif_corrected_source_pixels", "image_size": plan["image_size"]},
            "primary_text": primary, "problem_text": text, "assets": plan["assets"],
            "regions": regions, "warnings": warnings,
            "reading_order_note": "영역 순서는 좌표 기반 후보입니다. 전체 본문 전사와 원본으로 읽는 순서를 확인하세요.",
            "solver_contract": {"vision_input_required": True, "same_problem_id": row["id"],
                                "image_paths_relative_to": "problem.json directory", "beta_tutor_connected": False},
        }
        core.validate_bundle(dest, bundle)
        core.write_json(path, bundle)
        core.write(dest/"problem.txt", text)
        review_page(dest, bundle)
        print("문제 패키지 저장:", path, flush=True)


def index(output, all_rows):
    headers = ["<p>중1만 처리합니다. 모든 모델 판독은 검수 전 후보이며 정확도 점수가 아닙니다.</p>",
               "<table><tr><th>문제</th><th>상태</th><th>보기</th></tr>"]
    completed, layout_count, warning_count = 0, 0, 0
    for row in all_rows:
        dest = models.folder(output, row)
        relative = "problems/"+row["name"]+"/"
        links = []
        state = "미처리"
        if (dest/"layout.json").exists():
            layout_count += 1
            state = "영역 검출 완료"
            links.append((relative+"images/layout_preview.png", "영역 이미지"))
        if (dest/"problem.json").exists():
            completed += 1
            bundle = core.read_json(dest/"problem.json")
            warning_count += len(bundle["warnings"])
            state = "OCR 초안 · 검수 전"
            links += [(relative+"review.html", "원본·영역·판독"), (relative+"problem.txt", "TXT"), (relative+"problem.json", "문제 패키지")]
        anchors = " ".join("<a href='"+quote(path, safe="/")+"'>"+label+"</a>" for path, label in links)
        headers.append("<tr><td>"+html.escape(row["name"])+"</td><td>"+state+"</td><td>"+anchors+"</td></tr>")
    headers.append("</table>")
    core.write(output/"index.html", core.display_html("중1 문제 패키지 검수", "\n".join(headers)), replace=True)
    core.write_json(output/"summary.json", {"updated_at": core.now(), "source_count": len(all_rows),
                    "layout_count": layout_count, "problem_bundle_count": completed,
                    "automatic_warning_count": warning_count, "accuracy_evaluated": False,
                    "training_executed": False, "solver_called": False}, replace=True)

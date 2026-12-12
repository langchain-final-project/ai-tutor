"""Versioned visual-source choices; the original model responses stay immutable."""

import json
from datetime import datetime, timezone

from app.ocr.trained import ABSENT, HEADINGS, parse_transcription


SECTION_HEADINGS = {"table": HEADINGS[1], "visual": HEADINGS[2]}


def ensure_schema(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS problem_input_visual_choices (
            input_version_id BIGINT PRIMARY KEY NOT NULL REFERENCES problem_input_versions(id),
            source_ocr_result_id BIGINT NOT NULL REFERENCES problem_ocr_results(id),
            selected_context_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)


def load_context(connection, input_version_id):
    if not connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='problem_input_visual_choices'"
    ).fetchone():
        return None
    row = connection.execute(
        "SELECT selected_context_json FROM problem_input_visual_choices WHERE input_version_id=?",
        (input_version_id,),
    ).fetchone()
    return json.loads(row[0]) if row else None


def build_context(connection, latest, choices):
    if not isinstance(choices, dict) or set(choices) - SECTION_HEADINGS.keys() or any(
        not isinstance(source, str) or source not in {"qwen", "omniedu", "terra"} for source in choices.values()
    ):
        raise ValueError("사용 가능한 표·그림 판독 출처를 선택해 주세요.")
    if not choices:
        return None
    if latest["source_ocr_result_id"] is None:
        raise ValueError("사진 OCR 결과에서만 판독 출처를 선택할 수 있습니다.")
    row = connection.execute(
        "SELECT raw_response_json FROM problem_ocr_results WHERE id=?",
        (latest["source_ocr_result_id"],),
    ).fetchone()
    raw = json.loads(row[0] or "{}") if row else {}
    hybrid = raw.get("hybrid_transcription") or {}
    if "terra" in hybrid:
        allowed = {"table": "qwen", "visual": "terra"}
        if any(source != allowed[section] for section, source in choices.items()):
            raise ValueError("표는 Qwen, 그림은 Terra의 판독 결과에서 선택해 주세요.")
    elif "terra" in choices.values():
        raise ValueError("이 문제에는 Terra 판독 결과가 없습니다.")
    merged = hybrid.get("merged_sections") or {}
    if any(not isinstance(merged.get(heading), str) or not merged[heading].strip() for heading in HEADINGS):
        raise ValueError("선택할 수 있는 하이브리드 OCR 원문이 없습니다.")
    sections = dict(merged)
    sources = dict(hybrid.get("visual_sources") or {})
    for section, source in choices.items():
        model = hybrid.get(source) or {}
        transcript = model.get("transcription") or {}
        candidate = transcript.get("sections") or {}
        value = candidate.get(SECTION_HEADINGS[section])
        if (source in {"omniedu", "terra"} and model.get("status") != "needs_review") or (
            model.get("status") not in (None, "needs_review") or
            transcript.get("format_valid") is False or not isinstance(value, str) or not value.strip()
        ):
            raise ValueError("정상적으로 완료된 모델의 판독 결과만 선택할 수 있습니다.")
        sections[SECTION_HEADINGS[section]] = value
        sources[SECTION_HEADINGS[section]] = source

    _, extraction, _ = parse_transcription("\n\n".join(h + "\n" + sections[h] for h in HEADINGS))
    for condition in extraction["conditions"]:
        section = "table" if condition["label"].startswith("표") else (
            "visual" if condition["label"].startswith("그림") else None)
        if section is None:
            continue
        source = sources.get(SECTION_HEADINGS[section], "qwen_fallback")
        provider = {"qwen": "Qwen", "omniedu": "OmniEdu", "terra": "Terra"}.get(source, "Qwen 대체")
        suffix = "선택" if section in choices else "판독 후보"
        condition["label"] = condition["label"].split(" · ")[0] + f" · {provider} {suffix}"
        if source == "qwen_fallback" and condition["value"] not in ABSENT:
            condition["value"] = "미확정(OmniEdu 판독 실패 또는 결과 없음): " + condition["value"]
    return {
        "schema_version": "hybrid-visual-selection-v1",
        "choices": dict(choices), "source_ocr_result_id": latest["source_ocr_result_id"],
        "effective_sources": sources, "sections": sections, "condition_extraction": extraction,
        "models": {name: (hybrid.get(name) or {}).get("model")
                   for name in (("qwen", "terra") if "terra" in hybrid else ("qwen", "omniedu"))},
    }


def save_context(connection, input_version_id, context):
    if context is not None:
        connection.execute(
            """INSERT INTO problem_input_visual_choices
                (input_version_id, source_ocr_result_id, selected_context_json, created_at)
                VALUES (?, ?, ?, ?)""",
            (input_version_id, context["source_ocr_result_id"],
             json.dumps(context, ensure_ascii=False, allow_nan=False),
             datetime.now(timezone.utc).isoformat()),
        )


def apply_context(connection, submission):
    latest = submission["latest_input"]
    context = load_context(connection, latest["id"]) if latest else None
    submission["visual_selection"] = context
    if context is not None:
        if context["source_ocr_result_id"] != latest["source_ocr_result_id"]:
            raise ValueError("선택한 판독 결과의 원본 OCR이 다릅니다.")
        submission["condition_extraction"] = context["condition_extraction"]
        submission["hybrid_transcription"] = {
            **(submission.get("hybrid_transcription") or {}),
            "merged_sections": context["sections"], "visual_sources": context["effective_sources"],
        }
        if submission.get("problem_package"):
            submission["problem_package"] = {**submission["problem_package"], "visual_selection": context}
    return submission

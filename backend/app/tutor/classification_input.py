"""Build classification input from the confirmed version and selected visuals."""

import hashlib

from .visual_context import VISUAL_CONDITIONS_HEADING, visual_context


def classification_input(submission):
    latest = submission.get("latest_input") or {}
    if not latest.get("confirmed_at"):
        raise ValueError("문제 내용 확인 완료가 필요합니다.")
    content = latest["content_text"]
    selection = submission.get("visual_selection") or {}
    if (selection and selection.get("source_ocr_result_id") != latest.get("source_ocr_result_id")):
        raise ValueError("선택한 조건과 현재 입력의 원본 OCR이 다릅니다.")
    # visual_context includes explicit source choices and user-written notes,
    # never unselected model descriptions merely because they exist.
    context = visual_context(submission, content)
    notes = (context or {}).get("confirmed_conditions", "").strip()
    if notes:
        main = content.partition(VISUAL_CONDITIONS_HEADING)[0].rstrip()
        content = main + "\n\n" + VISUAL_CONDITIONS_HEADING + "\n" + notes
    layout = (submission.get("layout_detection") or {}).get("layout") or {}
    has_visuals = bool(context) or any(
        region.get("kind") in {"figure", "graph", "table"}
        for region in layout.get("regions", []) if isinstance(region, dict)
    )
    return content, has_visuals


def classification_input_metadata(submission):
    text, has_visuals = classification_input(submission)
    latest = submission["latest_input"]
    selection = submission.get("visual_selection") or {}
    return {"input_version_number": latest.get("version_number"),
            "source_ocr_result_id": latest.get("source_ocr_result_id"),
            "confirmed": True, "has_visuals": has_visuals,
            "selected_visual_sources": dict(selection.get("choices") or {}),
            "classification_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "unselected_model_conditions_included": False}

"""전체 사진을 두 모델이 읽고 본문과 시각 정보를 출처별로 연결한다."""

import re
from dataclasses import replace
from io import BytesIO
from time import monotonic

from .images import open_image
from .llama import Backend
from .retry import critical_signature
from .tables import find_invalid_frequency_class
from .trained import ABSENT, HEADINGS, TrainingAlignedOCRPipeline, parse_transcription


def model_record(result, model):
    transcript = result.get("trained_transcription")
    return {"model": model, "status": result.get("status", "failed"),
            "transcription": transcript, "issues": result.get("issues", []),
            "regions": result.get("regions", [])}


def mark_visual_candidates(extraction, sections, sources, warnings, *, missing_body=False):
    table, figure = HEADINGS[1:3]
    invalid_class = find_invalid_frequency_class(sections[table], sections[HEADINGS[0]])
    if invalid_class is not None:
        warnings.append({"code": "frequency_class_bounds_invalid",
                         "message": (f"표에서 읽은 계급 ‘{invalid_class}’의 앞 값이 뒤 값보다 크거나 같아요. "
                                     "원본에서 두 값을 확인해 주세요.")})
    for condition in extraction["conditions"]:
        heading = table if condition["label"].startswith("표") else figure if condition["label"].startswith("그림") else None
        if heading is None:
            continue
        omni = sources[heading] == "omniedu"
        provider = "OmniEdu" if omni else "Qwen 대체"
        condition["label"] = condition["label"].split(" · ")[0] + f" · {provider} 판독 후보"
        if not omni:
            condition["value"] = "미확정(OmniEdu 판독 실패 또는 결과 없음): " + condition["value"]
        elif missing_body or heading == table and invalid_class is not None:
            condition["value"] = "미확정(원본 확인 필요): " + condition["value"]


def fallback_result(primary, alternate, *, qwen_model, omniedu_model):
    """Only a complete OmniEdu transcription can replace the failed Qwen body."""
    succeeded = alternate.get("status") == "needs_review" and (
        (alternate.get("trained_transcription") or {}).get("format_valid") is True
    )
    result = dict(primary)
    for key in ("status", "text", "raw_text", "regions", "trained_transcription", "condition_extraction"):
        if key in alternate:
            result[key] = alternate[key]
    result["status"] = "needs_review" if succeeded else "failed"
    result["retry_exhausted"] = True
    sections = (alternate.get("trained_transcription") or {}).get("sections") if succeeded else None
    sources = dict.fromkeys(HEADINGS[1:3], "omniedu") if succeeded else {}
    result["hybrid_transcription"] = {
        "schema_version": "hybrid-transcription-v1", "status": "completed" if succeeded else "failed",
        "body_source": "omniedu" if succeeded else None, "fallback_reason": "qwen_failed",
        "visual_sources": sources,
        "qwen": model_record(primary, qwen_model), "omniedu": model_record(alternate, omniedu_model),
        "merged_sections": sections, "content_accuracy_verified": False,
    }
    warnings = list(primary.get("transcription_review_warnings", []))
    warnings.extend(alternate.get("transcription_review_warnings", []))
    if succeeded:
        notice = {"code": "qwen_failed_omniedu_used", "message": "Qwen 인식 실패로 OmniEdu 결과를 사용했어요. 원본과 비교해 확인해 주세요."}
        warnings.append(notice)
        mark_visual_candidates(result["condition_extraction"], sections, sources, warnings)
        result["issues"] = list(dict.fromkeys((*alternate.get("issues", []), *(warning["message"] for warning in warnings))))
    else:
        result["text"] = ""
        result["issues"] = [f"{name}: {issue}" for name, record in (("Qwen", primary), ("OmniEdu", alternate))
                            for issue in record.get("issues", [])]
    result["transcription_review_warnings"] = warnings
    return result


def merge_transcriptions(qwen, omniedu, *, qwen_model="qwen", omniedu_model="omniedu"):
    """원문 두 개를 보존하며 차이를 정답으로 자동 보정하지 않는다."""
    first = qwen["trained_transcription"]["sections"]
    second = (omniedu.get("trained_transcription") or {}).get("sections")
    omni_ok = omniedu.get("status") == "needs_review" and second is not None
    omni_body = second[HEADINGS[0]] if omni_ok else ""
    missing_omni_body = omni_ok and (not omni_body or omni_body in ABSENT)
    chosen, sources, warnings = dict(first), {}, []
    if not omni_ok:
        warnings.append({"code": "omniedu_unavailable", "message": "OmniEdu 판독을 완료하지 못했어요. 시각 정보는 Qwen의 미확정 후보로 보존했습니다."})
    elif missing_omni_body:
        warnings.append({"code": "hybrid_omniedu_body_missing",
                         "message": "OmniEdu의 본문 판독이 비어 있어요. 남아 있는 표·그림 후보를 원본에서 확인해 주세요."})
    elif critical_signature(first[HEADINGS[0]]) != critical_signature(omni_body):
        warnings.append({"code": "hybrid_body_difference", "message": "두 모델이 읽은 본문의 숫자·수식이 다릅니다. 표시된 Qwen 본문과 원본을 확인해 주세요.",
                         "first_text": first[HEADINGS[0]], "second_text": second[HEADINGS[0]],
                         "first_label": "Qwen 본문(현재 표시)", "second_label": "OmniEdu 참고 판독"})
    for heading, title in ((HEADINGS[1], "표"), (HEADINGS[2], "그림")):
        value = second[heading] if omni_ok else first[heading]
        sources[heading] = "omniedu" if omni_ok else "qwen_fallback"
        if omni_ok and value in ABSENT and first[heading] not in ABSENT:
            value, sources[heading] = first[heading], "qwen_fallback"
        chosen[heading] = value
        different = omni_ok and re.sub(r"\s+", "", first[heading]) != re.sub(r"\s+", "", second[heading])
        if different:
            warnings.append({"code": "hybrid_visual_difference", "message": f"두 모델의 {title} 판독이 다릅니다. 서로 다른 설명은 원본과 비교해 주세요.",
                             "section": "table" if heading == HEADINGS[1] else "visual",
                             "first_text": first[heading], "second_text": second[heading],
                             "first_label": "Qwen 판독 후보", "second_label": "OmniEdu 판독 후보"})
    unreadable = []
    for name, sections in (("Qwen", first), ("OmniEdu", second if omni_ok else None)):
        if sections and sections[HEADINGS[3]] not in ABSENT:
            unreadable.append(f"{name}: {sections[HEADINGS[3]]}")
    chosen[HEADINGS[3]] = "\n".join(unreadable) or "없음"
    joined = "\n\n".join(heading + "\n" + chosen[heading] for heading in HEADINGS)
    _, extraction, parse_warnings = parse_transcription(joined)
    warnings.extend(parse_warnings)
    mark_visual_candidates(extraction, chosen, sources, warnings, missing_body=missing_omni_body)
    layout = (qwen.get("layout_detection") or {}).get("layout") or {}
    if chosen[HEADINGS[2]] in ABSENT and any(node["kind"] in {"figure", "graph"} for node in layout.get("regions", [])):
        warnings.append({"code": "hybrid_figure_missing", "message": "그림 영역이 검출됐지만 두 모델의 설명이 비어 있어요. 그림 조건이 없다는 뜻은 아닙니다."})
    result = dict(qwen)
    result["condition_extraction"] = extraction
    result["hybrid_transcription"] = {
        "schema_version": "hybrid-transcription-v1", "status": "completed" if omni_ok and not missing_omni_body else "partial",
        "body_source": "qwen", "visual_sources": sources,
        "qwen": model_record(qwen, qwen_model),
        "omniedu": model_record(omniedu, omniedu_model),
        "merged_sections": chosen, "content_accuracy_verified": False,
    }
    result["transcription_review_warnings"] = list(qwen.get("transcription_review_warnings", []))
    result["issues"] = list(qwen.get("issues", []))
    for warning in warnings:
        if warning not in result["transcription_review_warnings"]:
            result["transcription_review_warnings"].append(warning)
        if warning["message"] not in result["issues"]:
            result["issues"].append(warning["message"])
    return result


class HybridOCRPipeline(TrainingAlignedOCRPipeline):
    def __init__(self, backend, omni_backend, **kwargs):
        super().__init__(backend, **kwargs)
        self.omni_backend = omni_backend
        self.format_retry_reserve = 60

    def stream(self, image, regions=None, *, check_text=False):
        primary = None
        for event in super().stream(image, regions, check_text=check_text):
            if event["type"] == "result":
                primary = event["result"]
            elif event["type"] != "conditions_complete":
                yield event
        if primary is None:
            raise ValueError("Qwen의 전체 문제 판독 결과가 없습니다.")
        recovering = primary["status"] != "needs_review"
        stage = "omniedu_fallback" if recovering else "omniedu"
        yield {"type": "stage", "stage": stage}
        try:
            remaining = self.deadline - monotonic() if self.deadline is not None else float("inf")
            if remaining <= 1:
                raise TimeoutError("전체 OCR 제한 시간이 끝나 OmniEdu 판독을 시작하지 못했습니다.")
            # Qwen이 확정한 회전만 적용한다. 같은 문제 전체를 사용하며 도형만 자르지 않는다.
            with open_image(image) as original:
                source = original.rotate(primary["rotation_ccw"], expand=True)
                try:
                    with BytesIO() as output:
                        source.save(output, "PNG")
                        content = output.getvalue()
                finally:
                    source.close()
            backend = self.omni_backend
            if isinstance(backend, Backend):
                backend = replace(backend, timeout=max(1, min(backend.timeout, remaining)))
            secondary = TrainingAlignedOCRPipeline(backend, primary_engine="qwen", allow_missing_body=not recovering)
            secondary.max_tokens = self.max_tokens
            secondary.deadline = self.deadline
            alternate = None
            for event in secondary.stream(content):
                if event["type"] == "result":
                    alternate = event["result"]
                elif recovering and event["type"] != "conditions_complete":
                    # region_start clears the failed live preview before OmniEdu deltas.
                    yield {**event, **({"stage": stage} if event["type"] == "stage" else {}), "model": "omniedu"}
                # Successful Qwen body is never replaced by secondary live deltas.
            if alternate is None:
                raise ValueError("OmniEdu의 전체 문제 판독 결과가 없습니다.")
        except Exception as error:
            alternate = {"status": "failed", "issues": [str(error)]}
        combine = fallback_result if recovering else merge_transcriptions
        result = combine(primary, alternate,
                                      qwen_model=getattr(self.paddle, "model_name", None) or "qwen",
                                      omniedu_model=getattr(self.omni_backend, "model_name", None) or "omniedu")
        yield {"type": "conditions_complete", "status": result["condition_extraction"]["status"],
               "count": len(result["condition_extraction"]["conditions"])}
        yield {"type": "result", "result": result}

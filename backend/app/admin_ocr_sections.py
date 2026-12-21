# 두 판독기가 공유하는 네 개의 제목을 유지한 OCR 검수 본문

import re

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ocr.trained import ABSENT, HEADINGS


BODY_SCOPE = "qwen_body_equations_choices"
FULL_SCOPE = "hybrid_full_transcription"
SECTION_KEYS = ("body", "table", "visual", "unreadable")


class ReviewedSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=24000, strict=True)
    table: str = Field(min_length=1, max_length=24000, strict=True)
    visual: str = Field(min_length=1, max_length=24000, strict=True)
    unreadable: str = Field(min_length=1, max_length=24000, strict=True)

    @model_validator(mode="after")
    def validate_complete_review(self):
        for value in self.model_dump().values():
            if not value.strip():
                raise ValueError("모든 검수 항목을 입력해 주세요. 해당 항목이 없으면 '없음'으로 적어 주세요.")
            if any(re.search(r"(?m)^\s*" + re.escape(heading) + r"\s*$", value) for heading in HEADINGS):
                raise ValueError("항목 제목은 자동으로 붙습니다. 입력란에는 해당 내용만 적어 주세요.")
        if self.body.strip() in ABSENT:
            raise ValueError("본문과 선택지를 입력해 주세요.")
        if len(self.transcription()) > 24000:
            raise ValueError("전체 검수본은 항목 제목을 포함해 24,000자 이내여야 합니다.")
        return self

    def transcription(self):
        values = self.model_dump()
        return "\n\n".join(heading + "\n" + values[key] for key, heading in zip(SECTION_KEYS, HEADINGS))


def recognized_sections(raw, body):
    # 이전 기록에 없는 정보는 ‘없음’으로 단정하지 않고 미확인 처리
    raw = raw if isinstance(raw, dict) else {}
    hybrid = raw.get("hybrid_transcription") or {}
    trained = raw.get("trained_transcription") or {}
    merged = hybrid.get("merged_sections") if isinstance(hybrid, dict) else None
    original = trained.get("sections") if isinstance(trained, dict) else None
    merged = merged if isinstance(merged, dict) else {}
    original = original if isinstance(original, dict) else {}
    result = {"body": body, "table": None, "visual": None, "unreadable": None}
    for key, heading in zip(SECTION_KEYS[1:], HEADINGS[1:]):
        value = merged.get(heading, original.get(heading))
        result[key] = value if isinstance(value, str) else None

    # 네 구역으로 나뉜 본문 없이 조건만 저장한 이전 형식 지원
    extraction = raw.get("condition_extraction") or {}
    buckets = {key: [] for key in SECTION_KEYS[1:]}
    conditions = extraction.get("conditions", []) if isinstance(extraction, dict) else []
    for condition in conditions if isinstance(conditions, list) else []:
        if not isinstance(condition, dict):
            continue
        label = str(condition.get("label", ""))
        value = condition.get("source_text") or condition.get("value")
        if not isinstance(value, str) or not value.strip():
            continue
        key = "table" if label.startswith("표") or condition.get("kind") == "table" else (
            "unreadable" if label.startswith("판독 불가") else "visual")
        buckets[key].append(value)
    for key, values in buckets.items():
        if result[key] is None and values:
            result[key] = "\n".join(values)
    return result

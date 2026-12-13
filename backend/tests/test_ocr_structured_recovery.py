"""Recovery must preserve originals and cannot invent missing printed content."""

from time import monotonic
import pytest

from app.ocr.body_quality import transcription_warnings
from app.ocr.trained import TrainingAlignedOCRPipeline, read_transcription
from app.ocr.hybrid import HybridOCRPipeline
from test_trained_ocr import Backend, TEXT, photo


def test_cosmetic_headers_recover_without_rewriting_values_or_raw_response():
    original = TEXT.replace("[표]", "**[표]**:")
    result = TrainingAlignedOCRPipeline(Backend(original)).recognize(photo())
    assert result["status"] == "needs_review"
    assert result["trained_transcription"]["raw_text"] == original
    assert result["trained_transcription"]["format_recovered"]
    assert "26°" in result["text"] and "68°" in result["text"]
    assert not result["trained_transcription"]["content_accuracy_verified"]


def test_reordered_complete_sections_can_be_recovered():
    source = "[표]\n없음\n[본문과 선택지]\nx=-3 ① -3 ② 3\n[판독 불가]\n없음\n[그림에 표시된 정보]\n없음"
    sections, _, _, recovered = read_transcription(source)
    assert recovered and sections["[본문과 선택지]"] == "x=-3 ① -3 ② 3"


@pytest.mark.parametrize("source", [
    "[본문과 선택지]\nx=-3\n[표]\n[그림에 표시된 정보]\n없음\n[판독 불가]\n없음",
    "[본문과 선택지]\nx=-3\n[표]\n없음\n[판독 불가]\n없음",
    TEXT.replace("[표]", "[표]\n[표]"),
])
def test_missing_empty_or_duplicate_sections_are_not_synthesized(source):
    with pytest.raises(ValueError):
        read_transcription(source)


class SequenceBackend(Backend):
    def __init__(self, values):
        super().__init__()
        self.values = iter(values)

    def stream(self, image, prompt, max_tokens):
        self.calls.append((image, prompt, max_tokens))
        yield {"type": "complete", "text": next(self.values), "finish_reason": "stop"}


def test_one_format_reread_keeps_both_original_responses():
    incomplete = TEXT.replace("[표]", "[표 없음]")
    backend = SequenceBackend([incomplete, TEXT])
    result = TrainingAlignedOCRPipeline(backend).recognize(photo())
    assert result["status"] == "needs_review"
    attempts = result["trained_transcription"]["attempts"]
    assert [a["text"] for a in attempts] == [incomplete, TEXT]
    assert len(backend.calls) == 2
    assert result["trained_transcription"]["raw_text"] == TEXT


def test_format_reread_does_not_exceed_remaining_budget():
    backend = Backend(TEXT.replace("[표]", "[표 없음]"))
    pipeline = TrainingAlignedOCRPipeline(backend)
    pipeline.deadline = monotonic() + 5
    result = pipeline.recognize(photo())
    assert result["status"] == "failed" and len(backend.calls) == 1


def test_configured_longer_budget_reaches_model_instead_of_silent_768_cap():
    backend = Backend()
    pipeline = TrainingAlignedOCRPipeline(backend)
    pipeline.max_tokens = 2048
    pipeline.recognize(photo())
    assert backend.calls[0][2] == 2048


def test_repetition_does_not_trigger_format_loop_and_falls_back_to_other_model():
    qwen, omni = Backend(TEXT, "repetition"), Backend(TEXT)
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert len(qwen.calls) == len(omni.calls) == 1
    assert result["hybrid_transcription"]["body_source"] == "omniedu"
    assert result["hybrid_transcription"]["qwen"]["transcription"]["failure_category"] == "repetition"


def test_mixed_duplicate_choice_markers_and_unreadable_text_are_flagged():
    codes = {w["code"] for w in transcription_warnings(r"다음 식의 값은? ① 3 \textcircled{1} 4 [판독 불가]")}
    assert {"duplicate_choice_labels", "body_unreadable"} <= codes


def test_hybrid_format_retry_reserves_time_for_the_alternate_model():
    qwen, omni = Backend(TEXT.replace("[표]", "[표 없음]")), Backend(TEXT)
    pipeline = HybridOCRPipeline(qwen, omni)
    pipeline.deadline = monotonic() + 45
    result = pipeline.recognize(photo())
    assert len(qwen.calls) == len(omni.calls) == 1
    assert result["hybrid_transcription"]["body_source"] == "omniedu"

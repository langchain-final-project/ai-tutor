"""Text/image OCR contracts, without model downloads or GPU inference."""

from contextlib import contextmanager
from io import BytesIO
import importlib
import json
from pathlib import Path

from PIL import Image
import pytest

from app.ocr.problem_package import build_problem_package
from app.ocr.trained import HEADINGS, TEXT_IMAGE_PROMPT, TextImageOCRPipeline


BODY = r"함수 \(y=x^2+1\)의 그래프를 보고 답하시오. ① 1 ② 2"
RESPONSE = f"[본문과 선택지]\n{BODY}\n[판독 불가]\n없음"


class Backend:
    def __init__(self, text=RESPONSE, finish="stop"):
        self.text, self.finish, self.calls = text, finish, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, max_tokens):
        self.calls.append((image, prompt, max_tokens))
        yield {"type": "complete", "text": self.text, "finish_reason": self.finish}


def photo():
    output = BytesIO()
    with Image.new("RGB", (100, 80), "white") as image:
        image.save(output, "PNG")
    return output.getvalue()


def test_text_formulas_are_preserved_without_generated_visual_conditions():
    backend = Backend()
    pipeline = TextImageOCRPipeline(backend)
    pipeline.max_tokens = 2048
    result = pipeline.recognize(photo())
    assert result["status"] == "needs_review"
    assert result["text"] == BODY
    assert result["condition_extraction"]["conditions"] == []
    assert "hybrid_transcription" not in result
    assert result["trained_transcription"]["prompt_version"] == "qwen-full-content-v6"
    assert tuple(result["trained_transcription"]["sections"]) == HEADINGS
    assert len(backend.calls) == 1
    assert backend.calls[0][1:] == (TEXT_IMAGE_PROMPT, 2048)


def test_qwen_table_is_preserved_while_generated_diagram_text_is_excluded():
    response = f"[본문과 선택지]\n{BODY}\n[표]\n임의의 표\n[그림에 표시된 정보]\n임의의 각도 30도\n[판독 불가]\n없음"
    result = TextImageOCRPipeline(Backend(response)).recognize(photo())
    assert result["text"] == BODY + "\n\n[표]\n임의의 표"
    assert result["raw_text"] == response
    assert result["condition_extraction"]["conditions"] == []
    sections = result["trained_transcription"]["sections"]
    assert sections[HEADINGS[1]] == "임의의 표"
    assert sections[HEADINGS[2]] == "없음"


def test_unreadable_body_remains_a_review_warning():
    result = TextImageOCRPipeline(Backend(RESPONSE.replace("없음", "본문 마지막 수식은 판독 불가"))).recognize(photo())
    assert any(w["code"] == "trained_unreadable" for w in result["transcription_review_warnings"])
    assert result["condition_extraction"]["conditions"] == []


@pytest.mark.parametrize("response", [
    "본문만", RESPONSE.replace(BODY, "없음"),
    RESPONSE.replace(BODY, ""),
    RESPONSE + "\n[본문과 선택지]\n중복",
    RESPONSE + "\n[판독 불가]\n중복",
    RESPONSE + "\n[표]\n순서가 잘못된 표",
])
def test_invalid_or_empty_body_is_not_saved_as_success(response):
    result = TextImageOCRPipeline(Backend(response)).recognize(photo())
    assert result["status"] == "failed"
    assert not result["text"]


@pytest.mark.parametrize("suffix", [
    "",
    "\n[표]\n없음",
    "\n[표]\n",
    "\n[판독 불가]\n",
    "\n[표]\n[판독 불가]\n",
    "\n[표]\n[그림에 표시된 정보]\n[판독 불가]\n",
    "\n[표]\n| 점수 | 도수 |\n| 60~80 | 10 |",
    # Regression: the failed 10–11 OCR output omitted only the last heading.
    "\n[표]\n없음\n[그림에 표시된 정보]\n없음",
])
def test_optional_sections_do_not_require_a_reread_or_claim_verified_accuracy(suffix):
    response = f"[본문과 선택지]\n{BODY}{suffix}"
    backend = Backend(response)
    result = TextImageOCRPipeline(backend).recognize(photo())
    assert result["status"] == "needs_review"
    expected = BODY + "\n\n" + suffix.lstrip("\n") if "| 점수 |" in suffix else BODY
    assert result["text"] == expected
    assert result["raw_text"] == response
    assert result["trained_transcription"]["content_accuracy_verified"] is False
    assert result["condition_extraction"]["conditions"] == []
    assert not any(w["code"] in {"trained_unreadable", "transcription_format_recovered"}
                   for w in result["transcription_review_warnings"])
    assert len(backend.calls) == 1


def test_optional_table_and_unreadable_notes_are_both_preserved():
    table = "| 점수 | 도수 |\n| 60~80 | [판독 불가] |"
    response = f"[본문과 선택지]\n{BODY}\n[표]\n{table}\n[판독 불가]\n도수 한 칸 확인 필요"
    result = TextImageOCRPipeline(Backend(response)).recognize(photo())
    assert result["status"] == "needs_review"
    assert result["text"] == BODY + "\n\n[표]\n" + table
    assert result["trained_transcription"]["sections"][HEADINGS[3]] == "도수 한 칸 확인 필요"
    assert any(w["code"] == "trained_unreadable" for w in result["transcription_review_warnings"])


def test_empty_optional_table_still_warns_when_layout_detected_a_table():
    class Layout:
        def detect(self, image):
            return {"status": "detected", "layout": {
                "image_size": [100, 80], "regions": [
                    {"id": "table", "kind": "table", "bbox": [10, 10, 90, 70], "reading_order": 0},
                ],
            }}
    response = f"[본문과 선택지]\n{BODY}\n[표]\n[판독 불가]\n"
    result = TextImageOCRPipeline(Backend(response), layout_detector=Layout()).recognize(photo())
    assert result["status"] == "needs_review"
    assert result["raw_text"] == response
    assert any(w["code"] == "qwen_table_missing" for w in result["transcription_review_warnings"])


@pytest.mark.parametrize("response", [
    f"### [본문과 선택지]\n{BODY}",
    f"```text\n[본문과 선택지]\n{BODY}\n```",
])
def test_optional_sections_allow_cosmetic_header_recovery(response):
    result = TextImageOCRPipeline(Backend(response)).recognize(photo())
    assert result["status"] == "needs_review"
    assert result["text"] == BODY
    assert result["raw_text"] == response
    assert result["trained_transcription"]["format_recovered"] is True


@pytest.mark.parametrize("response", [RESPONSE, f"[본문과 선택지]\n{BODY}\n[표]\n[판독 불가]\n"])
def test_truncated_body_fails_without_omniedu_fallback(response):
    backend = Backend(response, finish="length")
    events = list(TextImageOCRPipeline(backend).stream(photo()))
    assert events[-1]["result"]["status"] == "failed"
    assert not any("omniedu" in str(event.get("stage", "")) for event in events)
    assert len(backend.calls) == 1


def test_layout_boxes_never_mask_text_or_drawings_for_qwen_or_the_package():
    class Layout:
        def detect(self, image):
            return {"status": "detected", "layout": {
                "image_size": [100, 80], "regions": [
                    {"id": "picture", "kind": "figure", "bbox": [50, 10, 95, 70], "reading_order": 0},
                ],
            }}
    output = BytesIO()
    with Image.new("RGB", (100, 80), "red") as image:
        image.save(output, "PNG")
    original = output.getvalue()
    backend = Backend()
    result = TextImageOCRPipeline(backend, layout_detector=Layout()).recognize(original)
    with Image.open(BytesIO(backend.calls[0][0])) as model_input:
        assert model_input.getpixel((60, 20)) == (255, 0, 0)
        assert model_input.getpixel((10, 20)) == (255, 0, 0)
    from app.ocr.problem_package import package_archive
    from zipfile import ZipFile
    package = build_problem_package(original, result, package_id="masked-input")
    with ZipFile(BytesIO(package_archive(original, package))) as archive:
        with Image.open(BytesIO(archive.read("figure-1.png"))) as crop:
            assert crop.getpixel((10, 10)) == (255, 0, 0)


def test_successful_detection_with_no_visuals_is_distinct_from_unavailable_detector():
    result = TextImageOCRPipeline(Backend()).recognize(photo())
    result["layout_detection"] = {"status": "not_detected", "layout": {
        "image_size": [100, 80], "regions": [
            {"id": "root", "kind": "group", "bbox": [0, 0, 100, 80], "reading_order": 0},
        ],
    }}
    package = build_problem_package(photo(), result, package_id="empty-layout")
    assert package["status"] == "ready"
    assert package["visuals"] == []
    assert package["warnings"] == []


@pytest.mark.parametrize('finish', ['stop', 'repetition', 'length'])
def test_generated_drawing_code_is_never_accepted_as_printed_math(finish):
    from app.ocr.retry import assess_result
    response = '[본문과 선택지]\n다각형이 아닌 것은?\n① \\begin{tikzpicture}\n\\draw (0,0) circle (1);'
    backend = Backend(response, finish=finish)
    result = TextImageOCRPipeline(backend).recognize(photo())
    assert result['status'] == 'failed' and result['text'] == ''
    assert result['raw_text'] == response
    assert result['trained_transcription']['failure_category'] == 'diagram_codegen'
    assert 'diagram_codegen' in assess_result(result)['retry_reasons']
    assert len(backend.calls) == 1  # The outer retry owns the one corrective reread.

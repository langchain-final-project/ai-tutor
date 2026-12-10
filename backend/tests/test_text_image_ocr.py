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
    assert result["trained_transcription"]["prompt_version"] == "qwen-body-tables-v2"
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


@pytest.mark.parametrize("response", ["본문만", RESPONSE.replace(BODY, "없음"), RESPONSE.replace("[판독 불가]", "[표]"), RESPONSE + "\n[본문과 선택지]\n중복"])
def test_invalid_or_empty_body_is_not_saved_as_success(response):
    result = TextImageOCRPipeline(Backend(response)).recognize(photo())
    assert result["status"] == "failed"
    assert not result["text"]


def test_truncated_body_fails_without_omniedu_fallback():
    backend = Backend(finish="length")
    events = list(TextImageOCRPipeline(backend).stream(photo()))
    assert events[-1]["result"]["status"] == "failed"
    assert not any("omniedu" in str(event.get("stage", "")) for event in events)
    assert len(backend.calls) == 1


def test_visuals_are_masked_only_for_qwen_and_original_crops_keep_their_pixels():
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
        assert model_input.getpixel((60, 20)) == (255, 255, 255)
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



"""모델별 역할·전체 이미지·판독 차이·웹 저장의 회귀 검사."""

from contextlib import contextmanager, closing
from io import BytesIO
from pathlib import Path
import sqlite3
import json

from fastapi.testclient import TestClient
from PIL import Image

from app.ocr.hybrid import HybridOCRPipeline
from app.ocr.trained import TRAINING_PROMPT
from app.ocr_jobs import build_qwen_pipeline
from app.ocr_jobs import OCRJobManager
from app.submission_api import create_submission_app


def transcription(body, figure="없음", table="없음", unreadable="없음"):
    return f"[본문과 선택지]\n{body}\n\n[표]\n{table}\n\n[그림에 표시된 정보]\n{figure}\n\n[판독 불가]\n{unreadable}"


class Backend:
    def __init__(self, text, name, finish="stop"):
        self.text, self.model_name, self.finish, self.calls = text, name, finish, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, max_tokens):
        with Image.open(BytesIO(image)) as source:
            self.calls.append((source.size, source.getpixel((0, 0)), prompt))
        yield {"type": "delta", "text": self.text}
        yield {"type": "complete", "text": self.text, "finish_reason": self.finish}


def photo():
    with Image.new("RGB", (120, 80), "gray") as image:
        output = BytesIO()
        image.save(output, "PNG")
        return output.getvalue()


def pair():
    return (Backend(transcription("∠ABC=26° ①62° ②65°", "Qwen의 그림 설명"), "qwen"),
            Backend(transcription("∠ABC=26° ①62° ②68°", "B–A–D는 같은 직선 위. x는 ∠DCE."), "omniedu"))


def test_full_photos_same_prompt_and_roles_are_preserved_with_conflict_candidates():
    qwen, omni = pair()
    events = list(HybridOCRPipeline(qwen, omni, primary_engine="qwen").stream(photo()))
    results = [event["result"] for event in events if event["type"] == "result"]
    assert len(results) == 1
    result = results[0]
    assert result["text"] == "∠ABC=26° ①62° ②65°"
    assert qwen.calls == omni.calls == [((120, 80), (128, 128, 128), TRAINING_PROMPT)]
    assert result["hybrid_transcription"]["status"] == "completed"
    condition = result["condition_extraction"]["conditions"][0]
    assert "OmniEdu" in condition["label"]
    assert "∠DCE" in condition["value"]
    assert condition["value"].startswith("미확정")
    assert condition["source_text"] == "B–A–D는 같은 직선 위. x는 ∠DCE."
    assert {warning["code"] for warning in result["transcription_review_warnings"]} >= {"hybrid_body_difference", "hybrid_visual_difference"}
    assert not any(event.get("text") == omni.text for event in events if event["type"] == "delta")


def test_failed_omniedu_retains_qwen_candidates_and_marks_partial():
    qwen = Backend(transcription("본문", "Qwen 그림"), "qwen")
    omni = Backend("중간에 잘린 응답", "omniedu", "length")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["text"] == "본문"
    assert result["hybrid_transcription"]["status"] == "partial"
    assert "Qwen 대체" in result["condition_extraction"]["conditions"][0]["label"]
    assert result["hybrid_transcription"]["omniedu"]["transcription"]["raw_text"] == "중간에 잘린 응답"


def test_missing_visual_information_is_not_silently_deleted():
    qwen = Backend(transcription("본문", "선분 AB"), "qwen")
    omni = Backend(transcription("본문"), "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["hybrid_transcription"]["visual_sources"]["[그림에 표시된 정보]"] == "qwen_fallback"
    assert "선분 AB" in result["condition_extraction"]["conditions"][0]["value"]


def test_secondary_gets_the_same_corrected_orientation_once():
    qwen, omni = pair()

    class Orientation:
        def detect(self, image):
            assert image.size == (120, 80)
            return {"status": "corrected", "rotation_ccw": 90}

    result = HybridOCRPipeline(qwen, omni, orientation_detector=Orientation()).recognize(photo())
    assert result["rotation_ccw"] == 90
    assert qwen.calls[0][0] == omni.calls[0][0] == (80, 120)


def test_factory_configures_distinct_models(monkeypatch):
    monkeypatch.setenv("DIDGO_QWEN_MODEL", "qwen3vl-4b-ocr-lora")
    monkeypatch.setenv("DIDGO_QWEN_OCR_MODE", "hybrid")
    pipeline = build_qwen_pipeline()
    assert isinstance(pipeline, HybridOCRPipeline)
    assert pipeline.paddle.model_name == "qwen3vl-4b-ocr-lora"
    assert pipeline.omni_backend.model_name == "omniedu-4b-ocr-lora"


def test_default_factory_and_job_metadata_always_identify_both_models(monkeypatch, tmp_path):
    for name in ("DIDGO_QWEN_OCR_MODE", "DIDGO_QWEN_MODEL", "DIDGO_OMNIEDU_MODEL", "DIDGO_QWEN_URL", "DIDGO_OMNIEDU_URL"):
        monkeypatch.delenv(name, raising=False)
    pipeline = build_qwen_pipeline()
    assert isinstance(pipeline, HybridOCRPipeline)
    assert pipeline.paddle.url == pipeline.omni_backend.url == "http://127.0.0.1:8091/v1"
    manager = OCRJobManager(tmp_path / "not-opened.sqlite3")
    assert manager.model_name == "qwen3vl-4b-ocr-lora+omniedu-4b-ocr-lora"
    assert manager.pipeline_version == "qwen-omniedu-v1-hybrid"


def test_web_job_persists_both_model_outputs_and_selected_conditions(tmp_path, monkeypatch):
    path = tmp_path / "hybrid.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(path)) as connection:
        for filename in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql", "004_problem_submissions.sqlite.sql",
                         "005_problem_ocr_jobs.sqlite.sql", "006_problem_ocr_regions.sqlite.sql"):
            connection.executescript((migrations / filename).read_text(encoding="utf-8"))
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda image: {"policy_version": "test", "status": "no_warning", "warnings": []})
    qwen, omni = pair()
    app = create_submission_app(path, dev_token="hybrid-test", owner_id="test-owner",
                                pipeline_factory=lambda: HybridOCRPipeline(qwen, omni, primary_engine="qwen"))
    headers = {"Authorization": "Bearer hybrid-test"}
    with TestClient(app) as client:
        uploaded = client.post("/submissions/photo", headers=headers, files={"files": ("math.png", photo(), "image/png")})
        sid = uploaded.json()["id"]
        region = {"coordinate_space": "exif_transposed", "image_size": [120, 80], "bbox": [0, 0, 120, 80]}
        assert client.post(f"/submissions/{sid}/ocr", headers=headers, json={"region": region}).status_code == 202
        app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
        saved = client.get(f"/submissions/{sid}", headers=headers).json()
        assert saved["latest_input"]["content_text"] == "∠ABC=26° ①62° ②65°"
        # Preserve the current public API shape. Both model outputs are retained
        # in the existing raw OCR history, without a DB migration/new API field.
        with closing(sqlite3.connect(path)) as connection:
            raw = json.loads(connection.execute(
                "SELECT raw_response_json FROM problem_ocr_results ORDER BY rowid DESC LIMIT 1"
            ).fetchone()[0])
        assert raw["hybrid_transcription"]["omniedu"]["transcription"]["raw_text"] == omni.text
        assert "OmniEdu" in saved["condition_extraction"]["conditions"][0]["label"]
        assert any(warning["code"] == "hybrid_body_difference" for warning in saved["ocr_review"]["review_warnings"])
        assert len(qwen.calls) == len(omni.calls) == 1

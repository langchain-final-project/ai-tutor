"""모델별 역할·전체 이미지·판독 차이·웹 저장의 회귀 검사."""

from contextlib import contextmanager, closing
from io import BytesIO
from pathlib import Path
import sqlite3
from time import monotonic
import pytest

from fastapi.testclient import TestClient
from PIL import Image
import pytest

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


def pair(omni_table="없음"):
    return (Backend(transcription("∠ABC=26° ①62° ②65°", "Qwen의 그림 설명"), "qwen"),
            Backend(transcription("∠ABC=26° ①62° ②68°", "B–A–D는 같은 직선 위. x는 ∠DCE.", table=omni_table), "omniedu"))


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
    assert condition["value"] == condition["source_text"]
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
    assert result["condition_extraction"]["conditions"][0]["value"].startswith("미확정(OmniEdu 판독 실패 또는 결과 없음): ")
    assert result["hybrid_transcription"]["omniedu"]["transcription"]["raw_text"] == "중간에 잘린 응답"


@pytest.mark.parametrize("body", ("없음", "", "해당 없음."))
def test_missing_omniedu_body_preserves_its_visuals_as_review_candidates(body):
    qwen = Backend(transcription("∠ABC=26°를 확인하세요.", "선분 AB", table="Qwen 표"), "qwen")
    # 두 모델이 같은 그림을 읽어도 본문이 빠진 OmniEdu 결과는 후보로 남긴다.
    raw = transcription(body, figure="선분 AB")
    omni = Backend(raw, "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())

    hybrid = result["hybrid_transcription"]
    assert result["text"] == "∠ABC=26°를 확인하세요."
    assert hybrid["status"] == "partial"
    assert hybrid["content_accuracy_verified"] is False
    assert hybrid["omniedu"]["transcription"]["raw_text"] == raw
    assert hybrid["visual_sources"] == {"[표]": "qwen_fallback", "[그림에 표시된 정보]": "omniedu"}
    table, figure = result["condition_extraction"]["conditions"]
    assert "Qwen 대체" in table["label"] and table["source_text"] == "Qwen 표"
    assert "OmniEdu" in figure["label"] and figure["source_text"] == "선분 AB"
    assert figure["value"].startswith("미확정")
    codes = {warning["code"] for warning in result["transcription_review_warnings"]}
    assert "hybrid_omniedu_body_missing" in codes and "hybrid_body_difference" not in codes


@pytest.mark.parametrize(("raw", "finish"), (
    (transcription("없음", unreadable="보이지 않음"), "stop"),
    (transcription("없음", figure="각 C는 직각").replace("[표]", "[그림에 표시된 정보]"), "stop"),
    (transcription("없음", figure="각 C는 직각"), "length"),
))
def test_missing_omniedu_body_requires_complete_structured_visual_content(raw, finish):
    qwen = Backend(transcription("본문", "Qwen 그림"), "qwen")
    result = HybridOCRPipeline(qwen, Backend(raw, "omniedu", finish)).recognize(photo())

    assert result["hybrid_transcription"]["status"] == "partial"
    assert result["hybrid_transcription"]["omniedu"]["status"] == "failed"
    assert result["hybrid_transcription"]["visual_sources"]["[그림에 표시된 정보]"] == "qwen_fallback"


@pytest.mark.parametrize("alternate_body", ["없음", "참고 본문"])
def test_missing_qwen_body_needs_a_complete_omniedu_to_recover(alternate_body):
    qwen = Backend(transcription("없음", figure="각 C는 직각"), "qwen")
    omni = Backend(transcription(alternate_body, figure="선분 AB"), "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())

    assert len(omni.calls) == 1
    if alternate_body == "없음":
        assert result["status"] == "failed" and result["text"] == ""
    else:
        assert result["status"] == "needs_review" and result["text"] == alternate_body
        assert result["hybrid_transcription"]["body_source"] == "omniedu"


def test_missing_visual_information_is_not_silently_deleted():
    qwen = Backend(transcription("본문", "선분 AB"), "qwen")
    omni = Backend(transcription("본문"), "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["hybrid_transcription"]["visual_sources"]["[그림에 표시된 정보]"] == "qwen_fallback"
    assert "선분 AB" in result["condition_extraction"]["conditions"][0]["value"]
    assert result["condition_extraction"]["conditions"][0]["value"].startswith("미확정(OmniEdu 판독 실패 또는 결과 없음): ")


def test_repeating_qwen_is_replaced_only_by_a_complete_omniedu_transcript():
    qwen = Backend("직선으로 " * 60, "qwen", "repetition")
    omni = Backend(transcription("OmniEdu 전체 본문 ① 컴퍼스 ② 자", "점 P는 직선 밖에 있다."), "omniedu")
    events = list(HybridOCRPipeline(qwen, omni).stream(photo()))
    result = events[-1]["result"]
    assert result["status"] == "needs_review"
    assert result["text"] == "OmniEdu 전체 본문 ① 컴퍼스 ② 자"
    assert result["hybrid_transcription"]["body_source"] == "omniedu"
    assert result["hybrid_transcription"]["qwen"]["status"] == "failed"
    assert result["hybrid_transcription"]["qwen"]["regions"][0]["text"] == qwen.text
    assert result["retry_exhausted"] is True
    assert result["regions"][0]["finish_reason"] == "stop"
    assert any(w["code"] == "qwen_failed_omniedu_used" for w in result["transcription_review_warnings"])
    assert any(e.get("stage") == "omniedu_fallback" for e in events)
    assert any(e.get("model") == "omniedu" and e["type"] == "region_start" for e in events)
    assert len(qwen.calls) == len(omni.calls) == 1
    assert qwen.calls == omni.calls


def test_both_failed_models_keep_partial_outputs_without_creating_a_successful_body():
    qwen = Backend("Qwen 반복 " * 20, "qwen", "repetition")
    omni = Backend("OmniEdu 중간 출력", "omniedu", "length")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["status"] == "failed" and result["text"] == ""
    assert result["retry_exhausted"] is True
    assert result["hybrid_transcription"]["body_source"] is None
    assert result["hybrid_transcription"]["qwen"]["regions"][0]["text"] == qwen.text
    assert result["hybrid_transcription"]["omniedu"]["regions"][0]["text"] == omni.text
    assert len(qwen.calls) == len(omni.calls) == 1


def test_incomplete_omniedu_format_is_not_accepted_as_a_recovered_problem():
    qwen = Backend("중단", "qwen", "repetition")
    omni = Backend("본문만 있고 네 항목은 없는 응답", "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["status"] == "failed"
    assert result["hybrid_transcription"]["omniedu"]["transcription"]["format_valid"] is False


def test_expired_total_budget_does_not_start_another_model_request():
    qwen = Backend("중단", "qwen", "repetition")
    omni = Backend(transcription("본문"), "omniedu")
    pipeline = HybridOCRPipeline(qwen, omni)
    pipeline.deadline = monotonic() - 1
    result = pipeline.recognize(photo())
    assert result["status"] == "failed" and result["retry_exhausted"] is True
    assert len(qwen.calls) == 1 and not omni.calls
    assert result["hybrid_transcription"]["omniedu"]["issues"]


@pytest.mark.parametrize("recover", [False, True])
def test_web_job_preserves_both_models_and_does_not_repeat_the_failed_pair(tmp_path, monkeypatch, recover):
    path = tmp_path / "failed-hybrid.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(path)) as connection:
        for filename in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql", "004_problem_submissions.sqlite.sql",
                         "005_problem_ocr_jobs.sqlite.sql", "006_problem_ocr_regions.sqlite.sql"):
            connection.executescript((migrations / filename).read_text(encoding="utf-8"))
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda image: {"policy_version": "test", "status": "no_warning", "warnings": []})
    qwen = Backend("직선으로 " * 60, "qwen", "repetition")
    omni = Backend(transcription("OmniEdu 대체 본문", "점 P") if recover else "OmniEdu 중단", "omniedu", "stop" if recover else "length")
    app = create_submission_app(path, dev_token="hybrid-test", owner_id="test-owner",
                                pipeline_factory=lambda: HybridOCRPipeline(qwen, omni))
    headers = {"Authorization": "Bearer hybrid-test"}
    with TestClient(app) as client:
        uploaded = client.post("/submissions/photo", headers=headers, files={"files": ("math.png", photo(), "image/png")})
        sid = uploaded.json()["id"]
        region = {"coordinate_space": "exif_transposed", "image_size": [120, 80], "bbox": [0, 0, 120, 80]}
        assert client.post(f"/submissions/{sid}/ocr", headers=headers, json={"region": region}).status_code == 202
        app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
        saved = client.get(f"/submissions/{sid}", headers=headers).json()
        if recover:
            assert saved["latest_input"]["content_text"] == "OmniEdu 대체 본문"
            assert saved["hybrid_transcription"]["body_source"] == "omniedu"
            assert any(w["code"] == "qwen_failed_omniedu_used" for w in saved["ocr_review"]["review_warnings"])
        else:
            assert saved["latest_input"] is None
        assert len(qwen.calls) == len(omni.calls) == 1
    from app.db.submissions import submission_connection
    from app.db.admin_ocr_reviews import get_ocr_review_detail
    from migrations.admin_ocr_corrections import prepare
    with submission_connection(path, write=True) as connection:
        # Standalone OCR API fixtures do not have the student auth table.
        connection.execute("CREATE TABLE users(id TEXT PRIMARY KEY, name TEXT)")
    prepare(path)
    with submission_connection(path) as connection:
        detail = get_ocr_review_detail(connection, sid)
        assert detail["status"] == ("pending" if recover else "failed")
        assert detail["failure_code"] == (None if recover else "both_models_failed")
        assert [a["provider"] for a in detail["ocr_model_attempts"]] == ["qwen", "omniedu"]
        assert [a["text"] for a in detail["ocr_model_attempts"]] == [qwen.text, omni.text]


@pytest.mark.parametrize(("body", "table", "expected"), (
    ("도수분포표의 평균을 구하여라.", "20이상~4미만 | 4", "20이상~4미만"),
    ("표를 보고 답하시오.", "| 계급 | 도수(명) |\n| −1.5 ∼ −1.50 | 2 |", "−1.5 ∼ −1.50"),
    ("표를 보고 답하시오.", "| 계급 | 도수(명) |\n| −4~−2 | 4 |", None),
    ("표를 보고 답하시오.", "| 기록 범위 | 학생 이름 |\n| 20~4 | 4 |", None),
))
def test_frequency_class_warning_preserves_selected_table(body, table, expected):
    qwen = Backend(transcription(body, table=table), "qwen")
    omni = Backend(transcription(body, table=table), "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())

    assert result["text"] == body
    assert result["hybrid_transcription"]["merged_sections"]["[표]"] == table
    assert result["condition_extraction"]["conditions"][0]["source_text"] == table
    warnings = [item for item in result["transcription_review_warnings"]
                if item["code"] == "frequency_class_bounds_invalid"]
    if expected is None:
        assert warnings == []
    else:
        warning, = warnings
        assert expected in warning["message"]
        assert result["condition_extraction"]["conditions"][0]["value"].startswith("미확정")


def test_frequency_class_warning_uses_selected_model_only():
    body = "도수분포표의 평균을 구하여라."
    invalid = "20이상~4미만 | 4"
    qwen = Backend(transcription(body, table=invalid), "qwen")
    omni = Backend(transcription(body, table="2이상~4미만 | 4"), "omniedu")
    accepted = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert not any(w["code"] == "frequency_class_bounds_invalid" for w in accepted["transcription_review_warnings"])

    fallback = HybridOCRPipeline(qwen, Backend(transcription(body), "omniedu")).recognize(photo())
    assert any(w["code"] == "frequency_class_bounds_invalid" for w in fallback["transcription_review_warnings"])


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
    assert manager.pipeline_version == "qwen-omniedu-v4-structured-quality"


def test_web_job_persists_both_model_outputs_and_selected_conditions(tmp_path, monkeypatch):
    path = tmp_path / "hybrid.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(path)) as connection:
        for filename in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql", "004_problem_submissions.sqlite.sql",
                         "005_problem_ocr_jobs.sqlite.sql", "006_problem_ocr_regions.sqlite.sql"):
            connection.executescript((migrations / filename).read_text(encoding="utf-8"))
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda image: {"policy_version": "test", "status": "no_warning", "warnings": []})
    invalid_table = "| 성적(점) | 도수(명) |\n| 20이상~4미만 | 4 |"
    qwen, omni = pair(omni_table=invalid_table)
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
        assert saved["hybrid_transcription"]["omniedu"]["transcription"]["raw_text"] == omni.text
        table, figure = saved["condition_extraction"]["conditions"]
        assert table["source_text"] == invalid_table
        assert "OmniEdu" in table["label"] and "OmniEdu" in figure["label"]
        assert any(warning["code"] == "hybrid_body_difference" for warning in saved["ocr_review"]["review_warnings"])
        assert any(warning["code"] == "frequency_class_bounds_invalid" for warning in saved["ocr_review"]["review_warnings"])
        assert len(qwen.calls) == len(omni.calls) == 1

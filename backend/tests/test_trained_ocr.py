"""학습과 같은 전체 이미지·지시문·TXT 출력의 웹 연결을 검사한다."""

from contextlib import contextmanager, closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.ocr.trained import HEADINGS, TRAINING_PROMPT, TrainingAlignedOCRPipeline, parse_transcription
from app.ocr_jobs import build_qwen_pipeline
from app.submission_api import create_submission_app


TEXT = """[본문과 선택지]
다음 그림에서 각 x의 크기는? ∠ABC=26°
① 62° ② 68°

[표]
| x | 1 | 2 |
| y | 3 | 6 |

[그림에 표시된 정보]
B, A, D가 같은 직선 위에 있다. x는 CD와 CE 사이의 각이다.

[판독 불가]
점 P의 좌표는 판독 불가
"""


class Backend:
    def __init__(self, text=TEXT, finish="stop"):
        self.text, self.finish, self.calls = text, finish, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, max_tokens):
        self.calls.append((image, prompt, max_tokens))
        yield {"type": "complete", "text": self.text, "finish_reason": self.finish}


def photo():
    with Image.new("RGB", (1100, 800), "gray") as image:
        output = BytesIO()
        image.save(output, "PNG")
        return output.getvalue()


def test_training_prompt_matches_committed_manifest_without_loading_answers():
    path = Path(__file__).resolve().parents[2] / "data/finetune/experiments/m1_shared_v2/manifest.json"
    if not path.exists():
        pytest.skip("공통 학습 manifest가 없는 독립 beta checkout")
    assert TRAINING_PROMPT == json.loads(path.read_text(encoding="utf-8-sig"))["prompt"]


def test_full_image_and_training_prompt_are_used_once_and_all_sections_preserved():
    backend = Backend()
    pipeline = TrainingAlignedOCRPipeline(backend, primary_engine="qwen")
    pipeline.retry_preprocess = True
    result = pipeline.recognize(photo())
    assert len(backend.calls) == 1
    image, prompt, budget = backend.calls[0]
    assert prompt == TRAINING_PROMPT
    assert budget == 1024
    with Image.open(BytesIO(image)) as prepared:
        assert prepared.size == (1100, 800)
        assert prepared.getpixel((0, 0)) == (128, 128, 128)
    assert result["text"].startswith("다음 그림")
    assert "[그림에 표시된 정보]" not in result["text"]
    assert result["trained_transcription"]["raw_text"] == TEXT
    assert tuple(result["trained_transcription"]["sections"]) == HEADINGS
    assert result["condition_extraction"]["status"] == "completed"
    assert [item["value"] for item in result["condition_extraction"]["conditions"]] == [
        "| x | 1 | 2 |\n| y | 3 | 6 |", "B, A, D가 같은 직선 위에 있다. x는 CD와 CE 사이의 각이다.", "점 P의 좌표는 판독 불가",
    ]
    list(pipeline.complete_conditions(photo(), result))
    assert pipeline.verify_candidates(photo(), [result, result]) is None
    assert len(backend.calls) == 1


@pytest.mark.parametrize("text", ["본문만", TEXT.replace("[표]", "[표]\n[표]"), TEXT.replace("[표]", "[표 없음]")])
def test_malformed_sections_do_not_become_a_successful_problem(text):
    result = TrainingAlignedOCRPipeline(Backend(text)).recognize(photo())
    assert result["status"] == "failed"
    assert not result["text"]
    assert result["trained_transcription"]["raw_text"] == text
    assert not result["trained_transcription"]["format_valid"]


def test_truncated_output_is_not_accepted_even_when_headers_are_present():
    result = TrainingAlignedOCRPipeline(Backend(TEXT, "length")).recognize(photo())
    assert result["status"] == "failed"
    assert not result["regions"][0]["usable"]


@pytest.mark.parametrize("obsolete_mode", ["training", "legacy", "text_images"])
def test_obsolete_environment_modes_cannot_switch_away_from_hybrid(monkeypatch, obsolete_mode):
    from app.ocr.hybrid import HybridOCRPipeline
    monkeypatch.setenv("DIDGO_QWEN_MODEL", "qwen3vl-4b-ocr-lora")
    monkeypatch.setenv("DIDGO_QWEN_OCR_MODE", obsolete_mode)
    pipeline = build_qwen_pipeline()
    assert isinstance(pipeline, HybridOCRPipeline)
    assert pipeline.condition_extractor is None
    assert pipeline.formula is None
    assert pipeline.paddle.model_name == "qwen3vl-4b-ocr-lora"
    assert pipeline.omni_backend.model_name == "omniedu-4b-ocr-lora"


def test_four_sections_survive_web_job_save_and_reload(tmp_path, monkeypatch):
    path = tmp_path / "trained.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(path)) as connection:
        for filename in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql", "004_problem_submissions.sqlite.sql",
                         "005_problem_ocr_jobs.sqlite.sql", "006_problem_ocr_regions.sqlite.sql"):
            connection.executescript((migrations / filename).read_text(encoding="utf-8"))
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda image: {"policy_version": "test", "status": "no_warning", "warnings": []})
    backend = Backend()
    app = create_submission_app(path, dev_token="trained-test", owner_id="test-owner",
                                pipeline_factory=lambda: TrainingAlignedOCRPipeline(backend, primary_engine="qwen"))
    headers = {"Authorization": "Bearer trained-test"}
    with TestClient(app) as client:
        uploaded = client.post("/submissions/photo", headers=headers, files={"files": ("math.png", photo(), "image/png")})
        assert uploaded.status_code == 201
        sid = uploaded.json()["id"]
        region = {"coordinate_space": "exif_transposed", "image_size": [1100, 800], "bbox": [0, 0, 1100, 800]}
        assert client.post(f"/submissions/{sid}/ocr", headers=headers, json={"region": region}).status_code == 202
        app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
        saved = client.get(f"/submissions/{sid}", headers=headers).json()
        assert saved["latest_input"]["content_text"].startswith("다음 그림")
        assert saved["trained_transcription"]["raw_text"] == TEXT
        assert len(saved["condition_extraction"]["conditions"]) == 3
        assert any(warning["code"] == "trained_unreadable" for warning in saved["ocr_review"]["review_warnings"])
        assert len(backend.calls) == 1

"""Upload-to-package integration, without GPU/model calls or student data."""

from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from app.ocr.problem_package import build_problem_package, package_archive
from app.ocr.hybrid import HybridOCRPipeline
from app.ocr.trained import TRAINING_PROMPT
from app.ocr_jobs import build_qwen_pipeline
from app.submission_api import create_submission_app


HEADERS = {"Authorization": "Bearer package-test"}
TEXT = r"다음 그림에서 \(x+2=3\)일 때 x의 값은? ① 1 ② 2"


def photo():
    with Image.new("RGB", (160, 120), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 79, 59), fill="red")
        draw.rectangle((80, 60, 159, 119), fill="blue")
        output = BytesIO()
        image.save(output, "PNG")
        return output.getvalue()


class Backend:
    def __init__(self, text=TEXT, finish="stop"):
        self.text, self.finish, self.calls = text, finish, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, max_tokens):
        self.calls.append((image, prompt, max_tokens))
        value = self.text if self.text.startswith("[본문과 선택지]") else (
            "[본문과 선택지]\n" + self.text + "\n[표]\n없음\n[그림에 표시된 정보]\n없음\n[판독 불가]\n없음"
        )
        yield {"type": "complete", "text": value, "finish_reason": self.finish}


class Layout:
    def detect(self, image):
        width, height = image.size
        return {"status": "detected", "layout": {
            "image_size": [width, height], "regions": [
                {"id": "figure-1", "kind": "figure", "bbox": [0, 0, width // 2, height // 2], "reading_order": 0},
                {"id": "graph-1", "kind": "graph", "bbox": [width // 2, height // 2, width, height], "reading_order": 1},
                {"id": "table-1", "kind": "table", "bbox": [0, height // 2, width // 2, height], "reading_order": 2},
            ],
        }}


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "packages.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(path)) as connection:
        for name in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql",
                     "004_problem_submissions.sqlite.sql", "005_problem_ocr_jobs.sqlite.sql",
                     "006_problem_ocr_regions.sqlite.sql"):
            connection.executescript((migrations / name).read_text(encoding="utf-8"))
    return path


def app_for(database, monkeypatch, backend, owner="student-A", layout=None, rotation=0, *, alternate=None):
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda _: {
        "policy_version": "test", "status": "no_warning", "warnings": [],
    })
    return create_submission_app(database, dev_token="package-test", owner_id=owner,
        pipeline_factory=lambda: HybridOCRPipeline(backend, alternate or Backend(), primary_engine="qwen",
                                                   layout_detector=layout or Layout(), rotation=rotation))


def upload_and_read(client, app, region=None):
    response = client.post("/submissions/photo", headers=HEADERS,
                           files={"files": ("question.png", photo(), "image/png")})
    assert response.status_code == 201, response.text
    sid = response.json()["id"]
    assert client.get(f"/submissions/{sid}/package", headers=HEADERS).status_code == 409
    response = client.post(f"/submissions/{sid}/ocr", headers=HEADERS,
                           json={"region": region or {"coordinate_space": "exif_transposed",
                                 "image_size": [160, 120], "bbox": [0, 0, 160, 120]}})
    assert response.status_code == 202, response.text
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    return sid, client.get(f"/submissions/{sid}", headers=HEADERS).json()


def test_default_factory_uses_both_models_without_layout_detection(monkeypatch):
    monkeypatch.delenv("DIDGO_QWEN_OCR_MODE", raising=False)
    pipeline = build_qwen_pipeline()
    assert isinstance(pipeline, HybridOCRPipeline)
    assert pipeline.omni_backend.model_name == "omniedu-4b-ocr-lora"
    assert pipeline.qwen is None
    assert pipeline.condition_extractor is None
    assert pipeline.formula is None
    assert pipeline.layout_detector is None


def test_upload_ocr_package_download_latest_edits_and_owner_checks(database, monkeypatch):
    backend = Backend()
    app = app_for(database, monkeypatch, backend)
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        package = saved["problem_package"]
        assert package["status"] == "ready"
        assert [v["kind"] for v in package["visuals"]] == ["figure", "graph", "table"]
        assert package["problem_text"] == TEXT
        assert package["input_version_number"] == 1
        assert saved["review_status"] == "needs_review"
        assert not package["training_eligible"]
        assert len(backend.calls) == 1
        assert backend.calls[0][1] == TRAINING_PROMPT

        response = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert response.headers["cache-control"] == "no-store"
        with ZipFile(BytesIO(response.content)) as archive:
            assert archive.read("problem.txt").decode("utf-8") == TEXT
            metadata = json.loads(archive.read("problem.json"))
            assert metadata == package
            for asset in metadata["assets"]:
                assert sha256(archive.read(asset["path"])).hexdigest() == asset["sha256"]
            with Image.open(BytesIO(archive.read("images/regions/visual-001-figure.png"))) as crop:
                assert crop.size == (80, 60)
                assert crop.getpixel((10, 10)) == (255, 0, 0)
            assert "review.html" in archive.namelist()

        corrected = TEXT + "\n사람이 수정한 내용 <script>alert(1)</script>"
        edited = client.post(f"/submissions/{sid}/confirm", headers=HEADERS,
                             json={"content_text": corrected, "expected_version_number": 1})
        assert edited.status_code == 200, edited.text
        response = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            assert archive.read("problem.txt").decode("utf-8") == corrected
            assert b"<script>alert(1)</script>" not in archive.read("review.html")
            metadata = json.loads(archive.read("problem.json"))
            assert metadata["review_status"] == "confirmed"
            assert metadata["input_version_number"] == 2
            assert metadata["assets"] == package["assets"]
            assert not metadata["training_eligible"]
        assert len(backend.calls) == 1
        assert client.get(f"/submissions/{sid}/package").status_code == 401
    other = app_for(database, monkeypatch, backend, owner="student-B")
    with TestClient(other) as client:
        assert client.get(f"/submissions/{sid}/package", headers=HEADERS).status_code == 404


def test_selection_and_rotation_share_exact_ocr_coordinate_frame(database, monkeypatch):
    backend = Backend()
    app = app_for(database, monkeypatch, backend, rotation=90)
    region = {"coordinate_space": "exif_transposed", "image_size": [160, 120], "bbox": [80, 0, 160, 120]}
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app, region)
        assert saved["problem_package"]["coordinate_space"]["image_size"] == [120, 80]
        response = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            assert archive.read("images/source.png") == backend.calls[0][0]
            with Image.open(BytesIO(archive.read("images/regions/visual-001-figure.png"))) as crop:
                assert crop.size == (60, 40)
                assert crop.getpixel((10, 10)) == (255, 255, 255)


def test_old_adapter_headings_do_not_turn_visual_descriptions_into_body():
    backend = Backend("[본문과 선택지]\n" + TEXT + "\n[표]\n표 설명\n[그림에 표시된 정보]\n추측한 각도\n[판독 불가]\n없음")
    result = HybridOCRPipeline(backend, Backend(), layout_detector=Layout()).recognize(photo())
    assert result["text"] == TEXT
    assert "추측한 각도" in result["raw_text"]
    assert result["hybrid_transcription"]["body_source"] == "qwen"
    assert len(backend.calls) == 1


def test_failed_detection_keeps_source_and_explicit_warning(database, monkeypatch):
    class Unavailable:
        def detect(self, image):
            return {"status": "unavailable", "layout": None}
    backend = Backend()
    app = app_for(database, monkeypatch, backend, layout=Unavailable())
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        assert saved["problem_package"]["status"] == "source_only"
        assert saved["problem_package"]["warnings"]
        assert saved["problem_package"]["visuals"] == []
        assert any(w["code"] == "layout_unavailable" for w in saved["ocr_review"]["review_warnings"])
        with ZipFile(BytesIO(client.get(f"/submissions/{sid}/package", headers=HEADERS).content)) as archive:
            assert "images/source.png" in archive.namelist()


@pytest.mark.parametrize("omni_finish", ["length", "stop"])
def test_truncated_qwen_needs_complete_omniedu_for_a_package(database, monkeypatch, omni_finish):
    backend = Backend(finish="length")
    app = app_for(database, monkeypatch, backend, alternate=Backend(finish=omni_finish))
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        package = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        if omni_finish == "length":
            assert saved["latest_input"] is None and saved["problem_package"] is None
            assert package.status_code == 409
        else:
            assert saved["latest_input"]["content_text"] == TEXT
            assert saved["hybrid_transcription"]["body_source"] == "omniedu"
            assert package.status_code == 200


def test_package_rejects_mismatched_source_and_unsafe_asset_paths():
    result = HybridOCRPipeline(Backend(), Backend(), layout_detector=Layout()).recognize(photo())
    package = build_problem_package(photo(), result, package_id="test-id")
    with pytest.raises(ValueError):
        package_archive(b"different image", package)
    package["assets"][1]["path"] = "../outside.png"
    with pytest.raises(ValueError):
        package_archive(photo(), package)

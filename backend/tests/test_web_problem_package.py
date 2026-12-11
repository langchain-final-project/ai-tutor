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

from app.ocr.problem_package import build_problem_package, package_archive, package_source, png_bytes
from app.ocr.hybrid import HybridOCRPipeline
from app.ocr.trained import TEXT_IMAGE_PROMPT, TextImageOCRPipeline
from app.ocr_jobs import build_qwen_pipeline
from app.submission_api import create_submission_app


HEADERS = {"Authorization": "Bearer package-test"}
TEXT = r"다음 그림에서 \(x+2=3\)일 때 x의 값은? ① 1 ② 2"


@pytest.fixture(autouse=True)
def stub_visual_provider(monkeypatch):
    from app.ocr.terra import MODEL

    class Terra:
        def analyze(self, bundle):
            return {"model": MODEL, "status": "completed", "text": json.dumps({
                "body_facts": [], "question_target": None, "visual_facts": [], "unreadable": []})}

    monkeypatch.setattr("app.ocr.visual_pipeline.TerraVisionClient.from_env", lambda: Terra())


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
            "[본문과 선택지]\n" + self.text
            + ("" if prompt == TEXT_IMAGE_PROMPT else "\n[표]\n없음\n[그림에 표시된 정보]\n없음")
            + "\n[판독 불가]\n없음"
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


def app_for(database, monkeypatch, backend, owner="student-A", layout=None, rotation=0, *, alternate=None, visual_router_factory=None):
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda _: {
        "policy_version": "test", "status": "no_warning", "warnings": [],
    })
    def pipeline():
        options = {"primary_engine": "qwen", "layout_detector": layout or Layout(), "rotation": rotation}
        if alternate is not None:  # Explicit historical hybrid coverage.
            return HybridOCRPipeline(backend, alternate, **options)
        return TextImageOCRPipeline(backend, **options,
                                    visual_router=visual_router_factory() if visual_router_factory else None)
    return create_submission_app(database, dev_token="package-test", owner_id=owner, pipeline_factory=pipeline)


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


def test_default_factory_uses_qwen_and_layout_detection(monkeypatch):
    monkeypatch.delenv("DIDGO_QWEN_OCR_MODE", raising=False)
    pipeline = build_qwen_pipeline()
    assert isinstance(pipeline, TextImageOCRPipeline)
    assert not hasattr(pipeline, "omni_backend")
    assert pipeline.qwen is None
    assert pipeline.condition_extractor is None
    assert pipeline.formula is None
    assert pipeline.layout_detector is not None
    from app.ocr.visual_routing import VisualRegionRouter
    assert isinstance(pipeline.visual_router, VisualRegionRouter)


@pytest.mark.parametrize('routing_status', ['ready', 'needs_review'])
def test_web_routing_keeps_original_crops_and_uses_one_plan_even_on_qwen_retry(database, monkeypatch, routing_status):
    from app.ocr.terra import MODEL
    from app.ocr.visual_routing import VisualRegionRouter
    calls = []
    class RouterClient:
        def analyze(self, bundle):
            calls.append(bundle)
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
                'status': routing_status, 'groups': [
                    {'kind': 'figure', 'content': 'visual', 'label': '원기둥',
                     'bbox': [0, 0, 500, 500], 'mask_boxes': [[0, 0, 500, 500]], 'preserve_boxes': []},
                    {'kind': 'choices', 'content': 'visual', 'label': '그림 선택지 묶음',
                     'bbox': [500, 500, 1000, 1000], 'mask_boxes': [[500, 500, 1000, 1000]], 'preserve_boxes': []}],
                'issues': []})}
    class RetryBackend(Backend):
        def stream(self, image, prompt, max_tokens):
            self.finish = 'length' if not self.calls else 'stop'
            with Image.open(BytesIO(image)) as model_input:
                assert model_input.getpixel((20, 20)) == (255, 255, 255)
                assert model_input.getpixel((100, 90)) == (255, 255, 255)
            yield from super().stream(image, prompt, max_tokens)
    backend = RetryBackend()
    app = app_for(database, monkeypatch, backend,
                  visual_router_factory=lambda: VisualRegionRouter(RouterClient))
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        assert len(calls) == 1
        if routing_status == 'ready':
            assert len(backend.calls) == 2
            assert saved['latest_input']['content_text'] == TEXT
            with ZipFile(BytesIO(client.get(f'/submissions/{sid}/package', headers=HEADERS).content)) as archive:
                manifest = json.loads(archive.read('problem.json'))
                assert [v.get('container_kind') for v in manifest['visuals']] == [None, 'figure', 'choices']
                with Image.open(BytesIO(archive.read('figure-3.png'))) as choices:
                    assert choices.size == (80, 60) and choices.getpixel((20, 20)) == (0, 0, 255)
        else:
            assert backend.calls == []
            assert saved['latest_input'] is None
            with sqlite3.connect(database) as connection:
                rows = connection.execute('SELECT o.raw_response_json FROM problem_ocr_results o '
                                          'JOIN problem_submissions s ON s.uploaded_problem_id=o.uploaded_problem_id '
                                          'WHERE s.id=?', (sid,)).fetchall()
            assert len(rows) == 1
            failure = json.loads(rows[0][0])
            assert failure['visual_routing']['raw_response']['status'] == 'completed'
            assert failure['retry_summary']['retry_skipped'] == 'visual_routing_unresolved'


def test_drawing_codegen_retry_changes_instructions_and_preserves_original_diagrams(database, monkeypatch):
    bad = '[본문과 선택지]\n다음 중 다각형이 아닌 것을 모두 고르면? (정답 2개)\n① \\begin{tikzpicture}\\draw (0,0) -- (1,1);'
    good = '[본문과 선택지]\n다음 중 다각형이 아닌 것을 모두 고르면? (정답 2개)\n① [그림] ② [그림] ③ [그림] ④ [그림] ⑤ [그림]'
    class CodegenBackend(Backend):
        def stream(self, image, prompt, max_tokens):
            first = not self.calls
            self.text, self.finish = (bad, 'repetition') if first else (good, 'stop')
            yield from super().stream(image, prompt, max_tokens)
    backend = CodegenBackend()
    app = app_for(database, monkeypatch, backend)
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        assert len(backend.calls) == 2
        assert backend.calls[0][1] != backend.calls[1][1]
        assert 'enumerate' in backend.calls[1][1]
        assert saved['latest_input']['content_text'] == good.split('\n', 1)[1]
        assert saved['ocr_review']['selected_attempt'] == 2
        assert saved['problem_package']['visual_readings'][0]['scope'] == 'problem_overview'
        assert saved['trained_transcription']['prompt_version'] == 'qwen-diagram-placeholder-retry-v1'
        assert client.get(f'/submissions/{sid}/package', headers=HEADERS).status_code == 200


def test_repeated_drawing_codegen_stays_failed_and_does_not_add_more_retries(database, monkeypatch):
    bad = '[본문과 선택지]\n다음 중 다각형이 아닌 것은?\n① \\begin{tikzpicture}\\draw (0,0);'
    backend = Backend(bad, finish='repetition')
    app = app_for(database, monkeypatch, backend)
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        assert len(backend.calls) == 2 and backend.calls[0][1] != backend.calls[1][1]
        assert saved['latest_input'] is None and saved['problem_package'] is None
        with sqlite3.connect(database) as connection:
            message, = connection.execute('SELECT error_message FROM problem_ocr_jobs WHERE submission_id=?', (sid,)).fetchone()
        assert '도형 선택지' in message
        assert client.get(f'/submissions/{sid}/package', headers=HEADERS).status_code == 409


def test_qwen_retry_extracts_conditions_once_for_the_whole_problem_after_text_selection(database, monkeypatch):
    from app.ocr.terra import MODEL
    calls = []
    raw_text = json.dumps({"body_facts": [], "question_target": None, "unreadable": [], "visual_facts": [
        {"asset_id": "figure-1", "kind": "angle_measure", "target": "ABC", "value": "30", "unit": "degree",
         "status": "candidate", "evidence": "인쇄된 각도"}]}, ensure_ascii=False)

    class Terra:
        def analyze(self, bundle):
            calls.append(bundle)
            return {"model": MODEL, "status": "completed", "text": raw_text}

    class RetryBackend(Backend):
        def stream(self, *args):
            self.finish = "length" if not self.calls else "stop"
            yield from super().stream(*args)

    monkeypatch.setattr("app.ocr.visual_pipeline.TerraVisionClient.from_env", lambda: Terra())
    backend = RetryBackend()
    app = app_for(database, monkeypatch, backend)
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        assert saved["review_status"] == "needs_review"
        assert len(backend.calls) == 2  # Qwen retried before visual generation.
        assert len(calls) == 1  # One overview request covers all nested figures/graphs.
        package = saved["problem_package"]
        assert len(package["visual_readings"]) == 1 and len(package["visual_facts"]) == 1
        assert len(package["visuals"]) == 3
        response = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            exported = json.loads(archive.read("problem.json"))
            assert len(exported["visuals"]) == 1 and len(exported["visual_conditions"]) == 1
            assert all(item['image_id'] == 'source' for item in exported['visual_conditions'])
            assert exported["visual_condition_extraction"]["status"] == "completed"
        # Reading or downloading saved results must never invoke a provider again.
        client.get(f"/submissions/{sid}", headers=HEADERS)
        assert len(calls) == 1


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
        assert backend.calls[0][1] == TEXT_IMAGE_PROMPT
        assert saved["hybrid_transcription"] is None
        assert saved["condition_extraction"]["conditions"] == []

        response = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert response.headers["cache-control"] == "no-store"
        with ZipFile(BytesIO(response.content)) as archive:
            metadata = json.loads(archive.read("problem.json"))
            assert metadata["problem_text"] == TEXT
            assert metadata["schema_version"] == "visual-problem-input-v1"
            for asset in metadata["visuals"]:
                assert sha256(archive.read(asset["image_ref"])).hexdigest() == asset["sha256"]
            with Image.open(BytesIO(archive.read("figure-1.png"))) as crop:
                assert crop.size == (160, 120)
                assert crop.getpixel((10, 10)) == (255, 0, 0)
            assert set(archive.namelist()) == {"problem.json", "figure-1.png"}

        corrected = TEXT + "\n사람이 수정한 내용 <script>alert(1)</script>"
        edited = client.post(f"/submissions/{sid}/confirm", headers=HEADERS,
                             json={"content_text": corrected, "expected_version_number": 1})
        assert edited.status_code == 200, edited.text
        response = client.get(f"/submissions/{sid}/package", headers=HEADERS)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            metadata = json.loads(archive.read("problem.json"))
            assert metadata["problem_text"] == corrected
            assert metadata["review_status"] == "confirmed"
            assert metadata["input_version_number"] == 2
            assert [item["sha256"] for item in metadata["visuals"]] == [package["assets"][0]["sha256"]]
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
            with Image.open(BytesIO(backend.calls[0][0])) as model_input:
                assert model_input.size == (120, 80)
                assert model_input.getpixel((90, 60)) == (0, 0, 255)
            with Image.open(BytesIO(archive.read("figure-1.png"))) as crop:
                assert crop.size == (120, 80)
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
            assert json.loads(archive.read("problem.json"))["visuals"][0]["kind"] == "source"
            assert "figure-1.png" in archive.namelist()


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

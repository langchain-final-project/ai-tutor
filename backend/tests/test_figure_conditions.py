"""도형 자르기·불확실성·본문 결합 실패 시 보존을 모델 없이 검증한다."""

from contextlib import contextmanager
from io import BytesIO
import json

from PIL import Image

from app.ocr.condition_extractor import ConditionExtractor
from app.ocr.figures import FIGURE_PROMPT, angle_conflicts, extract_figures
from app.ocr.pipeline import OCRPipeline
from app.ocr.retry import assess_result


class Backend:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, max_tokens):
        with Image.open(BytesIO(image)) as source:
            size = source.size
        self.calls.append({"prompt": prompt, "size": size})
        yield {"type": "complete", "text": next(self.outputs), "finish_reason": "stop"}


def detection():
    return {"status": "detected", "layout": {"image_size": [1200, 900], "regions": [
        {"id": "figure-1", "kind": "figure", "reading_order": 1, "bbox": [800, 200, 1100, 400]},
    ]}}


def response(observations=None, targets=None, unreadable=None):
    return json.dumps({"observations": observations or [], "targets": targets or [],
                       "unreadable": unreadable or []}, ensure_ascii=False)


def finish(generator):
    while True:
        try:
            next(generator)
        except StopIteration as ended:
            return ended.value


def test_diagram_crop_uses_dedicated_prompt_and_keeps_unknown_target():
    backend = Backend([response(["점 A, B, C가 보인다"], ["x는 BC와 CD 사이의 각"], ["수치를 판독할 수 없다"])])
    with Image.new("RGB", (1200, 900), "gray") as image:
        report, conditions, warnings = extract_figures(image, detection(), backend, "")
    assert backend.calls[0]["prompt"] == FIGURE_PROMPT
    assert backend.calls[0]["size"][0] < 1200
    assert backend.calls[0]["size"][1] < 900
    assert report["regions"][0]["bbox"] == [800, 200, 1100, 400]
    assert any("값 미확정" in item["value"] for item in conditions)
    assert any(item["label"].endswith("판독 불가") for item in conditions)
    assert any(warning["code"] == "figure_unreadable" for warning in warnings)


def test_angle_conflicts_only_compare_same_or_explicitly_possible_vertex():
    baseline = r"\(\angle ABC=26^\circ\) ① 62° ② 68°"
    assert angle_conflicts(baseline, "∠ABC = 25°")[0]["match"] == "exact_label"
    assert angle_conflicts(baseline, "∠CBA = 25°")
    assert angle_conflicts(baseline, "∠B = 25°")[0]["match"] == "possible_vertex"
    assert angle_conflicts(baseline, "각도 표시된 점 B에서의 각도는 25도")[0]["match"] == "possible_vertex"
    assert not angle_conflicts(baseline, "∠BCD = 25°")
    assert not angle_conflicts(baseline, "∠ABD = 25°")
    assert not angle_conflicts(baseline, "∠ABC = 26°")


def test_bad_json_is_preserved_without_becoming_given_conditions():
    backend = Backend(["∠B=25°. 나머지 조건은 불명"])
    with Image.new("RGB", (1200, 900), "gray") as image:
        report, conditions, warnings = extract_figures(image, detection(), backend, "")
    assert report["status"] == "failed"
    assert report["regions"][0]["raw_text"].startswith("∠B=25°")
    assert not conditions
    assert warnings[0]["code"] == "figure_read_failed"


def test_empty_whole_image_extraction_does_not_discard_crop_after_assembly_fallback():
    backend = Backend(['{"conditions": []}', response(["∠ABC = 25°", "점 B, C, E는 같은 직선 위"], ["x는 CD와 CE 사이의 각"])])
    pipeline = OCRPipeline(backend, primary_engine="qwen", condition_extractor=ConditionExtractor(backend))
    result = {"status": "needs_review", "text": r"\(\angle ABC=26^\circ\)",
              "rotation_ccw": 0, "layout_detection": detection(), "issues": [],
              "region_assembly": {"status": "fallback", "text": "original"},
              "retry_summary": {"review_warnings": []}}
    with Image.new("RGB", (1200, 900), "gray") as image:
        output = BytesIO()
        image.save(output, "PNG")
    list(pipeline.complete_conditions(output.getvalue(), result))
    assert result["region_assembly"]["status"] == "fallback"
    assert result["figure_extraction"]["status"] == "completed"
    assert len(result["condition_extraction"]["conditions"]) == 3
    assert result["condition_extraction"]["conditions"][0]["value"].startswith("미확정")
    assert result["text"] == r"\(\angle ABC=26^\circ\)"
    assert any(warning["code"] == "figure_angle_conflict" for warning in result["retry_summary"]["review_warnings"])
    assert any(warning["code"] == "figure_angle_conflict" for warning in assess_result(result)["review_warnings"])
    assert backend.calls[1]["prompt"] == FIGURE_PROMPT


def test_no_diagram_does_not_make_extra_model_requests():
    backend = Backend([])
    with Image.new("RGB", (1200, 900), "gray") as image:
        report, conditions, warnings = extract_figures(image, None, backend, "")
    assert report["status"] == "not_run"
    assert not backend.calls
    assert not conditions


def test_empty_diagram_response_is_failure_not_no_given_conditions():
    backend = Backend(['{"conditions": []}', response()])
    pipeline = OCRPipeline(backend, condition_extractor=ConditionExtractor(backend))
    result = {"text": "본문", "layout_detection": detection(), "issues": [], "retry_summary": {"review_warnings": []}}
    with Image.new("RGB", (1200, 900), "gray") as image:
        value = finish(pipeline.read_visual_conditions(image, result))
    assert value["status"] == "failed"
    assert not value["conditions"]
    assert any(warning["code"] == "figure_conditions_missing" for warning in result["retry_summary"]["review_warnings"])


def test_web_job_persists_figure_notes_and_warnings_after_text_fallback(tmp_path, monkeypatch):
    from contextlib import closing
    from pathlib import Path
    import sqlite3
    from fastapi.testclient import TestClient
    from app.submission_api import create_submission_app

    database = tmp_path / "figures.sqlite3"
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with closing(sqlite3.connect(database)) as connection:
        for filename in ("001_problem_bank.sqlite.sql", "002_problem_classification.sqlite.sql",
                         "004_problem_submissions.sqlite.sql", "005_problem_ocr_jobs.sqlite.sql",
                         "006_problem_ocr_regions.sqlite.sql"):
            connection.executescript((migrations / filename).read_text(encoding="utf-8"))
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda content: {
        "status": "no_warning", "warnings": [], "policy_version": "fixture",
    })
    baseline = r"문제 \(\angle ABC=26^\circ\) ① 62° ② 68° ③ 72°"
    primary = Backend([baseline, "문제"])
    figures = Backend(['{"conditions": []}', response(["∠B = 25°"], ["x는 점 C에서의 각"] )])
    layout = detection()
    layout["layout"].update(schema_version="layout-v1", coordinate_space="ocr_image")
    layout["layout"]["regions"].insert(0, {"id": "image-root", "kind": "group", "role": "unknown", "parent_id": None,
                                         "bbox": [0, 0, 1200, 900], "reading_order": 0})
    layout["layout"]["regions"][1].update(parent_id="image-root", role="unknown")
    layout["layout"]["regions"].append({"id": "body", "kind": "text", "role": "unknown", "parent_id": "image-root",
                                        "bbox": [10, 10, 700, 500], "reading_order": 0})

    class Layout:
        def detect(self, image):
            return layout

    def factory():
        return OCRPipeline(primary, formula=Backend([]), primary_engine="qwen", layout_detector=Layout(),
                           condition_extractor=ConditionExtractor(figures))

    app = create_submission_app(database, dev_token="test-figure", owner_id="test-owner", pipeline_factory=factory)
    headers = {"Authorization": "Bearer test-figure"}
    with Image.new("RGB", (1200, 900), "gray") as image:
        output = BytesIO()
        image.save(output, "PNG")
    with TestClient(app) as client:
        uploaded = client.post("/submissions/photo", headers=headers, files={"files": ("figure.png", output.getvalue(), "image/png")})
        assert uploaded.status_code == 201
        sid = uploaded.json()["id"]
        region = {"coordinate_space": "exif_transposed", "image_size": [1200, 900], "bbox": [0, 0, 1200, 900]}
        started = client.post(f"/submissions/{sid}/ocr", headers=headers, json={"region": region})
        assert started.status_code == 202
        app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
        saved = client.get(f"/submissions/{sid}", headers=headers).json()
        assert saved["latest_input"]["content_text"] == baseline
        assert saved["region_assembly"]["status"] == "fallback"
        assert saved["figure_extraction"]["regions"][0]["targets"] == ["x는 점 C에서의 각"]
        assert len(saved["condition_extraction"]["conditions"]) == 2
        assert any(warning["code"] == "figure_angle_conflict" for warning in saved["ocr_review"]["review_warnings"])
        assert len(primary.calls) == 2  # 본문 전사 요청에 그림이 섞이지 않는다.


def test_assembly_skips_diagram_transcription_when_condition_extraction_is_deferred():
    from app.ocr.assembly import recognize_layout
    from app.ocr.pipeline import _read

    backend = Backend([])
    layout = detection()
    layout["layout"]["regions"].insert(0, {"id": "image-root", "kind": "group", "parent_id": None,
                                         "bbox": [0, 0, 1200, 900], "reading_order": 0})
    layout["layout"]["regions"][1]["parent_id"] = "image-root"
    with Image.new("RGB", (1200, 900), "gray") as image:
        result = finish(recognize_layout(image, layout, "원래 본문", backend, None, _read, "본문 전사"))
    assert result["text"] == "원래 본문"
    assert result["status"] == "fallback"
    assert not backend.calls

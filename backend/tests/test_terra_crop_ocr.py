from hashlib import sha256
from io import BytesIO
import json
from time import monotonic
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.ocr.problem_package import build_problem_package, package_archive, two_file_package_archive, with_latest_input
from app.ocr.retry import assess_result
from app.ocr.terra import QwenTerraOCRPipeline
from app.ocr_jobs import OCRJobManager, TERRA_PIPELINE_VERSION, build_qwen_pipeline
from app.submission_api import create_submission_app
from app.tutor.vision_model import ModelReply
from test_hybrid_ocr import Backend, photo, transcription
from test_web_problem_package import database, HEADERS, upload_and_read


class Layout:
    def __init__(self, *regions):
        self.regions = regions

    def detect(self, image):
        width, height = image.size
        return {
            "model": "PP-DocLayout_plus-L",
            "status": "detected" if self.regions else "not_detected",
            "layout": {
                "schema_version": "layout-v1", "image_size": [width, height],
                "regions": [{"id": "root", "kind": "group", "bbox": [0, 0, width, height], "reading_order": 0}]
                + [{"id": name, "kind": kind, "bbox": bbox, "reading_order": index, "parent_id": "root"}
                   for index, (name, kind, bbox) in enumerate(self.regions)],
            },
        }


def fake_terra(monkeypatch, text=None):
    calls = []

    def respond(**kwargs):
        calls.append(kwargs)
        return ModelReply(text if text is not None else json.dumps({
            "observations": [{"text": "y축 눈금은 2", "evidence_bbox_px": [0, 0, 3, 3]}], "unreadable": [],
        }, ensure_ascii=False), {"input_tokens": 123, "output_tokens": 47})

    monkeypatch.setattr("app.ocr.terra.generate_response", respond)
    return calls


def test_sends_only_doclayout_visual_crop_and_packages_identical_bytes(monkeypatch):
    calls = fake_terra(monkeypatch)
    body = "다음 그래프에서 x의 값을 구하시오."
    qwen = Backend(transcription(body, "Qwen 그림 후보", "Qwen 표"), "qwen")
    layout = Layout(("graph-1", "graph", [10, 10, 65, 55]), ("table-1", "table", [70, 10, 115, 65]))
    content = photo()
    result = QwenTerraOCRPipeline(qwen, layout_detector=layout).recognize(content)

    assert result["text"] == body
    assert len(qwen.calls) == len(calls) == 1
    assert qwen.calls[0][0] == (120, 80)
    call, = calls
    image, = call["images"]
    with Image.open(BytesIO(image)) as crop:
        assert crop.size == (61, 51)
    assert call["provider"] == "openai" and call["model"] == "gpt-6.1-terra"
    assert body not in call["text"]
    hybrid = result["hybrid_transcription"]
    assert hybrid["body_source"] == "qwen"
    assert hybrid["visual_sources"] == {"[표]": "qwen", "[그림에 표시된 정보]": "terra"}
    assert hybrid["merged_sections"]["[표]"] == "Qwen 표"
    assert hybrid["merged_sections"]["[그림에 표시된 정보]"] == "y축 눈금은 2"
    assert "Qwen 그림 후보" in hybrid["qwen"]["transcription"]["raw_text"]
    assert hybrid["content_accuracy_verified"] is False
    record, = hybrid["terra"]["regions"]
    digest = sha256(image).hexdigest()
    assert record["crop_sha256"] == digest
    assert record["usage"] == {"input_tokens": 123, "output_tokens": 47}

    package = build_problem_package(content, result, package_id="terra")
    graph, table = package["visuals"]
    assert graph["bbox"] == record["bbox"] == [7, 7, 68, 58]
    assert graph["recognition"]["crop_sha256"] == digest
    assert "recognition" not in table
    with ZipFile(BytesIO(package_archive(content, package))) as archive:
        assert archive.read("images/regions/visual-001-graph.png") == image


@pytest.mark.parametrize(("line", "layout_result", "status"), [
    ("x+2=4를 푸시오.", Layout(("table", "table", [10, 10, 65, 55])), "completed"),
    ("다음 그래프에서 x의 값을 구하시오.", Layout(), "partial"),
    ("다음 그림에서 x의 값을 구하시오.", Layout(("oversized", "figure", [0, 0, 120, 80])), "partial"),
])
def test_table_or_missing_eligible_visual_never_calls_terra(monkeypatch, line, layout_result, status):
    calls = fake_terra(monkeypatch)
    qwen = Backend(transcription(line), "qwen")
    result = QwenTerraOCRPipeline(qwen, layout_detector=layout_result).recognize(photo())
    assert result["status"] == "needs_review"
    assert result["hybrid_transcription"]["status"] == status
    assert not calls
    warnings = {item["code"] for item in result["transcription_review_warnings"]}
    assert ("terra_visual_review_required" in warnings) == (status == "partial")


def test_broken_terra_response_preserves_ready_body_and_marks_visual_for_review(monkeypatch):
    calls = fake_terra(monkeypatch, '{"observations":[{"text":"추측", "evidence_bbox_px":[0,0,200,200]}],"unreadable":[]}')
    body = "다음 그림에서 x의 값을 구하시오."
    qwen = Backend(transcription(body), "qwen")
    result = QwenTerraOCRPipeline(qwen, layout_detector=Layout(("figure", "figure", [10, 10, 65, 55]))).recognize(photo())
    assert len(calls) == 1 and result["text"] == body and result["status"] == "needs_review"
    hybrid = result["hybrid_transcription"]
    assert hybrid["terra"]["status"] == "failed"
    assert hybrid["terra"]["regions"][0]["observations"] == []
    assert hybrid["merged_sections"]["[그림에 표시된 정보]"] == "없음"


def test_expired_shared_budget_skips_paid_call_and_keeps_body(monkeypatch):
    calls = fake_terra(monkeypatch)
    qwen = Backend(transcription("다음 그림에서 x의 값을 구하시오."), "qwen")
    pipeline = QwenTerraOCRPipeline(qwen, layout_detector=Layout(("figure", "figure", [10, 10, 65, 55])))
    pipeline.deadline = monotonic() - 1
    result = pipeline.recognize(photo())
    assert not calls
    assert result["status"] == "needs_review"
    assert "예산" in result["hybrid_transcription"]["terra"]["regions"][0]["unreadable"][0]


def test_factory_uses_doclayout_and_configured_budget(monkeypatch, tmp_path):
    detector = Layout()
    monkeypatch.setenv("DIDGO_OCR_PIPELINE", "qwen-terra")
    monkeypatch.setenv("DIDGO_TERRA_TIMEOUT", "21")
    monkeypatch.setenv("DIDGO_TERRA_MODEL", "gpt-6.1-terra")
    monkeypatch.setattr("app.ocr_jobs.get_layout_detector", lambda: detector)
    pipeline = build_qwen_pipeline()
    assert isinstance(pipeline, QwenTerraOCRPipeline)
    assert pipeline.layout_detector is detector
    assert pipeline.terra_timeout == 21
    manager = OCRJobManager(tmp_path / "no-open.sqlite3")
    assert manager.pipeline_version == TERRA_PIPELINE_VERSION
    assert manager.model_name.endswith("+gpt-6.1-terra")


def test_web_job_retries_qwen_missing_stem_before_one_terra_call(database, monkeypatch):
    calls = fake_terra(monkeypatch)
    first = Backend(transcription("7. ① 2 ② 4"), "qwen")
    second = Backend(transcription("다음 그림에서 x의 값을 구하여라.", table="Qwen 표"), "qwen")
    attempts = iter((first, second))
    detector = Layout(("figure", "figure", [20, 15, 80, 55]))
    monkeypatch.setattr("app.submission_api.check_photo_quality", lambda image: {
        "policy_version": "test", "status": "no_warning", "warnings": [],
    })
    app = create_submission_app(
        database, dev_token="package-test", owner_id="test-owner",
        pipeline_factory=lambda: QwenTerraOCRPipeline(next(attempts), layout_detector=detector),
    )
    with TestClient(app) as client:
        submission_id, saved = upload_and_read(client, app)
        assert saved["latest_input"]["content_text"] == "다음 그림에서 x의 값을 구하여라."
        assert len(first.calls) == len(second.calls) == len(calls) == 1
        assert "선택지보다 앞선 발문" in second.calls[0][2]
        assert saved["hybrid_transcription"]["terra"]["regions"][0]["status"] == "read"
        assert saved["problem_package"]["visuals"][0]["recognition"]["status"] == "read"
        package = client.get(f"/submissions/{submission_id}/package", headers=HEADERS)
        assert package.status_code == 200
        with ZipFile(BytesIO(package.content)) as archive:
            metadata = json.loads(archive.read("problem.json"))
            region, = metadata["visuals"]
            with Image.open(BytesIO(archive.read("source.png"))) as original, original.crop(region["bbox_px"]) as crop:
                output = BytesIO()
                crop.save(output, "PNG")
                assert output.getvalue() == calls[0]["images"][0]


def test_duplicate_formula_image_label_stays_local(monkeypatch):
    calls = fake_terra(monkeypatch)
    bbox = [10, 10, 65, 55]
    layout = Layout(("equation", "formula", bbox), ("false-image", "figure", bbox))
    result = QwenTerraOCRPipeline(Backend(transcription("x+2=4를 푸시오."), "qwen"), layout_detector=layout).recognize(photo())
    assert not calls
    assert result["hybrid_transcription"]["status"] == "completed"
    assert build_problem_package(photo(), result, package_id="text")["visuals"] == []


def test_keeps_complete_qwen_body_when_unused_visual_tail_repeats(monkeypatch):
    calls = fake_terra(monkeypatch)
    body = "다음 그림에서 값을 구하시오. ① 2 ② 4"
    table = "| x | 1 |"
    raw = transcription(body, "반복되는 그림 설명", table).split("\n[판독 불가]")[0]
    layout = Layout(("figure", "figure", [20, 15, 80, 55]))
    result = QwenTerraOCRPipeline(Backend(raw, "qwen", finish="repetition"),
                                   layout_detector=layout).recognize(photo())
    assert assess_result(result)["usable"]
    assert result["raw_text"] == raw and result["text"] == body
    assert result["regions"][0]["finish_reason"] == "repetition"
    assert result["trained_transcription"]["sections"]["[표]"] == table
    assert any(warning["code"] == "qwen_body_prefix" for warning in result["transcription_review_warnings"])
    assert len(calls) == 1
    incomplete = QwenTerraOCRPipeline(Backend(raw.split("\n[표]")[0], "qwen", finish="repetition"),
                                       layout_detector=layout).recognize(photo())
    assert incomplete["status"] == "failed"
    assert len(calls) == 1


def test_chart_tie_wins_and_composite_keeps_its_nested_parts(monkeypatch):
    calls = fake_terra(monkeypatch)
    bbox = [4, 4, 43, 31]
    layout = Layout(("same-figure", "figure", bbox), ("chart", "graph", bbox),
                    ("small-part-1", "figure", [62, 13, 81, 55]),
                    ("composite", "figure", [51, 3, 101, 63]),
                    ("small-part-2", "figure", [83, 13, 99, 55]))
    body = "다음 그래프와 그림에서 x의 값을 구하시오."
    result = QwenTerraOCRPipeline(Backend(transcription(body), "qwen"), layout_detector=layout).recognize(photo())
    assert len(calls) == 2
    records = result["hybrid_transcription"]["terra"]["regions"]
    assert [(record["id"], record["kind"]) for record in records] == [("chart", "graph"), ("composite", "figure")]
    assert [item["id"] for item in build_problem_package(photo(), result, package_id="visual")["visuals"]] == ["chart", "composite"]


def test_two_file_handoff_has_reproducible_source_crop_and_review_status(monkeypatch):
    calls = fake_terra(monkeypatch)
    body, table = "다음 그림과 표에서 x를 구하시오.", "| x | 1 |"
    layout = Layout(("figure", "figure", [10, 10, 65, 55]))
    content = photo()
    result = QwenTerraOCRPipeline(Backend(transcription(body, table=table), "qwen"), layout_detector=layout).recognize(content)
    package = build_problem_package(content, result, package_id="portable-problem")
    latest = {"content_text": body, "version_number": 1, "source_ocr_result_id": 42}
    pending = with_latest_input(package, latest, "needs_review")

    def read_portable(current):
        with ZipFile(BytesIO(two_file_package_archive(content, current))) as archive:
            assert archive.namelist() == ["source.png", "problem.json"]
            metadata = json.loads(archive.read("problem.json"))
            source = archive.read("source.png")
            assert sha256(source).hexdigest() == metadata["source_image"]["sha256"]
            region, = metadata["visuals"]
            with Image.open(BytesIO(source)) as image, image.crop(region["bbox_px"]) as crop:
                actual = BytesIO()
                crop.save(actual, "PNG")
            assert actual.getvalue() == calls[0]["images"][0]
            assert sha256(actual.getvalue()).hexdigest() == region["recognition"]["crop_sha256"]
            return metadata

    handoff = read_portable(pending)
    assert handoff["schema_version"] == "didgo-ocr-package-v1"
    assert handoff["problem_id"] == "portable-problem"
    assert handoff["body_review_status"] == "needs_review"
    assert handoff["problem_text"] == body + "\n\n[표]\n" + table
    confirmed = with_latest_input(package, latest, "confirmed")
    assert read_portable(confirmed)["problem_text"] == body
    confirmed["visual_selection"] = {"choices": {"table": "qwen"}, "sections": {"[표]": table}}
    assert read_portable(confirmed)["problem_text"].endswith(table)

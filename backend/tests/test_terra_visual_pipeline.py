from copy import deepcopy
from io import BytesIO
import json
from zipfile import ZipFile

from PIL import Image
import pytest

from app.ocr.problem_package import build_problem_package, package_archive, with_latest_input
from app.ocr.terra import MODEL, TerraVisionError
from app.ocr.visual_pipeline import read_problem_visuals


def photo():
    out = BytesIO()
    with Image.new("RGB", (200, 100), "red") as image:
        image.save(out, "PNG")
    return out.getvalue()


def result(kinds=("figure", "graph", "table")):
    return {"status": "needs_review", "text": r"함수 \(y=2x^2-4x-6\)에서 넓이를 구하여라.",
            "rotation_ccw": 0, "issues": [], "layout_detection": {"status": "detected", "layout": {
                "image_size": [200, 100], "regions": [
                    {"id": f"r{i}", "kind": kind, "bbox": [i*50, 0, (i+1)*50, 100], "reading_order": i}
                    for i, kind in enumerate(kinds)] or [
                        {"id": "root", "kind": "group", "bbox": [0, 0, 200, 100], "reading_order": 0}]}}}


def raw(value="y=2x²-x-6", status="candidate"):
    return {"body_facts": [], "question_target": None, "unreadable": ["작은 숫자"], "visual_facts": [
        {"asset_id": "figure-1", "kind": "graph_equation", "target": "곡선", "value": value,
         "unit": None, "status": status, "evidence": "인쇄된 함수식"}]}


class Client:
    def __init__(self, reading=None):
        self.bundles = []
        self.reading = raw() if reading is None else reading

    def analyze(self, bundle):
        self.bundles.append(bundle)
        return {"model": MODEL, "status": "completed", "text": json.dumps(self.reading, ensure_ascii=False)}


def test_one_overview_call_preserves_raw_observations_and_conflicts_in_one_json():
    client = Client()
    original = result()
    enriched = read_problem_visuals(photo(), original, package_id="one", client_factory=lambda: client)
    assert len(client.bundles) == 1  # No repeated calls for overlapping crops.
    assert client.bundles[0].manifest['source_image_size'] == [200, 100]
    assert len(client.bundles[0].images) == 1
    assert all(original["text"] not in b.prompt for b in client.bundles)
    package = build_problem_package(photo(), enriched, package_id="one")
    assert package["problem_text"] == original["text"]
    assert package["question"]["text"] in original["text"]
    assert len(package["visual_facts"]) == 1
    assert [f["asset_id"] for f in package["visual_facts"]] == ["source"]
    assert json.loads(package["visual_readings"][0]["raw_response"]["text"]) == client.reading
    codes = {i["code"] for i in package["validation"]["issues"]}
    assert {"formula_conflict", "unreadable_information"} <= codes
    assert package["validation"]["solver_ready"] is False
    assert package["solver_policy"]["allow_unverified_visual_facts"] is False
    with ZipFile(BytesIO(package_archive(photo(), package))) as z:
        saved = json.loads(z.read("problem.json"))
        assert saved["problem_text"] == package["problem_text"]
        assert len(saved["visual_conditions"]) == 1
        assert all(fact["status"] == "uncertain" for fact in saved["visual_conditions"])
        assert all(fact["image_ref"] in z.namelist() for fact in saved["visual_conditions"])
        assert saved["visual_condition_extraction"]["content_accuracy_verified"] is False
        assert all(item["image_ref"] in z.namelist() for item in saved["visuals"])


def test_current_body_revalidated_without_recalling_provider_or_approving_visuals():
    client = Client()
    enriched = read_problem_visuals(photo(), result(("graph",)), package_id="one", client_factory=lambda: client)
    pack = build_problem_package(photo(), enriched, package_id="one")
    before = deepcopy(pack["visual_readings"][0]["raw_response"])
    updated = with_latest_input(pack, {"content_text": r"함수 \(y=2x^2-x-6\)에서 넓이를 구하여라.",
                                      "version_number": 2, "source_ocr_result_id": 1}, "confirmed")
    assert not any(i["code"] == "formula_conflict" for i in updated["validation"]["issues"])
    assert updated["visual_readings"][0]["raw_response"] == before
    assert updated["visual_review_status"] == "needs_review"
    assert updated["validation"]["solver_ready"] is False
    assert updated["visual_conditions"][0]["status"] == "candidate"
    assert len(client.bundles) == 1


@pytest.mark.parametrize("error", [TerraVisionError("HTTP 503"), RuntimeError("bad provider data")])
def test_visual_failure_keeps_successful_body(error):
    class Failed:
        def analyze(self, _):
            raise error
    original = result(("figure",))
    enriched = read_problem_visuals(photo(), original, package_id="one", client_factory=Failed)
    pack = build_problem_package(photo(), enriched, package_id="one")
    assert enriched["status"] == "needs_review" and enriched["text"] == original["text"]
    assert pack["visual_facts"] == [] and pack["validation"]["status"] == "needs_review"
    with ZipFile(BytesIO(package_archive(photo(), pack))) as archive:
        saved = json.loads(archive.read("problem.json"))
        assert saved["problem_text"] == original["text"] and saved["visual_conditions"] == []
        assert saved["visual_condition_extraction"]["status"] == "failed"
        assert "figure-1.png" in archive.namelist()


def test_detail_evidence_is_bound_to_the_exported_crop_not_an_unexported_detail_image():
    output = BytesIO()
    with Image.new("RGB", (3000, 1500), "blue") as image:
        image.save(output, "PNG")
    content = output.getvalue()
    reading = {"body_facts": [], "question_target": None, "unreadable": [], "visual_facts": [{
        "asset_id": "figure-1", "kind": "segment_length", "target": "CD", "value": "6", "unit": None,
        "status": "candidate", "evidence": "CD 전체 치수선의 6",
        "evidence_region": {"image_id": "figure-1-detail-1", "bbox": [0, 0, 1000, 1000]}}]}
    value = {**result(("figure",)), "text": "도형에서 길이를 구하여라.", "layout_detection": {
        "status": "detected", "layout": {"image_size": [3000, 1500], "regions": [
            {"id": "drawing", "kind": "figure", "bbox": [1200, 0, 3000, 900], "reading_order": 0}]}}}
    client = Client(reading)
    enriched = read_problem_visuals(content, value, package_id="detail", client_factory=lambda: client)
    pack = build_problem_package(content, enriched, package_id="detail")
    with ZipFile(BytesIO(package_archive(content, pack))) as archive:
        saved = json.loads(archive.read("problem.json"))
        condition, = saved["visual_conditions"]
        assert condition["image_id"] == "source" and condition["image_ref"] == "figure-1.png"
        assert condition["target"] == "CD" and condition["value"] == "6"
        assert condition["evidence_region"]["bbox"] == pytest.approx([.4, 0, 1, .6])
        assert condition["evidence_region"]["coordinate_space"] == "normalized_crop_0_1"
        assert set(archive.namelist()) == {"problem.json", "figure-1.png", 'figure-2.png'}
    assert len(client.bundles) == 1 and len(client.bundles[0].images) == 2


@pytest.mark.parametrize(("text", "kind", "task"), [("수직선의 점을 구하여라.", "figure", "number_line"),
                                                    ("작도 과정을 보아라.", "figure", "construction"),
                                                    ("표에서 값을 읽어라.", "table", "table")])
def test_diagrams_use_dedicated_prompts_and_tables_are_delegated_to_qwen(text, kind, task):
    client = Client()
    read_problem_visuals(photo(), {**result((kind,)), "text": text}, package_id="tasks", client_factory=lambda: client)
    if kind == "table":
        assert client.bundles == []
    else:
        assert client.bundles[0].manifest["task"] == task


def test_unknown_image_and_unapproved_fact_schema_are_not_exported_as_conditions():
    reading = raw(status="verified")
    reading["visual_facts"].append({**raw()["visual_facts"][0], "asset_id": "unknown-image"})
    enriched = read_problem_visuals(photo(), result(("graph",)), package_id="bad", client_factory=lambda: Client(reading))
    package = build_problem_package(photo(), enriched, package_id="bad")
    assert package["visual_conditions"] == []
    assert package["visual_condition_extraction"]["review_status"] == "needs_review"


def test_text_only_and_missing_layout_never_construct_api_client():
    def forbidden():
        pytest.fail("must not call Terra")
    for d in [result(()), {**result(()), "layout_detection": None}]:
        enriched = read_problem_visuals(photo(), d, package_id="one", client_factory=forbidden)
        pack = build_problem_package(photo(), enriched, package_id="one")
        assert pack["visual_facts"] == []
        assert pack["visual_review_status"] == ("not_applicable" if d["layout_detection"] else "needs_review")


def test_incomplete_provider_response_is_retained_but_not_used_as_a_fact():
    class Incomplete:
        def analyze(self, _):
            return {"model": MODEL, "status": "incomplete", "text": json.dumps(raw())}
    enriched = read_problem_visuals(photo(), result(("figure",)), package_id="one", client_factory=Incomplete)
    package = build_problem_package(photo(), enriched, package_id="one")
    assert package["visual_facts"] == []
    assert package["visual_readings"][0]["raw_response"]["status"] == "incomplete"
    assert any(i["code"] == "incomplete_visual_reading" for i in package["validation"]["issues"])


@pytest.mark.parametrize("reading", [[], {"visual_facts": None}, raw(status="verified"), raw(status="uncertain")])
def test_malformed_or_uncertain_reading_is_never_approved(reading):
    client = Client(reading)
    enriched = read_problem_visuals(photo(), result(("figure",)), package_id="one", client_factory=lambda: client)
    pack = build_problem_package(photo(), enriched, package_id="one")
    assert pack["validation"]["issues"]
    assert pack["validation"]["auto_approved_fact_indices"] == []
    assert pack["validation"]["content_accuracy_verified"] is False

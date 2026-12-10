from copy import deepcopy
import json

import pytest

from app.ocr.visual_validation import validate_visual_reading, polynomial_formula, body_conditions_from_text


def fact(kind, target, value, **extra):
    return {"asset_id": "figure-1", "kind": kind, "target": target, "value": value,
            "unit": None, "status": "candidate", "evidence": "보이는 표기", **extra}


def problem(facts=(), body=()):
    return {"visual_facts": list(facts), "body_facts": list(body)}


def codes(report):
    return {issue["code"] for issue in report["issues"]}


def test_formula_identity_handles_term_order_unicode_and_fractions():
    assert polynomial_formula("y=3x²+1") == polynomial_formula("y=1+3*x^2")
    assert polynomial_formula(r"y=\frac{1}{2}x^2") == polynomial_formula("y=0.5x*x")
    assert polynomial_formula("y=2x^2-x-6") != polynomial_formula("y=2x^2-4x-6")


@pytest.mark.parametrize("value", ["y=__import__('os').system('bad')", "y=sin(x)", "y=x**9999999", "y=1/0", "y=1e999"])
def test_unsupported_and_executable_formulas_are_not_evaluated(value):
    assert polynomial_formula(value) is None


def test_real_coefficient_error_is_detected_without_changing_raw_facts():
    data = problem([fact("graph_equation", "포물선", "y=2x²-x-6")],
                   [{"kind": "graph_equation", "target": "graph-1", "value": "y=2x^2-4x-6"}])
    before = deepcopy(data)
    report = validate_visual_reading(data)
    assert "formula_conflict" in codes(report)
    assert data == before
    assert report["solver_ready"] is False


def test_equivalent_formula_is_not_flagged_and_matching_does_not_certify_it():
    report = validate_visual_reading(problem([fact("graph_equation", "graph", "y=1+3x*x")],
                                           [{"kind": "graph_equation", "value": "y=3x^2+1"}]))
    assert "formula_conflict" not in codes(report)
    assert report["content_accuracy_verified"] is False
    assert report["auto_approved_fact_indices"] == []


@pytest.mark.parametrize("count", [19, 22])
def test_scatter_population_mismatch(count):
    data = problem([fact("scatter_points", "산점도", json.dumps([[i, i] for i in range(count)]))],
                   [{"kind": "population_size", "value": "20"}])
    issue = next(i for i in validate_visual_reading(data)["issues"] if i["code"] == "scatter_count_conflict")
    assert issue["details"] == {"expected": 20, "observed": count}


def test_overlapping_points_are_reviewed_instead_of_deleted():
    data = problem([fact("scatter_points", "산점도", "[[1,2],[1,2]]")])
    assert "duplicate_coordinates" in codes(validate_visual_reading(data))
    assert data["visual_facts"][0]["value"] == "[[1,2],[1,2]]"


def test_grounding_checks_reject_unknown_images_and_do_not_verify_valid_boxes():
    manifest = {"images": [{"image_id": "figure-1"}]}
    f = fact("point_on_circle", "D", "원 위", evidence_region={"image_id": "missing", "bbox": [0, 0, 100, 100]})
    assert "invalid_evidence_region" in codes(validate_visual_reading(problem([f]), image_manifest=manifest))
    f["evidence_region"]["image_id"] = "figure-1"
    report = validate_visual_reading(problem([f]), image_manifest=manifest)
    assert "invalid_evidence_region" not in codes(report)
    assert report["requires_visual_review"] is True and report["solver_ready"] is False


@pytest.mark.parametrize("bad", [None, [], {"kind": []}, fact("segment", None, None), fact("segment", "AB", None, status="verified")])
def test_bad_fact_shapes_are_reported_without_crashing(bad):
    assert codes(validate_visual_reading(problem([bad]))) & {"invalid_fact", "invalid_fact_schema"}


def test_body_and_question_leaking_into_crop_output_are_flagged():
    raw = {"body_facts": [{"given": "hidden body"}], "visual_facts": [], "question_target": "answer", "unreadable": []}
    assert "crop_scope_violation" in codes(validate_visual_reading({}, raw))
    assert "invalid_reading_json" in codes(validate_visual_reading({}, "not JSON"))


def test_explicit_angles_match_reversed_names_but_not_unrelated_angles():
    body = [{"kind": "angle_measure", "target": "ABC", "value": "30"}]
    assert "numeric_condition_conflict" in codes(validate_visual_reading(problem([fact("angle_measure", "CBA", "40")], body)))
    assert "numeric_condition_conflict" not in codes(validate_visual_reading(problem([fact("angle_measure", "BAC", "40")], body)))


def test_body_extractor_ignores_choices_and_keeps_population():
    facts = body_conditions_from_text(r"학생 20명, 함수 \(y=2x^2-4x-6\). ① \(y=x\)")
    assert any(f["kind"] == "population_size" and f["value"] == "20" for f in facts)
    assert any(polynomial_formula(f["value"]) == polynomial_formula("y=2x²-4x-6") for f in facts if f["kind"] == "graph_equation")
    assert all(f["value"] != "y=x" for f in facts)


def test_explicit_body_lengths_and_angle_are_compared_without_inference():
    body = body_conditions_from_text(r"\(\overline{AC}=\overline{BC}=10\), \(\angle ABC=30^\circ\).")
    assert {(f["kind"], f["target"], f["value"]) for f in body} >= {
        ("segment_length", "AC", "10"), ("segment_length", "BC", "10"), ("angle_measure", "ABC", "30")}
    p = problem([fact("angle_measure", "∠CBA", "40"), fact("segment_length", "CA", "12")], body)
    issues = validate_visual_reading(p)["issues"]
    assert len([i for i in issues if i["code"] == "numeric_condition_conflict"]) == 2

"""A diameter alone should not restrict solid questions to plane circles."""

from pathlib import Path

import pytest

from app.tutor.classification_semantics import CIRCLES, SIMILARITY, TRIANGLES, analyze_question
from app.tutor.unit_type_matcher import classify_for_tutoring, get_unit_matcher


@pytest.mark.parametrize("question", [
    "반지름이 4cm인 원기둥의 높이가 7cm일 때 부피를 구하시오.",
    "원뿔의 밑면인 원의 반지름이 3이고 높이는 5이다. 부피를 구하여라.",
    "반지름의 길이가 4cm인 구의 부피를 구하여라.",
    "원뿔의 전개도에서 옆면인 부채꼴의 중심각과 밑면의 지름으로 겉넓이를 구하여라.",
    "밑면인 원의 반지름이 12cm인 물통에 쇠공을 넣을 때 물의 높이를 구하시오.",
])
def test_solid_dimensions_do_not_force_a_plane_circle_scope(question):
    profile = analyze_question(question)
    assert "geometry" in profile.concepts
    assert "circle" not in profile.concepts
    assert CIRCLES not in profile.scopes
    assert (1, 2, "06") not in profile.scopes


@pytest.mark.parametrize("question,scope", [
    ("반지름이 3인 원의 두 접선이 만나는 점을 구하시오.", CIRCLES),
    ("원기둥의 밑면인 원에 그은 접선의 길이를 구하시오.", CIRCLES),
    ("삼각형 ABC의 내접원의 반지름을 구하시오.", TRIANGLES),
    ("반지름이 3인 부채꼴의 중심각이 90도일 때 넓이를 구하시오.", (1, 2, "06")),
    ("두 원기둥의 닮음비가 2:3일 때 밑면의 반지름의 비를 구하시오.", SIMILARITY),
])
def test_explicit_geometry_cues_remain_available(question, scope):
    assert scope in analyze_question(question).scopes


@pytest.mark.parametrize("measurement", ["반지름의 길이가 12 cm", "지름이 24 cm"])
def test_displacement_question_retrieves_inscribed_solid_from_local_bank(measurement):
    path = Path(__file__).resolve().parents[2] / "data/problem_bank/problem_bank.seed.sqlite3"
    if not path.is_file():
        pytest.skip("The full problem bank is not installed")
    question = (
        f"다음 그림과 같이 물이 가득 차 있는 원기둥 모양의 그릇에 {measurement}인 쇠공을 넣었다가 "
        "다시 꺼냈을 때, 원기둥 모양의 그릇에 남아 있는 물의 높이를 구하시오. "
        "(단, 쇠공은 원기둥 모양의 그릇에 꼭 맞게 들어가고, 그릇의 두께는 무시한다.)"
    )
    result = classify_for_tutoring(get_unit_matcher(path), question, has_visuals=True)
    assert "원기둥에 꼭 맞게 들어가는 구" in result["candidates"][0]["source_topic_name"]

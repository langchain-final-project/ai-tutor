"""Cross-round task evidence, including counterexamples to scope shortcuts."""

import pytest

from app.tutor.bank_type_matcher import BankTypeMatcher
from app.tutor.classification_semantics import analyze_question, topic_evidence, unestablished_type_conditions
from app.tutor.unit_type_matcher import classify_for_tutoring


@pytest.mark.parametrize("text,scope", [
    ("두 자연수의 최대공약수가 18일 때 공약수는 모두 몇 개인가?", (1, 1, "01")),
    ("두 자연수 a,b의 최소공배수가 24일 때 두 자리 공배수는 몇 개인가?", (1, 1, "01")),
    ("ab<0이고 a>b일 때 제1사분면에 있는 점은? ① (-a,b) ② (a,-b)", (1, 1, "04")),
    ("점 (a,b)는 제2사분면에 있다. 점 (ab,b-a)는 어느 사분면인가?", (1, 1, "04")),
    ("2x+3=ax-4가 일차방정식이 되기 위한 a의 조건을 구하여라.", (1, 1, "03")),
    ("사과를 4명에게 a개씩 주고 7개 남았다. 사과 수를 a를 사용한 식으로 나타내시오.", (1, 1, "03")),
    ("√5의 소수 부분을 a라 할 때 a²+2a의 값을 구하여라.", (3, 1, "01")),
    ("n≤500일 때 √(2n)이 자연수가 되는 n의 개수를 구하여라.", (3, 1, "01")),
])
def test_explicit_task_outweighs_incidental_products_and_bounds(text, scope):
    assert scope in analyze_question(text).scopes
    assert (2, 1, "03") not in analyze_question(text).scopes


@pytest.mark.parametrize("text,scope", [
    ("제곱근을 포함하는 부등식 √x<3의 해를 구하여라.", (2, 1, "03")),
    ("이차방정식 x²-√2x+1=0의 해를 구하여라.", (3, 1, "03")),
    ("이차함수 y=x²의 그래프가 제1사분면의 점 A를 지날 때 기울기를 구하여라.", (3, 1, "04")),
    ("인수분해 x²-2√3x+3을 하여라.", (3, 1, "02")),
])
def test_compound_explicit_tasks_survive_new_object_rules(text, scope):
    assert scope in analyze_question(text).scopes


def test_relation_subtypes_and_integer_assignments_reject_false_premises():
    inverse = analyze_question("반비례 y=a/x의 그래프에서 a를 구하여라.")
    assert not topic_evidence(inverse, "y=ax에서 a의 값")[0]
    assert topic_evidence(inverse, "y=a/x에서 a의 값")[0]
    integers = analyze_question("a=7,b=-3일 때 2a-b의 값을 구하여라.")
    assert not topic_evidence(integers, "주어진 값이 분수일 때 식의 값 구하기")[0]
    fractions = analyze_question("a=1/2,b=-3일 때 2a-b의 값을 구하여라.")
    assert topic_evidence(fractions, "주어진 값이 분수일 때 식의 값 구하기")[0]


def test_arithmetic_and_geometric_goal_mismatches():
    root = analyze_question("√3+√12를 계산하여라.")
    assert not topic_evidence(root, "분모의 유리화")[0]
    trig = analyze_question("sinθ+cosθ=1일 때 sin²θ+cos²θ의 값을 구하여라.")
    assert trig.target == "삼각비의값"
    assert not topic_evidence(trig, "삼각비를 이용하여 각의 크기 구하기")[0]
    area = analyze_question("직각삼각형의 넓이를 구하여라.")
    assert not topic_evidence(area, "직각삼각형의 변의 길이 구하기(1)")[0]
    circle = analyze_question("삼각형 ABC의 외접원의 넓이를 구하여라.")
    assert not topic_evidence(circle, "삼각형의 내접원")[0]


def test_solid_path_and_representation_goals():
    path = analyze_question("직육면체의 모든 면을 지나 돌아오는 최단 거리를 구하여라.")
    assert not topic_evidence(path, "회전체의 전개도")[0]
    expression = analyze_question("세 사람에게 a개씩 나누고 7개가 남았다. 전체를 식으로 나타내시오.")
    assert not topic_evidence(expression, "과부족 문제 (1)")[0]
    assert topic_evidence(expression, "수량을 식으로 나타내는 방법 - 종합")[0]


def test_integer_solution_count_is_not_a_fractional_coefficient_exercise():
    p = analyze_question("부등식 (2x-1)/4<a/2를 만족하는 자연수가 3개일 때 a의 범위를 구하여라.")
    assert topic_evidence(p, "자연수인 해의 개수가 주어진 경우")[0]
    assert not topic_evidence(p, "계수가 분수인 일차부등식의 풀이")[0]


def test_graph_condition_and_area_ratio_preserve_similarity_candidates():
    p = analyze_question(r"△ABC에서 PQ\parallel AB이고 PR\parallel AC이다. 넓이가 주어질 때 BP의 길이를 구하여라.")
    assert (2, 2, "07") in p.scopes
    p = analyze_question("삼각형 ABC의 AB는 10% 늘이고 AC는 20% 줄였다. 넓이는 몇 배인가?")
    assert p.target == "넓이비"
    assert not topic_evidence(p, "사각형내에서의 삼각형의 넓이의 비")[0]
    assert unestablished_type_conditions(p, "닮은 두 삼각형의 넓이의 비")
    assert not unestablished_type_conditions(analyze_question("삼각형 ABC에 내접하는 정사각형의 한 변의 길이를 구하여라."), "닮은 두 삼각형의 넓이의 비")


def test_quadrant_premise_does_not_override_a_graph_calculation():
    p = analyze_question("두 직선 l,m 사이의 점 P가 제2사분면에 있다. P에서 x축,y축에 평행한 선과 두 직선의 교점을 A,B라 할 때 PA/PB의 값을 구하여라.")
    assert "quadrant" not in p.concepts
    assert (2, 1, "05") in p.scopes


def test_non_linear_representation_is_not_forced_into_middle1_word_expressions():
    p = analyze_question("세 양수 x,y,z에 대하여 xyz=1이다. z+1/y를 x,y에 관한 식으로 나타내라.")
    assert (1, 1, "03") not in p.scopes
    assert "elementary_representation" not in p.concepts


def test_triangle_determination_is_not_an_angle_calculation():
    p = analyze_question("∠C가 주어졌을 때 △ABC가 하나로 정해지기 위해 필요한 조건은?")
    assert p.scopes == ((1, 2, "05"),)
    assert p.target is None


def test_empty_graphical_choices_keep_related_candidates_but_never_auto_select():
    text = "다음 중 다각형이 아닌 것을 고르시오. ① ② ③ ④ ⑤"
    matcher = BankTypeMatcher([row("7206001", "다각형과 정다각형", text)])
    result = classify_for_tutoring(matcher, text)
    assert result["candidates"] and not result["selected_type"]


def test_missing_subtype_premises_hold_without_discarding_related_types():
    p = analyze_question("삼각형 ABC의 ∠A=40°일 때 ∠B의 크기를 구하여라.")
    assert unestablished_type_conditions(p, "이등변삼각형의 성질(1)-두 밑각의 크기")
    assert unestablished_type_conditions(p, "평행선에서 각의 크기 구하기(5)-비가 주어진 경우")
    equal = analyze_question("이등변삼각형 ABC의 ∠A=40°일 때 ∠B의 크기를 구하여라.")
    assert not unestablished_type_conditions(equal, "이등변삼각형의 성질(1)-두 밑각의 크기")


def row(code, name, body):
    return dict(id=code, grade=int(code[0])-6, semester=int(code[1]), unit_code=code[2:4],
                unit_name="단원", source_topic_code=code, source_topic_name=name,
                question_text=body, figure_text=None)


@pytest.mark.parametrize("text,reason", [
    ("15\n공세 공식을 이용하여 다음을 계산하여라.", "missing_expression"),
    ("다음 중 항등식인 것을 모두 고른 것은?\n① ② ③ ④ ⑤", "missing_choices"),
    ("다음 연립방정식의 해가 실수로만 존재하기 위한 m,n의 값을 구하여라.", "missing_equations"),
])
def test_incomplete_ocr_cannot_auto_select_even_an_exact_bank_match(text, reason):
    matcher = BankTypeMatcher([row("7103038", "방정식과 항등식의 뜻", text)])
    result = classify_for_tutoring(matcher, text)
    assert result["input_quality"]["reason"] == reason
    assert not result["candidates"] and not result["selected_type"]


def test_quadrant_rule_does_not_invent_a_topic_when_bank_lacks_it():
    matcher = BankTypeMatcher([row("8103005", "부등식의 성질", "a<b일 때 부등식의 성질을 이용하여라.")])
    result = classify_for_tutoring(matcher, "ab<0일 때 제1사분면에 있는 점을 고르시오.")
    assert not result["selected_type"] and not result["candidates"]

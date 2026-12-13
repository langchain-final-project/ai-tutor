"""Task/condition counterexamples: no filenames or folder grades enter prediction."""

import pytest

from app.tutor.bank_type_matcher import BankTypeMatcher
from app.tutor.classification_semantics import analyze_question, topic_evidence
from app.tutor.question_intent import has_trig_functions, intent_scope, question_parts
from app.tutor.unit_type_matcher import classify_for_tutoring


def ref(code, name, body):
    return dict(id=code, grade=int(code[0]) - 6, semester=int(code[1]), unit_code=code[2:4],
                unit_name="단원", source_topic_code=code, source_topic_name=name,
                question_text=body, figure_text=None)


@pytest.mark.parametrize("formula", ["sin x", "cos A", "tan θ", "sinx", r"\sin\theta", r"\cos{B}"])
def test_trig_tokens_survive_space_or_latex_variants(formula):
    assert has_trig_functions(formula)
    assert intent_scope(formula + "의 값을 구하여라.") == (3, 2, "05")


@pytest.mark.parametrize("word", ["cost", "constant", "sine", "cosine", "tangent"])
def test_english_substrings_are_not_trig_functions(word):
    assert not has_trig_functions(word)


def test_angular_domain_does_not_turn_a_trig_value_task_into_inequalities():
    p = analyze_question("2 tan x=cos x일 때 sin x의 값을 구하여라. (단 0°<x<90°)")
    assert p.scopes == ((3, 2, "05"),)
    assert p.target == "삼각비의값"
    assert not topic_evidence(p, "삼각비를 이용하여 각의 크기 구하기")[0]
    assert topic_evidence(p, "한 삼각비의 값을 알 때 다른 삼각비의 값 구하기")[0]


def test_real_trig_inequality_and_composite_quadratic_keep_both_units():
    p = analyze_question("삼각비 sin x에 대한 부등식 sin x<1/2의 해를 구하여라.")
    assert {(2, 1, "03"), (3, 2, "05")} <= set(p.scopes)
    p = analyze_question("이차방정식 x^2-2x-c=0의 두 근이 sin A+cos A와 sin A-cos A일 때 a+b의 값을 구하여라.")
    assert (3, 2, "05") in p.scopes and (3, 1, "03") in p.scopes
    assert p.target != "삼각비의값"


def test_choice_relations_cannot_replace_the_explicit_graph_task():
    text = "두 일차함수 y=ax+b, y=cx+d의 그래프에서 옳은 것을 골라라.\n[보기]\nㄱ. a>c\nㄴ. (a+b)(c+d)>0"
    main, _ = question_parts(text)
    assert "a>c" not in main
    assert analyze_question(text).scopes == ((2, 1, "05"),)
    assert "inequality_properties" not in analyze_question(text).concepts
    # The same choice operators still matter when the actual task is order.
    assert "inequality_properties" in analyze_question("a<b, c<0일 때 옳은 것은? ① ac>bc ② a/c<b/c").concepts


def test_graph_judgement_requires_the_diagram_conditions_before_auto_selection():
    p = analyze_question("오른쪽 그림은 두 일차함수 y=ax+b, y=cx+d의 그래프이다. 옳은 것을 골라라.")
    assert p.missing_visuals
    p = analyze_question("오른쪽 그림은 두 일차함수 y=ax+b, y=cx+d의 그래프이다. 옳은 것을 골라라.\n[사진에서 확인한 조건]\n첫 직선의 기울기는 양수, y절편은 음수이다.")
    assert p.confirmed_visuals and not p.missing_visuals


def test_length_application_rejects_proof_names_but_proof_questions_keep_them():
    p = analyze_question("직각삼각형의 한 변의 길이를 구하여라.")
    assert not topic_evidence(p, "바스카라의 방법")[0]
    proof = analyze_question("바스카라의 방법으로 피타고라스 정리를 증명하여라.")
    assert topic_evidence(proof, "바스카라의 방법")[0]


def test_triangle_symbol_and_inscribed_square_retrieve_similarity():
    p = analyze_question(r"\triangle ABC에 정사각형 PQRS가 내접한다. PQ의 길이를 구하여라.")
    assert (2, 2, "07") in p.scopes
    assert "similarity" in p.concepts


def test_sum_of_segments_and_division_does_not_invent_an_incircle():
    p = analyze_question("삼각형 ABC에서 AB=5, AC=6, BC=4이고 BC를 사등분하는 점을 D,E,F라 한다. AD+AF의 값을 구하여라.")
    assert p.target == "길이"
    assert {(2, 2, "07"), (2, 2, "08")} <= set(p.scopes)
    assert not topic_evidence(p, "삼각형의 내접원과 선분의 길이")[0]
    assert not topic_evidence(p, "둔각삼각형이 되기 위한 한 변의 길이의 범위 구하기")[0]
    actual_circle = analyze_question("삼각형 ABC의 내접원의 반지름의 길이를 구하여라.")
    assert topic_evidence(actual_circle, "삼각형의 내접원과 선분의 길이")[0]


def test_area_maximum_retains_optimization_without_assuming_centroid():
    p = analyze_question("직각삼각형에 내접한 직사각형의 넓이가 최대가 될 때의 넓이를 구하여라.")
    assert p.task == "optimize" and p.target == "넓이"
    assert (3, 1, "04") in p.scopes
    assert not topic_evidence(p, "삼각형의 무게중심과 넓이(1)")[0]


def test_coin_weight_order_is_not_probability_or_integer_remainder():
    p = analyze_question("동전 A,B,C 중 두 개의 무게는 같고 나머지 한 개는 가볍다. A의 무게는 B보다 작다. 가벼운 동전을 구하여라.")
    assert p.scopes == ((2, 1, "03"),)
    assert "remainder" not in p.concepts
    assert not topic_evidence(p, "최대 개수에 대한 일차부등식의 활용(2)-물건의 개수의 합이 주어진 경우")[0]
    assert "remainder" in analyze_question("2^n을 7로 나눈 나머지를 구하여라.").concepts


@pytest.mark.parametrize("body", ["어떤 자연수를 4로 나누면 나머지는 2이다.", "2^n을 5로 나눌 때의 나머지는?", "8로 나눴을 때 나머지가 3인 자연수를 구하라."])
def test_division_remainder_variants_are_still_mathematical(body):
    assert "remainder" in analyze_question(body).concepts


def test_division_without_a_remainder_task_is_not_a_remainder_concept():
    assert "remainder" not in analyze_question("다음 나눗셈 12/3을 계산하시오.").concepts


def test_quadratic_probability_is_not_just_finding_a_coefficient():
    p = analyze_question("주사위를 두 번 던져 나온 수 a,b에 대해 이차방정식 ax^2+bx+1=0이 중근을 가질 확률을 구하여라.")
    assert {(2, 2, "09"), (3, 1, "03")} <= set(p.scopes)
    assert p.target == "확률"


def test_distinct_roots_reject_repeated_roots_without_rewriting_the_input():
    text = "이차방정식 x^2+ax+1=0이 서로 다른 두 실근을 가질 때 a의 범위를 구하여라."
    p = analyze_question(text)
    assert "distinct_roots" in p.concepts
    assert not topic_evidence(p, "중근을 갖도록 계수 정하기")[0]
    assert topic_evidence(p, "근을 가질 조건과 근을 갖지 않을 조건")[0]


def test_solution_count_handles_parenthesized_tuples_and_rejects_value_tasks():
    p = analyze_question("세 방정식 xy=z, yz=x, zx=y를 모두 만족하는 순서쌍 (x,y,z)의 개수를 구하여라.")
    assert p.task == "count_solutions"
    assert "simultaneous_solutions" in p.concepts
    assert not topic_evidence(p, "조건식을 이용하여 식의 값 구하기")[0]
    assert not topic_evidence(p, "부등식의 해")[0]
    assert not topic_evidence(p, "일차방정식 ax+by+c=0의 해")[0]
    assert topic_evidence(p, "연립방정식의 해")[0]
    assert not topic_evidence(p, "자연수, 정수 조건이 있는 경우")[0]
    integer = analyze_question("방정식 xy=6을 만족하는 자연수 해의 개수를 구하여라.")
    assert topic_evidence(integer, "자연수, 정수 조건이 있는 경우")[0]


def test_reciprocal_has_no_fabricated_order_type_when_bank_lacks_it():
    bank = BankTypeMatcher([ref("7102013", "두 유리수의 대소 관계", "3과 1/3의 대소를 비교하여라.")])
    r = classify_for_tutoring(bank, "다음 중 서로 역수가 아닌 것은? ① 3, 1/3 ② 2, 1/3")
    assert not r["selected_type"] and not r["candidates"]
    assert r["coverage"]["topic_invented"] is False


def test_instruction_echo_is_an_invalid_input_not_a_math_candidate():
    bank = BankTypeMatcher([ref("7103047", "간단한 일차방정식의 풀이", "x+2=5를 풀어라.")])
    r = classify_for_tutoring(bank, "다음 네 항목으로 출력하고 마치세요.")
    assert r["input_quality"]["reason"] == "ocr_instruction_echo"
    assert not r["candidates"] and not r["selected_type"]


def test_probability_goal_needs_support_in_the_displayed_reference():
    bank = BankTypeMatcher([ref("9103012", "중근을 갖도록 계수 정하기", "이차방정식 ax^2+2x+1=0이 중근을 가질 때 a를 구하여라.")])
    r = classify_for_tutoring(bank, "주사위를 두 번 던져 a,b라 할 때 이차방정식 ax^2+2bx+1=0이 중근을 가질 확률을 구하여라.")
    assert not r["selected_type"]
    if r["candidates"]:
        assert "probability_target" in r["coverage"]["missing_task_reference_concepts"]

"""Cross-topic failures and counterexamples; no photo names enter prediction."""

import pytest

from app.tutor.bank_type_matcher import BankTypeMatcher
from app.tutor.classification_math import normalize_search, structural_features
from app.tutor.classification_semantics import analyze_question, reference_label_issues
from app.tutor.classification_input import classification_input
from app.tutor.unit_type_matcher import canonical, classify_for_tutoring


def row(code, name, body, number=0):
    return dict(id=f"ref-{number}-{code}", grade=int(code[0]) - 6, semester=int(code[1]),
                unit_code=code[2:4], unit_name="단원", source_topic_code=code,
                source_topic_name=name, question_text=body, figure_text=None)


def test_normalization_preserves_nested_fraction_radical_sign_and_direction():
    assert normalize_search(r"\frac{x+1}{\sqrt{a+b}}") == "(x+1)/(sqrt(a+b))"
    assert normalize_search(r"\sqrt{a}+b") != normalize_search(r"\sqrt{a+b}")
    assert normalize_search(r"x\leq -2") != normalize_search(r"x<-2")
    assert canonical(r"\overline{AB}") != canonical(r"\overrightarrow{AB}")
    assert structural_features(r"\overline{AB}") != structural_features(r"\overrightarrow{AB}")
    assert normalize_search("x²=-3") == normalize_search("x^{2}=-3")


@pytest.mark.parametrize("text", [
    "세 수 a,b,c를 수직선 위에 나타냈다. 옳은 것은? ① ab>cb ② 2a+3<2c+3",
    r"a<b이고 c<0일 때 옳은 것은? ① ac>bc ② a/c<b/c",
])
def test_transformed_symbolic_order_is_not_numeric_number_line(text):
    profile = analyze_question(text)
    assert (2, 1, "03") in profile.scopes
    assert (1, 1, "02") not in profile.scopes
    assert "inequality_properties" in profile.concepts


def test_numeric_order_is_still_allowed_in_middle1():
    profile = analyze_question("다음 중 두 수의 대소 관계가 옳은 것은? ①-3<-2 ②0>1")
    assert "inequality_properties" not in profile.concepts


def test_rate_application_requires_more_than_two_letters():
    body = "상수도 요금은 기본요금 a원과 추가요금 b원이다. 20m^3에 2000원, 30m^3에 3000원일 때 a,b의 값을 각각 구하라."
    assert (2, 1, "04") in analyze_question(body).scopes
    assert (2, 1, "04") not in analyze_question("이차함수를 a,b만큼 평행이동할 때 a,b의 값을 구하라.").scopes


def test_circle_with_radical_lengths_keeps_geometry_scopes():
    profile = analyze_question(r"직각삼각형 ABC에 외접하는 원에서 PA=2, PB=6, PC=2\sqrt{17}일 때 외접원의 반지름의 길이를 구하여라.")
    assert (3, 2, "06") in profile.scopes
    assert (3, 1, "01") not in profile.scopes
    assert profile.compound


def test_polynomial_and_factorization_candidates_survive_without_literal_unit_name():
    profile = analyze_question("x^2+x+1=0일 때 x^3+3x^2+x의 값을 구하여라.")
    assert {(2, 1, "02"), (3, 1, "02")} <= set(profile.scopes)
    assert analyze_question("두 다항식의 인수 중 일차식의 공통인 인수가 있다.").scopes == ((3, 1, "02"),)


def test_number_line_properties_use_existing_inequality_reference():
    bank = BankTypeMatcher([
        row("7102006", "유리수와 수직선", "수직선의 점 A에 대응하는 수를 구하라."),
        row("8103005", "부등식의 성질(1)-a, b의 대소 관계가 주어진 경우", "a<b, c<0일 때 ac와 bc의 대소 관계를 구하라."),
    ])
    result = classify_for_tutoring(bank, "세 수 a,b,c를 수직선 위에 나타냈다. 옳은 것은? ① ab>cb ② 2a+3<2c+3")
    assert result["candidates"][0]["source_topic_code"] == "8103005"
    assert all(c["scope"]["unit_code"] == "03" for c in result["candidates"])


def test_histogram_object_beats_shared_story_and_choices():
    bank = BankTypeMatcher([
        row("7208028", "도수분포다각형의 이해 종합", "학생들의 통학 시간 그래프이다. 설명으로 옳지 않은 것은? ① 계급의 크기 ② 학생 수"),
        row("7208020", "히스토그램의 이해 종합", "학생들의 기록을 나타낸 히스토그램의 설명으로 옳지 않은 것은?"),
        row("7208017", "히스토그램의 이해(1)-도수, 비율", "히스토그램에서 15분 이상인 학생의 비율을 구하라."),
    ])
    result = classify_for_tutoring(bank, "학생들의 통학 시간을 나타낸 히스토그램이다. 설명으로 옳지 않은 것은? ① 계급의 크기 ② 학생 수")
    assert result["candidates"][0]["source_topic_code"] == "7208020"
    assert all("도수분포다각형" not in c["source_topic_name"] for c in result["candidates"])


def test_total_frequency_goal_outweighs_incidental_story():
    bank = BankTypeMatcher([
        row("7208034", "상대도수, 도수, 전체 도수 사이의 관계", "도수분포표에서 8명의 상대도수가 0.4일 때 전체 학생 수를 구하라."),
        row("7208011", "도수분포표의 이해(3)-비율", "100m 달리기 기록을 나타낸 도수분포표이다. 16초 이상 18초 미만인 학생의 비율을 구하라."),
    ])
    result = classify_for_tutoring(bank, "100m 달리기 기록의 도수분포표이다. 16초 이상 18초 미만인 학생이 전체의 40%일 때 전체 학생은 몇 명인지 구하라.")
    assert result["candidates"][0]["source_topic_code"] == "7208034"


def test_composite_chart_and_choice_words_do_not_force_a_single_representation():
    assert analyze_question("히스토그램과 도수분포다각형을 함께 나타냈다.").forms == {"histogram", "polygon"}
    assert not analyze_question("다음 중 옳은 것은? ① 히스토그램 ② 도수분포다각형").forms


def test_conflicting_bank_label_is_flagged_without_rewriting_it():
    ref = row("7208028", "도수분포다각형의 이해 종합", "다음 히스토그램에서 학생들의 기록을 읽어 전체 학생 수와 계급의 개수를 구하라.")
    before = dict(ref)
    assert "representation_label_conflict" in reference_label_issues(ref)
    result = classify_for_tutoring(BankTypeMatcher([ref]), ref["question_text"])
    assert result["selected_type"] is None
    assert ref == before


def test_missing_concept_is_not_replaced_with_an_unrelated_bank_type():
    bank = BankTypeMatcher([row("7102006", "유리수와 수직선", "수직선의 점 A에 대응하는 수를 구하라.")])
    result = classify_for_tutoring(bank, "a<b이고 c<0일 때 ac와 bc의 대소 관계는? ① ac>bc ② ac<bc")
    assert not result["selected_type"]
    assert result["coverage"]["status"] == "no_compatible_reference"
    assert not result["coverage"]["topic_invented"]


def test_confirmed_diagram_changes_missing_visual_profile_without_using_raw_candidates():
    submission = {"input_kind": "photo", "latest_input": {"content_text": "오른쪽 그림에서 ∠x의 크기는?", "confirmed_at": "now", "source_ocr_result_id": 1},
                  "condition_extraction": {"conditions": [{"value": "임의의 원의 접선"}]}}
    body, _ = classification_input(submission)
    assert analyze_question(body).missing_visuals
    submission["visual_selection"] = {"source_ocr_result_id": 1, "choices": {"visual": "omniedu"},
        "sections": {"[그림에 표시된 정보]": "삼각형 ABC의 내각은 40°, 70°, x이다."}}
    body, _ = classification_input(submission)
    profile = analyze_question(body)
    assert profile.confirmed_visuals and not profile.missing_visuals
    assert "임의의" not in body


def test_interval_boundaries_in_a_frequency_table_do_not_mean_inequality_application():
    p = analyze_question("100m 달리기 도수분포표에서 16초 이상 18초 미만인 계급이 40%일 때 전체 학생은 몇 명인지 구하라.")
    assert p.scopes == ((1, 2, "08"),)


def test_physical_units_and_tariff_brackets_do_not_create_a_polynomial_or_inequality_task():
    p = analyze_question("상수도 기본요금 a원, 10m^3 초과요금 b원이다. 25m^3에 2430원, 40m^3에 5180원일 때 a,b의 값을 각각 구하라.")
    assert p.scopes == ((2, 1, "04"),)
    assert "polynomial" not in p.concepts


def test_question_number_does_not_count_as_a_visible_diagram_condition():
    assert analyze_question("5\n오른쪽 그림에서 ∠x의 크기를 구하시오.").missing_visuals


def test_parameter_goal_is_not_confused_with_evaluating_a_given_expression():
    assert analyze_question("두 다항식에 공통인 인수가 있을 때 상수 a의 값을 구하라.").target == "매개변수"


def test_consecutive_integer_bounds_are_not_just_sign_comparison():
    p = analyze_question("연속하는 세 자연수 x,y,z가 128≤x+y-z≤132를 만족할 때 x+y+z의 값은? (단 x>y>z)")
    assert "consecutive_integers" in p.concepts
    assert "inequality_properties" not in p.concepts


def test_explicit_quadratic_task_keeps_its_scope_with_parameter_inequalities():
    p = analyze_question("a>b일 때 이차방정식 x^2+ax+b=0의 두 근을 구하여라.")
    assert (3, 1, "03") in p.scopes
    assert p.primary_scope == (3, 1, "03")


def test_plain_multiline_matrix_is_marked_ambiguous_instead_of_repaired():
    p = analyze_question("| a b | =ad-bc\n| c d |\n| x-2 2 |=0\n| 1 x-3 |을 만족하는 x는?")
    assert p.ambiguous_math_layout


def test_two_unknown_bounds_are_distinguished_from_solving_one_inequality():
    p = analyze_question("부등식 -2≤2x-1≤4, 3≤4-y≤4를 만족하는 정수 x,y를 각각 구하라.")
    assert "multiple_bounds" in p.concepts

"""Question intent, confirmed context and missing-body regressions."""

import pytest

from app.ocr.body_quality import missing_question_stem
from app.tutor.bank_type_matcher import BankTypeMatcher, requested_scope
from app.tutor.classification_input import classification_input
from app.tutor.unit_type_matcher import classify_for_tutoring
from app.tutor.question_intent import requested_target, target_priority
from test_hybrid_ocr import Backend, photo, transcription
from app.ocr.hybrid import HybridOCRPipeline


@pytest.mark.parametrize("body", [
    "① 462\n② 693\n③ 924\n④ 1155",
    "07\n① 462 ② 693 ③ 924",
    r"7. \textcircled{1} 12 \textcircled{2} 14",
    "[판독 불가]\n① 3 ② 5",
    "7\n(정답 2개)\n① 3 ② 5",
])
def test_only_choices_are_not_a_complete_question(body):
    assert missing_question_stem(body)


@pytest.mark.parametrize("body", [
    "1+2=? ① 2 ② 3", "x+2=7", "본문", "∠ABC=26° ①62° ②65°",
    "다음 중 옳은 것은? ① 1+2=4 ② 1+2=3",
])
def test_short_or_formula_only_problems_are_preserved(body):
    assert not missing_question_stem(body)


def test_missing_qwen_stem_uses_complete_omni_without_altering_raw_results():
    qwen = Backend(transcription("① 462\n② 693\n③ 924"), "qwen")
    body = r"$\sqrt{x}+\sqrt{y}=\sqrt{2079}$일 때 x+y의 값은? ① 462 ② 693"
    omni = Backend(transcription(body), "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["status"] == "needs_review"
    assert result["text"] == body
    assert result["hybrid_transcription"]["body_source"] == "omniedu"
    assert result["hybrid_transcription"]["qwen"]["status"] == "failed"
    assert result["hybrid_transcription"]["qwen"]["transcription"]["raw_text"] == qwen.text
    assert len(qwen.calls) == len(omni.calls) == 1


def test_two_choices_only_transcripts_do_not_create_a_successful_problem():
    qwen = Backend(transcription("① 1 ② 2"), "qwen")
    omni = Backend(transcription("① 3 ② 4"), "omniedu")
    result = HybridOCRPipeline(qwen, omni).recognize(photo())
    assert result["status"] == "failed"
    assert result["text"] == ""


@pytest.mark.parametrize("text,scope", [
    ("다음 중 x와 y가 정비례하는 것은? ① 마름모의 넓이 ② 원의 접선", (1, 1, "04")),
    ("다음 중 x와 y가 반비례하지 않는 것은? ① 삼각비 ② 이차함수", (1, 1, "04")),
    ("두 직선 l, m 사이의 점 P에서 x축, y축에 평행한 직선을 그었다.", (2, 1, "05")),
    (r"그래프 y=\frac{1}{2}x와 선분 AB의 교점 P의 좌표를 구하여라.", (2, 1, "05")),
    (r"이차방정식 x^2-\sqrt{2}x+1=0의 근을 구하시오.", (3, 1, "03")),
    (r"이차함수 y=x^2+\sqrt{2}x의 그래프를 구하시오.", (3, 1, "04")),
    (r"y=ax와 y=\frac{b}{x}의 그래프의 교점", (1, 1, "04")),
    ("다음 자료의 최빈값을 이용하여 중앙값을 구하시오.", (3, 2, "07")),
    ("이 자료의 표준편차를 구하시오.", (3, 2, "07")),
    ("순환소수의 순환마디를 구하시오.", (2, 1, "01")),
])
def test_task_scope_is_not_overridden_by_choices_or_incidental_radicals(text, scope):
    assert requested_scope(text) == scope


def test_proportion_choices_cannot_retrieve_geometry_from_other_units():
    specs = [
        (1, 1, "04", "7104010", "정비례 관계", "다음 중 x와 y가 정비례하는 것은?"),
        (1, 1, "04", "7104025", "반비례 관계", "다음 중 x와 y가 반비례하는 것은?"),
        (3, 2, "05", "9205037", "일반사각형의 넓이", "마름모의 두 대각선으로 넓이를 구하여라."),
    ]
    rows = [dict(id=str(i), grade=g, semester=s, unit_code=u, unit_name="단원",
                 source_topic_code=code, source_topic_name=name, question_text=q, figure_text=None)
            for i, (g, s, u, code, name, q) in enumerate(specs)]
    matcher = BankTypeMatcher(rows)
    result = classify_for_tutoring(matcher, "다음 중 x와 y가 정비례하는 것은? ① 마름모의 두 대각선과 넓이 ② 사각형의 넓이")
    assert result["candidates"]
    assert all(c["scope"]["grade"] == 1 and c["scope"]["unit_code"] == "04" for c in result["candidates"])
    assert not classify_for_tutoring(matcher, "① 1 ② 2")["candidates"]


def selected_submission(confirmed=True):
    return {
        "input_kind": "photo",
        "latest_input": {"content_text": "다음 표에서 x와 y의 실생활 관계식을 구하여라.",
                         "confirmed_at": "now" if confirmed else None, "source_ocr_result_id": 9},
        "visual_selection": {
            "source_ocr_result_id": 9, "choices": {"table": "omniedu"},
            "sections": {"[표]": "|x|1|2|3|\n|y|3|6|9|",
                         "[그림에 표시된 정보]": "선택하지 않은 설명"},
        },
    }


def test_only_confirmed_selected_conditions_reach_classification():
    submission = selected_submission()
    text, has_visuals = classification_input(submission)
    assert "|y|3|6|9|" in text and has_visuals
    assert "선택하지 않은 설명" not in text
    assert submission["latest_input"]["content_text"] == "다음 표에서 x와 y의 실생활 관계식을 구하여라."
    with pytest.raises(ValueError):
        classification_input(selected_submission(False))
    submission["visual_selection"]["source_ocr_result_id"] = 99
    with pytest.raises(ValueError):
        classification_input(submission)


def test_model_candidates_are_not_silently_treated_as_verified_conditions():
    submission = selected_submission()
    submission.pop("visual_selection")
    submission["condition_extraction"] = {"conditions": [{"value": "임의의 원의 접선"}]}
    text, _ = classification_input(submission)
    assert text == submission["latest_input"]["content_text"]
    assert "접선" not in text


def test_selected_table_can_narrow_the_unit_without_inventing_a_relation():
    submission = selected_submission()
    submission["latest_input"]["content_text"] = "다음 표에서 x와 y의 관계식을 구하여라."
    text, _ = classification_input(submission)
    assert requested_scope(text) == (1, 1, "04")


def test_confirmed_graph_context_is_used_without_overriding_an_explicit_task():
    submission = selected_submission()
    submission["latest_input"]["content_text"] = "다음 그림에서 점 P의 좌표를 구하여라."
    submission["visual_selection"]["choices"] = {"visual": "qwen"}
    submission["visual_selection"]["sections"]["[그림에 표시된 정보]"] = "x축, y축. 직선 y=2x+3."
    text, _ = classification_input(submission)
    assert requested_scope(text) == (2, 1, "05")
    submission["latest_input"]["content_text"] = "두 변수 x와 y가 정비례하는 것은?"
    text, _ = classification_input(submission)
    assert requested_scope(text) == (1, 1, "04")


@pytest.mark.parametrize("text,target", [
    ("삼각형의 넓이가 18일 때 점 P의 좌표는? ① 넓이 ② 기울기", "좌표"),
    ("점 A의 좌표가 (1, 3)일 때 삼각형의 넓이를 구하여라.", "넓이"),
    ("최빈값이 3일 때 중앙값을 구하여라.", "중앙값"),
    ("일차함수의 그래프를 보고 기울기를 구하시오.", "기울기"),
    ("각각 구하고 다음 물음에 답하여라.", None),
])
def test_requested_result_is_separate_from_given_conditions(text, target):
    assert requested_target(text) == target
    if target == "좌표":
        assert target_priority(text, "일차함수의 그래프 위의 점") == 1
        assert target_priority(text, "두 점을 지나는 직선의 기울기") == 0


def test_reranker_prefers_requested_coordinates_over_incidental_gradient():
    rows = [
        dict(id="gradient", grade=2, semester=1, unit_code="05", unit_name="일차함수",
             source_topic_code="8105025", source_topic_name="두 점을 지나는 직선의 기울기",
             question_text="일차함수 y=2x의 그래프와 선분 AB의 교점 P를 보고 기울기를 구하여라.", figure_text=None),
        dict(id="point", grade=2, semester=1, unit_code="05", unit_name="일차함수",
             source_topic_code="8105014", source_topic_name="일차함수의 그래프 위의 점",
             question_text="일차함수 y=5x의 그래프 위의 점 P의 좌표를 구하여라.", figure_text=None),
    ]
    result = classify_for_tutoring(BankTypeMatcher(rows),
        "일차함수 y=3x의 그래프와 선분 AB의 교점 P의 좌표는?")
    assert result["candidates"][0]["source_topic_code"] == "8105014"


def test_missing_requested_quantity_type_does_not_auto_select_gradient():
    rows = [dict(id="gradient", grade=2, semester=1, unit_code="05", unit_name="일차함수",
                 source_topic_code="8105027", source_topic_name="선분과 만나는 일차함수의 그래프의 기울기",
                 question_text="일차함수 y=2x의 그래프와 선분 AB의 교점에서 선분 길이의 비를 구하여라.",
                 figure_text=None)]
    result = classify_for_tutoring(BankTypeMatcher(rows),
        "일차함수 y=3x의 그래프와 선분 AB의 교점에서 선분 길이의 비를 구하여라.")
    assert result["candidates"]
    assert result["selected_type"] is None and result["auto_select_allowed"] is False

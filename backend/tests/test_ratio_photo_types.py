import pytest

from app.tutor.frequency_relative import prepare_relative_frequency_photo, read_relative_frequency
from app.tutor.reciprocal_problem import prepare_reciprocal_photo, read_reciprocal_point


TABLE = '0~10: A\n10~20: 15\n합계: 20'


@pytest.mark.parametrize('ask', (
    '-5점인 학생이 속하는 계급의 상대도수를 구하여라.',
    '-10점 이상 20점 미만인 계급의 상대도수를 구하여라.',
    '1,005점인 학생이 속하는 계급의 상대도수를 구하여라.',
    '0점 이상 10점 미만인 계급의 도수를 구하고, 10점 이상 20점 미만인 계급의 상대도수를 구하여라.',
))
def test_relative_frequency_does_not_read_only_part_of_the_question(ask):
    assert read_relative_frequency(f'다음 도수분포표를 보고 {ask}\n{TABLE}') is None


def test_relative_frequency_uses_blank_count_and_actual_total_in_a_verified_photo():
    question = '다음 도수 분포표를 보고 0점 이상 10점 미만인 계급의 상대도수를 구하여라.'
    problem, clarification = prepare_relative_frequency_photo(question, TABLE)
    assert problem is not None and clarification is None
    assert read_relative_frequency(problem.recommendation_text).key == problem.key
    assert problem.check_step('A=5')[:2] == (True, False)
    assert problem.check_step('A/20=0.25')[:2] == (True, True)
    assert problem.check_step('A/2000=0.0025')[:2] == (False, False)


def test_relative_frequency_accepts_a_value_beginning_the_next_sentence():
    text = f'다음은 도수분포표이다. 0점 이상 10점 미만인 계급의 상대도수를 구하여라.\n{TABLE}'
    assert read_relative_frequency(text).subtotal == 5


def test_reciprocal_photo_checks_point_labels_sides_and_function():
    photo = '오른쪽 그림은 반비례 관계를 나타내는 식 y=a/x의 그래프이다. 이때 a-b의 값은?'
    notes = '오른쪽 점 A의 좌표는 (6,4)\n왼쪽 점 B의 좌표는 (-8,b)'
    problem, clarification = prepare_reciprocal_photo(photo, notes)
    assert clarification is None and problem.answer == 27
    assert read_reciprocal_point(problem.source_text).key == problem.key
    assert problem.check_step('a=2*12', set())[:2] == (False, False)
    for target, confirmed in (
        (photo, notes.replace('왼쪽 점 B', '왼쪽 점 A')),
        (photo, notes.replace('(6,4)', '(-9,4)')),
        (photo.replace('y=a/x', 'y=k/x'), notes),
    ):
        blocked, question = prepare_reciprocal_photo(target, confirmed)
        assert blocked is None and question
    assert read_reciprocal_point('함수 y=a/x의 그래프가 두 점 A(2,4), A(4,b)를 지날 때, a+b의 값을 구하여라.') is None

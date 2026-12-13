"""집단, 물체와 단위가 일치하는 풀이만 독립 성공으로 기록한다."""

from fractions import Fraction

import pytest

from app.tutor.frequency_relative import read_relative_frequency
from app.tutor.probability import matches_probability_answer, read_probability
from app.tutor.session_service import initial_state, run_turn
from app.tutor.telemetry import verdict
from experiments.evaluate_tutor import NoProvider


DRAW = ('파란 공 7개와 노란 공 3개가 들어 있는 주머니에서 공 한 개를 무작위로 뽑을 때, '
        '노란 공이 나올 확률을 구하여라.')
CLASS = '우리 반 학생 25명 중 10명이 버스로 등교한다. 버스로 등교하는 학생의 상대도수를 구하시오.'


def submit(prompt, *lines):
    problem = dict(target_text=prompt, subject='mathematics', attempt_mode='independent')
    steps = [dict(id=str(n), text=text, state='active') for n, text in enumerate(lines, 1)]
    result = run_turn(problem, initial_state(), [], dict(intent='submit', student_text='', steps=steps),
                      model_client=NoProvider(), visual_client=NoProvider())
    outcome = verdict(result['response'])[0]
    assert result['state']['independent_verified'] == result['state']['solved'] == (outcome == 'correct')
    return outcome


@pytest.mark.parametrize('lines', [
    ('7 + 3 = 10', '3/10'),
    ('3+7=10개', r'확률=\frac{3}{10}=0.3'),
    ('전체 공의 수=10개', '노란 공의 수=3개', '0.3'),
    ('3/(7+3)=0.3',),
])
def test_one_draw_requires_counts_from_the_same_bag(lines):
    assert submit(DRAW, *lines) == 'correct'


def test_target_and_actual_total_are_both_checked():
    assert submit(DRAW, '3+7=10', '7/10') == 'incorrect'
    assert submit(DRAW, '3+7=11', '3/10') == 'incorrect'
    assert submit(DRAW, '노란 공=7개', '전체=10', '3/10') == 'incorrect'
    assert submit(DRAW, '3/10') == 'partial'
    assert submit(DRAW, '3+7=10') == 'partial'
    assert not matches_probability_answer(read_probability(DRAW), '3/10개')
    marbles = DRAW.replace('공', '구슬').replace('7개', '9개')
    assert read_probability(marbles).answer == Fraction(1, 4)
    assert submit(marbles, '3/12=1/4') == 'correct'


def test_probability_is_dimensionless_even_when_the_outcomes_are_counted():
    prompt = '공정한 주사위를 던질 때, 짝수인 눈이 나올 확률을 구하여라.'
    assert submit(prompt, '전체=6가지', '조건에 맞는 경우의 수=3개', '1/2') == 'correct'
    assert submit(prompt, '전체=6가지', '조건에 맞는 경우의 수=3개', '1/2개') != 'correct'


@pytest.mark.parametrize('lines', [
    ('5+5=10', '3/10'), ('전체=10명', '3/10'), ('3+7=10', '3/10개'),
    ('노란 구슬=3개', '전체=10', '0.3'), ('흰 공=3개', '전체=10', '0.3'),
    ('전체 구슬의 수=10', '3/10'), ('3+7=10', '경우의 수=0.3'),
])
def test_mismatched_count_or_answer_unit_never_proves_a_draw(lines):
    assert submit(DRAW, *lines) != 'correct'


@pytest.mark.parametrize('prompt', [
    DRAW.replace('무작위로', ''), DRAW.replace('무작위로', '가중치를 주어'),
    DRAW.replace('한 개', '두 개'), DRAW.replace('파란 공', '노란색 공'),
    DRAW.replace('노란 공이', '빨간 공이'), DRAW.replace('노란 공이', '노란 공이 아닌 공이'),
    DRAW.replace('노란 공 3개', '노란 구슬 3개'), DRAW.replace('3개가', '3개와 흰 공 2개가'),
    DRAW.replace('3개가', '1 3개가'), DRAW.replace('공 한 개', '구슬 한 개'),
])
def test_no_assumption_about_unstated_or_different_draw_conditions(prompt):
    assert read_probability(prompt) is None


def test_relative_frequency_uses_matching_population_and_activity():
    assert submit(CLASS, '10 ÷ 25 = 0.4', '0.4') == 'correct'
    assert submit(CLASS, '10/25=40%') == 'correct'
    assert submit(CLASS, '25/10=2.5', '2.5') == 'incorrect'
    assert submit(CLASS, '0.4') == 'partial'
    assert submit(CLASS, '10/25=0.4', '0.4명') != 'correct'
    assert submit(CLASS, '해당 도수=15명', '10/25=0.4') == 'incorrect'
    sport = '어느 학교 학생 120명 중 18명이 축구를 좋아할 때, 축구를 좋아하는 학생의 상대도수를 구하여라.'
    assert submit(sport, '18/120=0.15') == 'correct'


@pytest.mark.parametrize('prompt', [
    CLASS.replace('버스로 등교하는', '지하철로 등교하는'),
    CLASS.replace('버스로 등교하는', '버스로 등교하지 않는'),
    CLASS.replace('등교하는 학생', '등교하는 남학생'),
    CLASS.replace('10명이', '26명이'), CLASS.replace('10명이', '10개가'),
    CLASS.replace('25명', '25개'), CLASS.replace('25명', '2 5명'),
    CLASS.replace('등교한다.', '등교한다. 이 중 5명은 자전거도 탄다.'),
])
def test_incompatible_relative_frequency_context_is_unsupported(prompt):
    assert read_relative_frequency(prompt) is None

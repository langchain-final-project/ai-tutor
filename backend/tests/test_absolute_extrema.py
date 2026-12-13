"""Local tutoring for the signed sum of original numbers selected by absolute value."""

from fractions import Fraction
from unittest.mock import patch

import pytest

from app.tutor.absolute_extrema import read_absolute_extrema
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import initial_state, run_turn


TARGET = '다음 수 중 절댓값이 가장 큰 수와 가장 작은 수의 합을 구하시오. -2.4, 1/2, -4, -2, 3'
WORK = [
    '절댓값 순서대로 줄세우기',
    '1/2 < 2 < 2.4 < 3 < 4',
    '절댓값이 가장 큰 수 = -4',
    '절댓값이 가장 작은 수 = 1/2',
    '-4 + 1/2 = -3.5',
]


def _turn(lines=(), *, intent='submit', target=TARGET, kind='text', mode='practice', student_text=''):
    problem = dict(target_text=target, source_text=target, subject='mathematics', input_kind=kind,
                   target_confirmed=True, attempt_mode=mode)
    steps = [dict(id=str(i), state='active', text=s) for i, s in enumerate(lines, 1)]
    request = dict(intent=intent, student_text=student_text, steps=steps)
    with patch('app.tutor.text_fallback.configured_terra_timeout', return_value=30), \
            patch('app.tutor.visual_service.run_visual_turn', side_effect=AssertionError('unexpected Terra call')), \
            patch('app.tutor.session_service.create_tutor_client', side_effect=AssertionError('unexpected LLM call')):
        return run_turn(problem, initial_state(), [], request)['response']


@pytest.mark.parametrize('kind', ['text', 'photo'])
def test_verified_work_includes_signed_choices_and_ranking(kind):
    response = _turn(WORK, kind=kind)
    assert response['tool_supported'] and response['action'] == 'complete'
    result = response['verification']
    assert result['judgement'] == 'correct'
    assert result['completion'] == 'complete'
    assert [row['judgement'] for row in result['steps']] == ['correct'] * 5
    assert result['valid_prefix_until_step_id'] == '5'
    assert result['first_error_step_id'] is None


@pytest.mark.parametrize(('index', 'line'), [
    (2, '1/2 < 2.4 < 2 < 3 < 4'),
    (3, '절댓값이 가장 큰 수 = 4'),
    (4, '절댓값이 가장 작은 수 = -2'),
    (5, '4+1/2=4.5'),
    (5, '-4+1/2=-4.5'),
    (5, '3+(-6.5)=-3.5'),
    (5, '-4+1/2=-4=-3.5'),
])
def test_first_error_survives_later_correct_answer(index, line):
    work = WORK.copy()
    work[index - 1] = line
    result = _turn(work)['verification']
    assert result['judgement'] == 'incorrect'
    assert result['first_error_step_id'] == str(index)
    assert result['valid_prefix_until_step_id'] == str(index - 1)


def test_multiple_errors_and_missing_work():
    incorrect = WORK[:2] + ['절댓값이 가장 큰 수 = 4', WORK[3], '4+1/2=4.5']
    result = _turn(incorrect)['verification']
    assert result['first_error_step_id'] == '3'
    assert result['steps'][4]['judgement'] == 'incorrect'
    partial = _turn(WORK[:-1])
    assert partial['action'] == 'work_confirmation'
    assert partial['verification']['completion'] == 'incomplete'
    assert _turn(student_text='-4+1/2')['verification']['completion'] == 'incomplete'
    assert _turn(student_text='답: -3.5')['action'] == 'complete'
    assert _turn(['-7/2'], mode='independent')['verification']['completion'] == 'incomplete'
    assert _turn(WORK, mode='independent')['verification']['completion'] == 'complete'


def test_clarify_unreadable_steps_but_keep_verified_arithmetic():
    result = _turn(['[판독 불가]', *WORK[1:]])['verification']
    assert result['judgement'] == 'undetermined'
    assert result['earliest_unresolved_step_id'] == '1'
    assert result['first_error_step_id'] is None
    assert result['steps'][4]['judgement'] == 'correct'


def test_answer_and_hint_do_not_call_models():
    hint = _turn(intent='hint')
    assert hint['action'] == 'first_hint' and '-7/2' not in hint['message']
    answer = _turn(intent='answer')
    assert answer['source'] == 'verified_answer'
    assert '-4 + 1/2 = -7/2' in answer['message']


def test_fractions_signed_comparison_and_original_pair():
    target = r'다음 중 절댓값이 가장 큰 수와 절댓값이 가장 작은 수의 합을 구하여라. $-3.2, \frac{1}{4}, -5, -3, 4$'
    work = [r'절댓값을 비교하면 $\frac{1}{4}<3<3.2<4<5$', '해당하는 두 수는 -5와 1/4', r'-5 + \frac14 = -4.75']
    assert _turn(work, target=target)['action'] == 'complete'
    target = '-6, 5, -1/2, 2 중 절댓값이 가장 큰 수와 절댓값이 가장 작은 수의 합을 구하시오.'
    assert prepare_target(target).problem.answer == Fraction(-13, 2)
    assert _turn(['|-6| > |5| > |2| > |-1/2|', '-6+(-1/2)=-6.5'], target=target)['action'] == 'complete'
    work = ['절댓값 순서는 1/2 < 2 < 5 < 6', '주어진 수 중에서 고른 원래 두 수는 6과 1/2', '6+1/2=6.5']
    assert _turn(work, target=target)['verification']['first_error_step_id'] == '2'


def test_labeled_choices_and_fraction_rewrites():
    choices = '절댓값이 가장 큰 수는 -4, 가장 작은 수는 1/2'
    assert _turn([choices, '-4+1/2=-8/2+1/2=-7/2'])['action'] == 'complete'
    wrong = [choices.replace('-4', '4'), '-4+1/2=-7/2']
    assert _turn(wrong)['verification']['first_error_step_id'] == '1'
    assert _turn(['-4+1/2=-8/2-1/2=-7/2'])['verification']['first_error_step_id'] == '1'


@pytest.mark.parametrize('line', [
    '|-4|=4',
    r'\lvert-4\rvert=4, \left|\frac12\right|=0.5',
    '|-4| > |-2.4|',
    '|1/2| = 0.5 < |-2| = 2',
])
def test_partial_magnitudes_are_valid_steps_but_not_an_independent_solution(line):
    result = _turn([line, '-7/2'], mode='independent')['verification']
    assert result['steps'][0]['reason_code'] == 'absolute_magnitude'
    assert result['completion'] == 'incomplete'
    assert _turn([line, WORK[-1]], mode='independent')['action'] == 'complete'


@pytest.mark.parametrize('line', ['|-4|=-4', '|-4|=4, |-2|=3', '|-4| < |-2.4|'])
def test_incorrect_magnitude_is_not_erased_by_a_correct_sum(line):
    assert _turn([line, WORK[-1]])['verification']['first_error_step_id'] == '1'


def test_common_denominator_steps_need_the_original_sum_and_a_final_value():
    assert _turn(['-4+1/2=(-8+1)/2=-7/2'], mode='independent')['action'] == 'complete'
    assert _turn(['-4+1/2', r'\frac{-8+1}{2}=-3.5'], mode='independent')['action'] == 'complete'
    assert _turn(['-4+1/2=(-8+1)/2'])['verification']['completion'] == 'incomplete'
    wrong = _turn(['-4+1/2=(-8-1)/2=-7/2'])['verification']
    assert wrong['first_error_step_id'] == '1'
    assert _turn(['(-8+1)/2=-7/2'], mode='independent')['action'] != 'complete'


@pytest.mark.parametrize('text', [
    TARGET.replace('합', '차'),
    TARGET.replace('절댓값이', ''),
    TARGET.replace('1/2', '1/0'),
    TARGET.replace('1/2', '1 2'),
    TARGET.replace('1/2', '1/2, -1/2'),
    TARGET.replace('-4', '-4, 4'),
    TARGET.replace('1/2', '[판독 불가]'),
    TARGET + ' 단, 음수는 제외한다.',
    TARGET + ', x',
    TARGET + ',',
])
def test_decline_ambiguous_or_unsupported_statements(text):
    assert read_absolute_extrema(text) is None

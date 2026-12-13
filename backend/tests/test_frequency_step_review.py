"""도수분포표에서 확인한 계급의 도수와 학생의 풀이를 따로 검증한다."""

from unittest.mock import patch

import pytest

from app.tutor.session_service import initial_state, run_turn
from app.tutor.frequency_problem import division_terms
from app.tutor.learning_state import WORK_CONFIRMATION_MESSAGE


TARGET = ('8\n오른쪽은 선명이네 반 학생들의 100 m 달리기 기록을 조사하여 나타낸 도수분포표이다. '
          '100 m 달리기 기록이 16초 이상 18초 미만인 계급에 속하는 학생이 전체의 40 %일 때, '
          '선명이네 반 전체 학생은 몇 명인지 구하시오.')
CONFIRMED = '16초 이상 18초 미만인 계급의 도수는 12명'
WORK = ['16초 이상 18초 미만이 전체의 40%', '전체의 40%가 12명 이라는 말', '전체를 x로 두면',
        '0.4x = 12', r'x = 12 \cdot \frac{10}{4}', 'x = 30', '30명']
SELECTED = """[표]
| 기록(초) | 도수(명) |
| --- | --- |
| 12~14 | 4 |
| 14~16 |   |
| 16~18 | 12 |
| 18~20 | 5 |
| 20~22 |   |
| 합계 |   |"""


def _submit(lines, *, target=TARGET, conditions=CONFIRMED, mode='practice', student_text=''):
    problem = dict(input_kind='photo', subject='mathematics', target_text=target, source_text=target,
                   target_confirmed=True, attempt_mode=mode,
                   visual_context={'kind': '표', 'confirmed_conditions': conditions})
    steps = [dict(id=str(i), state='active', text=line) for i, line in enumerate(lines, 1)]
    request = dict(intent='submit', student_text=student_text, steps=steps)
    with patch('app.tutor.text_fallback.configured_terra_timeout', return_value=30), \
            patch('app.tutor.visual_service.run_visual_turn', side_effect=AssertionError('unexpected Terra call')), \
            patch('app.tutor.session_service.create_tutor_client', side_effect=AssertionError('unexpected tutor call')):
        return run_turn(problem, initial_state(), [], request)


def _review(lines, **kwargs):
    return _submit(lines, **kwargs)['response']


@pytest.mark.parametrize('calculation', [WORK[4], 'x=12·10/4', 'x=12×(10/4)', r'x=12⋅\frac{10}{4}'])
def test_confirmed_row_supports_all_seven_lines(calculation):
    work = WORK.copy()
    work[4] = calculation
    response = _review(work)
    assert response['tool_supported'] and response['action'] == 'complete'
    result = response['verification']
    assert result['verification_basis'] == 'confirmed_frequency_table_ratio'
    assert result['judgement'] == 'correct'
    assert result['completion'] == 'complete'
    assert [s['text'] for s in result['steps']] == work
    assert [s['judgement'] for s in result['steps']] == ['correct'] * 7
    assert result['valid_prefix_until_step_id'] == '7'
    assert result['first_error_step_id'] is None


def test_selected_two_column_table_is_also_an_explicit_confirmation():
    assert _review(WORK, conditions=SELECTED)['action'] == 'complete'
    html = ('[표]\n<table><tr><th>기록(초)</th><th>도수(명)</th></tr>'
            '<tr><td>16~18</td><td>12</td></tr></table>')
    assert _review(WORK, conditions=html)['action'] == 'complete'


@pytest.mark.parametrize('conditions', [
    SELECTED.replace('[표]\n', ''), SELECTED.replace('도수(명)', '누적도수(명)'),
    SELECTED.replace('기록(초)', '기록(분)'), SELECTED.replace('16~18 | 12', '16~18 | ?'),
    SELECTED.replace('합계 |   ', '합계 | 35'), SELECTED.replace('16~18', '14~16'),
    SELECTED.replace('18~20 | 5', '18~20 | 27'), SELECTED.replace('16~18 | 12', '16~18 | 12 | 15'),
])
def test_unclear_or_conflicting_table_cannot_verify_submission(conditions):
    assert _review(WORK, conditions=conditions)['action'] == 'ask_confirmation'


@pytest.mark.parametrize(('index', 'line'), [
    (1, '14초 이상 18초 미만이 전체의 40%'),
    (1, '16초 초과 18초 이하가 전체의 40%'),
    (1, '16초 이상 18초 미만이 전체의 50%'),
    (2, '전체의 40%가 15명 이라는 말'),
    (2, '전체의 30%가 9명 이라는 말'),
    (2, '전체의 40%가 12개'),
    (4, '0.3x=9'),
    (5, 'x=12×4/10'),
    (6, 'x=31'),
    (7, '31명'),
])
def test_first_contradiction_is_not_erased_by_correct_final_number(index, line):
    work = WORK.copy()
    work[index - 1] = line
    response = _review(work)
    assert response['action'] == 'retry'
    result = response['verification']
    assert result['first_error_step_id'] == str(index)
    assert result['judgement'] == 'incorrect'
    assert result['steps'][index - 1]['judgement'] == 'incorrect'


@pytest.mark.parametrize('conditions', ['', '14초 이상 16초 미만인 계급의 도수는 12명', '전체의 40%가 12명'])
def test_student_claim_never_supplies_missing_confirmed_table_data(conditions):
    response = _review(WORK, conditions=conditions)
    assert response['action'] == 'ask_confirmation'
    assert not response['tool_supported']
    assert response['verification']['judgement'] == 'undetermined'
    assert '30명' not in response['message']


def test_declarations_are_incomplete_and_do_not_replace_independent_work():
    for result in (_submit([], student_text=WORK[0]), _submit(WORK[:3])):
        response = result['response']
        assert response['action'] == 'work_confirmation'
        assert response['message'] == WORK_CONFIRMATION_MESSAGE
        assert response['guidance'] == {'kind': 'notice', 'next_hint_intent': 'hint'}
        assert response['verification']['completion'] == 'incomplete'
        assert result['state']['hint_count'] == 0 and not result['state']['assisted']
        assert not result['state']['solved'] and not result['state']['independent_verified']
    assert _review([*WORK[:3], '30명'], mode='independent')['action'] == 'continue'
    assert _review(WORK, mode='independent')['action'] == 'complete'


def test_new_bounds_and_new_count_come_from_the_problem():
    target = TARGET.replace('16초 이상 18초 미만', '12초 이상 14초 미만').replace('40 %', '25 %')
    conditions = '12초 이상 14초 미만인 계급의 도수는 8명'
    steps = [r'12초 이상 14초 미만인 계급에 속하는 학생이 전체의 25\%', '전체의 25%는 8명이다',
             '전체 학생 수를 x라고 하자', '25%x=8', '32명']
    assert _review(steps, target=target, conditions=conditions)['action'] == 'complete'


@pytest.mark.parametrize('unreadable', ['전체의 40%가 1 2명', '전체의 40%가 12명은 아니다', '전체를 x로 두면 0.3x=9'])
def test_only_recognized_complete_sentences_are_verified(unreadable):
    result = _review([unreadable, *WORK[3:]])['verification']
    assert result['judgement'] == 'undetermined'
    assert result['steps'][0]['judgement'] == 'undetermined'


def test_division_needs_grouped_numerator():
    assert division_terms('10+2/x') is None
    assert division_terms('(10+2)/x') == ('(10+2)', 'x')
    assert _review(['(10+2)/x=40%', 'x=30'], mode='independent')['action'] == 'complete'
    for wrong in ['10+2/x=40%', '40%=14-2/x', '10+2/(x)=0.4']:
        response = _review([wrong, 'x=30'])
        assert response['action'] == 'retry'
        assert response['verification']['first_error_step_id'] == '1'


@pytest.mark.parametrize('lines', [
    ['40%x=12', 'x=12÷0.4=30명'],
    ['x=12÷40%=30명'],
    ['x=12×10/4'],
    ['x=12·(10/4)=30명'],
    [r'x = 12 \cdot \frac{10}{4}'],
])
def test_direct_calculations_prove_total(lines):
    assert _review(lines, mode='independent')['action'] == 'complete'


@pytest.mark.parametrize('line', ['x=12÷0.4=31명', 'x=12÷0.5=30명', 'x=9÷0.3=30명',
                                  'x=12×4/10=30명', 'x=9×10/3', 'x=9·(10/3)=30명'])
def test_direct_calculation_checks_intermediate_value_and_setup(line):
    response = _review([line, 'x=30'])
    assert response['action'] == 'retry'
    assert response['verification']['first_error_step_id'] == '1'

"""연립 문장제의 조건 해석과 계산을 실제 튜터 흐름으로 확인한다."""

import pytest

from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.weighted_count_problem import (
    COUNT_TOTAL_TYPE,
    PURCHASE_TOTAL_TYPE,
    check_stored_weighted_answer,
    read_weighted_count_problem,
)


ADMISSION = (
    '박물관의 입장료가 어른이 1000원, 어린이가 500원이다. '
    '8500원을 내고 15명이 입장하였을 때, 입장한 어린이는 모두 몇 명인지 구하여라.'
)
ADMISSION_VARIANT = (
    '입장료는 성인 5000원, 어린이 3000원이다. '
    '총 10명이 입장하고 38000원을 냈을 때, 어린이는 몇 명인가요?'
)
PURCHASE = (
    '700원짜리 사과와 100원짜리 귤을 섞어서 10개를 사고, '
    '4000원을 지불하였다. 사과와 귤의 개수를 각각 구하여라.'
)
BICYCLES = (
    '어느 자전거 보관대에 두발자전거와 네발자전거가 모두 합하여 15대가 있고, '
    '바퀴 수의 합은 38개라고 한다. 이때, 두발자전거는 모두 몇 대인지 구하여라.'
)


class NoModel:
    def generate(self, *args, **kwargs):
        pytest.fail('검증된 연립 문장제를 모델에 맡기지 않습니다.')


def _turn(source, intent, *steps, mode='practice', state=None):
    problem = {'id': 1, 'input_version_number': 1, 'subject': 'mathematics',
               'source_text': source, 'target_text': source, 'attempt_mode': mode}
    payload = {'intent': intent, 'student_text': '', 'steps': [
        {'id': f'line-{index}', 'text': text, 'state': 'active'} for index, text in enumerate(steps, 1)
    ]}
    return run_turn(problem, state or {}, [], payload, model_client=NoModel())


def _error_hint(source, *steps):
    submitted = _turn(source, 'submit', *steps)
    assert submitted['response']['action'] == 'retry'
    assert submitted['state']['hint_count'] == 0 and not submitted['state']['assisted']
    hinted = _turn(source, 'hint', *steps, state=submitted['state'])
    assert hinted['response']['action'] == 'error_hint'
    assert hinted['state']['hint_count'] == 1 and not hinted['state']['answer_revealed']
    assert hinted['response']['verification']['steps'] == submitted['response']['verification']['steps']
    return hinted['response']


@pytest.mark.parametrize(('text', 'type_code', 'answer', 'stored_answer'), (
    (ADMISSION, PURCHASE_TOTAL_TYPE, (2, 13), '$13$명'),
    (ADMISSION_VARIANT, PURCHASE_TOTAL_TYPE, (4, 6), '6명'),
    (PURCHASE, PURCHASE_TOTAL_TYPE, (5, 5), '사과 : $5$개, 귤 : $5$개'),
    (BICYCLES, COUNT_TOTAL_TYPE, (11, 4), '$11$대'),
))
def test_reads_only_the_model_and_the_quantity_requested(text, type_code, answer, stored_answer):
    result = prepare_target(text)
    assert result.learning_type_code == type_code
    assert result.problem.answers == answer
    assert result.analysis['normalized_text'] is None
    assert check_stored_weighted_answer(result.problem, stored_answer)
    assert not check_stored_weighted_answer(result.problem, '0')


def test_purchase_model_reports_setup_error_and_arithmetic_error_separately():
    first = _turn(ADMISSION, 'hint')['response']
    assert (first['action'], first['source']) == ('first_hint', 'verified_first_hint')
    assert '13명' not in first['message']

    setup = _error_hint(ADMISSION, 'x+y=15', '1000x+500y=8900')
    assert setup['verification']['first_error_step_id'] == 'line-2'
    assert setup['verification']['steps'][0]['judgement'] == 'correct'
    assert setup['verification']['steps'][1]['reason_code'] == 'weighted_setup_total'
    assert '총합' in setup['message']

    calculation = _error_hint(ADMISSION, 'x+y=15', '2x+y=17', 'x=3')
    assert calculation['verification']['first_error_step_id'] == 'line-3'
    assert calculation['verification']['steps'][1]['reason_code'] == 'weighted_setup_complete'
    assert calculation['verification']['steps'][2]['reason_code'] == 'weighted_calculation'
    assert '계산' in calculation['message']

    corrected = _turn(ADMISSION, 'submit', '15=y+x', '2x+y=17', 'x=2', 'y=13', mode='independent')
    assert corrected['state']['independent_verified']
    assert corrected['response']['action'] == 'complete'


def test_incidental_equation_and_bare_correct_answer_do_not_complete_setup():
    guessed = _turn(ADMISSION, 'submit', '13명')
    assert guessed['response']['verification']['steps'][0]['reason_code'] == 'weighted_setup_required'
    assert not guessed['state']['solved']

    intermediate = _turn(ADMISSION, 'submit', '500x=1000')
    assert intermediate['response']['verification']['steps'][0]['judgement'] == 'correct'
    assert intermediate['response']['verification']['steps'][0]['reason_code'] == 'weighted_setup_required'
    assert not intermediate['state']['solved']

    same_root = _turn(ADMISSION, 'submit', 'x+y=15', '2000x+500y=10500', '13명')
    assert same_root['response']['verification']['first_error_step_id'] == 'line-2'
    assert same_root['response']['verification']['steps'][1]['reason_code'] == 'weighted_setup_total'
    assert not same_root['state']['solved']


def test_student_can_choose_variable_roles_without_skipping_setup():
    named = _turn(ADMISSION, 'submit', 'x=어른 수, y=어린이의 수', 'x+y=15', '2x+y=17', '어린이 13명')
    assert named['state']['solved']
    assert named['response']['verification']['steps'][0]['reason_code'] == 'weighted_variable_roles'

    reversed_roles = ('x=어린이 수', 'y=어른 수')
    hint = _turn(ADMISSION, 'hint', *reversed_roles)['response']
    assert '어린이의 수를 x' in hint['message']
    assert '어른의 수를 y' in hint['message']
    reversed_answer = _turn(ADMISSION, 'submit', *reversed_roles, 'x+y=15', 'x+2y=17', 'x=13명')
    assert reversed_answer['state']['solved']
    assert reversed_answer['response']['verification']['steps'][0]['reason_code'] == 'weighted_variable_roles_reversed'

    conflicting = _turn(ADMISSION, 'submit', *reversed_roles, 'y=어린이 수')
    assert conflicting['response']['verification']['first_error_step_id'] == 'line-3'
    assert not conflicting['state']['solved']

    late_reversal = _turn(ADMISSION, 'submit', 'x+y=15', 'x=어린이 수')
    assert late_reversal['response']['verification']['first_error_step_id'] == 'line-2'


def test_reversed_roles_also_apply_to_numeric_pairs_and_unit_assignments():
    admission_pair = ADMISSION.replace('입장한 어린이는 모두 몇 명인지 구하여라.',
                                       '어른과 어린이는 각각 몇 명씩 입장하였는지 구하여라.')
    setup = ('x=어린이, y=어른', 'x+y=15', 'x+2y=17')
    assert _turn(admission_pair, 'submit', *setup, '(13,2)')['state']['solved']
    assert _turn(admission_pair, 'submit', *setup, 'x=13명, y=2명')['state']['solved']
    assert not _turn(admission_pair, 'submit', *setup, '(2,13)')['state']['solved']


def test_requested_single_and_pair_answers_after_setup():
    pair_only = _turn(PURCHASE, 'submit', 'x+y=10', '7x+y=40', 'x=5')
    assert not pair_only['state']['solved']
    pair = _turn(PURCHASE, 'submit', 'x+y=10; 7x+y=40', '귤: 5개, 사과: 5개')
    assert pair['state']['solved']
    assert _turn(PURCHASE, 'submit', 'x+y=10; 7x+y=40', '사과 5개, 귤 5개')['state']['solved']

    single = _turn(BICYCLES, 'submit', 'x+y=15', 'x+2y=19', 'x=11')
    assert single['state']['solved']
    answer = _turn(BICYCLES, 'answer')['response']
    assert answer['source'] == 'verified_answer'
    assert '문제에서 구하는 답은 두발자전거 11대' in answer['message']


def test_does_not_infer_unstated_values_or_compute_unasked_results():
    assert read_weighted_count_problem(ADMISSION.replace('어린이는 모두 몇 명인지', '청소년은 모두 몇 명인지')) is None
    assert read_weighted_count_problem(ADMISSION.replace('500원', '1000원')) is None
    assert read_weighted_count_problem(ADMISSION.replace('8500원', '8600원')) is None
    assert read_weighted_count_problem(BICYCLES.replace('두발자전거', '자전거')) is None

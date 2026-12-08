from datetime import timedelta
from fractions import Fraction

from fastapi.testclient import TestClient
import pytest

from app.tutor import learning_catalog
from app.tutor.bank_type_matcher import question_focus
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.quadratic import QUADRATIC_FACTOR_TYPE
from app.tutor.recurring_decimal import RECURRING_DECIMAL_TYPE, read_recurring_decimal
from app.tutor.session_service import run_turn
from app.tutor.unit_type_matcher import classify_for_tutoring, get_unit_matcher
from test_learning_paths import learner, login, new_tutor, next_activity, read, start, turn


@pytest.mark.parametrize(('numeral', 'answer'), [
    ('0.1(6)', Fraction(1, 6)),
    ('0.16666…', Fraction(1, 6)),
    (r'0.1\dot{6}', Fraction(1, 6)),
    (r'0.1\left(6\right)', Fraction(1, 6)),
    (r'-3.1\overline{27}', Fraction(-172, 55)),
    ('1.2̇34̇', Fraction(137, 111)),
    ('.(45)', Fraction(5, 11)),
])
def test_recurring_notation_is_checked_as_an_exact_fraction(numeral, answer):
    problem = read_recurring_decimal(f'순환소수 ${numeral}$를 기약분수로 나타내어라.')
    assert problem and problem.answer == answer
    assert problem.key == (RECURRING_DECIMAL_TYPE, answer)


@pytest.mark.parametrize('numeral', ('0.16', r'0.\dot{1}6', '0.16…', '0.12122122…', '0.1 6'))
def test_photo_ocr_asks_which_digits_repeat_before_checking(numeral):
    session = {'input_kind': 'photo', 'subject': 'mathematics',
               'target_text': f'순환소수 {numeral}을 분수로 바꾸시오.'}
    assert prepare_session_target(session).problem is None
    assert question_focus(session['target_text'])[0] is None
    result = run_turn(session, {}, [], {'intent': 'submit', 'student_text': '1/6'})
    assert result['response']['action'] == 'ask_confirmation'
    assert '반복되나요' in result['response']['message']
    assert not result['state']['independent_verified']

    session['target_text'] = '순환소수 0.1(6)을 분수로 바꾸시오.'
    assert prepare_session_target(session).problem.answer == Fraction(1, 6)


def test_bank_reference_selects_unseen_supported_factorization():
    text = 'x^2-9x+14를 인수분해하시오.'
    result = classify_for_tutoring(get_unit_matcher(), text)
    assert result['status'] == 'classified'
    assert result['selected_type']['source_topic_code'] == QUADRATIC_FACTOR_TYPE


def test_alternative_subtraction_formula_and_reduced_fraction():
    problem = read_recurring_decimal(r'0.1\overline{6}을 기약분수로 나타내어라.')
    checked = set()
    assert problem.check_step(r'\frac{16-1}{100-10}', checked, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('15/90', checked, require_reasoning=True)[2] == 'recurring_reduce_fraction'
    assert problem.check_step(r'\frac{1}{6}', checked, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('1/6', set(), require_reasoning=True)[2] == 'recurring_reasoning_required'
    rounded = set()
    assert problem.check_step('(17-2)/90', rounded, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('1/6', rounded, require_reasoning=True)[2] == 'recurring_reasoning_required'


def _shifted_line(problem, multiplier):
    shifted = multiplier * problem.answer
    whole = int(abs(shifted))
    cycle = int((abs(shifted) - whole) * (10 ** problem.repeat_length - 1))
    sign = '-' if shifted < 0 else ''
    return f'{multiplier}x={sign}{whole}.({cycle:0{problem.repeat_length}d})'


def test_unseen_recurring_decimal_reaches_fresh_independent_work_and_review(learner):
    _, app, client, _, clock = learner
    text = r'순환소수 $2.03\overline{18}$을 분수로 나타내어라.'
    source = new_tutor(client, text)
    problem = prepare_target(text).problem
    assert source['target_selection']['status'] == 'structured_reasoning'
    assert all(learning_catalog.problem_key(item['target_text']) != problem.key
               for item in learning_catalog.load_catalog()[0] if item['type_code'] == RECURRING_DECIMAL_TYPE)

    low = 10 ** problem.prefix_length
    high = low * 10 ** problem.repeat_length
    good = (_shifted_line(problem, low), _shifted_line(problem, high),
            f'{high-low}x={(high-low)*problem.answer}', f'x={problem.answer}')
    first, _ = turn(client, source['id'], intent='hint')
    assert first['events'][-1]['response']['source'] == 'verified_first_hint'
    wrong, _ = turn(client, source['id'], lines=(good[0], '10000x=20318.(81)', *good[2:]))
    evidence = wrong['events'][-1]['response']['verification']
    assert evidence['first_error_step_id'] == 'line-2'
    assert evidence['steps'][1]['reason_code'] == 'recurring_shift_changed'
    assert not wrong['state']['solved']
    solved, _ = turn(client, source['id'], lines=good)
    assert solved['state']['solved'] and solved['state']['assisted']

    activity_ids = set()
    path = start(client, source)
    assert path['type']['code'] == RECURRING_DECIMAL_TYPE
    assert path['remediation']['concept_cards'][0]['concept_id'] == 'm2.s1.u01.c005'
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            with TestClient(app) as reopened:
                login(reopened, register=False)
                assert read(reopened, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        activity_ids.add(path['history'][-1]['source_question_id'])
        session_id = path['active_session_id']
        active = client.get(f'/tutor-sessions/{session_id}').json()
        selected = prepare_target(active['target_text']).problem
        low = 10 ** selected.prefix_length
        high = low * 10 ** selected.repeat_length
        aligned = (_shifted_line(selected, low), _shifted_line(selected, high))
        answer = f'x={selected.answer}'
        work = (*aligned, f'{high-low}x={(high-low)*selected.answer}', answer)
        if phase == 'independent':
            absent, _ = turn(client, session_id, lines=(*aligned, answer))
            response = absent['events'][-1]['response']
            assert response['action'] == 'continue'
            assert '근거' in response['message']
            assert not absent['state']['independent_verified']
        result, _ = turn(client, session_id, lines=work)
        assert result['state']['solved'], result['events'][-1]['response']
        if phase != 'practice':
            assert result['state']['independent_verified'] and not result['state']['assisted']
        path = read(client, path)
    assert len(activity_ids) == 3
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']

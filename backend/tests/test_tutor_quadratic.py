from datetime import timedelta

import pytest

from app.tutor import learning_catalog
from app.tutor.learning_state import WORK_CONFIRMATION_MESSAGE
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from app.tutor.quadratic import (
    QUADRATIC_FACTOR_ERROR, QUADRATIC_FACTOR_TYPE, QUADRATIC_SOLVE_TYPE, quadratic_choices,
    read_quadratic,
)
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn


@pytest.mark.parametrize('final', [
    '따라서 x=3', '그러므로 x는 -3입니다.', '∴ x=3', '결국 x=-3',
    '답: x=3', '정답은 x=-3입니다.', '해는 3', '최종 답: x=3, x=3', '따라서 답은 x는 3이다.',
])
def test_declared_solution_set_cannot_borrow_roots_from_earlier_work(final):
    question = '이차방정식 x²-9=0을 풀어라.'
    problem = dict(source_text=question, target_text=question, input_kind='text',
                   subject='mathematics', target_confirmed=True, input_version_number=1,
                   attempt_mode='independent')
    work = ('(x-3)(x+3)=0', 'x=-3 또는 x=3', final)
    steps = [dict(id=str(i), text=line, state='active') for i, line in enumerate(work, 1)]
    result = run_turn(problem, {}, [], dict(intent='submit', student_text='', steps=steps))
    checked = result['response']['verification']
    assert checked['judgement'] == 'incorrect'
    assert checked['first_error_step_id'] == '3'
    assert checked['steps'][-1]['reason_code'] == 'quadratic_missing_root'
    assert not result['state']['independent_verified'] and not result['state']['solved']


@pytest.mark.parametrize('source, factor, final', [
    ('x²-9=0', '(x-3)(x+3)=0', '정답은 x=3 또는 x=-3입니다.'),
    ('x²-9=0', '(x-3)(x+3)=0', '답: x=±3'),
    ('y²-8y+16=0', '(y-4)^2=0', '해는 y=4'),
])
def test_explicit_complete_solution_or_double_root(source, factor, final):
    problem = read_quadratic(source)
    work = set()
    assert problem.check_step(factor, work)[:2] == (True, False)
    assert problem.check_step(final, work, require_reasoning=True)[:2] == (True, True)
    assert problem.matches_answer(final)


def test_factorization_checks_expansion_even_when_the_constant_product_matches():
    problem = read_quadratic('다음 식을 인수분해하시오. $z^{2}+8z-65$')
    assert problem.type_code == QUADRATIC_FACTOR_TYPE
    assert problem.check_step('(z-13)(z+5)', set())[:3] == (False, False, QUADRATIC_FACTOR_ERROR)
    assert problem.check_step('-(z+13)(5-z)', set())[:2] == (True, True)
    assert problem.check_step('z^2+13z-5z-65', set())[:2] == (True, False)


def test_equivalent_alternative_certificate_and_no_credit_for_bare_roots():
    problem = read_quadratic('이차방정식 $x^2-14x+33=0$을 풀어라.')
    assert problem.check_step('x=7±4', set(), require_reasoning=True)[:3] == (
        True, False, 'quadratic_reasoning_required')
    resolved = set()
    assert problem.check_step('(x-7)^2=16', resolved, require_reasoning=True)[:3] == (True, False, 'quadratic_square')
    assert problem.check_step('x=7±4', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('x=3 또는 x=11', resolved, require_reasoning=True)[:2] == (True, True)

    specified = read_quadratic('인수분해로 이차방정식 $x^2-14x+33=0$을 풀어라.')
    for require_reasoning in (False, True):
        assert specified.check_step('x=7±4', resolved, require_reasoning=require_reasoning)[:3] == (
            True, False, 'quadratic_factor_reasoning_required')


def test_unseen_two_sided_equation_attributes_factor_error_only_after_zero_form():
    problem = read_quadratic('이차방정식 2y²-35=y²+2y를 풀어라.')
    assert problem.type_code == QUADRATIC_SOLVE_TYPE
    work = set()
    bad_factors = '(y+7)(y-5)=0'
    assert problem.check_step(bad_factors, work)[:3] == (False, False, 'quadratic_equation_changed')
    assert problem.check_step('y²-2y-35=0', work)[:2] == (True, False)
    assert problem.check_step(bad_factors, work)[:3] == (False, False, QUADRATIC_FACTOR_ERROR)
    assert problem.check_step('(y-7)(y+5)=0', work)[:3] == (True, False, 'quadratic_factored')
    assert problem.check_step('y=7', work, require_reasoning=True)[:3] == (True, False, 'quadratic_root_incomplete')
    assert problem.check_step('y=-5', work, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('text', (
    '이차방정식 $x^2-9=0$에서 x>0인 해를 구하시오.',
    '다음 이차방정식을 풀어라. x2-9=0',
    '이차방정식 x^2+1=0을 풀어라.',
    '이차방정식 x^2-2=0을 풀어라.',
    '이차방정식 x^2-9를 풀어라.',
    '이차방정식 [x+1)(x-2)=0을 풀어라.',
))
def test_outside_verification_scope_is_held(text):
    assert read_quadratic(text) is None
    assert prepare_target(text).learning_type_code is None


def test_only_readable_problems_get_a_target():
    choices = quadratic_choices('다음 식을 인수분해하시오. ⑴ $x^2+3x+2$ ⑵ $x^2+xy-2y^2$ ⑶ $x^2-x-6$')
    assert [option['id'] for option in choices] == ['subquestion-1', 'subquestion-3']
    assert read_quadratic(choices[-1]['target_text']).roots == {-2, 3}


def test_each_quadratic_type_has_five_checked_originals():
    items, error = learning_catalog.load_catalog()
    assert not error
    for code in (QUADRATIC_FACTOR_TYPE, QUADRATIC_SOLVE_TYPE):
        entries = [item for item in items if item['type_code'] == code]
        assert len({item['source_id'] for item in entries}) >= 5
        assert all(prepare_target(item['target_text']).learning_type_code == code for item in entries)


def _session_problem(client, session_id):
    text = client.get(f'/tutor-sessions/{session_id}').json()['target_text']
    return read_quadratic(text)


def _complete_problem(client, session_id, *, reasoning=True):
    problem = _session_problem(client, session_id)
    variable = problem.variable
    factors = ''.join(f'({variable}+{-root})' if root < 0 else
                      f'({variable}-{root})' if root else variable for root in sorted(problem.roots))
    if problem.type_code == QUADRATIC_FACTOR_TYPE:
        return turn(client, session_id, lines=(factors,))[0]
    roots = ' 또는 '.join(f'{variable}={root}' for root in sorted(problem.roots))
    return turn(client, session_id, lines=((factors + '=0', roots) if reasoning else (roots,)))[0]


def test_external_quadratic_uses_factoring_prerequisite_and_returns_to_unhinted_solving(learner):
    _, _, client, _, clock = learner
    wrong_root = new_tutor(client, '이차방정식 x^2-8x-65=0을 풀어라.')
    miss, _ = turn(client, wrong_root['id'], 'x=13 또는 x=-6')
    assert miss['events'][-1]['response']['evidence']['reason_code'] == 'quadratic_wrong_root'
    root_path = next_activity(client, start(client, wrong_root))
    assert _session_problem(client, root_path['active_session_id']).type_code == QUADRATIC_SOLVE_TYPE

    source = new_tutor(client, '인수분해로 이차방정식 x^2-11x-42=0을 풀어라.')
    bare, _ = turn(client, source['id'], 'x=14 또는 x=-3')
    assert not bare['state']['solved']
    response = bare['events'][-1]['response']
    assert response['action'] == 'work_confirmation'
    assert response['message'] == WORK_CONFIRMATION_MESSAGE
    assert response['verification']['steps'][0]['reason_code'] == 'quadratic_factor_reasoning_required'
    assert not bare['state']['assisted'] and bare['state']['hint_count'] == 0
    miss, _ = turn(client, source['id'], lines=('x^2-11x-42=0', '(x+14)(x-3)=0', 'x=14 또는 x=-3'))
    result = miss['events'][-1]['response']
    assert result['verification']['first_error_step_id'] == 'line-2'
    assert result['evidence']['reason_code'] == QUADRATIC_FACTOR_ERROR
    assert not miss['state']['solved']

    path = start(client, source)
    assert path['remediation']['concept_cards'][0]['concept_id'] == 'm3.s1.u02.c018'
    path = next_activity(client, path)
    practice = path['history'][-1]
    assert _session_problem(client, path['active_session_id']).type_code == QUADRATIC_FACTOR_TYPE
    assert _complete_problem(client, path['active_session_id'])['state']['solved']

    path = next_activity(client, read(client, path))
    independent = path['history'][-1]
    assert path['phase'] == 'independent' and independent['is_new_question']
    result = _complete_problem(client, path['active_session_id'], reasoning=False)
    assert not result['state']['independent_verified']
    result = _complete_problem(client, path['active_session_id'])
    assert result['state']['independent_verified'] and not result['state']['assisted']
    assert read(client, path)['status'] == 'review_scheduled'

    clock['now'] += timedelta(days=1)
    path = next_activity(client, read(client, path))
    review_item = path['history'][-1]
    assert path['phase'] == 'review' and review_item['is_new_question']
    assert _complete_problem(client, path['active_session_id'])['state']['independent_verified']
    assert read(client, path)['history'][-1]['outcome']['code'] == 'review_pass'
    assert len({entry['source_question_id'] for entry in (practice, independent, review_item)}) == 3

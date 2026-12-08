"""새 기본 유형의 원본과 학생 학습 경로를 확인한다."""

from datetime import timedelta
from itertools import combinations

import pytest
from app.db.student_store import bank_connection
from app.tutor import learning_catalog as catalog
from app.tutor.bank_type_matcher import question_focus
from app.tutor.problem_target import prepare_target
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture

NEW_TYPES = {
    '7102001', '7102003', '7103001', '7205053', '7206004',
    '8101001', '8103002', '8103005', '9101012', '9101060', '9103002',
}


def test_new_types_use_five_independent_bank_originals_each():
    items, error = catalog.load_catalog()
    assert error is None
    with bank_connection(catalog.DEFAULT_BANK) as bank:
        for code in NEW_TYPES:
            selected = [item for item in items if item['type_code'] == code and item.get('source_kind') != 'authored']
            assert len(selected) == len({item['source_id'] for item in selected}) == 5
            assert len({catalog.problem_key(item['target_text']) for item in selected}) == 5
            for item in selected:
                target = item['target_text']
                assert prepare_target(target).learning_type_code == question_focus(target)[0] == code
                row = bank.execute(
                    'SELECT * FROM questions q WHERE id=? AND NOT EXISTS ('
                    'SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)',
                    (item['source_question_id'],),
                ).fetchone()
                assert row['source_id'] == item['source_id'] and row['source_topic_code'] == code
                assert not (row['figure_text'] or '').strip()
                assert 'answer' not in item and 'expected_answer' not in item


def test_triangle_proof_uses_the_longest_side_and_checks_equality():
    target = '세 변의 길이가 각각 4cm, 5cm, 9cm일 때 삼각형을 만들 수 있는지 판단하여라.'
    problem = prepare_target(target).problem
    assert problem.type_code == '7205053'
    assert problem.check_step('가능', set())[:2] == (False, False)
    assert problem.check_step('4+5>9', set())[2] == 'triangle_sides_comparison_changed'
    assert problem.check_step('5+9>4', set())[2] == 'triangle_sides_longest'
    assert problem.check_step('불가능', set(), require_reasoning=True)[:2] == (True, False)
    work = set()
    assert problem.check_step('4+5=9', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('불가능', work, require_reasoning=True)[:2] == (True, True)
    ambiguous = target.replace('4cm', '4m')
    assert prepare_target(ambiguous).learning_type_code is None


def test_diagonal_proof_checks_double_counting_and_the_given_vertex_condition():
    direct = prepare_target('칠각형의 대각선의 개수를 구하여라.').problem
    assert direct.type_code == '7206004'
    assert direct.check_step('14개', set(), require_reasoning=True)[:2] == (True, False)
    assert direct.check_step('7*(7-3)=28', set(), require_reasoning=True)[:2] == (True, False)
    assert direct.check_step('대각선의 개수=7*(7-3)/2=14', set(), require_reasoning=True)[:2] == (True, True)
    derived = prepare_target('한 꼭짓점에서 그을 수 있는 대각선의 개수가 10개인 다각형의 대각선의 개수를 구하여라.').problem
    assert derived.type_code == '7206004'
    assert derived.check_step('13*10/2=65', set(), require_reasoning=True)[:2] == (True, False)
    work = set()
    assert derived.check_step('n=10+3=13', work, require_reasoning=True)[:2] == (True, False)
    assert derived.check_step('13*10/2=65', work, require_reasoning=True)[:2] == (True, True)


def _triangle_work(problem):
    lines = []
    for a, b, c in sorted(set(combinations(problem.lengths, 3))):
        comparison = '>' if a+b > c else '<' if a+b < c else '='
        lines.append(f'{a}+{b}{comparison}{c}')
    return (*lines, str(problem.answer) if problem.count_mode else '가능' if problem.answer else '불가능')


def _sign_work(problem):
    answer = ('+' if problem.answer >= 0 else '') + str(problem.answer)
    return f'0{answer}={answer}', answer


def _diagonal_work(problem):
    n = int(dict(problem.facts)['n'])
    return (f'{n}*({n}-3)/2={n*(n-3)//2}',)


def _inequality_work(problem):
    left, right = problem.left, problem.right
    return f'좌변={left}', f'우변={right}', f'{left}{problem.relation}{right}'


def _candidate_work(problem):
    def substitute(polynomial, n):
        c, b, a = polynomial.coefficients
        return f'({a})*({n})^2+({b})*({n})+({c})'

    roots = problem.roots
    lines = []
    for n in problem.candidates:
        left, right = substitute(problem.left, n), substitute(problem.right, n)
        relation = '=' if n in roots else '≠'
        lines.append(f'{problem.variable}={n}: {left}{relation}{right}')
    answer = ', '.join(f'{problem.variable}={n}' for n in sorted(roots)) or '해는 없다'
    return (*lines, answer)


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'make_work'), [
    ('7205053', '세 변의 길이가 각각 5, 6, 13일 때 삼각형을 만들 수 있는지 판단하여라.', '5+6>13', _triangle_work),
    ('7206004', '십육각형의 대각선의 개수를 구하여라.', '208개', _diagonal_work),
    ('7102001', '해수면보다 8m 낮다. +와 - 부호를 사용하여 나타내세요.', '+8m', _sign_work),
    ('8103002', '“어떤 수 x를 5배 하여 3을 더한 것은 18보다 크거나 같다.”를 부등식으로 나타내어라.',
     '5x+3>18', _inequality_work),
    ('9103002', '$x$의 값이 $-3,-2,-1,0,2$일 때, 이차방정식 $x^2-3x+2=0$의 해를 구하여라.',
     'x=1', _candidate_work),
])
def test_free_entry_can_restart_from_first_error_and_reach_review(learner, code, prompt, wrong, make_work):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    if code == '9103002':
        assert source['target_selection']['supports_final_answer']
    failed, _ = turn(client, source['id'], lines=(wrong,))
    assert failed['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    fixed, _ = turn(client, source['id'], lines=make_work(prepare_target(prompt).problem))
    assert fixed['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code
    originals = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = prepare_target(attempt['target_text']).problem
        if phase == 'independent':
            answer = str(problem.answer[0]) if code == '7206004' else make_work(problem)[-1]
            bare, _ = turn(client, attempt['id'], lines=(answer,))
            assert not bare['state']['independent_verified']
        solved, _ = turn(client, attempt['id'], lines=make_work(problem))
        assert solved['state']['solved'] and solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(originals) == 3
    assert path['history'][-1]['outcome']['code'] == 'review_pass'

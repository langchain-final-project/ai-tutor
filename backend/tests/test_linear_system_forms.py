from fractions import Fraction

import pytest

from app.tutor.learning_state import WORK_CONFIRMATION_MESSAGE
from app.tutor.linear_system import (
    CHAINED_EQUALITIES_SYSTEM,
    ISOLATE_THEN_SUBSTITUTE_SYSTEM,
    PARENTHESIZED_SYSTEM,
    PROPORTION_SYSTEM,
    SUBSTITUTION_SYSTEM,
    check_stored_system_answer,
    check_system_step,
    read_linear_system,
    solve_system_rows,
)
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn


ISOLATE = '연립방정식 2x+y=6;3x-2y=-5를 대입법으로 풀어라.'
CHAIN = '연립방정식 2x+y=4x-2y=8의 해를 구하여라.'
PROPORTION = '연립방정식 (x+2):y=3:2;x:(y+2)=2:1을 풀어라.'


@pytest.mark.parametrize(('prompt', 'code'), (
    (ISOLATE, ISOLATE_THEN_SUBSTITUTE_SYSTEM),
    ('연립방정식 2x+y=6;3x-2y=-5를 풀어라.', SUBSTITUTION_SYSTEM),
    ('연립방정식 y=6-2x;3x-2y=-5를 대입법으로 풀어라.', SUBSTITUTION_SYSTEM),
    ('연립방정식 2(x+y)=6;x-y=1을 대입법으로 풀어라.', PARENTHESIZED_SYSTEM),
))
def test_isolation_requires_an_explicit_substitution_task_without_an_isolated_variable(prompt, code):
    assert read_linear_system(prompt).type_code == code


def test_chain_and_proportion_reuse_two_exact_linear_rows():
    chained = read_linear_system(CHAIN)
    assert chained.type_code == CHAINED_EQUALITIES_SYSTEM
    assert chained.answers == (Fraction(3), Fraction(2))
    assert check_stored_system_answer(chained, '$x=3, y=2$')
    proportional = read_linear_system(PROPORTION)
    assert proportional.type_code == PROPORTION_SYSTEM
    assert proportional.answers == (Fraction(-20), Fraction(-12))
    assert check_stored_system_answer(proportional, '$x=-20, y=-12$')


def test_shared_solver_preserves_exact_fractions_and_requires_a_unique_intersection():
    assert solve_system_rows(((2, 3, 1), (3, -2, 0))) == (Fraction(2, 13), Fraction(3, 13))
    assert solve_system_rows(((2, 3, 1), (4, 6, 2))) is None


def test_reordering_chained_expressions_keeps_the_same_learning_problem():
    reordered = '연립방정식 4x-2y=2x+y=8의 해를 구하여라.'
    unrelated = '연립방정식 x+y=5=2x-y+1의 해를 구하여라.'
    assert read_linear_system(CHAIN).key == read_linear_system(reordered).key
    assert read_linear_system(CHAIN).key != read_linear_system(unrelated).key


def test_subquestion_preparation_preserves_the_shared_substitution_instruction():
    direction = '다음 연립방정식을 대입법으로 풀어라. '
    first = r'$\left\{\begin{array}{l}2x+y=6 \\ 3x-2y=-5\end{array}\right.$'
    second = r'$\left\{\begin{array}{l}x-y=4 \\ x+y=2\end{array}\right.$'
    prepared = prepare_target(f'{direction}(1) {first} (2) {second}')
    analysis = prepared.analysis
    assert analysis['status'] == 'open_problem' and analysis['choices'] == []
    assert prepared.problem is None and prepared.verification_target is None
    assert analysis['question_items'] == [
        {'id': 'item-1', 'label': '(1)', 'question_text': first},
        {'id': 'item-2', 'label': '(2)', 'question_text': second},
    ]
    problems = [prepare_target(direction + item['question_text']).problem for item in analysis['question_items']]
    assert [problem.type_code for problem in problems] == [ISOLATE_THEN_SUBSTITUTE_SYSTEM] * 2
    assert [problem.answers for problem in problems] == [(1, 4), (3, -1)]


@pytest.mark.parametrize('prompt', (
    '연립방정식 x:y=2:3;x-2y=0을 풀어라.',
    '연립방정식 x:y=2:0;x=1을 풀어라.',
    '연립방정식 x:y=2:x;x+y=3을 풀어라.',
    '연립방정식 x:y=1;x=3을 풀어라.',
    '연립방정식 x+y=x-y=3=2의 해를 구하여라.',
    '연립방정식 x+y=2x+2y=6의 해를 구하여라.',
))
def test_rejects_undefined_proportions_and_unsupported_equalities(prompt):
    assert read_linear_system(prompt) is None


@pytest.mark.parametrize(('prompt', 'setup', 'unrelated', 'answer'), (
    (CHAIN, ('2x+y=8', '4x-2y=8'), 'x+y=5;x-y=1', '(3, 2)'),
    (PROPORTION, ('2(x+2)=3y', 'x=2(y+2)'), 'x+y=-32;x-y=-8', '(-20, -12)'),
))
def test_checks_source_relations_in_setup_instead_of_only_their_shared_answer(prompt, setup, unrelated, answer):
    problem = read_linear_system(prompt)
    resolved = set()
    assert check_system_step(problem, unrelated, resolved)[:3] == (False, False, 'system_setup_equation')
    assert check_system_step(problem, setup[0], resolved)[:3] == (True, False, 'verified_system_relation')
    assert check_system_step(problem, setup[1], resolved)[:3] == (True, False, 'verified_system_setup')
    assert check_system_step(problem, answer, resolved)[:2] == (True, True)


def test_checks_student_proportion_denominators_before_accepting_a_step():
    problem = read_linear_system(PROPORTION)
    assert check_system_step(problem, 'x:(y+12)=1:1', set())[:3] == (False, False, 'system_proportion_denominator')


@pytest.mark.parametrize(('target', 'setup', 'answer', 'first_hint', 'next_hint'), (
    (ISOLATE, 'y=6-2x', '(1,4)', '혼자 남겨', '다른 식'),
    (CHAIN, '2x+y=4x-2y;4x-2y=8', '(3,2)', '첫째와 둘째', '없앨'),
    (PROPORTION, '2(x+2)=3y;x=2(y+2)', '(-20,-12)', '외항', '없앨'),
))
def test_followup_advances_after_a_verified_setup_through_the_common_tutor(target, setup, answer, first_hint, next_hint):
    class NoModel:
        def generate(self, *_args):
            pytest.fail('지원하는 연립방정식의 기본 힌트와 검증은 모델을 호출하지 않아야 합니다.')

    problem = {'id': 1, 'input_version_number': 1, 'subject': 'mathematics',
               'source_text': target, 'target_text': target}
    hint = run_turn(problem, {}, [], {'intent': 'hint'}, model_client=NoModel())
    assert first_hint in hint['response']['message']
    setup_step = {'id': 'setup', 'text': setup, 'state': 'active'}
    result = run_turn(problem, hint['state'], [], {'intent': 'submit', 'steps': [setup_step]},
                      model_client=NoModel())
    assert result['response']['action'] == 'work_confirmation'
    assert result['response']['message'] == WORK_CONFIRMATION_MESSAGE
    assert result['state']['hint_count'] == hint['state']['hint_count'] == 1
    assert result['response']['verification']['completion'] == 'incomplete'
    followup = run_turn(problem, result['state'], [], {'intent': 'hint', 'steps': [setup_step]},
                        model_client=NoModel())
    assert followup['response']['action'] == 'next_step'
    assert followup['state']['hint_count'] == 2
    assert next_hint in followup['response']['message']
    assert not result['state']['solved']
    final = {'id': 'solution', 'text': answer, 'state': 'active'}
    solved = run_turn(problem, followup['state'], [], {'intent': 'submit', 'steps': [setup_step, final]},
                      model_client=NoModel())
    assert solved['state']['solved'] and solved['state']['assisted']
    assert solved['state']['hint_count'] == 2 and not solved['state']['independent_verified']


def _submit(source, mode, *lines):
    problem = {'id': 1, 'input_version_number': 1, 'subject': 'mathematics',
               'source_text': source, 'target_text': source, 'attempt_mode': mode}
    return run_turn(problem, {}, [], {'intent': 'submit', 'steps': [
        {'id': f'line-{index}', 'text': text, 'state': 'active'} for index, text in enumerate(lines)
    ]})


@pytest.mark.parametrize(('source', 'proof', 'given_only', 'answer'), (
    (ISOLATE, ('y=6-2x',), ('2x+y=6', '3x-2y=-5'), '(1,4)'),
    (CHAIN, ('2x+y=8', '8=4x-2y'), ('2x+y=4x-2y=8',), '(3,2)'),
    (PROPORTION, ('6y=4(x+2)', '6(y+2)=3x'), ('(x+2):y=3:2', 'x:(y+2)=2:1'), '(-20,-12)'),
))
def test_new_system_types_require_work_in_independent_and_review_only(source, proof, given_only, answer):
    assert _submit(source, 'practice', answer)['state']['solved']
    for mode in ('independent', 'review'):
        for unsupported in ((), given_only):
            result = _submit(source, mode, *unsupported, answer)
            assert not result['state']['independent_verified']
            assert result['response']['verification']['reason_code'] == 'assessment_reasoning_required'
        assert _submit(source, mode, *proof, answer)['state']['independent_verified']


@pytest.mark.parametrize('expression', ('3x-2(6-2x)=-5', '-5=7x-12', '6-2x=(y)'))
def test_accepts_unexpanded_or_equivalently_expanded_substitution(expression):
    result = _submit(ISOLATE, 'independent', expression, '(1,4)')
    assert result['state']['independent_verified']


def test_a_valid_elimination_result_does_not_demonstrate_substitution_by_itself():
    result = _submit(ISOLATE, 'independent', '7x=7', '(1,4)')
    assert result['response']['verification']['steps'][0]['judgement'] == 'correct'
    assert result['response']['verification']['reason_code'] == 'assessment_reasoning_required'


def test_intersection_evidence_uses_verified_rows_including_answer_prefix_and_axis_equations():
    source = '두 일차방정식 x+y=4와 x-y=0의 그래프의 교점의 좌표를 구하여라.'
    assert _submit(source, 'independent', '답: 2x=4', '(2,2)')['state']['independent_verified']
    assert not _submit(source, 'independent', 'x=2', 'y=2')['state']['independent_verified']
    assert not _submit(source, 'independent', '(x)=2', '(2,2)')['state']['independent_verified']
    axis_source = '두 일차방정식 x=3과 y=5의 그래프의 교점의 좌표를 구하여라.'
    assert _submit(axis_source, 'independent', 'x=3', 'y=5', '(3,5)')['state']['independent_verified']
    assert _submit(axis_source, 'independent', '답: y=5,x=3')['state']['independent_verified']
    assert not _submit(axis_source, 'independent', '(3,5)', '(3,5)')['state']['independent_verified']

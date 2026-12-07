from fractions import Fraction

import pytest

from app.tutor.candidate_substitution import (
    CANDIDATE_EQUATION,
    CANDIDATE_INEQUALITY,
    candidate_substitution_clarification,
    read_candidate_substitution,
)


def test_equation_checks_all_allowed_candidates_before_independent_success():
    problem = read_candidate_substitution('x가 1, 2, 3 중 하나일 때 방정식 2x+1=5의 해를 모두 구하여라.')
    assert problem.type_code == CANDIDATE_EQUATION
    steps = set()
    assert problem.check_step('답: x=2', steps, require_reasoning=True)[2] == 'candidate_reasoning_needed'
    assert problem.check_step('x=1: 2(1)+1=4≠5', steps)[2] == 'candidate_substitution_value'
    assert not steps
    assert problem.check_step('x=4: 9≠5', steps)[2] == 'candidate_outside_domain'
    assert problem.check_step('x=1: 2(1)+1=3≠5', steps)[:2] == (True, False)
    assert problem.check_step('x=2: 2(2)+1=5=5', steps)[:2] == (True, False)
    assert problem.check_step('x=2', steps, require_reasoning=True)[2] == 'candidate_reasoning_needed'
    assert problem.check_step('x=3일 때 7=5 거짓', steps)[:2] == (True, False)
    assert problem.check_step('답: x=2', steps, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('task', 'values', 'answer'), (
    (r'$ |x| \leq \frac{5}{2}$인 정수일 때, 방정식 $-2x-5=x-2$의 해를 구하여라.', (-2, -1, 0, 1, 2), {-1}),
    ('x가 -2보다 크고 3보다 작은 정수일 때, 방정식 5(x+2)=3(x+2)의 해를 구하여라.', (-1, 0, 1, 2), set()),
    ('-1≤y<1인 정수일 때, 방정식 2y+3=y+2의 해를 구하여라.', (-1, 0), {-1}),
    ('x가 -1/2, 0.1, 1/2 중 하나일 때, 방정식 2x+1=0의 해를 구하여라.',
     (Fraction(-1, 2), Fraction(1, 10), Fraction(1, 2)), {Fraction(-1, 2)}),
))
def test_equation_uses_exact_bounds_and_values(task, values, answer):
    problem = read_candidate_substitution(task)
    assert problem.candidates == values
    assert problem.answer == answer
    if not answer:
        assert problem.check_step('해가 없다.', set())[:2] == (True, True)


def test_inequality_checks_inclusion_and_the_whole_solution_set():
    problem = read_candidate_substitution('x의 값이 4, 5, 6일 때, 부등식 2x-1>8의 해를 모두 구하여라.')
    assert problem.type_code == CANDIDATE_INEQUALITY
    steps = set()
    assert problem.check_step('x=4: 7>8 참', steps)[2] == 'candidate_comparison'
    assert problem.check_step('x=4: 7≠8', steps)[2] == 'candidate_relation_needed'
    assert not steps
    for line in ('x=4: 7≤8', 'x=5: 9>8', 'x=6: 11>8'):
        assert problem.check_step(line, steps)[:2] == (True, False)
    assert problem.check_step('x=5', steps, require_reasoning=True)[2] == 'candidate_solution_set'
    assert problem.check_step('x=6, x=5', steps, require_reasoning=True)[:2] == (True, True)
    inclusive = read_candidate_substitution('x가 3 이하인 자연수일 때 부등식 2x-1≥5의 해를 구하여라.')
    assert inclusive.candidates == (1, 2, 3) and inclusive.answer == {3}
    assert inclusive.check_step('x=3: 5=5', set())[2] == 'candidate_checked'


@pytest.mark.parametrize('task', (
    '일차방정식 2x+1=5를 풀어라.',
    'x가 자연수일 때 부등식 2x+1>5의 해를 구하여라.',
    'x가 1, 2, 3 중 하나일 때 부등식 2y+1>5의 해를 구하여라.',
    'x가 1, 2, 2 중 하나일 때 부등식 2x+1>5의 해를 구하여라.',
    'x가 1 이상 500 이하의 정수일 때, 방정식 2x+1=5의 해를 구하여라.',
    'x가 1, 2, 3 중 하나일 때 방정식 x^2=4의 해를 구하여라.',
))
def test_reader_limits_scope_to_one_linear_relation_and_clear_candidates(task):
    assert read_candidate_substitution(task) is None


def test_clear_candidate_request_with_conflicting_condition_asks_for_confirmation():
    task = 'x가 1, 2, 3 중 하나일 때 방정식 2y+1=5의 해를 구하여라.'
    assert '범위' in candidate_substitution_clarification(task)
    assert candidate_substitution_clarification('방정식 2x+1=5의 해를 구하여라.') is None

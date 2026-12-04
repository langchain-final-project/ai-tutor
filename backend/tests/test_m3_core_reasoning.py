from collections import Counter

import pytest

from app.tutor.learning_catalog import load_catalog
from app.tutor.problem_target import prepare_target
from app.tutor.quadratic_methods import SQUARE_ROOT_METHOD_TYPE, SUBSTITUTE_ROOT_TYPE, read_quadratic_method
from app.tutor.radical_practice import MIXED_RADICALS, SIGNED_SQUARE_ROOTS, read_radical_practice


def test_signed_square_roots_verify_each_sign_condition():
    problem = read_radical_practice(r'$a<0$일 때, $\sqrt{16a^2}-\sqrt{4a^2}$을 간단히 하여라.')
    assert problem.type_code == SIGNED_SQUARE_ROOTS

    resolved = set()
    assert problem.check_step('2a', resolved, require_reasoning=True)[:3] == (
        False, False, 'radical_sign_condition')
    assert problem.check_step('-2a', resolved, require_reasoning=True)[:3] == (
        True, False, 'radical_reasoning_required')
    assert problem.check_step(r'\sqrt{16a^2}=|4a|=-4a', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('-2a', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(r'\sqrt{(-2a)^2}=|-2a|=-2a', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('-2a', resolved, require_reasoning=True)[:2] == (True, True)

    positive = read_radical_practice(r'$a>0$일 때, $\sqrt{(3a)^2}$을 간단히 하여라.')
    assert positive.check_step(r'\sqrt{(3a)^2}=3a', set(), require_reasoning=True)[:2] == (True, True)
    assert read_radical_practice(r'$a<0$일 때, $\sqrt{b^2}$을 간단히 하여라.') is None


def test_mixed_radical_work_checks_value_and_substantive_transformation():
    problem = read_radical_practice(r'다음을 계산하여라. $(4\sqrt{3}-3)(2\sqrt{3}+1)$')
    assert problem.type_code == MIXED_RADICALS
    resolved = set()
    assert problem.check_step('21-2√3', resolved, require_reasoning=True)[:3] == (
        True, False, 'radical_reasoning_required')
    assert problem.check_step('(4√3-3)(2√3+1)=21+2√3', resolved, require_reasoning=True)[:3] == (
        False, False, 'radical_value_changed')
    assert problem.check_step('(4√3-3)(2√3+1)=(4√3-3)(2√3+1)+0', resolved,
                              require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('21-2√3', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(4√3-3)(2√3+1)=24+4√3-6√3-3', resolved,
                              require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('21-2√3', resolved, require_reasoning=True)[:2] == (True, True)


def test_quadratic_candidate_checks_keep_roots_outside_the_given_list_out():
    problem = read_quadratic_method('$x$의 값이 $0,1,2$일 때, 이차방정식 $2x^2+1=3x$의 해를 구하여라.')
    assert problem.type_code == SUBSTITUTE_ROOT_TYPE
    resolved = set()
    assert problem.check_step('해는 없다', resolved, require_reasoning=True)[:3] == (
        False, False, 'quadratic_candidate_wrong_result')
    assert problem.check_step('x=1/2', resolved, require_reasoning=True)[:3] == (
        False, False, 'quadratic_candidate_wrong_result')
    assert problem.check_step('x=1', resolved, require_reasoning=True)[:3] == (
        True, False, 'quadratic_candidate_reasoning_required')
    assert problem.check_step('x=1: 2(1)^2+1=3(2)', resolved, require_reasoning=True)[:3] == (
        False, False, 'quadratic_candidate_substitution')
    for step in (r'x=0: 1\neq0', 'x=1: 2(1)^2+1=3(1)', 'x=2: 2(2)^2+1≠3(2)'):
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('답: x=1', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('equation', 'steps', 'answer'), (
    ('4x^2-24=0', ('x^2=6',), 'x=±√6'),
    ('x^2=16', ('4^2=16', '(-4)^2=16'), 'x=±4'),
    ('4x^2=0', ('x^2=0',), 'x=0'),
    ('x^2=-16', ('x^2>=0',), '해가 없다'),
))
def test_square_root_method_handles_unshifted_square_equations(equation, steps, answer):
    problem = read_quadratic_method(f'제곱근을 이용하여 다음 이차방정식을 풀어라. ${equation}$.')
    assert problem.type_code == SQUARE_ROOT_METHOD_TYPE
    resolved = set()
    assert problem.check_step(answer, resolved, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required')
    for step in steps:
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)


def test_m3_types_have_five_distinct_verified_bank_sources():
    types = {MIXED_RADICALS, SIGNED_SQUARE_ROOTS, SUBSTITUTE_ROOT_TYPE}
    items, error = load_catalog()
    assert error is None
    selected = [item for item in items if item['type_code'] in types]
    assert Counter(item['type_code'] for item in selected) == dict.fromkeys(types, 5)
    assert len({item['source_id'] for item in selected}) == len(selected)
    assert len({prepare_target(item['target_text']).problem.key for item in selected}) == len(selected)

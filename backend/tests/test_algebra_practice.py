from collections import defaultdict

import pytest
from app.tutor.algebra_practice import (
    ALGEBRA_TYPES,
    COMMON,
    DIFFERENCE_OF_SQUARES,
    DISTRIBUTE,
    DISTRIBUTION_ERROR,
    MONOMIAL,
    NONMONIC,
    PERFECT_SQUARE,
    POLY_ADD,
    POLY_DIVIDE,
    POWER_POWER,
    POWER_PRODUCT,
    POWER_QUOTIENT,
    QUADRATIC_ADD,
    algebra_choices,
    algebra_target,
    read_algebra_practice,
)
from app.tutor.learning_catalog import load_catalog


@pytest.mark.parametrize(('code', 'original', 'wrong', 'correct'), [
    (POWER_PRODUCT, 'x^2*y^3*x^4*y', 'x^8y^3', 'x^6y^4'),
    (POWER_POWER, '(a^3)^4', 'a^7', 'a^12'),
    (POWER_QUOTIENT, 'x^3 ÷ x^5', 'x^2', '1/x^2'),
    (MONOMIAL, '12x^5y ÷ (-3x^2) * 2y', '-8x^7y^2', '-8x^3y^2'),
    (POLY_ADD, '(3x+5y)-(x-2y)', '2x+3y', '2x+7y'),
    (QUADRATIC_ADD, '(3x^2-y^2)-(x^2-2y^2)', '2x^2-3y^2', '2x^2+y^2'),
    (DISTRIBUTE, '-3x(5x-2y+7)', '-15x^2-6xy-21x', '-15x^2+6xy-21x'),
    (POLY_DIVIDE, '(8x^3-12xy) ÷ 4x', '2x^2-3xy', '2x^2-3y'),
    (COMMON, '6ab+9ac', '2a(3b+9c)', '3a(2b+3c)'),
    (PERFECT_SQUARE, '4a^2-12ab+9b^2', '(2a+3b)^2', '(2a-3b)^2'),
    (DIFFERENCE_OF_SQUARES, '16x^2-25y^2', '(4x+5y)^2', '(4x+5y)(4x-5y)'),
    (NONMONIC, '6x^2+7x+2', '(3x-2)(2x+1)', '(3x+2)(2x+1)'),
])
def test_algebra_checks_first_error_requested_form_and_independent_evidence(code, original, wrong, correct):
    problem = read_algebra_practice(algebra_target(code, original))
    assert problem.type_code == code
    resolved = set()
    assert problem.check_step(wrong, resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step(correct, resolved, require_reasoning=True)[:3] == (True, False, 'algebra_reasoning_required')
    assert problem.check_step(f'{original} = {correct}', resolved, require_reasoning=True)[:2] == (True, True)


def test_polynomial_subtraction_identifies_the_specific_distribution_error():
    fixtures = (
        ('(4x+3y+7)-(2x-5y+9)', '2x-2y-2', '2x+8y-2'),
        ('(7a-4b+5)-(3a+2b-6)', '4a-2b+11', '4a-6b+11'),
    )
    keys = set()
    for source, wrong, correct in fixtures:
        problem = read_algebra_practice(algebra_target(POLY_ADD, source))
        assert problem.check_step(wrong, set())[:3] == (False, False, DISTRIBUTION_ERROR)
        assert problem.check_step(f'{source}={correct}', set(), require_reasoning=True)[:2] == (True, True)
        keys.add(problem.key)
    assert len(keys) == 2


def test_independent_algebra_allows_commuted_terms_and_rejects_identity_padding():
    source = '(x+2y)+(3x-y)'
    problem = read_algebra_practice(algebra_target(POLY_ADD, source))
    resolved = set()
    assert problem.check_step(f'{source}={source}+0', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('4x+y', resolved, require_reasoning=True)[:3] == (True, False, 'algebra_reasoning_required')
    assert problem.check_step('(3x-y)+(2y+x)=4x+y', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('code', 'source', 'intermediate', 'answer'), [
    (POLY_ADD, '(4x+3y+7)-(2x-5y+9)', '4x+3y+7-2x+5y-9', '2x+8y-2'),
    (POLY_ADD, '(4x+3y+7)-(2x-5y+9)', '(4-2)x+(3+5)y+(7-9)', '8y-2+2x'),
    (DISTRIBUTE, '-3x(5x-2y+7)', '-3x(5x)+3x(2y)-3x(7)', '-15x^2+6xy-21x'),
    (POLY_DIVIDE, '(8x^3-12xy)÷4x', '8x^3/(4x)-12xy/(4x)', '2x^2-3y'),
    (POWER_QUOTIENT, 'x^3÷x^5', 'x^(3-5)', '1/x^2'),
    (COMMON, '6x^2+9x', '3(2x^2+3x)', '3x(2x+3)'),
])
def test_independent_algebra_accepts_substantive_intermediates_on_separate_lines(code, source, intermediate, answer):
    problem = read_algebra_practice(algebra_target(code, source))
    for first_steps in ((intermediate,), (source, intermediate), (f'{source}={intermediate}',), (source, f'={intermediate}')):
        resolved = set()
        for step in first_steps:
            assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
        assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)


def test_independent_algebra_does_not_carry_proof_from_a_copy_padding_or_abandoned_work():
    source, expanded, answer = '(4x+3y+7)-(2x-5y+9)', '4x+3y+7-2x+5y-9', '2x+8y-2'
    problem = read_algebra_practice(algebra_target(POLY_ADD, source))
    for previous_steps in ((source,), (source, f'{source}+0'), (source, f'{answer}+0'),
                           (source, expanded, source), (source, expanded, '2x-2y-2')):
        resolved = set()
        for step in previous_steps:
            problem.check_step(step, resolved, require_reasoning=True)
        assert problem.check_step(answer, resolved, require_reasoning=True)[:3] == (
            True, False, 'algebra_reasoning_required',
        )


def test_variable_division_keeps_the_source_domain_and_negative_powers_are_not_final():
    problem = read_algebra_practice('다음 식을 간단히 하여라. $x^3÷x^5$')
    assert problem.type_code == POWER_QUOTIENT and problem.excluded == {'x'}
    assert 'x≠0' in problem.instruction
    assert problem.check_step('x^(-2)', set())[:2] == (True, False)
    assert problem.check_step('y/(yx^2)', set())[:3] == (False, False, 'algebra_domain_error')
    assert problem.check_step('x^3÷x^5=1/x^2', set(), require_reasoning=True)[:2] == (True, True)
    assert read_algebra_practice('다음 식을 간단히 하여라. $0^3÷0^2$') is None


def test_factored_form_is_required_and_alternate_factors_are_accepted():
    problem = read_algebra_practice(algebra_target(COMMON, '6x^2+9x'))
    assert problem.check_step('3(2x^2+3x)', set())[:2] == (True, False)
    assert problem.check_step('6x^2+9x=(-3x)(-2x-3)', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('1(6x^2+9x)', set())[:2] == (True, False)


def test_numbered_algebra_requires_a_single_selected_expression():
    text = '다음 식을 간단히 하여라. (1) $a^2a^3$ (2) $(x^3)^4$'
    assert read_algebra_practice(text) is None
    options = algebra_choices(text)
    assert [read_algebra_practice(item['target_text']).type_code for item in options] == [POWER_PRODUCT, POWER_POWER]


def test_each_algebra_type_has_distinct_originals_and_valid_revealed_answers():
    items, error = load_catalog()
    assert error is None
    by_type = defaultdict(dict)
    for item in items:
        if item['type_code'] not in ALGEBRA_TYPES:
            continue
        problem = read_algebra_practice(item['target_text'])
        assert problem.type_code == item['type_code']
        assert problem.key not in by_type[item['type_code']].values()
        previous = by_type[item['type_code']]
        assert item['source_id'] not in previous
        previous[item['source_id']] = problem.key
        answer = problem.help({'steps': [], 'first_error_step_id': None}, 'answer')
        assert '정리한 식은 ' in answer
        assert problem.check_step(answer.split('정리한 식은 ')[1].removesuffix('이에요.'), set())[:2] == (True, True)
    assert set(by_type) == set(ALGEBRA_TYPES)
    assert all(len(originals) == (6 if code in {POLY_ADD, DISTRIBUTE} else 5)
               for code, originals in by_type.items())

import pytest

from app.tutor.polynomial_expansion import (
    BINOMIAL_SQUARE,
    CONJUGATE_PRODUCT,
    LINEAR_PRODUCT,
    matches_polynomial_expansion_answer,
    read_polynomial_expansion,
)


@pytest.mark.parametrize(('prompt', 'code', 'answer', 'proof'), (
    (r'곱셈 공식을 이용하여 다음 식을 전개하여라. $\left(\frac12 x+3\right)^2$',
     BINOMIAL_SQUARE, 'x^2/4+3x+9', '(x/2+3)^2=x^2/4+3x+9'),
    (r'다음 식을 전개하여라. $\left(2a+3b\right)\,\left(2a-3b\right)$',
     CONJUGATE_PRODUCT, '4a^2-9b^2', '(2a-3b)(2a+3b)=(2a)^2-(3b)^2=4a^2-9b^2'),
    ('(2x-1)(3x+5)를 전개하여라.', LINEAR_PRODUCT, '6x^2+7x-5', '(3x+5)(2x-1)=6x^2+7x-5'),
    ('(x-5)²을 전개하여라.', BINOMIAL_SQUARE, 'x^2-10x+25', '(5-x)^2=x^2-10x+25'),
))
def test_polynomial_expansion_formats_and_equivalent_factor_order(prompt, code, answer, proof):
    problem = read_polynomial_expansion(prompt)
    assert problem is not None and problem.type_code == code
    assert matches_polynomial_expansion_answer(problem, answer)
    assert problem.check_step(answer, set(), require_reasoning=True)[:3] == (
        True, False, 'expansion_reasoning_required',
    )
    assert problem.check_step(proof, set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('expression', 'intermediate', 'answer'), (
    ('(2x+3)^2', '4x^2+2*(2x)*3+9', '4x^2+12x+9'),
    ('(2a+3b)(2a-3b)', '4a^2-6ab+6ab-9b^2', '4a^2-9b^2'),
    ('(2x-1)(3x+5)', '6x^2+10x-3x-5', '6x^2+7x-5'),
))
def test_correct_intermediate_distribution_can_precede_a_separate_answer(expression, intermediate, answer):
    problem = read_polynomial_expansion(expression)
    resolved = set()
    assert problem.check_step(intermediate, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)


def test_wrong_variable_sign_and_domain_are_rejected():
    problem = read_polynomial_expansion('(x-2)^2')
    for work, reason in (
        ('x^2+4x+4', 'algebra_distribution_error'),
        ('X^2-4X+4', 'expansion_variable_changed'),
        ('x^2-4x+4+y-y', 'expansion_variable_changed'),
        ('x^2-4x+4+x/x-1', 'expansion_domain_changed'),
        ('9', 'expansion_expression_error'),
        ('합차 공식으로 (x-2)^2=x^2-4x+4', 'expansion_wrong_rule'),
    ):
        resolved = set()
        assert problem.check_step(work, resolved, require_reasoning=True)[:3] == (False, False, reason)
        assert not resolved


@pytest.mark.parametrize('padding', ('x^2+4x+4+0', 'x^2+4x+12*5/15', 'x^2+4x+6-2', '(x+2)^2*1'))
def test_cosmetic_or_unrelated_numeric_work_does_not_ground_a_correct_answer(padding):
    problem = read_polynomial_expansion('(x+2)^2')
    resolved = set()
    assert problem.check_step(padding, resolved, require_reasoning=True)[0]
    assert problem.check_step('x^2+4x+4', resolved, require_reasoning=True)[:3] == (
        True, False, 'expansion_reasoning_required',
    )


def test_keys_match_a_reordered_or_renamed_problem_and_ignore_other_tasks():
    first = read_polynomial_expansion('(2a+3b)^2')
    renamed = read_polynomial_expansion('(3T+2S)^2')
    assert first.key == renamed.key
    assert read_polynomial_expansion('다음 식을 인수분해하여라. x^2+4x+4') is None
    assert read_polynomial_expansion('다음 식을 전개하여라. (x+y+z)^2') is None
    assert read_polynomial_expansion('합과 차의 곱 공식을 이용하여 다음 식을 전개하여라. (x+2)^2') is None

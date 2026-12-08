import pytest

from app.tutor.grouped_factorization import read_grouped_factorization
from app.tutor.quadratic_double_root import read_quadratic_double_root


def test_grouped_factorization_requires_both_groups_to_show_the_common_factor():
    problem = read_grouped_factorization('다음 식을 인수분해하여라. $xy-3x+4y-12$')
    resolved = set()
    assert problem.check_step('(xy-3x)+4(y-3)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(x+4)(y-3)', resolved, require_reasoning=True)[2] == 'grouping_reasoning_required'
    assert problem.check_step('x(y-3)+4(y-3)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(y-3)(x+4)', resolved, require_reasoning=True)[:2] == (True, True)


def test_grouped_factorization_accepts_another_pairing_and_checks_every_equality():
    problem = read_grouped_factorization('항을 묶어 다음 식을 인수분해하여라. $xy-3x+4y-12$')
    assert problem.check_step('y(x+4)-3(x+4)=(x+4)(y-3)', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('y(x+4)+3(x+4)=(x+4)(y-3)', set())[:3] == (False, False, 'grouping_factor_error')
    assert problem.check_step('(X+4)(y-3)', set())[2] == 'grouping_variable_changed'
    assert problem.check_step('x(x+4)(y-3)/x', set())[2] == 'grouping_domain_changed'


@pytest.mark.parametrize('text', [
    '다음 식을 인수분해하여라. $x^2-4$',
    '다음 식을 인수분해하여라. $xy+2x+3y+1$',
    '다음 식을 인수분해하여라. $2xy+2x+2y+2$',
    '다음 식을 전개하여라. $xy+x+y+1$',
])
def test_grouped_factorization_leaves_other_scopes_to_existing_readers(text):
    assert read_grouped_factorization(text) is None


_DOUBLE_ROOT_TEXT = '이차방정식 $x^2+6x+11-m=0$이 중근을 가질 때, 상수 $m$의 값을 구하여라.'


def test_double_root_checks_discriminant_and_requires_coefficients_and_zero():
    problem = read_quadratic_double_root(_DOUBLE_ROOT_TEXT)
    resolved = set()
    assert problem.check_step('m=2', resolved, require_reasoning=True)[2] == 'double_root_reasoning_required'
    assert problem.check_step('D=b²-4ac=0', resolved, require_reasoning=True)[2] == 'double_root_reasoning_required'
    assert problem.check_step('D=36-4(11+m)=0', resolved)[2] == 'double_root_discriminant_error'
    assert problem.check_step('판별식 D=b²-4ac=6²-4(11-m)=0', resolved, require_reasoning=True)[:2] == (True, True)


def test_double_root_accepts_quarter_discriminant_and_completed_square():
    problem = read_quadratic_double_root(_DOUBLE_ROOT_TEXT)
    resolved = set()
    assert problem.check_step('D/4=9-(11-m)=0', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('2', resolved, require_reasoning=True)[:2] == (True, True)
    resolved.clear()
    assert problem.check_step('(x+3)^2=m-2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('m-2=0', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('m=2', resolved, require_reasoning=True)[:2] == (True, True)


def test_double_root_does_not_infer_discriminant_from_an_arbitrary_parameter_equation():
    problem = read_quadratic_double_root(_DOUBLE_ROOT_TEXT)
    resolved = set()
    assert problem.check_step('8m=4m+8', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('m=2', resolved, require_reasoning=True)[2] == 'double_root_reasoning_required'


def test_double_root_handles_a_nonzero_right_side_and_fractional_answer():
    text = '이차방정식 $x^2-3x+2k=2x$이 중근을 가질 때, 상수 $k$의 값을 구하여라.'
    problem = read_quadratic_double_root(text)
    resolved = set()
    assert problem.check_step('D=9-8k=0', resolved)[2] == 'double_root_discriminant_error'
    assert problem.check_step('D=25-8k=0', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(r'$k=\frac{25}{8}$', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('expression', ['(m-1)x^2+3x+1=0', 'x^2+mx+11=0', 'x^2+6x+m^2=0', 'x^2+6x+11=0'])
def test_double_root_only_supports_one_parameter_linear_in_the_constant_term(expression):
    assert read_quadratic_double_root(_DOUBLE_ROOT_TEXT.replace('x^2+6x+11-m=0', expression)) is None

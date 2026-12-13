import pytest
from app.tutor.geometry_exact import spelling
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_target
from app.tutor.quadratic import QUADRATIC_SOLVE_TYPE
from app.tutor.quadratic_methods import (
    QUADRATIC_FORMULA_TYPE,
    QUADRATIC_METHOD_TYPES,
    SQUARE_ROOT_METHOD_TYPE,
    SUBSTITUTE_ROOT_TYPE,
    ZERO_PRODUCT_TYPE,
    matches_quadratic_method_answer,
    read_quadratic_method,
)
from app.tutor.radical_practice import (
    ADD,
    MULTIPLY_ROOTS,
    PRODUCT,
    REWRITE,
    SIMPLIFY_THEN_ADD,
    read_radical_practice,
)


def test_explicit_zero_product_requires_factor_conditions_instead_of_copying_equation():
    problem = read_quadratic_method('다음 이차방정식을 AB=0의 성질을 이용하여 풀어라. x(3x-2)=0')
    assert problem.type_code == ZERO_PRODUCT_TYPE
    work = set()
    assert problem.check_step('x(3x-2)=0', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=0 또는 x=2/3', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )
    assert problem.check_step('x=0 또는 3x+2=0', work, require_reasoning=True)[:3] == (
        False, False, 'quadratic_method_wrong_root',
    )
    assert problem.check_step('x=0 또는 3x-2=0', work, require_reasoning=True)[:2] == (True, True)


def test_square_root_method_accepts_exact_fractional_radical_and_tracks_each_sign():
    problem = read_quadratic_method('다음 이차방정식을 제곱근을 이용하여 풀어라. 3(2x-1)^2=15')
    work = set()
    assert problem.check_step('답: x=(1+√5)/2', work, require_reasoning=True)[:3] == (
        False, False, 'quadratic_method_missing_root',
    )
    assert not work
    assert problem.check_step('2x-1=±√5', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=(1+√5)/2', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(r'x=\frac{1-\sqrt{5}}{2}', work, require_reasoning=True)[:2] == (True, True)


def test_completing_square_requires_equivalent_perfect_square_evidence():
    problem = read_quadratic_method('다음 이차방정식을 완전제곱식을 이용하여 풀어라. x^2+8x+13=0')
    work = set()
    assert problem.check_step('(x+4)^2=29', work, require_reasoning=True)[:3] == (
        False, False, 'quadratic_method_square_changed',
    )
    assert not work
    assert problem.check_step('x=-4±√3', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )
    assert problem.check_step('x^2+8x+16=3', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_equivalent',
    )
    assert problem.check_step('x=-4±√3', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )
    assert problem.check_step('[x+4]^2=3', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=-4+√3 또는 x=-4-√3', work, require_reasoning=True)[:2] == (True, True)
    assert not matches_quadratic_method_answer(problem, 'x=-4±√3 또는 x+12=0')


def test_copying_given_square_or_regularizing_its_spelling_does_not_prove_method():
    problem = read_quadratic_method('다음 이차방정식을 제곱근을 이용하여 풀어라. (x-3)^2=7')
    work = set()
    assert problem.check_step('7=x^2-6x+9', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=3±√7', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )


def test_isolating_square_with_non_unit_inner_coefficient_is_valid_method_evidence():
    problem = read_quadratic_method('다음 이차방정식을 제곱근을 이용하여 풀어라. 3(2x-1)^2=15')
    work = set()
    assert problem.check_step('6(2x-1)^2=30', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_equivalent',
    )
    assert problem.check_step('(2x-1)^2=5', work, require_reasoning=True)[:3] == (True, False, 'quadratic_method_square_step')
    assert problem.check_step('따라서 x=(1±√5)/2', work, require_reasoning=True)[:2] == (True, True)


def test_method_and_generic_quadratic_equations_share_history_identity():
    specific = '다음 이차방정식을 제곱근을 이용하여 풀어라. 2(x-4)^2=18'
    generic = '다음 이차방정식을 풀어라. x^2-8x+7=0'
    assert prepare_target(specific).learning_type_code == SQUARE_ROOT_METHOD_TYPE
    assert prepare_target(generic).learning_type_code == QUADRATIC_SOLVE_TYPE
    assert problem_key(specific) == problem_key(generic)
    assert prepare_target('이차방정식 x^2+1=0을 완전제곱식을 이용하여 풀어라.').learning_type_code is None


def test_numbered_problem_retains_the_requested_quadratic_method():
    direction = '다음 이차방정식을 제곱근을 이용하여 풀어라. '
    prepared = prepare_target(direction + '(1) $(x+2)^2=7$ (2) $2(x-1)^2=9$')
    analysis = prepared.analysis
    assert analysis['status'] == 'open_problem' and analysis['choices'] == []
    assert prepared.problem is None and prepared.verification_target is None
    assert analysis['question_items'] == [
        {'id': 'item-1', 'label': '(1)', 'question_text': '$(x+2)^2=7$'},
        {'id': 'item-2', 'label': '(2)', 'question_text': '$2(x-1)^2=9$'},
    ]
    assert [prepare_target(direction + item['question_text']).learning_type_code
            for item in analysis['question_items']] == [
        SQUARE_ROOT_METHOD_TYPE, SQUARE_ROOT_METHOD_TYPE,
    ]


def test_quadratic_formula_checks_setup_and_does_not_credit_an_unexplained_answer():
    problem = read_quadratic_method('다음 이차방정식의 해를 근의 공식을 이용하여 구하여라. 3x²−5x−1=0')
    assert problem.type_code == QUADRATIC_FORMULA_TYPE
    work = set()
    assert problem.check_step('a=3,b=5,c=-1', work)[:3] == (False, False, 'quadratic_method_wrong_coefficients')
    assert problem.check_step('a=3,b=-5,c=-1', work)[:3] == (True, False, 'quadratic_method_coefficients')
    assert problem.check_step('x=(b±√D)/(2a)', work)[:3] == (False, False, 'quadratic_method_wrong_formula')
    assert problem.check_step('x=(-b±√(b²-4ac))/(2a)', work)[:2] == (True, False)
    assert problem.check_step('D=37', work)[:2] == (True, False)
    assert problem.check_step('답: x=(5±√37)/6', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )
    assert problem.check_step('x=(5±√37)/6+0*√((-5)^2-4*3*(-1))', set(), require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )
    assert problem.check_step('D=(-5)^2-4*3*(-1)=13', work)[:3] == (
        False, False, 'quadratic_method_wrong_discriminant',
    )
    assert problem.check_step('D=b²-4ac=(-5)^2-4(3)(-1)=37', work)[:2] == (True, False)
    assert problem.check_step('답: x=(5+√37)/6', work, require_reasoning=True)[:3] == (
        False, False, 'quadratic_method_missing_root',
    )
    assert problem.check_step('답: x=(5±√37)/6', work, require_reasoning=True)[:2] == (True, True)


def test_quadratic_formula_accepts_substituted_latex_and_equivalent_standard_form():
    problem = read_quadratic_method('근의 공식을 이용하여 이차방정식을 풀어라. 2x²+4x=2')
    work = set()
    assert problem.check_step('x^2+2x-1=0', work)[:2] == (True, False)
    assert problem.check_step(
        r'x=\frac{-2\pm\sqrt{2^2-4(1)(-1)}}{2(1)}', work, require_reasoning=True,
    )[:2] == (True, True)
    assert matches_quadratic_method_answer(problem, 'x=-1±√2')
    assert problem.check_step('x=(-2±√(2^2-4(1)(-1)))/4', set())[:3] == (
        False, False, 'quadratic_method_wrong_root',
    )


def test_quadratic_formula_accepts_sign_simplification_and_checks_every_link_in_a_formula_chain():
    problem = read_quadratic_method('근의 공식을 이용하여 이차방정식을 풀어라. 3x²-4x-2=0')
    result = 'x=(2±√10)/3'
    work = set()
    assert problem.check_step('D=4^2+4*3*2=40', work)[:2] == (True, False)
    assert problem.check_step(result, work, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step(
        'x=(-b±√D)/(2a)=(4±√40)/6=(2±√10)/3', set(), require_reasoning=True,
    )[:3] == (True, False, 'quadratic_method_reasoning_required')
    assert problem.check_step(
        'x=(-b±√D)/(2a)=(4±√(4^2+4*3*2))/6=(2±√10)/3', set(), require_reasoning=True,
    )[:2] == (True, True)
    assert problem.check_step(
        'x=(4±√(4^2+4*3*2))/6=(2±√10)/6=(2±√10)/3', set(), require_reasoning=True,
    )[:3] == (False, False, 'quadratic_method_wrong_root')
    assert problem.check_step('x=(2+√10)/3=(2-√10)/3', set())[:3] == (
        False, False, 'quadratic_method_wrong_root',
    )


def test_quadratic_formula_handles_repeated_root_and_no_real_roots():
    double = read_quadratic_method('다음 이차방정식을 근의 공식을 이용하여 풀어라. 4x²-12x+9=0')
    assert matches_quadratic_method_answer(double, 'x=3/2')
    assert double.check_step('답: x=(12±√((-12)^2-4*4*9))/8', set(), require_reasoning=True)[:2] == (True, True)
    no_real = read_quadratic_method('다음 이차방정식을 근의 공식을 이용하여 풀어라. x²+4x+6=0')
    work = set()
    assert not no_real.roots
    assert no_real.is_work('답: 실수 해가 없다')
    assert no_real.check_step('답: 실수 해가 없다', work, require_reasoning=True)[:3] == (
        True, False, 'quadratic_method_reasoning_required',
    )
    assert no_real.check_step('4^2-4*1*6=-8', work)[:2] == (True, False)
    assert no_real.check_step('답: 실수 해가 없다', work, require_reasoning=True)[:2] == (True, True)
    assert matches_quadratic_method_answer(no_real, '답: 실근이 없다')
    assert not matches_quadratic_method_answer(double, '답: 실근이 없다')


def test_quadratic_formula_can_omit_zero_linear_coefficient_from_numerator():
    problem = read_quadratic_method('다음 이차방정식을 근의 공식으로 풀어라. 2x^2-4=0')
    assert problem.check_step('x=±√(0²-4*2*(-4))/(2*2)', set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('prompt', 'formula', 'result', 'code', 'legacy_code'), [
    ('제곱근의 곱셈을 이용하여 다음 식을 간단히 하여라.', '√3*2√10', '2√30', MULTIPLY_ROOTS, PRODUCT),
    ('제곱근의 곱셈을 이용하여 다음 식을 간단히 하여라.', '(-7√3)*2√10', '-14√30', MULTIPLY_ROOTS, ADD),
    ('근호 안을 정리한 뒤 다음 식을 계산하여라.', '√24-2√54', '-4√6', SIMPLIFY_THEN_ADD, ADD),
])
def test_radical_method_uses_explicit_goal_and_keeps_previous_keys(prompt, formula, result, code, legacy_code):
    problem = read_radical_practice(f'{prompt} ${formula}$')
    legacy = read_radical_practice(f'다음 식을 간단히 하여라. ${formula}$')
    assert problem.type_code == code
    assert legacy.type_code == legacy_code
    assert problem.key == legacy.key
    assert problem.check_step(result, set(), require_reasoning=True)[:3] == (True, False, 'radical_reasoning_required')
    assert problem.check_step(f'{formula}={result}', set(), require_reasoning=True)[:2] == (True, True)


def test_radical_goal_does_not_take_over_one_radical_and_accepts_implicit_product():
    original = read_radical_practice('근호 안을 간단히 하여라. $√24$')
    assert original.type_code == REWRITE
    product = read_radical_practice('제곱근의 곱셈으로 다음 식을 간단히 하여라. $√2√3$')
    assert product.type_code == MULTIPLY_ROOTS
    assert product.check_step('√2√3=√6', set(), require_reasoning=True)[:2] == (True, True)


def test_new_m3_methods_are_registered_and_have_at_least_five_distinct_reviewed_originals():
    items, error = load_catalog()
    assert not error
    method_codes = QUADRATIC_METHOD_TYPES.keys() - {SUBSTITUTE_ROOT_TYPE}
    for code in {*QUADRATIC_METHOD_TYPES, MULTIPLY_ROOTS, SIMPLIFY_THEN_ADD}:
        selected = [i for i in items if i['type_code'] == code]
        assert len({i['source_id'] for i in selected}) == len({problem_key(i['target_text']) for i in selected}) >= 5
        for item in selected:
            target = prepare_target(item['target_text'])
            assert target.learning_type_code == code
            problem = target.problem
            if code == SUBSTITUTE_ROOT_TYPE:
                # Candidate substitution has its own proof-path tests.
                assert problem.candidates
                continue
            if code in method_codes:
                variable = problem.variable
                values = [spelling(dict(root)) for root in sorted(problem.roots)]
                answer = ' 또는 '.join(f'{variable}={value}' for value in values)
                if code == ZERO_PRODUCT_TYPE:
                    evidence = ' 또는 '.join(f'{variable}-({value})=0' for value in values)
                elif code == QUADRATIC_FORMULA_TYPE:
                    c, b, a = problem.original.coefficients
                    evidence = f'D=({b})^2-4({a})({c})'
                else:
                    c, b, _ = problem.original.monic()
                    evidence = f'({variable}+({b / 2}))^2={b * b / 4 - c}'
                work = set()
                assert problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, False)
                assert problem.check_step(evidence, work, require_reasoning=True)[:2] == (True, False)
                assert problem.check_step(answer, work, require_reasoning=True)[:2] == (True, True)
            else:
                answer = spelling(dict(problem.exact))
                assert problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, False)
                assert problem.check_step(f'{problem.expression}={answer}', set(), require_reasoning=True)[:2] == (True, True)

from fractions import Fraction

import pytest

from app.tutor.geometry_pythagorean import (
    PYTHAGOREAN_CLASSIFY,
    PYTHAGOREAN_SIDE,
    PYTHAGOREAN_UNKNOWN,
    matches_catalog_answer,
    prepare_pythagorean,
)


def test_length_answer_uses_the_length_unit_and_allows_squared_calculations():
    problem, confirmation = prepare_pythagorean(
        '△ABC에서 ∠C=90°이고 AB=13㎝, AC=5cm일 때, BC의 길이를 구하여라.')
    assert confirmation is None
    for wrong in ('BC=12 m', 'BC=12 cm²'):
        assert problem.check_step(wrong, set())[:3] == (False, False, 'pythagorean_wrong_unit')
    steps = set()
    assert problem.check_step('BC²=169cm²-25cm²=144cm²', steps, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('BC=12 cm', steps, require_reasoning=True)[:2] == (True, True)


def test_photo_requires_the_right_angle_and_consistent_length_facts():
    text = '다음 그림의 직각삼각형 ABC에서 x의 값을 구하여라.'
    given = 'AB=5 cm, BC=x cm, AC=13 cm.'
    problem, clarification = prepare_pythagorean(text, given)
    assert problem is None and '직각' in clarification
    problem, clarification = prepare_pythagorean(text, '각 B의 크기가 90도, AB=5cm.')
    assert problem is None and '길이' in clarification
    problem, clarification = prepare_pythagorean(text, f'∠B=90°. {given} 각 B는 75도이다.')
    assert problem is None and '달라요' in clarification
    problem, clarification = prepare_pythagorean(text, f'∠B=90°. {given} BA=6 cm.')
    assert problem is None and '달라요' in clarification
    problem, clarification = prepare_pythagorean(text, f'각 B의 크기가 90도. {given}')
    assert clarification is None and problem.type_code == PYTHAGOREAN_SIDE
    assert problem.source_text == text and matches_catalog_answer(problem, '12 cm')


def test_wrong_hypotenuse_and_invalid_equation_are_detected_even_with_correct_answer():
    text = '직각삼각형 ABC에서 ∠B=90°, AB=5, BC=x, AC=13이다. x의 값을 구하여라.'
    problem, _ = prepare_pythagorean(text)
    seen = set()
    assert problem.check_step('빗변은 AB', seen)[2] == 'pythagorean_hypotenuse'
    assert problem.check_step('빗변은 AB', seen)[0] is False
    assert problem.check_step('AB^2+AC^2=BC^2', seen)[:2] == (False, False)
    assert problem.check_step('x=12', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('AC²-AB²=BC²', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=12', seen, require_reasoning=True)[:2] == (True, True)


def test_square_root_forms_are_exact_and_positive():
    problem, clarification = prepare_pythagorean(
        '직각삼각형에서 직각을 낀 두 변의 길이는 각각 3, √3이고 빗변의 길이는 x이다. x의 값을 구하시오.'
    )
    assert clarification is None and problem.answers == (Fraction(12),)
    assert matches_catalog_answer(problem, r'$2\sqrt{3}$')
    assert matches_catalog_answer(problem, '√12')
    assert not matches_catalog_answer(problem, '-√12')
    assert not matches_catalog_answer(problem, '3.46')
    seen = set()
    assert problem.check_step(r'x^2=3^2+(\sqrt{3})^2', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(r'x=\sqrt{12}', seen, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(
    ('lengths', 'comparison', 'answer'),
    [('12,15,9', '15^2=12^2+9^2', '직각삼각형'),
     ('5,7,10', '5^2+7^2<10^2', '둔각삼각형'),
     ('√3,√4,√5', '(√5)^2<(√3)^2+(√4)^2', '예각삼각형')],
)
def test_side_classification_compares_the_actual_longest_side(lengths, comparison, answer):
    text = f'세 변의 길이가 각각 {lengths}인 삼각형은 어떤 삼각형인지 말하여라.'
    problem, clarification = prepare_pythagorean(text)
    assert clarification is None and problem.type_code == PYTHAGOREAN_CLASSIFY
    seen = set()
    assert problem.check_step(answer, seen, require_reasoning=True)[2] == 'pythagorean_reasoning_required'
    assert problem.check_step(comparison, seen)[:2] == (True, False)
    assert problem.check_step(answer, seen, require_reasoning=True)[:2] == (True, True)


def test_invalid_triangle_and_nondeducing_inequality_do_not_verify():
    problem, clarification = prepare_pythagorean('세 변의 길이가 3,4,7인 삼각형은 어떤 삼각형인지 구하여라.')
    assert problem is None and clarification
    problem, _ = prepare_pythagorean('세 변의 길이가 3,4,5인 삼각형은 어떤 삼각형인지 구하여라.')
    seen = set()
    assert problem.check_step('가장 긴 변은 4', seen)[0] is False
    assert problem.check_step('3^2+4^2≥5^2', seen)[0] is True
    assert problem.check_step('직각삼각형', seen, require_reasoning=True)[:2] == (True, False)


def test_equal_totals_from_other_squared_lengths_do_not_prove_triangle_kind():
    problem, _ = prepare_pythagorean('세 변의 길이가 3,4,5인 삼각형은 어떤 삼각형인지 구하여라.')
    seen = set()
    result = problem.check_step('5^2=1^2+(√24)^2', seen, require_reasoning=True)
    assert result[:3] == (False, False, 'pythagorean_square_terms')
    assert problem.check_step('5^2=25', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('직각삼각형', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('4²+3²=25=5²', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('25=25', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('직각삼각형', seen, require_reasoning=True)[:2] == (True, True)


def test_wrong_square_terms_do_not_anchor_a_correct_side_length():
    problem, _ = prepare_pythagorean(
        '직각삼각형에서 두 직각변의 길이는 각각 3,4이고 빗변의 길이는 x이다. x의 값을 구하여라.'
    )
    seen = set()
    assert problem.check_step('x²=1²+(√24)^2', seen, require_reasoning=True)[:3] == (
        False, False, 'pythagorean_square_terms')
    assert problem.check_step('x=5', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x²=9+16', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x²=25', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=5', seen, require_reasoning=True)[:2] == (True, True)


def test_classification_accepts_grounded_sum_and_comparison_on_separate_lines():
    problem, _ = prepare_pythagorean('세 변의 길이가 9,10,12인 삼각형은 어떤 삼각형인지 구하여라.')
    seen = set()
    assert problem.check_step('9^2+10^2=181', seen)[:2] == (True, False)
    assert problem.check_step('12^2=144', seen)[:2] == (True, False)
    assert problem.check_step('144<181', seen)[:2] == (True, False)
    assert problem.check_step('예각삼각형', seen, require_reasoning=True)[:2] == (True, True)


def test_unknown_length_can_use_a_given_longest_side():
    text = '세 변의 길이가 6, 8, n인 삼각형이 직각삼각형이 되기 위한 n의 값을 구하여라. (단, n>8)'
    problem, clarification = prepare_pythagorean(text)
    assert clarification is None and problem.type_code == PYTHAGOREAN_UNKNOWN
    assert matches_catalog_answer(problem, '10')
    seen = set()
    assert problem.check_step('8^2=6^2+n^2', seen)[0] is False
    assert problem.check_step('n^2=8^2+6^2', seen)[:2] == (True, False)
    assert problem.check_step('n=10', seen, require_reasoning=True)[:2] == (True, True)


def test_required_right_vertex_can_give_an_affine_side_equation():
    prompt = '다음 그림의 △ABC에서 ∠C=90°가 되도록 하는 x의 값을 구하여라.'
    problem, clarification = prepare_pythagorean(prompt, 'AB=x+3, AC=x, BC=4.')
    assert clarification is None and problem.type_code == PYTHAGOREAN_UNKNOWN
    seen = set()
    assert problem.check_step('(x+3)^2=x^2+3^2', seen)[0] is False
    assert problem.check_step('(x+3)^2=x^2+4^2', seen)[:2] == (True, False)
    assert problem.check_step('6x=7', seen)[:2] == (True, False)
    assert problem.check_step(r'x=\frac{7}{6}', seen, require_reasoning=True)[:2] == (True, True)


def test_other_math_and_mixed_length_units_are_not_automatically_judged():
    assert prepare_pythagorean('삼각형 ABC에서 ∠A=50°이고 ∠B=70°일 때 ∠C의 크기를 구하여라.') == (None, None)
    assert prepare_pythagorean(r'\frac{1}{2}x=7을 풀어라.') == (None, None)
    text = '직각삼각형에서 두 직각변의 길이는 각각 30cm, 4m이고 빗변의 길이는 x이다. x의 값을 구하여라.'
    problem, clarification = prepare_pythagorean(text)
    assert problem is None and '길이' in clarification


def test_named_result_accepts_the_other_order_of_the_same_segment():
    problem, question = prepare_pythagorean(
        '삼각형 ABC에서 빗변은 AC이고 AB=6, AC=10일 때 BC의 길이를 구하여라.'
    )
    assert question is None and problem.answers == (Fraction(64),)
    seen = set()
    assert problem.check_step('BC²+AB²=AC²', seen)[:2] == (True, False)
    assert problem.check_step('CB=8', seen, require_reasoning=True)[:2] == (True, True)

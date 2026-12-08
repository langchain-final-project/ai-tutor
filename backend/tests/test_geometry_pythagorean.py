from fractions import Fraction

import pytest

from app.tutor.geometry_pythagorean import (
    PYTHAGOREAN_CLASSIFY,
    PYTHAGOREAN_SIDE,
    PYTHAGOREAN_UNKNOWN,
    RECTANGLE_DISTANCE,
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


def test_rectangle_opposite_vertex_distances_require_a_grounded_relation():
    target = '직사각형 ABCD 내부에 점 P가 있다. AP=2 cm, BP=2 cm, CP=4 cm일 때 DP의 길이를 구하여라.'
    problem, question = prepare_pythagorean(target)
    assert question is None and problem.type_code == RECTANGLE_DISTANCE
    assert problem.answers == (Fraction(16),)
    seen = set()
    assert problem.check_step('DP=4', seen, require_reasoning=True)[2] == 'pythagorean_reasoning_required'
    assert problem.check_step('AP²+BP²=CP²+DP²', seen)[0] is False
    # 숫자로는 맞지만 마주 보는 꼭짓점의 짝을 잘못 적었다.
    assert problem.check_step('AP²+DP²=BP²+CP²', seen)[2] == 'pythagorean_square_terms'
    assert not seen
    assert problem.check_step('PD²=2²+4²-2²', seen)[:2] == (True, False)
    assert problem.check_step('PD=4 cm', seen, require_reasoning=True)[:2] == (True, True)


def test_rectangle_rearranged_relation_allows_a_numeric_equality_chain():
    target = '직사각형 ABCD 안에 점 P가 있다. AP=2 cm, BP=3 cm, CP=4 cm일 때 DP의 길이를 구하여라.'
    problem, question = prepare_pythagorean(target)
    assert question is None and problem.type_code == RECTANGLE_DISTANCE
    seen = set()
    assert problem.check_step('2²+4²-3²=11', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('AP²+CP²=4+16=20', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('DP²+BP²=DP²+9', seen, require_reasoning=True)[:2] == (True, False)
    assert not seen
    assert not problem.check_step('DP²=2²+4²-3²=12', seen, require_reasoning=True)[0]
    assert not seen
    assert problem.check_step('DP²=2²+4²-3²=11', seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('DP=√11 cm', seen, require_reasoning=True)[:2] == (True, True)


def test_rectangle_distance_asks_for_missing_or_conflicting_picture_conditions():
    target = '다음 그림의 직사각형 ABCD에서 DP의 길이를 구하여라.'
    lengths = 'AP=2 cm, BP=3 cm, CP=4 cm.'
    inside = '점 P는 직사각형 ABCD의 내부에 있다.'
    problem, question = prepare_pythagorean(target, lengths)
    assert problem is None and '내부' in question
    problem, question = prepare_pythagorean(target, inside + 'AP=2 cm, CP=4 cm.')
    assert problem is None and '길이' in question
    problem, question = prepare_pythagorean(target, inside + lengths + 'PA=5 cm.')
    assert problem is None and '서로 달라요' in question
    problem, question = prepare_pythagorean(target, inside + lengths)
    assert question is None and matches_catalog_answer(problem, '√11 cm')


@pytest.mark.parametrize(('setup', 'notes'), (
    ('직사각형 ABCD가 아니다. 사각형 ABCD의 내부에 점 P가 있다.', ''),
    ('사각형 ABCD의 내부에 점 P가 있다.', '직사각형 ABCD인지 확인이 필요하다.'),
    ('사각형 ABCD의 내부에 점 P가 있다.', '직사각형 ABCD로 보이지만 확실하지 않다.'),
    ('직사각형 ABCD 안에 점 P가 없다.', ''),
    ('점 P는 직사각형 ABCD 내부에 있지 않다.', ''),
))
def test_rectangle_distance_asks_to_confirm_negated_or_uncertain_conditions(setup, notes):
    target = f'{setup} AP=2 cm, BP=3 cm, CP=4 cm일 때 DP의 길이를 구하여라.'
    problem, question = prepare_pythagorean(target, notes)
    assert problem is None and question


def test_rectangle_mention_does_not_block_an_explicit_right_triangle():
    target = ('직사각형 ABCD의 옆에 직각삼각형 ABP를 붙였다. ∠B=90°, AB=3 cm, BP=4 cm일 때, '
              'AP의 길이를 구하여라.')
    problem, question = prepare_pythagorean(target)
    assert question is None and problem.type_code == PYTHAGOREAN_SIDE
    assert matches_catalog_answer(problem, '5 cm')


def test_rectangle_read_from_a_confirmed_ocr_transcription_with_segment_arrows():
    target = (r'다음 그림과 같이 직사각형 ABCD의 내부의 한 점 P에 대하여 $\overrightarrow{AP} = 4$, '
              r'$\overrightarrow{BP} = 5$, $\overrightarrow{DP} = 6$일 때, '
              r'$\overrightarrow{CP}$의 길이를 구하여라.')
    problem, question = prepare_pythagorean(target)
    assert question is None and problem.type_code == RECTANGLE_DISTANCE
    assert matches_catalog_answer(problem, '3√5')

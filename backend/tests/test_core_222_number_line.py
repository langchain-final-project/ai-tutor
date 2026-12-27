from collections import Counter

import pytest
from app.tutor.core_207_text import POINT_ON_VERTICAL_SHIFT, read_core_207_text
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.number_properties import COMMON_MULTIPLES, read_number_property
from app.tutor.problem_target import prepare_target


@pytest.mark.parametrize(('upper_bound', 'answer'), [('60 이하', '5개'), ('60 미만', '4개')])
def test_common_multiple_count_respects_the_bound_and_needs_the_basis(upper_bound, answer):
    problem = read_number_property(f'두 자연수의 최소공배수가 12일 때, 공배수 중 {upper_bound}인 것의 개수를 구하여라.')
    assert problem.type_code == COMMON_MULTIPLES
    work = set()
    assert problem.check_step('공배수=6n', work, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step(answer, work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('공배수=12n', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, work, require_reasoning=True)[:2] == (True, True)


def test_nearest_common_multiple_compares_the_two_surrounding_multiples():
    template = '두 자연수 A,B의 최소공배수가 12일 때, A,B의 공배수 중 {}에 가장 가까운 수를 구하여라.'
    assert read_number_property(template.format(30)) is None
    problem = read_number_property(template.format(31))
    work = set()
    assert problem.check_step('24', work, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('공배수=12n', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('36', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('12의 배수: 24,36', work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('36', work, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('line', 'amount', 'coordinates', 'wrong', 'formula', 'substitution', 'answer'), [
    ('y=2x+3', 'a', '(2,11)', '2*2+3-a=11', 'y=2x+3+a', '2*2+3+a=11', 'a=4'),
    ('y=-2x', '3', '(-1,a)', '(-2)*(-1)-3=a', 'y=-2x+3', '대입: a=(-2)*(-1)+3', 'a=5'),
])
def test_shifted_line_requires_the_coordinates_in_the_shifted_formula(line, amount, coordinates,
                                                               wrong, formula, substitution, answer):
    problem = read_core_207_text(
        f'일차함수 ${line}$의 그래프를 y축 방향으로 ${amount}$만큼 평행이동하면 점 ${coordinates}$을 지난다. '
        '이때 a의 값을 구하여라.'
    )
    assert problem.type_code == POINT_ON_VERTICAL_SHIFT
    work = set()
    assert problem.check_step(wrong, work, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step(formula, work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(substitution, work, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, work, require_reasoning=True)[:2] == (True, True)


def test_each_type_has_five_verified_distinct_bank_originals():
    codes = {COMMON_MULTIPLES, POINT_ON_VERTICAL_SHIFT}
    items, error = load_catalog()
    assert not error
    verified = [item for item in items
                if item['type_code'] in codes and item.get('source_kind') != 'authored']
    assert Counter(item['type_code'] for item in verified) == dict.fromkeys(codes, 5)
    assert len({item['source_id'] for item in verified}) == len(verified)
    assert len({problem_key(item['target_text']) for item in verified}) == len(verified)


def test_unknown_shift_is_not_graded_when_a_second_point_condition_is_unhandled():
    target = ('일차함수 y=x+1의 그래프를 y축의 방향으로 a만큼 평행이동하면 '
              '점 (2,11)과 점 (2,8)을 지난다. 이때 a의 값을 구하여라.')
    assert prepare_target(target).problem is None
    target = target.replace('과 점 (2,8)을 지난다', '을 지난다고 한다. 또 점 (2,8)을 지난다')
    assert prepare_target(target).problem is None


def test_shift_parameter_cannot_make_the_stated_linear_function_constant():
    target = ('일차함수 y=ax+1의 그래프를 y축 방향으로 1만큼 평행이동하면 '
              '점 (3,2)를 지난다. 이때 a의 값을 구하여라.')
    assert read_core_207_text(target) is None
    problem = read_core_207_text(target.replace('(3,2)', '(3,8)'))
    assert problem.expected == (2,)

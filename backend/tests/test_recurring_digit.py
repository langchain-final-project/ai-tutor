from fractions import Fraction

import pytest

from app.tutor.recurring_decimal import (
    RECURRING_DIGIT_TYPE,
    read_recurring_digit,
    recurring_digit_clarification,
)


def _task(fraction, position):
    return f'분수 {fraction}를 소수로 나타낼 때 소수점 아래 {position}번째 자리의 숫자를 구하여라.'


@pytest.mark.parametrize(('fraction', 'position', 'digit'), (
    (r'\frac{31}{111}', 43, 2), ('1/7', 2500, 8), ('5/22', 1, 2), ('5/22', 25, 7),
    ('-5/22', 25, 7), ('10/44', 25, 7), ('1/97', 999999999, 4),
))
def test_exact_digit_including_prefix_long_period_and_original_fraction(fraction, position, digit):
    problem = read_recurring_digit(_task(fraction, position))
    assert problem.type_code == RECURRING_DIGIT_TYPE
    assert problem.answer == digit


def test_first_wrong_repetition_or_position_blocks_a_correct_digit():
    problem = read_recurring_digit(_task('5/22', 25))
    steps = set()
    assert problem.check_step('5/22=0.(27)', steps)[2] == 'recurring_digit_period_changed'
    assert problem.check_step('5/22=0.2(27)', steps)[:2] == (True, False)
    assert problem.check_step('25÷2=12 나머지 1', steps)[2] == 'recurring_digit_index_changed'
    assert problem.check_step('(25-1)÷2=12 나머지 1', steps)[2] == 'recurring_digit_division'
    assert problem.check_step('답:7', steps, require_reasoning=True)[2] == 'recurring_digit_reasoning_needed'
    assert problem.check_step('(25-1)÷2=12 나머지 0', steps)[:2] == (True, False)
    assert problem.check_step('답:7', steps, require_reasoning=True)[:2] == (True, True)


def test_position_inside_shown_nonrepeating_prefix_needs_no_cycle_division():
    problem = read_recurring_digit(_task('5/22', 1))
    steps = set()
    assert problem.check_step('5/22=0.2(27)', steps)[:2] == (True, False)
    assert problem.check_step('답:2', steps, require_reasoning=True)[:2] == (True, True)


def test_uses_the_actual_denominator_in_modular_proof():
    problem = read_recurring_digit(_task('10/44', 25))
    equivalent = read_recurring_digit(_task('5/22', 25))
    assert problem.value == Fraction(5, 22) and problem.key == equivalent.key
    steps = set()
    assert problem.check_step('10^24×10을 22로 나눈 나머지=32', steps)[2] == 'recurring_digit_index_changed'
    assert problem.check_step('10^24×10을 44로 나눈 나머지=31', steps)[2] == 'recurring_digit_index_changed'
    assert problem.check_step('10^24×10을 44로 나눈 나머지=32', steps)[:2] == (True, False)
    assert problem.check_step('답:7', steps, require_reasoning=True)[:2] == (True, True)
    remainder_work = set()
    assert problem.check_step('10^24×10 ≡ 32 (mod 44)', remainder_work)[:2] == (True, False)
    assert problem.check_step('7', remainder_work, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('fraction', 'position'), (('1/0', 4), ('3/□', 7), ('5/22', 0), ('5/22', '몇')))
def test_missing_or_conflicting_digit_inputs_are_not_verified(fraction, position):
    task = _task(fraction, position)
    assert read_recurring_digit(task) is None
    assert recurring_digit_clarification(task)


def test_plain_terminating_and_previous_notation_prompts_keep_separate_routes():
    assert read_recurring_digit(_task('1/8', 4)) is None
    assert recurring_digit_clarification(_task('1/8', 4)) is None
    assert read_recurring_digit('분수 5/22를 순환소수로 나타내어라.') is None

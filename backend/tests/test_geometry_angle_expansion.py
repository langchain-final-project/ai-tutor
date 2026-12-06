from fractions import Fraction

import pytest

from app.tutor.geometry_angles import (
    PARALLEL_TRIANGLE_ANGLE_TYPE,
    STRAIGHT_RIGHT_ANGLE_TYPE,
    prepare_angles,
)


ASK_ANGLE = '다음 그림에서 ∠x의 크기를 구하여라.'


@pytest.mark.parametrize(('conditions', 'equation', 'answer'), (
    ('평각을 나눈 세 각의 크기는 각각 x°, 3x°, 5x°이다.', '평각이므로 x+3x+5x=180', 20),
    ('평각을 나눈 세 각의 크기는 각각 90°, x°, 60°이다.', '직각이므로 x+60=90', 30),
    ('직각을 나눈 두 각의 크기는 각각 30°, x°이다.', '직각이므로 x=90-30', 60),
    ('직각을 나눈 두 각은 ∠AOC와 ∠COB이다. ∠AOC=48°.', '직각이므로 ∠AOC+∠COB=90', 42),
))
def test_straight_and_right_angle_partitions(conditions, equation, answer):
    ask = ASK_ANGLE if 'COB' not in conditions else ASK_ANGLE.replace('∠x', '∠COB')
    problem, clarification = prepare_angles(ask, conditions)
    assert clarification is None and problem.type_code == STRAIGHT_RIGHT_ANGLE_TYPE
    assert problem.answer == answer

    resolved = set()
    assert problem.check_step(f'x={answer}', resolved, require_reasoning=True)[0:2] == (True, False)
    assert problem.check_step(f'맞꼭지각이므로 x={answer}', resolved)[:3] == (False, False, 'geometry_angle_reason_changed')
    assert problem.check_step(equation, resolved, require_reasoning=True)[0]
    assert problem.check_step(f'x={answer}', resolved, require_reasoning=True)[0:2] == (True, True)


@pytest.mark.parametrize('conditions', (
    '직각 표시와 x°, 30°가 있다.',
    '평각을 나눈 세 각의 크기는 각각 x°, 50°이다.',
    '평각을 나눈 각의 크기는 각각 x°, 20°, 30°, 35°, 45°이다.',
    '평각을 나눈 두 각의 크기는 각각 x°, 140°이다. 평각을 나눈 두 각의 크기는 각각 x°, 130°이다.',
))
def test_under_specified_or_conflicting_straight_and_right_angles_ask_for_confirmation(conditions):
    problem, clarification = prepare_angles(ASK_ANGLE, conditions)
    assert problem is None and clarification


@pytest.mark.parametrize(('relationship', 'given', 'other', 'transfer', 'sum_step', 'answer'), (
    ('동위각', '65', '50', '동위각이므로 ∠a=65', 'x+65+50=180', 65),
    ('엇각', '65', '(180-125)', '엇각이므로 ∠a=65', 'x+65+55=180', 60),
    ('맞꼭지각', '40', '75', '맞꼭지각이므로 ∠a=40', 'x+40+75=180', 65),
    ('동측내각', '115', '50', '동측내각이므로 ∠a+115=180', 'x+65+50=180', 65),
    ('동위각', '70', '(180-(2x+10))', '동위각이므로 ∠a=70', 'x+70+180-(2x+10)=180', 60),
))
def test_parallel_triangle_checks_both_relationships(relationship, given, other, transfer, sum_step, answer):
    conditions = (f'삼각형의 한 내각 ∠a는 표시된 {given}°인 각과 {relationship}이다. '
                  f'나머지 두 내각의 크기는 각각 {other}°, x°이다.')
    problem, clarification = prepare_angles('l // m일 때, ' + ASK_ANGLE, conditions)
    assert clarification is None and problem.type_code == PARALLEL_TRIANGLE_ANGLE_TYPE
    assert problem.answer == Fraction(answer)

    resolved = set()
    assert problem.check_step(sum_step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(f'x={answer}', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(f'{relationship}이므로 x={answer}', resolved)[:3] == (False, False, 'geometry_angle_reason_changed')
    assert problem.check_step(transfer, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(f'x={answer}', resolved, require_reasoning=True)[:2] == (True, True)


def test_named_parallel_transfer_requires_shared_transversal_and_confirmed_parallel_lines():
    target = '△ABC에서 ∠BAC의 크기를 구하여라.'
    related_angles = '∠ACB=50°. ∠ABC와 ∠BDE는 동위각이다. ∠BDE=65°.'
    for conditions in (related_angles, 'AB ∥ DE. ' + related_angles):
        problem, clarification = prepare_angles(target, conditions)
        assert problem is None and clarification

    problem, clarification = prepare_angles(target, 'AB ∥ DE. B-C-D는 일직선이다. ' + related_angles)
    assert clarification is None and problem.type_code == PARALLEL_TRIANGLE_ANGLE_TYPE
    resolved = set()
    assert problem.check_step('∠ABC=∠BDE', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('∠BAC=180-(∠ABC+∠ACB)', resolved, require_reasoning=True)[:2] == (True, True)

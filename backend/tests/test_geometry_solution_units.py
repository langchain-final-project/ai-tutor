"""Check the complete tutoring turn for unit errors and equivalent written work."""

import pytest

from app.tutor.geometry_problem import prepare_geometry
from experiments.tutor_curriculum import examples
from test_geometry_dimensional_consistency import _assert_rejected, _submit


TRIANGLE = '△ABC에서 ∠C=90°이고 AB=41cm, AC=9cm일 때, BC의 길이를 구하여라.'
TRIG = 'tan A=7/24이고 0°<A<90°일 때, sin A의 값을 구하여라.'
RATIO = '대변:밑변:빗변=7:24:25'
CIRCLE = 'PA, PB는 원 O의 접선이고 두 점 A, B는 접점이다. ∠AOB=118°일 때, ∠APB의 크기를 구하여라.'
ARC = '원 O에서 호 CD에 대한 원주각의 크기가 41°일 때, 같은 호 CD에 대한 중심각의 크기를 구하시오.'
LINE = '두 직선이 한 점에서 교차할 때 생기는 네 각 중 한 각의 크기가 68°이다. 그 각과 이웃한 각의 크기를 구하여라.'
LEGS = '직각삼각형에서 두 직각변의 길이는 각각 5cm, 12cm일 때, 빗변의 길이를 구하여라.'
ISOSCELES = '이등변삼각형 DEF에서 DE=DF이고 ∠D=52°일 때 ∠F의 크기를 구하시오.'


def _verified(question, *work):
    result = _submit(question, *work)
    assert result['response']['verification']['judgement'] == 'correct'
    assert result['state']['solved'] and result['state']['independent_verified']


@pytest.mark.parametrize('n', range(1, 7))
@pytest.mark.parametrize('unit', ['m2-s2-similarity', 'm3-s2-trigonometry', 'm3-s2-circles'])
def test_generated_solution_and_same_calculation_with_corrupt_unit(n, unit):
    item = next(item for item in examples(n) if item.unit == unit)
    _verified(item.question, *item.work)
    work = list(item.work)
    if unit == 'm2-s2-similarity':
        work[0] += 'cm'
        step = 1
    elif unit == 'm3-s2-trigonometry':
        opposite, _, hypotenuse = work[0].split('=')[-1].split(':')
        work[1] = f'sin A={opposite}cm/{hypotenuse}m'
        step = 2
    else:
        angle = item.question.split('∠AOB=')[1].split('°')[0]
        work[1] = work[1].replace('∠AOB', f'{angle}cm')
        step = 2
    _assert_rejected(_submit(item.question, *work), step)


@pytest.mark.parametrize(('target', 'work', 'error'), [
    (TRIANGLE, ('BC²=41²-9²=1600cm', 'BC=40cm'), 1),
    (TRIANGLE, ('1681-81=1600cm', 'BC=40cm'), 1),
    (TRIANGLE, ('BC²=1681-81=1600', 'BC=20cm*2cm'), 2),
    (TRIANGLE, ('BC²=1681-81=1600', 'BC=√(1600cm)'), 2),
    (TRIG, (RATIO, 'sin A=7cm²/25cm'), 2),
    (TRIG, (RATIO, 'sin A=7cm/25m'), 2),
    (TRIG, (RATIO, 'sin A=7cm/25cm=7/25cm'), 2),
    (CIRCLE, ('∠OAP=90°', '∠APB=180°-118cm=62°'), 2),
    (CIRCLE, ('∠OAP=90°', '∠APB=32cm+30cm'), 2),
    (CIRCLE, ('∠OAP=90°', '∠APB=62°*1cm'), 2),
    (LINE, ('180°-68°=112°', '56°×2°'), 2),
    (LINE, ('180°-68°=112°', '224°÷2°'), 2),
])
def test_correct_numeric_value_cannot_mask_a_dimension_error(target, work, error):
    _assert_rejected(_submit(target, *work), error)


@pytest.mark.parametrize(('target', 'work'), [
    (TRIANGLE, ('BC²=41²-9²=1600cm²', 'BC=400mm')),
    (TRIANGLE, ('BC²=1600cm²=41²-9²', 'BC=√(1600cm²)')),
    (TRIANGLE, ('41²-9²=1600cm²=BC²', 'BC=20cm*2')),
    (TRIG, (RATIO, 'sin A=7cm/25cm')),
    (TRIG, (RATIO, 'sin A=7cm/0.25m')),
    (TRIG, (RATIO, 'sin A=0.07m/25cm')),
    (TRIG, ('대변:밑변:빗변=7cm:240mm:0.25m', 'sin A=7/25')),
    (CIRCLE, ('∠OAP=90°', '∠APB=180°-118°=62°')),
    (ARC, ('41°×2=82°', '82°')),
    (LINE, ('180°-68°=112°', '112°')),
    (LINE, ('180°-68°=112°', '56°×2')),
    (LEGS, ('12²+5²=169cm²', '13cm')),
    (ISOSCELES, ('∠F+∠E=180°-52°=128°', '∠F=128°÷2=64°')),
    ('정팔각형의 한 내각의 크기를 구하시오.', ('180°×(8-2)=1080°', '1080°÷8=135°', '135°')),
    ('다음 식의 값을 구하시오. cos 60° + sin 30°', ('1/2+1/2', '1')),
])
def test_equivalent_work_and_explicit_unit_conversions(target, work):
    _verified(target, *work)


@pytest.mark.parametrize(('target', 'work'), [
    (ARC, ('82°',)),
    (LINE, ('110°+2°=112°', '112°')),
    (LEGS, ('100+69=169', '13cm')),
    (ISOSCELES, ('∠F+∠E=128°', '∠F=64°')),
    (ISOSCELES, ('∠F+∠F=128°', '∠F=128°÷2=64°')),
])
def test_answer_or_unrelated_arithmetic_does_not_prove_the_relation(target, work):
    result = _submit(target, *work)
    assert not result['state']['independent_verified'] and not result['state']['solved']


@pytest.mark.parametrize('target', [
    ARC.replace('같은 호 CD', '같은 호 CE'),
    ARC.replace('41°', '180°'),
    LINE.replace('두 직선', '두 선분'),
    LEGS.replace('12cm', '12m'),
])
def test_missing_or_inconsistent_givens_do_not_activate_a_rule(target):
    assert prepare_geometry(target)[0] is None

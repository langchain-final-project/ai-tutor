from collections import Counter
from pathlib import Path

import pytest

from app.tutor.geometry_exact import spelling
from app.tutor.geometry_problem import prepare_geometry, read_geometry
from app.tutor.geometry_trig import TRIG_FROM_RATIO, TRIG_GIVEN_RATIO, TRIG_RATIO, TRIG_SPECIAL_LENGTH, TRIG_SPECIAL_VALUES
from app.tutor.learning_catalog import load_catalog


def _assess(problem, *work):
    resolved = set()
    return [problem.check_step(line, resolved, require_reasoning=True) for line in work]


def test_trig_from_a_given_ratio_requires_grounded_steps():
    problem, clarification = prepare_geometry('tan A=4/3이고 0°<A<90°일 때, sin A의 값을 구하여라.')
    assert clarification is None and problem.type_code == TRIG_FROM_RATIO
    assert _assess(problem, '4/5')[0][:3] == (True, False, 'trig_reasoning_required')
    assert _assess(problem, 'sin A=cos A=4/5')[0][0] is False
    assert not _assess(problem, '대변:밑변:빗변=3:4:5')[0][0]
    assert _assess(problem, '대변:밑변:빗변=8:6:10', 'sin A=4/5')[-1][:2] == (True, True)
    assert _assess(problem, 'cos A^2=1/(1+(4/3)^2)', 'sin A=cos A*tan A=4/5')[-1][:2] == (True, True)


def test_trig_from_a_given_ratio_accepts_valid_alternative_and_exact_complement():
    problem, _ = prepare_geometry('sin A=12/13이고 A는 예각일 때, cos A × tan A의 값을 구하여라.')
    assert _assess(problem, 'cos A×tan A=sin A=12/13')[-1][:2] == (True, True)
    body = r'$\angle C=90^\circ$인 직각삼각형 ABC에서 $\sin B=\frac{5}{13}$일 때, $\tan(90^\circ-B)$의 값을 구하여라.'
    problem, clarification = prepare_geometry(body)
    assert clarification is None and problem.type_code == TRIG_FROM_RATIO
    assert _assess(problem, 'cos B²=1-sin B²', 'tan B=sin B/cos B', 'tan(90°-B)=12/5')[-1][:2] == (True, True)
    complement, _ = prepare_geometry('직각삼각형 ABC에서 ∠C=90°이고 sin A=3/5이다. cos B의 값을 구하여라.')
    assert not _assess(complement, 'cos B=3/5')[-1][1]
    assert _assess(complement, 'cos B=sin A=3/5')[-1][:2] == (True, True)
    from_cosine, _ = prepare_geometry('A는 예각이고 cos A=4/5일 때, tan A의 값을 구하여라.')
    assert _assess(from_cosine, 'tan A=√(1/(cos A)^2-1)=3/4')[-1][:2] == (True, True)


@pytest.mark.parametrize('notes', ('', '∠B=90°인지 확인해 주세요.', '∠B=90°, ∠B=85°.', '∠B=90°, ∠A=30°.'))
def test_trig_from_a_given_ratio_does_not_fill_missing_or_conflicting_conditions(notes):
    problem, clarification = prepare_geometry('다음 그림의 직각삼각형 ABC에서 sin A=3/5일 때, tan A의 값을 구하여라.', notes)
    assert problem is None and clarification


def test_trig_from_a_given_ratio_checks_acute_and_rejects_impossible_values():
    for given in ('sin A=3/2', 'sin A=-3/5', 'tan A=0', 'cos A=3/5은 아니다'):
        problem, clarification = prepare_geometry(f'{given}이고 A는 예각일 때, tan A의 값을 구하여라.')
        assert problem is None and clarification


def test_trig_from_a_given_ratio_reads_the_entire_affine_equation():
    for equation, answer in (('1+5sin A-3=0', '√21/5'), ('-5sin A+3=0', '4/5')):
        problem, clarification = prepare_geometry(f'A는 예각이고 {equation}이다. cos A의 값을 구하여라.')
        assert clarification is None and spelling(problem.expected[0]) == answer
    for equation in ('-5sin A-3=0', '0.5sin A-1=0'):
        problem, clarification = prepare_geometry(f'A는 예각이고 {equation}이다. cos A의 값을 구하여라.')
        assert problem is None and clarification


def test_trig_from_a_given_ratio_does_not_assume_acute_values_from_inexact_conditions():
    for condition in ('-80°<A<90°', 'A는 예각 또는 둔각', 'A는 예각이 아닌 각'):
        problem, clarification = prepare_geometry(f'{condition}이고 cos A=4/5일 때, sin A의 값을 구하여라.')
        assert problem is None and clarification
    for body, notes in (
        ('A는 예각이다. sin A=3/5로 추정된다. cos A의 값을 구하여라.', ''),
        ('직각삼각형 ABC에서 sin A=3/5일 때, tan A의 값을 구하여라.', '∠C=90°, AB=BC.'),
    ):
        problem, clarification = prepare_geometry(body, notes)
        assert problem is None and clarification


def test_trig_side_ratio_needs_compatible_length_units():
    problem, _ = prepare_geometry('A는 예각이고 sin A=3/5일 때, cos A의 값을 구하여라.')
    for wrong in ('대변:밑변:빗변=3cm:4mm:5m', '대변:밑변:빗변=3°:4°:5°'):
        assert _assess(problem, wrong)[0][:3] == (False, False, 'trig_wrong_unit')
    assert _assess(problem, '대변:밑변:빗변=3cm:4cm:5cm', 'cos A=4/5')[-1][:2] == (True, True)


def test_trig_bank_figures_have_distinct_originals_per_type():
    items, error = load_catalog()
    assert error is None
    counts = {TRIG_RATIO: 5, TRIG_GIVEN_RATIO: 5, TRIG_SPECIAL_VALUES: 5, TRIG_SPECIAL_LENGTH: 7}
    trig = [item for item in items if item['type_code'] in counts]
    assert Counter(item['type_code'] for item in trig) == counts
    assert len({item['source_id'] for item in trig}) == len({read_geometry(item['target_text']).key for item in trig}) == len(trig)


def test_trig_unseen_photo_needs_right_angle_and_checks_opposite_side():
    assert (Path(__file__).with_name('fixtures') / 'geometry_photos' / 'M3_2_05_00044_13949.png').is_file()
    body = '다음 그림의 직각삼각형 ABC에서 sin A × cos A의 값을 구하여라.'
    assert prepare_geometry(body, 'AB=15 cm, BC=8 cm')[0] is None
    assert prepare_geometry(body, '∠B=90°, ∠C=90°, AB=15 cm, BC=8 cm')[0] is None
    problem, clarification = prepare_geometry(body, '∠ABC=90°, AB=15 cm, BC=8 cm')
    assert clarification is None
    assert problem.type_code == TRIG_RATIO
    assert _assess(problem, 'sin A=AB/AC=15/17', 'sin A×cos A=120/289')[0][:3] == (False, False, 'trig_wrong_ratio')
    assert _assess(problem, '120/289') == [(True, False, 'trig_reasoning_required', problem.instruction)]
    assert _assess(problem, '99+21=120', '120/289')[-1][:3] == (True, False, 'trig_reasoning_required')
    checked = _assess(problem, 'AC²=15²+8²', 'sin A=BC/AC=8/17', 'cos A=AB/AC=15/17', 'sin A×cos A=120/289')
    assert all(result[0] for result in checked)
    assert checked[-1][1]


def test_equal_legs_do_not_mask_wrong_assignment_of_sine_numerator():
    problem, clarification = prepare_geometry('직각삼각형 ABC에서 sin A의 값을 구하여라.', '∠C=90°, AC=1, BC=1.')
    assert clarification is None
    assert _assess(problem, 'sin A=AC/AB=√2/2')[0][:3] == (False, False, 'trig_wrong_ratio')
    assert _assess(problem, 'sin A=(AC*1)/AB=√2/2')[0][:3] == (False, False, 'trig_wrong_ratio')
    assert _assess(problem, 'sin A=√2/2+0')[0][:3] == (True, False, 'trig_reasoning_required')
    assert _assess(problem, 'sin A=√2/2 cm')[0][:3] == (False, False, 'trig_wrong_unit')
    assert problem.check_step('sin A=sin A*1', set())[:2] == (True, False)
    assert _assess(problem, 'sin A=BC/AB=√2/2')[-1][:2] == (True, True)


def test_given_sine_and_special_angle_keep_radical_length_exact():
    body = '직각삼각형 ABC에서 BC=6, sin B=√5/3일 때, AB의 길이를 구하여라.'
    problem, clarification = prepare_geometry(body, '∠C=90°')
    assert clarification is None
    assert problem.type_code == TRIG_GIVEN_RATIO
    assert _assess(problem, 'cos B=BC/AB=2/3', 'AB=9')[-1][:2] == (True, True)
    problem, clarification = prepare_geometry('직각삼각형 ABC에서 x, y의 값을 각각 구하여라.',
                                             '∠C=90°, ∠B=60°, AB=8, AC=x, BC=y.')
    assert clarification is None
    assert problem.type_code == TRIG_SPECIAL_LENGTH
    assert _assess(problem, 'sin B=AC/AB=√3/2', 'cos B=BC/AB=1/2', 'x=4√3, y=4')[-1][:2] == (True, True)
    assert _assess(problem, 'sin B=AC/AB=√3/2', 'x=4√3, y=4')[-1][:3] == (
        True, False, 'trig_reasoning_required')
    assert _assess(problem, 'sin B=AC/AB=√3/2', 'x=6.928203, y=4')[-1][0] is False


def test_special_angle_calculation_and_unreadable_math():
    problem, clarification = prepare_geometry(r'\sin 30^\circ+\cos 60^\circ의 값을 구하여라.')
    assert clarification is None
    assert problem.type_code == TRIG_SPECIAL_VALUES
    assert _assess(problem, 'sin 30°+cos 60°=1/2+1/2=1')[-1][:2] == (True, True)
    assert _assess(problem, 'tan 45°=1', '1')[-1][:3] == (True, False, 'trig_reasoning_required')
    assert _assess(problem, 'sin 30°=√3/2', '1')[0][0] is False
    with pytest.raises(ValueError):
        _assess(problem, 'sin 30°=(1/2')

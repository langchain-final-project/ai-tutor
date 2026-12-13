"""Verify the complete text-only tutoring turn, including independent credit."""

import pytest

from app.tutor.geometry_problem import prepare_geometry
from app.tutor.session_service import initial_state, run_turn
from test_verifier_normalization import AREA, RADIUS, VOLUME


PRISM = VOLUME.replace('20cm²', '4cm²')
RADIUS_WORK = ('AO=BO=CO', 'AO+CO+AC=30')
NO_SCALE_PRISM = '밑넓이가 20이고 높이가 4인 각기둥의 부피를 구하여라.'
NO_SCALE_CIRCLE = '반지름의 길이가 4인 원의 넓이를 구하여라.'
DIAGONALS = '십삼각형의 대각선의 개수를 구하시오.'
EXTERIOR = '정십오각형의 한 외각의 크기를 구하시오.'


class NoModel:
    def generate(self, *args, **kwargs):
        pytest.fail('A locally verifiable geometry submission must not require a model')


def _submit(target, *lines, mode='independent'):
    problem = dict(id=1, input_version_number=1, input_kind='text', subject='mathematics',
                   target_text=target, source_text=target, target_confirmed=True, attempt_mode=mode)
    request = dict(intent='submit', student_text='', steps=[
        dict(id=f's{index}', state='active', text=line) for index, line in enumerate(lines, 1)
    ])
    return run_turn(problem, initial_state(), [], request, model_client=NoModel(), visual_client=NoModel())


def _assert_rejected(turn, step):
    result = turn['response']['verification']
    assert result['judgement'] == 'incorrect'
    assert result['first_error_step_id'] == f's{step}'
    assert not turn['state']['solved']
    assert not turn['state']['independent_verified']


@pytest.mark.parametrize(('target', 'lines', 'step'), [
    (DIAGONALS, ('13×(13-3)/2=65°', '65개'), 1),
    (DIAGONALS, ('13×(13-3)/2=65', '65cm²'), 2),
    (DIAGONALS, ('13×(13-3)/2=65', '65cm'), 2),
    (DIAGONALS, ('n=13°', '13×(13-3)/2=65개'), 1),
    (EXTERIOR, ('360/15=24°', '24개'), 2),
    (EXTERIOR, ('360/15=24개=24°',), 1),
])
def test_polygon_counts_and_angles_are_not_interchangeable(target, lines, step):
    _assert_rejected(_submit(target, *lines), step)


@pytest.mark.parametrize(('target', 'formula', 'answer'), [
    (DIAGONALS, '13×(13-3)/2', '65개'),
    (EXTERIOR, '360/15', '24°'),
])
def test_exact_formula_on_previous_line_is_evidence_but_a_number_alone_is_not(target, formula, answer):
    assert not _submit(target, answer)['state']['independent_verified']
    assert _submit(target, formula, answer)['state']['independent_verified']


@pytest.mark.parametrize('wrong', [
    'S=12π°+3π°', 'S=15π°+0', 'S=15πcm²+0°', 'S=12π°+3πcm²', 'r=t-144',
    'S=(12π°+3π°)/1°', 'S=15πcm²+0°/1°',
])
def test_angle_terms_cannot_become_area_or_length_after_a_correct_step(wrong):
    _assert_rejected(_submit(AREA, 'S=π*6^2*150/360', wrong), 2)


@pytest.mark.parametrize('wrong', [
    'AO*2cm=16cm', 'AO/8cm=1cm', '(AO+CO)*1cm=16cm', '답 4cm*2cm', 'AO=AO*1cm=8cm',
])
def test_length_factors_are_checked_before_units_are_removed(wrong):
    _assert_rejected(_submit(RADIUS, *RADIUS_WORK, wrong, 'OB=8cm'), 3)


@pytest.mark.parametrize('wrong', [
    '밑넓이*밑넓이', '높이*높이', 'h^2', 'B*4cm²', 'B*h+0*B', '(B+h)*2',
])
def test_valid_setup_and_result_do_not_excuse_an_invalid_intermediate(wrong):
    _assert_rejected(_submit(PRISM, f'V=밑넓이*높이={wrong}=16cm³'), 1)


@pytest.mark.parametrize(('target', 'line'), [
    (AREA, 'S=12π°+3π°'), (RADIUS, 'AO*2cm=16cm'), (PRISM, 'V=B*B=16cm³'),
])
def test_practice_submissions_also_require_consistent_dimensions(target, line):
    _assert_rejected(_submit(target, line, mode='practice'), 1)


@pytest.mark.parametrize(('target', 'lines'), [
    (AREA, ('S=π*6^2*150°/360°=1500πmm²',)),
    (AREA, ('S=π*6^2*150/360°',)),
    (AREA, ('S=π*(6cm)^2*150/360°',)),
    (AREA, ('S=π*6cm*6*150/360',)),
    (AREA, ('S=π*r^2*t/360', 'S=12πcm²+3πcm²')),
    ('호의 길이가 16cm이고 반지름의 길이가 10cm인 부채꼴의 넓이를 구하여라.', ('S=r*16/2=80cm²',)),
    (RADIUS, (*RADIUS_WORK, 'AO*2=16cm', 'OB=80mm')),
    (RADIUS, (*RADIUS_WORK, 'AO/8cm=1', 'AO/(8)cm=1', 'OB=80mm')),
    (RADIUS, ('x=AO=CO=BO', '30=2x+14cm', 'OB=8cm')),
    (PRISM, ('V=밑넓이*높이=4cm²*4cm=16cm³',)),
    (PRISM, ('V=(4*밑넓이)=16mL',)),
    (PRISM, ('V=4h=16cm³',)),
    (PRISM, ('V=4cm²*4=16cm³',)),
    (PRISM, ('V=4cm*4=16cm³',)),
    (VOLUME, ('V=20cm²*4=80cm³',)),
    (VOLUME, ('V=20*4cm=80cm³',)),
    (VOLUME, ('V=20cm²*0.04m=80cm³',)),
    (NO_SCALE_PRISM, ('V=20cm²*40mm=80cm³',)),
    (NO_SCALE_CIRCLE, ('S=π*4^2=16πcm²', 'S=1600πmm²')),
    (RADIUS.replace('cm', ''), ('AO=BO=CO', 'AO+CO+AC=30cm', 'OB=80mm')),
])
def test_consistent_units_ratios_and_partial_substitutions_preserve_independent_credit(target, lines):
    turn = _submit(target, *lines)
    checked = turn['response']['verification']
    assert (checked['judgement'], checked['completion']) == ('correct', 'complete')
    assert turn['state']['solved'] and turn['state']['independent_verified']


@pytest.mark.parametrize(('target', 'lines'), [
    (VOLUME, ('V=20cm³*4=80cm³',)),
    (VOLUME, ('V=20cm*4=80cm³',)),
    (NO_SCALE_PRISM, ('V=20cm²*4m=80cm³',)),
    (NO_SCALE_PRISM, ('V=20cm²*4mm=80cm³',)),
    (NO_SCALE_CIRCLE, ('S=π*4^2=16πcm²', 'S=16πm²')),
    (RADIUS.replace('cm', ''), ('AO=BO=CO', 'AO+CO+AC=30cm', 'OB=8m')),
])
def test_partial_and_mixed_units_cannot_change_scale_or_quantity(target, lines):
    _assert_rejected(_submit(target, *lines), len(lines))


@pytest.mark.parametrize(('target', 'line'), [
    (NO_SCALE_PRISM, 'V=20mm²*4cm=80m³'),  # conversion exceeds the arithmetic bound
    (RADIUS, 'OB=8cm+0mm'),  # mixed-unit sum is outside this verifier's scope
])
def test_ambiguous_or_out_of_range_conversions_are_deferred(target, line):
    turn = _submit(target, line)
    assert turn['response']['verification']['judgement'] == 'undetermined'
    assert not turn['state']['solved'] and not turn['state']['independent_verified']


@pytest.mark.parametrize(('target', 'wrong', 'correct'), [
    (NO_SCALE_CIRCLE, 'S=100πm²', 'S=π*4^2=16πcm²'),
    (NO_SCALE_PRISM, 'V=16m³', 'V=20cm²*4=80cm³'),
    (RADIUS.replace('cm', ''), 'OB=9m', 'OB=8cm'),
])
def test_rejected_step_cannot_establish_the_solution_scale(target, wrong, correct):
    problem, _ = prepare_geometry(target)
    resolved = set()
    assert not problem.check_step(wrong, resolved)[0]
    assert not resolved
    assert problem.check_step(correct, resolved)[:2] == (True, True)

"""Regression checks on the public verification and independent tutoring paths."""

import pytest

from app.tutor.geometry_properties import prepare_properties
from app.tutor.measurement_units import normalize_measurements
from app.tutor.session_service import initial_state, run_turn
from app.tutor.step_verifier import STRUCTURED_REASONING_PROFILE, verify
from test_step_verifier import problem, work
from test_tutor_policy import Model, request
from test_verifier_normalization import AREA, RADIUS, VOLUME


PARALLELOGRAM = '평행사변형 ABCD에서 AB=11cm이고 ∠A=11°이다. CD의 길이를 구하여라.'
GRAPH = '정비례 관계 y=-3x의 그래프를 그려라.'
CALCULATION = 'x=1일 때 y=-3*1'
DRAWING = '@drawing {"points":[["0","0"],["2/3","-2"]]}'


def _verify(target, *lines, independent=True):
    return verify(problem(target, profile=STRUCTURED_REASONING_PROFILE), work(*lines),
                  require_reasoning=independent)


def _independent_turn(*lines):
    value = dict(target_text=PARALLELOGRAM, source_text=PARALLELOGRAM, target_confirmed=True,
                 subject='mathematics', input_kind='text', attempt_mode='independent')
    return run_turn(value, initial_state(), [], request('submit', *lines), model_client=Model())


@pytest.mark.parametrize('error', [
    '∠A=CD', 'x=∠A', '∠x=11°', 'x=11°', 'AB=∠DAB=11', 'x+∠A=22', 'CD+∠A-∠A=11',
])
def test_equal_numbers_do_not_make_lengths_and_angles_interchangeable(error):
    turn = _independent_turn('x=CD', error, 'AB=CD', 'x=11', 'CD=11cm')
    checked = turn['response']['verification']
    assert checked['judgement'] == 'incorrect'
    assert checked['first_error_step_id'] == checked['steps'][1]['step_id']
    assert not turn['state']['solved'] and not turn['state']['independent_verified']


@pytest.mark.parametrize('answer', ['110mm', '0.11m', '1.1dm', '11센티미터'])
def test_an_angle_statement_can_coexist_with_a_separate_length_proof(answer):
    turn = _independent_turn('y=∠DAB', 'y=11°', 'x=CD', 'AB=CD', f'x={answer}')
    assert turn['state']['independent_verified']


def test_givens_keep_symbol_kinds_and_cannot_equate_different_quantities():
    target = PARALLELOGRAM.replace('AB=11cm', 'AB=11cm, CD=x')
    checked = _verify(target, 'x=∠A', 'AB=CD', 'CD=11cm')
    assert checked['first_error_step_id'] == 's1'
    conflict, _ = prepare_properties(target.replace('∠A=11°', '∠A=x°'))
    assert conflict is None


def test_transitive_aliases_keep_the_original_quantity():
    assert _verify(PARALLELOGRAM, 'x=CD', 'y=x', 'AB=CD', 'y=110mm')['completion'] == 'complete'
    checked = _verify(PARALLELOGRAM, 'x=∠A', 'y=x', 'y=11cm', 'AB=CD', 'CD=11cm')
    assert checked['first_error_step_id'] == 's3'
    assert checked['steps'][2]['reason_code'] == 'geometry_properties_wrong_unit'


def test_invalid_declaration_cannot_grant_evidence_or_leak_to_next_attempt():
    current, _ = prepare_properties(RADIUS)
    resolved = set()
    assert not current.check_step('x=AO=CO=AC', resolved)[0]
    assert not resolved
    assert _verify(RADIUS, 'x=8', 'OB=8cm')['judgement'] == 'undetermined'
    assert _verify(RADIUS, 'AO=BO=CO', 'AO+CO+AC=30', 'x=8')['judgement'] == 'undetermined'


@pytest.mark.parametrize('expression', [
    '11**100000', '11.__class__', 'abs(-11)', '11 if True else 0',
    '9' * 450 + '!', '1+' * 150 + '11', '1' * 50,
])
def test_unsupported_or_excessive_expressions_cannot_establish_a_proof(expression):
    checked = _verify(PARALLELOGRAM, 'AB=CD', 'CD=' + expression, 'CD=11cm')
    assert checked['judgement'] == 'undetermined'
    assert checked['earliest_unresolved_step_id'] == 's2'


@pytest.mark.parametrize('order', ['x=AO=CO=BO', 'AO=x=CO=BO', 'AO=CO=BO=x'])
def test_chain_definition_accepts_substitution_and_conversion(order):
    good = _verify(RADIUS, order, '30=2x+14', 'OB=80mm')
    assert (good['judgement'], good['completion']) == ('correct', 'complete')
    bad = _verify(RADIUS, order, '30=2x+15', 'OB=80mm')
    assert bad['first_error_step_id'] == 's2'


@pytest.mark.parametrize('steps', [
    ('AD=BC', '2AD+2AB=28', '28=2x+12'),
    ('2AD+2AB=28', 'AD=BC', '2x=28-12'),
    ('선분 AD의 길이를 x로 두면', 'AD=BC', '2x+12=28'),
    ('AD=BC', 'x를 AD의 길이라고 하자', '28=2x+12'),
])
def test_variable_binding_is_shared_across_geometry_topics(steps):
    target = '평행사변형 ABCD에서 AB=6cm이고 평행사변형 ABCD의 둘레가 28cm일 때 AD의 길이를 구하여라.'
    checked = _verify(target, *steps, 'x=8')
    assert (checked['judgement'], checked['completion']) == ('correct', 'complete')


@pytest.mark.parametrize('target,line', [
    (AREA, 'S=15π°'), (AREA, 'r=6cm²'), (AREA, 't=150cm'),
    (AREA, 'S=15πcm+0cm²'), (AREA, 'S=15πcm²*1cm²'),
    (VOLUME, 'V=80cm²+0cm³'), (VOLUME, 'V=20cm³*4cm³'),
    (VOLUME, '답80cm²'), (VOLUME, 'V=80cm²+0'), (AREA, 'S=15πcm+0'),
    (RADIUS, 'OB=4cm*2cm'),
    (VOLUME.replace('4cm', '1cm'), 'V=B=20'),
])
def test_scalar_dimension_must_match_the_named_quantity(target, line):
    assert _verify(target, line)['judgement'] == 'incorrect'


def test_dimensions_combine_when_multiplying_measurements():
    assert _verify(VOLUME, 'V=20cm²*4cm=80cm³')['completion'] == 'complete'


@pytest.mark.parametrize('amount', ['80㎖', '0.8dL', '8센티리터', '80000㎕', '0.00008kL'])
def test_capacity_and_cubic_units_keep_exact_scale(amount):
    assert _verify(VOLUME, 'V=' + amount, independent=False)['completion'] == 'complete'
    assert normalize_measurements(amount, 'cm³') == '80cm^3'
    assert normalize_measurements('80cm³', 'dL') == '4/5dL'


@pytest.mark.parametrize('answer', ['S=1500*πmm²', 'S=(3/20)πdm²'])
def test_pi_coefficient_is_kept_exact_during_conversion(answer):
    assert _verify(AREA, answer, independent=False)['completion'] == 'complete'


@pytest.mark.parametrize('independent', [True, False])
@pytest.mark.parametrize('lines', [(DRAWING, CALCULATION), (CALCULATION, DRAWING)])
def test_drawing_and_calculation_are_order_independent_without_moving_rows(independent, lines):
    checked = _verify(GRAPH, *lines, independent=independent)
    assert (checked['judgement'], checked['completion']) == ('correct', 'complete')
    assert [row['text'] for row in checked['steps']] == list(lines)
    assert [row['step_id'] for row in checked['steps']] == ['s1', 's2']
    assert checked['steps'][lines.index(DRAWING)]['reason_code'] == 'drawing_complete'


def test_latest_graph_needs_complete_points_and_its_own_valid_work():
    assert _verify(GRAPH, DRAWING)['completion'] == 'incomplete'
    assert _verify(GRAPH, CALCULATION)['completion'] == 'incomplete'
    partial = '@drawing {"points":[["0","0"]]}'
    assert _verify(GRAPH, DRAWING, partial, CALCULATION)['completion'] == 'incomplete'
    assert _verify(GRAPH, DRAWING, 'x=1, y=3')['first_error_step_id'] == 's2'
    steps = work(DRAWING, CALCULATION)
    steps['steps'][1]['state'] = 'deleted'
    p = problem(GRAPH, profile=STRUCTURED_REASONING_PROFILE)
    assert verify(p, steps, require_reasoning=True)['completion'] == 'incomplete'
    steps['steps'][1]['state'] = 'uncertain'
    assert verify(p, steps, require_reasoning=True)['judgement'] == 'undetermined'

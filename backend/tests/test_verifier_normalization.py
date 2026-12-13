"""Common student-notation handling, through the same verification path as submit."""

import pytest

from app.tutor.geometry_problem import prepare_geometry
from app.tutor.learning_profile import resolve_learning_profile
from app.tutor.measurement_units import normalize_measurements
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import _evidence
from app.tutor.step_verifier import normalize_work_statement


RADIUS = '점 O는 삼각형 ABC의 외심이다. AC=14cm이고 삼각형 AOC의 둘레는 30cm일 때 OB의 길이를 구하여라.'
AREA = '반지름의 길이는 6cm이고 중심각의 크기는 150°인 부채꼴의 넓이를 구하여라.'
VOLUME = '밑넓이 20cm², 높이가 4cm인 각기둥의 부피를 구하여라.'
ABS = '다음 수 중 절댓값이 가장 큰 수와 가장 작은 수의 합을 구해 보세요. -2.4, 1/2, -4, -2, 3'


def verify(target, *lines):
    problem = {'target_text': target, 'subject': 'mathematics', 'target_confirmed': True}
    steps = [{'id': str(i), 'text': line, 'state': 'active'} for i, line in enumerate(lines, 1)]
    request = {'intent': 'submit', 'steps': steps}
    result = _evidence({'problem': problem, 'state': {}, 'request': request})['observation']['verification']
    assert [step['text'] for step in steps] == list(lines)
    return result


@pytest.mark.parametrize(('target', 'answer'), [
    (RADIUS, '그러므로 OB의 길이는 80밀리미터입니다.'),
    (RADIUS, r'OB=\frac{2}{25}\mathrm{m}'),
    (RADIUS, 'OB=0.08m=8cm=80mm'),
    (AREA, '넓이는 15π제곱센티미터입니다.'),
    (AREA, 'S=1500πmm²'),
    (AREA, 'S=0.0015πm²'),
    (VOLUME, 'V=0.00008m³'),
    (VOLUME, '부피는 80세제곱센티미터입니다.'),
    (VOLUME, 'V=0.08L'),
    (VOLUME, 'V=80mL'),
    (VOLUME, 'V=80000mm³'),
])
def test_equivalent_measurements(target, answer):
    result = verify(target, answer)
    assert (result['judgement'], result['completion']) == ('correct', 'complete')


@pytest.mark.parametrize(('target', 'answer'), [
    (RADIUS, 'OB=8mm'), (RADIUS, 'OB=80mm²'), (RADIUS, 'OB=8cm=8mm'),
    (AREA, 'S=15πcm=15πcm²'), (AREA, 'S=15πcm³'), (AREA, 'S=150πmm²'),
    (VOLUME, 'V=80cm²'), (VOLUME, 'V=80L'),
])
def test_known_wrong_dimension_or_value(target, answer):
    assert verify(target, answer)['judgement'] == 'incorrect'


@pytest.mark.parametrize(('target', 'answer'), [
    (RADIUS, 'OB=8inch'), (RADIUS, 'OB=8 0mm'), (RADIUS, 'OB=8cm+0mm'),
    ('2x+1=7', 'x=3일 수도 있습니다.'),
])
def test_unsupported_or_ambiguous_work_is_not_an_error(target, answer):
    result = verify(target, answer)
    assert result['judgement'] == 'undetermined'
    assert result['first_error_step_id'] is None


def test_conversion_is_exact_and_does_not_supply_reasoning():
    assert normalize_measurements('1/3m²', 'cm²') == '10000/3cm^2'
    assert normalize_measurements('1m³', 'mm³') == '1000000000mm^3'
    assert normalize_measurements('1π㎠', 'mm²') == '100πmm^2'
    assert normalize_measurements('8mm', '') == '8mm'
    problem, _ = prepare_geometry(RADIUS)
    assert problem.check_step('OB=80mm', set(), require_reasoning=True)[:2] == (True, False)


@pytest.mark.parametrize(('target', 'work'), [
    (RADIUS, ['AO+OC+AC=30', 'CO=AO=BO', '16=y+y', 'y=8', 'OB=0.08m']),
    (RADIUS, ['x=AO=CO=BO', '30=2x+14', 'OB=8cm']),
    (RADIUS, ['AO=BO=CO', 'AO+CO+AC=30', '30-14=2x', 'x는 8입니다.', 'OB=8cm']),
    ('2x+1=7', ['2x=6', '따라서 x의 값은 3입니다.']),
    ('2x+1=7', ['6=2x', '3=x']),
    (ABS, ['절댓값의 크기는 1/2 < 2 < 2.4 < 3 < 4', '따라서 1/2+(-4) = -3.5입니다.']),
])
def test_alternative_order_preserves_all_steps(target, work):
    result = verify(target, *work)
    assert result['completion'] == 'complete'
    assert [step['judgement'] for step in result['steps']] == ['correct'] * len(work)


def test_correct_final_result_does_not_hide_bad_work():
    result = verify(RADIUS, 'x=AO=CO=BO', '30=2x+15', 'OB=80mm')
    assert result['first_error_step_id'] == '2'
    result = verify(ABS, '절댓값의 크기는 1/2 < 2.4 < 2 < 3 < 4', '1/2+(-4)=-3.5')
    assert result['first_error_step_id'] == '1'


@pytest.mark.parametrize('final', ['답: x=7', '정답은 x=7입니다.', '따라서 답은 x는 7이다.'])
def test_explicit_root_list_must_be_complete_but_one_intermediate_root_can_be_correct(final):
    target = '다음 이차방정식을 제곱근을 이용하여 풀어라. 2(x-4)^2=18'
    draft = verify(target, '(x-4)^2=9', 'x=7')
    assert (draft['judgement'], draft['completion']) == ('correct', 'incomplete')
    declared = verify(target, '(x-4)^2=9', final)
    assert declared['first_error_step_id'] == '2'
    assert declared['steps'][1]['reason_code'] == 'quadratic_method_missing_root'
    assert verify(target, '(x-4)^2=9', '답: x=1, x=7')['completion'] == 'complete'


@pytest.mark.parametrize('ending', ['을 풀면?', '을 풀면 ？'])
def test_single_linear_question_accepts_interrogative_without_discarding_extra_conditions(ending):
    equation = '0.3(x-5)-0.7(x-2)=0'
    text = '일차방정식 ' + equation + ending
    assert prepare_target(text).analysis['normalized_text'] == equation
    assert resolve_learning_profile({'target_text': text}).type_code == '7103049'
    assert verify(text, 'x=-1/4')['completion'] == 'complete'
    assert prepare_target(text + ' 단, x는 자연수이다.').analysis['status'] != 'single_equation'


@pytest.mark.parametrize('line', ['해이다', 'x절편은자연수이다', '②의문자차수는1이다', '각x에대응하는y는하나이다'])
def test_natural_language_predicates_are_evidence(line):
    assert normalize_work_statement(line) == line

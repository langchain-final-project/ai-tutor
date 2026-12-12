"""Replay a complete handwritten solution without GPU, paid models or DB writes."""

from copy import deepcopy
from fractions import Fraction

import pytest

from app.tutor.problem_target import analyze_target
from app.tutor.session_service import run_turn
from app.tutor.step_verifier import _equation
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING, visual_context


BODY = '08 다음 방정식을 풀어라.\n' + r'\(x+\frac{x+\frac{x}{2}}{2}=6x-4\)'
WRONG = ['2x + x + x/2 = 12x - 8', '4x + 2x + x = 24x - 8',
         '7x - 24x = -8', '-17x = -8', 'x = 8/17']
CORRECT = ['2x + x + x/2 = 12x - 8', '4x + 2x + x = 24x - 16',
           '7x - 24x = -16', '-17x = -16', 'x = 16/17']


class Model:
    def __init__(self):
        self.calls = []

    def generate(self, problem, context, action):
        self.calls.append((action, deepcopy(context)))
        return {'message': '양변에 같은 수를 곱할 때 상수항에도 곱했는지 확인해 볼까요?',
                'model': 'test-only', 'usage': {}}


def problem():
    return {'id': 1, 'subject': 'mathematics', 'input_kind': 'photo', 'target_confirmed': True,
            'input_version_number': 1, 'source_text': BODY, 'target_text': BODY,
            # Frozen sessions created before the fix can contain this stale hint.
            'visual_context': {'kind': '그림·표', 'confirmed_conditions': ''}}


def request(lines, intent='submit'):
    return {'intent': intent, 'student_text': '', 'work_input_mode': 'handwriting',
            'steps': [{'id': f's{i}', 'text': line, 'state': 'active'} for i, line in enumerate(lines, 1)]}


@pytest.mark.parametrize('macro', ['frac', 'dfrac', 'tfrac'])
def test_nested_fraction_target_preserves_grouping_and_exact_solution(macro):
    body = BODY.replace('frac', macro)
    analysis = analyze_target(body)
    assert analysis['status'] == 'single_equation'
    assert _equation(analysis['normalized_text'], 'x')['root'] == Fraction(16, 17)


def test_numeric_nested_denominator_is_parenthesized_instead_of_reassociating_division():
    analysis = analyze_target('다음 방정식을 풀어라. ' + r'\(x+\frac{x}{2+\frac{1}{2}}=7\)')
    assert analysis['status'] == 'single_equation'
    assert _equation(analysis['normalized_text'], 'x')['root'] == 5


def test_whole_wrong_notebook_points_to_first_error_and_renders_a_hint():
    p, payload, model = problem(), request(WRONG), Model()
    before = deepcopy(payload)
    result = run_turn(p, {}, [], payload, model_client=model)
    response = result['response']
    assert response['action'] == 'retry'
    assert response['verification']['first_error_step_id'] == 's2'
    assert response['verification']['valid_prefix_until_step_id'] == 's1'
    assert not result['state']['assisted'] and not model.calls
    hinted = run_turn(p, result['state'], [], request([], intent='hint'), model_client=model)
    response = hinted['response']
    assert response['action'] == 'error_hint'
    assert response['reason'] == 'verified_error'
    assert response['guidance']['kind'] == 'hint'
    assert response['verification']['first_error_step_id'] == 's2'
    assert response['verification']['valid_prefix_until_step_id'] == 's1'
    assert not result['state']['solved']
    assert response['source'] == 'verified_error_hint'
    assert '2배' in response['message'] and '오른쪽 상수항' in response['message']
    assert response['evidence']['step_id'] == 's2'
    assert not model.calls  # This exact arithmetic comparison needs no available LLM server.
    assert payload == before  # Neither the parser nor feedback repairs student work.


def test_corrected_whole_notebook_completes_existing_session_without_extra_hint_calls():
    p, model = problem(), Model()
    wrong = run_turn(p, {}, [], request(WRONG), model_client=model)
    calls = len(model.calls)
    fixed = run_turn(p, wrong['state'], [], request(CORRECT), model_client=model)
    assert fixed['response']['action'] == 'complete'
    assert fixed['response']['verification']['judgement'] == 'correct'
    assert fixed['state']['solved']
    assert len(model.calls) == calls


def test_uncertain_handwriting_and_independent_mode_keep_their_existing_boundaries():
    p, model = problem(), Model()
    payload = request(CORRECT)
    payload['steps'][1]['state'] = 'uncertain'
    uncertain = run_turn(p, {}, [], payload, model_client=model)
    assert uncertain['response']['action'] == 'ask_confirmation'
    assert uncertain['response']['reason'] != 'visual_conditions_missing'
    assert not uncertain['state']['solved']
    assessment = run_turn({**p, 'attempt_mode': 'independent'}, {}, [], request(WRONG), model_client=model)
    assert assessment['response']['verification']['first_error_step_id'] == 's2'
    assert assessment['response']['guidance']['kind'] == 'notice'
    assert not model.calls


@pytest.mark.parametrize('body', [r'\frac{x}{x+1}=2', r'\frac{x+\frac{x}{2}}{0}=6',
                                 r'1\frac{1}{2}x=3', r'\frac{x+\frac{x}{2}}{2=6'])
def test_unsupported_or_ambiguous_targets_are_not_promoted_to_linear_equations(body):
    assert analyze_target(body)['status'] != 'single_equation'


def text_submission():
    return {'input_kind': 'photo', 'layout_detection': {'layout': {'regions': [
        {'kind': 'figure'}, {'kind': 'table'}]}},
        'problem_package': {'vision_input_required': False, 'visual_content_assessment': {
            'content_type': 'text_only', 'vision_input_required': False}}}


def test_new_text_only_sessions_do_not_keep_false_layout_geometry_requirements():
    source = text_submission()
    assert visual_context(source, BODY) is None
    source['problem_package'] = {'visual_routing': {'status': 'ready', 'method': 'terra_container_routing', 'groups': []}}
    assert visual_context(source, BODY) is None


def test_real_diagram_references_reviewed_notes_and_conflicting_routes_are_preserved():
    source = text_submission()
    assert visual_context(source, '오른쪽 그림의 각을 구하시오.') is not None
    text = BODY + '\n' + VISUAL_CONDITIONS_HEADING + '\nAB=3'
    assert visual_context(source, text)['confirmed_conditions'] == 'AB=3'
    source['problem_package']['visual_routing'] = {'status': 'ready', 'groups': [{'kind': 'figure'}]}
    assert visual_context(source, '부피를 구하시오.') is not None

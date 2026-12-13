"""Unsupported text math can receive Terra hints without an Ollama dependency."""

from copy import deepcopy
import json
from time import time
from app.db.submissions import submission_connection
from test_tutor_policy import Model

import pytest

from app.tutor.session_model import TutorModelError
from app.tutor.session_service import _evidence, initial_state, run_turn
from app.tutor.text_fallback import configured_terra_timeout, needs_terra_text
from app.tutor.visual_service import public_state
from app.tutor.visual_solver import TerraTextSolver, TerraVisualSolver
from app.ocr.terra import MODEL
from test_tutor_api import tutor
from test_visual_tutor import result, request


QUESTION = r'''17
\[\frac{4}{k\times(k+1)\times(k+2)}
=\frac{2}{k\times(k+1)}-\frac{2}{(k+1)\times(k+2)}\]
를 이용하여 다음을 계산할 때, \(a\)의 값은?
\[\frac{4}{1\times2\times3}+\frac{4}{2\times3\times4}+\cdots
+\frac{4}{10\times11\times12}=\frac{1}{a}-\frac{1}{66}\]
① 1 ② 2 ③ 3 ④ 4 ⑤ 5'''


def problem():
    return {'target_text': QUESTION, 'source_text': QUESTION, 'target_input_text': QUESTION,
            'subject': 'mathematics', 'input_kind': 'photo', 'input_version_number': 1,
            'target_confirmed': True}


def text_result(context, *, complete=False):
    value = result(context)
    value['solution'].update(problem_summary='주어진 식을 이용한 분수의 합',
        solution_summary='주어진 차의 형태로 바꾸어 중간 항을 소거하면 a=1입니다.',
        final_answer='a=1', conditions=[
            {'id': 'c1', 'statement': '주어진 분수는 이웃한 두 분수의 차와 같다.',
             'source': 'text', 'image_id': None, 'bbox': None, 'uncertain': False, 'evidence': '본문의 첫 번째 등식'},
            {'id': 'c2', 'statement': '연속된 열 항의 합은 1/a-1/66이다.',
             'source': 'text', 'image_id': None, 'bbox': None, 'uncertain': False, 'evidence': '계산할 식의 마지막 등식'}],
        derived_conditions=[])
    for goal in value['solution']['goals']:
        goal.update(image_ids=[], condition_ids=['c1'])
    for row in value['review']['steps']:
        row.update(image_ids=[], condition_ids=['c1'])
    hints = ['주어진 등식에 k=1과 k=2를 각각 대입하면 어떤 두 분수의 차가 될까요?',
             '두 결과를 나란히 더해 보세요. 음수로 적힌 항과 다음 식의 양수 항 중 같은 것을 찾아볼까요?',
             '첫 두 식에서 같은 크기의 양수 항과 음수 항 하나씩에 표시해 보세요. 서로 더하면 얼마인가요?']
    message = hints[min(context.get('help_request_index', 1)-1, 2)]
    value['guidance'] = dict.fromkeys(value['guidance'], message)
    value['message'] = message
    value['classification'] = None
    if complete and value['review']['steps']:
        value['review'].update(judgement='correct', completion='complete', current_goal_id=None, next_goal_id=None)
        value['review']['steps'][-1]['role'] = 'final_answer'
    return value


class TextReview:
    def __init__(self):
        self.contexts = []
        self.fail = False

    def generate(self, value, context):
        self.contexts.append(deepcopy(context))
        if self.fail:
            raise TutorModelError('text provider unavailable')
        return {'result': text_result(context, complete=bool(context['has_work'])),
                'model': MODEL, 'source': 'terra_text_model', 'usage': {'input_tokens': 100, 'output_tokens': 50}}


def test_the_reported_problem_is_confirmed_but_outside_deterministic_tool_coverage():
    value = problem()
    observed = _evidence({'problem': value, 'state': initial_state(), 'request': request()})['observation']
    assert observed['problem_confirmed'] and not observed['problem_supported']
    assert not observed['tool_supported']
    assert needs_terra_text(value, observed)


@pytest.mark.parametrize('change', ['unconfirmed', 'selection', 'tool', 'supported_problem', 'missing_image', 'visual_question', 'uncertain_step', 'non_math'])
def test_terra_text_does_not_bypass_verification_or_required_input_confirmation(change):
    value = problem()
    observed = {'problem_confirmed': True, 'target_analysis': {'status': 'open_problem'},
                'verification': {'action': 'unsupported'}}
    if change == 'unconfirmed': observed['problem_confirmed'] = False
    if change == 'selection': observed['target_analysis']['status'] = 'selection_required'
    if change == 'tool': observed['tool_supported'] = True
    if change == 'supported_problem': observed['problem_supported'] = True
    if change == 'missing_image': value['visual_context'] = {'confirmed_conditions': ''}
    if change == 'visual_question': observed['visual_question'] = '그림을 확인해 주세요.'
    if change == 'uncertain_step': observed['verification']['action'] = 'ask_confirmation'
    if change == 'non_math': value['subject'] = 'science'
    assert not needs_terra_text(value, observed)


def test_default_route_calls_configured_solver_and_never_constructs_an_ollama_client(monkeypatch):
    monkeypatch.setenv('DIDGO_SOLVER_API_KEY', 'test-key')
    monkeypatch.setenv('DIDGO_SOLVER_ENABLED', '1')
    solver = TextReview()
    monkeypatch.setattr('app.tutor.visual_service.create_problem_solver', lambda **kwargs: solver)
    def no_ollama():
        raise AssertionError('Unsupported text must not depend on Ollama')
    monkeypatch.setattr('app.tutor.session_service.create_tutor_client', no_ollama)
    checked = run_turn(problem(), initial_state(), [], request())
    assert checked['response']['action'] == 'first_hint'
    assert checked['response']['source'] == 'terra_text_model'
    assert checked['response']['review_mode'] == 'text'
    assert checked['state']['hint_count'] == 1
    assert not checked['response']['tool_supported']
    assert 'a=1' not in json.dumps(checked['response'], ensure_ascii=False)
    assert 'visual_solution' not in public_state(checked['state'])


def test_first_hint_more_help_and_correct_work_complete_using_existing_ai_policy():
    solver = TextReview()
    first = run_turn(problem(), initial_state(), [], request(), text_client=solver)
    more = run_turn(problem(), first['state'], [], request('more_help'), text_client=solver)
    assert first['response']['message'] != more['response']['message']
    assert solver.contexts[-1]['previous_help']
    assert solver.contexts[-1]['previous_solution']
    assert more['state']['hint_count'] == 2
    work = [{'id': 'work', 'text': '합=1-1/66', 'state': 'active'},
            {'id': 'answer', 'text': 'a=1', 'state': 'active'}]
    completed = run_turn(problem(), more['state'], [], request('submit', work), text_client=solver)
    assert completed['response']['action'] == 'tutor_complete'
    assert completed['state']['visual_tutoring']['status'] == 'completed'
    assert not completed['state']['solved'] and not completed['state']['independent_verified']
    assert not completed['response']['tool_supported']
    assert completed['state']['hint_count'] == 2
    again = run_turn(problem(), completed['state'], [], request(), text_client=solver)
    assert again['response']['action'] == 'tutor_complete' and len(solver.contexts) == 3


def test_answer_is_revealed_only_on_request_and_reuses_the_saved_solution():
    solver = TextReview()
    first = run_turn(problem(), initial_state(), [], request(), text_client=solver)
    answered = run_turn(problem(), first['state'], [], request('answer'), text_client=solver)
    assert answered['response']['action'] == 'answer'
    assert 'a=1' in answered['response']['message']
    assert answered['response']['source'] == 'saved_text_turn'
    assert len(solver.contexts) == 1
    assert answered['state']['answer_revealed'] and answered['state']['hint_count'] == 1


def test_plain_text_submission_gets_a_stable_review_row():
    solver = TextReview()
    checked = run_turn(problem(), initial_state(), [], request('submit', text='합=1-1/66, a=1'), text_client=solver)
    assert solver.contexts[0]['steps'][0]['id'] == 'response'
    assert checked['state']['last_steps'][0]['id'] == 'response'


def test_wrong_numeric_work_overrules_a_correct_ai_review():
    solver = TextReview()
    checked = run_turn(problem(), initial_state(), [], request('submit', [
        {'id': 'wrong', 'text': '2+3=7', 'state': 'active'},
        {'id': 'answer', 'text': 'a=1', 'state': 'active'}]), text_client=solver)
    assert checked['response']['action'] != 'tutor_complete'
    assert checked['response']['numeric_checks'][0]['judgement'] == 'incorrect'
    assert checked['state']['visual_tutoring']['status'] == 'in_progress'


def test_failed_terra_response_does_not_consume_a_hint_or_change_the_input():
    solver = TextReview(); solver.fail = True
    state = initial_state(); original = deepcopy(state)
    with pytest.raises(TutorModelError):
        run_turn(problem(), state, [], request(), text_client=solver)
    assert state == original


def test_supported_equation_keeps_its_existing_verifier(monkeypatch):
    def unexpected(**kwargs):
        raise AssertionError('Verified equations do not need a Terra solve')
    monkeypatch.setattr('app.tutor.visual_service.create_problem_solver', unexpected)
    monkeypatch.setattr('app.tutor.session_service.create_tutor_client', unexpected)
    checked = run_turn({'target_text': '2x+3=7', 'target_confirmed': True}, initial_state(), [], request('submit', [
        {'id': 'w', 'text': '2x=4', 'state': 'active'}, {'id': 'a', 'text': 'x=2', 'state': 'active'}]))
    assert checked['response']['verification']['judgement'] == 'correct'
    assert checked['response']['tool_supported']


def test_text_transport_sends_confirmed_math_without_images_or_ollama_configuration():
    captured = []
    context = {'steps': [], 'has_work': False, 'selected_action': 'first_hint'}
    class Transport:
        def generate_response(self, payload):
            captured.append(payload)
            return {'status': 'completed', 'model': MODEL, 'text': json.dumps(text_result(context)), 'usage': {}}
    generated = TerraTextSolver(Transport()).generate(problem(), context)
    payload, = captured
    assert payload['model'] == MODEL and not payload['store']
    assert payload['text']['format']['strict']
    assert all(part['type'] == 'input_text' for part in payload['input'][0]['content'])
    metadata = json.loads(payload['input'][0]['content'][0]['text'])
    assert metadata['input_mode'] == 'text' and metadata['target_text'] == QUESTION
    assert generated['source'] == 'terra_text_model'
    with pytest.raises(TutorModelError):
        TerraVisualSolver(Transport()).generate(problem(), context)


def test_api_failed_hint_can_retry_on_terra_once_without_touching_ocr(tutor, monkeypatch):
    monkeypatch.setenv('DIDGO_SOLVER_API_KEY', 'test-key')
    monkeypatch.setenv('DIDGO_SOLVER_ENABLED', '1')
    _, _, client, runner, _ = tutor
    solver = TextReview(); solver.fail = True
    monkeypatch.setattr('app.tutor.visual_service.create_problem_solver', lambda **kwargs: solver)
    monkeypatch.setattr(type(runner), '__call__', lambda self, p, s, e, r: run_turn(p, s, e, r))
    uploaded = client.post('/submissions/text', json={'content_text': QUESTION})
    assert uploaded.status_code == 201, uploaded.text
    sid = uploaded.json()['id']
    confirmed = client.post(f'/submissions/{sid}/confirm', json={'content_text': QUESTION, 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f'/submissions/{sid}/tutor-sessions', json={
        'target_text': QUESTION, 'expected_input_version_number': confirmed.json()['latest_input']['version_number']})
    assert started.status_code == 201, started.text
    endpoint = f"/tutor-sessions/{started.json()['id']}"
    body = {'request_id': 'terra-text-retry-001', 'expected_revision': 0, **request()}
    assert client.post(endpoint + '/turns', json=body).status_code == 503
    failed = client.get(endpoint).json()
    assert failed['state']['hint_count'] == 0 and not failed['events']
    solver.fail = False
    resumed = client.post(endpoint + '/turns', json=body)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()['events'][0]['response']['source'] == 'terra_text_model'
    assert resumed.json()['state']['hint_count'] == 1
    assert client.post(endpoint + '/turns', json=body).status_code == 200
    assert len(solver.contexts) == 2


def test_default_route_calls_terra_and_never_constructs_an_ollama_client(monkeypatch):
    solver = TextReview()
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('DIDGO_TERRA_ENABLED', '1')
    monkeypatch.setattr('app.tutor.visual_service.create_problem_solver', lambda **kwargs: solver)
    def no_ollama():
        raise AssertionError('Unsupported text must not depend on Ollama')
    monkeypatch.setattr('app.tutor.session_service.create_tutor_client', no_ollama)
    checked = run_turn(problem(), initial_state(), [], request())
    assert checked['response']['action'] == 'first_hint'
    assert checked['response']['source'] == 'terra_text_model'
    assert checked['response']['review_mode'] == 'text'
    assert checked['state']['hint_count'] == 1
    assert not checked['response']['tool_supported']
    assert 'a=1' not in json.dumps(checked['response'], ensure_ascii=False)
    assert 'visual_solution' not in public_state(checked['state'])


@pytest.mark.parametrize('key, enabled, timeout, expected', [
    ('test-key', '1', '180', 180), ('test-key', '0', '180', None),
    ('', '1', '180', None), ('test-key', '1', 'invalid', None),
])
def test_optional_terra_configuration(key, enabled, timeout, expected, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', key)
    monkeypatch.setenv('DIDGO_SOLVER_ENABLED', enabled)
    monkeypatch.setenv('DIDGO_SOLVER_TIMEOUT', timeout)
    monkeypatch.setenv('DIDGO_SOLVER_API_KEY', '')
    assert configured_terra_timeout() == expected


def test_disabled_terra_preserves_existing_text_route(monkeypatch):
    monkeypatch.setenv('DIDGO_SOLVER_ENABLED', '0')
    model = Model('주어진 두 식에서 같은 항을 살펴보세요.')
    monkeypatch.setattr('app.tutor.session_service.create_tutor_client', lambda: model)
    checked = run_turn(problem(), initial_state(), [], request())
    assert 'review_mode' not in checked['response']
    assert model.calls == 1


def test_unsupported_independent_submission_does_not_switch_to_ai_review():
    solver = TextReview()
    checked = run_turn({**problem(), 'attempt_mode': 'independent'}, initial_state(), [],
                       request('submit', text='합을 계산했습니다.'), text_client=solver)
    assert solver.contexts == []
    assert checked['response']['action'] == 'undetermined'
    assert not checked['state']['independent_verified']


def test_terra_turn_lease_covers_token_counts_and_one_repeated_generation(tutor, monkeypatch):
    database, _, client, runner, _ = tutor
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('DIDGO_TERRA_ENABLED', '1')
    monkeypatch.setenv('DIDGO_TERRA_TIMEOUT', '180')
    monkeypatch.setenv('DIDGO_SOLVER_ENABLED', '1')
    monkeypatch.setenv('DIDGO_SOLVER_TIMEOUT', '180')
    remaining = []

    def check_lease(problem, state, events, request):
        with submission_connection(database) as connection:
            lease, = connection.execute('SELECT lease_expires_at FROM tutor_turns WHERE request_id=?',
                                        (request['request_id'],)).fetchone()
        remaining.append(lease - time())

    runner.hook = check_lease
    uploaded = client.post('/submissions/text', json={'content_text': QUESTION})
    submission_id = uploaded.json()['id']
    confirmed = client.post(f'/submissions/{submission_id}/confirm', json={
        'content_text': QUESTION, 'expected_version_number': 1})
    version = confirmed.json()['latest_input']['version_number']
    started = client.post(f'/submissions/{submission_id}/tutor-sessions', json={
        'target_text': QUESTION, 'expected_input_version_number': version})
    assert started.status_code == 201, started.text
    endpoint = f"/tutor-sessions/{started.json()['id']}/turns"
    response = client.post(endpoint, json={'request_id': 'terra-extended-lease-001',
                                          'expected_revision': 0, **request()})
    assert response.status_code == 200, response.text
    seconds, = remaining
    assert 720 < seconds <= 750

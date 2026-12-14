"""Separate classification ownership, image delivery and solver cache reuse."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app.ocr.terra import TerraVisionClient, TerraVisionError
from app.ocr.terra_budget import TerraBudget, TerraBudgetExceeded
from app.tutor.session_model import TutorModelError, create_tutor_client
from app.tutor.session_service import initial_state, run_turn
from app.tutor.solver_config import SOL_MODEL, TERRA_MODEL, solver_transport
from app.tutor.solver_text import SolverTextTutorClient
from app.tutor.visual_classification import classification_context
from app.tutor.visual_solver import TerraVisualSolver, VisualTutorResult, solver_identity
from test_tutor_api import tutor
from test_visual_classification import GEOMETRY, bank, observation, visual_problem
from test_visual_tutor import TEXT, ocr_result, photo, problem, request, result


def test_sol_generation_and_telemetry_are_counted_separately_from_terra():
    from app.tutor.telemetry import counters

    turn = run_turn(problem(), initial_state(), [], request(), visual_client=SolSolver())
    usage = turn['response']['usage']
    assert usage['generation_calls'] == usage['sol_calls'] == 1
    assert usage['terra_calls'] == usage['tutor_calls'] == 0
    assert counters(usage)['sol_calls'] == 1


def complete_result(context):
    return VisualTutorResult.model_validate(result(context)).model_dump()


class SolSolver:
    model = SOL_MODEL

    def __init__(self):
        self.calls = []

    def generate(self, problem, context):
        self.calls.append((deepcopy(problem), deepcopy(context)))
        return {'result': {**result(context), 'classification': None}, 'model': self.model, 'usage': {}}


def test_solver_settings_do_not_change_terra_ocr_or_type_transport(monkeypatch):
    monkeypatch.setenv('DIDGO_SOLVER_MODEL', SOL_MODEL)
    monkeypatch.setenv('DIDGO_SOLVER_API_KEY', 'solver-test-key')
    monkeypatch.setenv('DIDGO_SOLVER_TIMEOUT', '150')
    monkeypatch.setenv('DIDGO_TERRA_API_KEY', 'type-test-key')
    monkeypatch.setenv('DIDGO_TERRA_TIMEOUT', '80')
    solver, classifier = solver_transport(), TerraVisionClient.from_env()
    assert (solver.model, solver.timeout, solver.api_key) == (SOL_MODEL, 150, 'solver-test-key')
    assert (classifier.model, classifier.timeout, classifier.api_key) == (TERRA_MODEL, 80, 'type-test-key')
    monkeypatch.setenv('DIDGO_TUTOR_PROVIDER', 'openai')
    assert isinstance(create_tutor_client(), SolverTextTutorClient)


def test_tool_text_tutor_keeps_verifier_evidence_and_validates_output():
    captured = []
    response = {'model': SOL_MODEL, 'status': 'completed',
                'text': json.dumps({'message': '양변에 같은 수를 빼 볼까요?'}), 'usage': {}}

    def generate(payload):
        captured.append(payload)
        return response

    client = SolverTextTutorClient(SimpleNamespace(generate_response=generate))
    context = {'verified_solution': 'x=2', 'tool_supported': True}
    reply = client.generate({'target_text': '2x+3=7'}, context, 'first_hint')
    assert reply['model'] == SOL_MODEL
    data = json.loads(captured[0]['input'][0]['content'][0]['text'])
    assert 'verified_solution' not in data['context'] and 'x=2' not in str(data)
    client.generate({'target_text': '2x+3=7'}, context, 'answer')
    assert json.loads(captured[-1]['input'][0]['content'][0]['text'])['context']['verified_solution'] == 'x=2'
    client.generate({'target_text': '2x+3=7'},
                    {**context, 'must_add_support': True, 'rejected_repeated_hint': 'previous hint'}, 'scaffold')
    assert 'rejected_repeated_hint' in captured[-1]['instructions']
    response['text'] = json.dumps({'message': 'hello', 'classification': 'invented'})
    with pytest.raises(TutorModelError):
        client.generate({'target_text': '2x+3=7'}, context, 'first_hint')


def test_shared_budget_override_preserves_prior_spend_and_reservations(monkeypatch, tmp_path):
    monkeypatch.setattr('app.ocr.terra.ROOT', tmp_path)
    monkeypatch.setenv('DIDGO_TERRA_BUDGET_PATH', str(tmp_path / 'shared.sqlite'))
    monkeypatch.setenv('DIDGO_SOLVER_MODEL', SOL_MODEL)
    monkeypatch.delenv('DIDGO_TERRA_BUDGET_LIMIT_USD', raising=False)
    original = TerraVisionClient.from_env().budget()
    assert original.snapshot()['limit_usd'] == 4
    original.import_prior_usage('3.55', reference='previous')
    original.reserve(model=TERRA_MODEL)
    original.reserve(model=SOL_MODEL)
    with pytest.raises(TerraBudgetExceeded, match=r'\$4 '):
        original.reserve()

    (tmp_path / '.env').write_text('DIDGO_TERRA_BUDGET_LIMIT_USD=8\n', encoding='utf-8')
    sol, terra = solver_transport().budget(), TerraVisionClient.from_env().budget()
    assert sol.path == terra.path == original.path
    assert sol.snapshot() == terra.snapshot() == {
        'limit_usd': 8, 'estimated_spent_usd': 3.55, 'reserved_or_unknown_usd': .45, 'remaining_usd': 4,
    }
    sol.import_prior_usage('3.55', reference='more')
    sol.reserve(model=SOL_MODEL)
    terra.reserve(model=TERRA_MODEL)
    assert sol.snapshot()['remaining_usd'] == 0
    with pytest.raises(TerraBudgetExceeded, match=r'\$8 '):
        terra.reserve()
    monkeypatch.setenv('DIDGO_TERRA_BUDGET_LIMIT_USD', '0')
    assert solver_transport().budget().limit == 0


@pytest.mark.parametrize('value', ['8.000000001', '80', '-1', 'NaN', 'inf', 'bad'])
def test_invalid_budget_fails_before_model_requests(monkeypatch, value):
    monkeypatch.setenv('DIDGO_TERRA_BUDGET_LIMIT_USD', value)
    for factory in (TerraVisionClient.from_env, solver_transport):
        with pytest.raises(TerraVisionError, match='DIDGO_TERRA_BUDGET_LIMIT_USD'):
            factory()


def test_shared_budget_accounts_for_sol_rate_and_incomplete_billing(tmp_path):
    budget = TerraBudget(tmp_path / 'shared.sqlite', limit_nanos=600_000_000)
    sol, terra = budget.reserve(model=SOL_MODEL), budget.reserve(model=TERRA_MODEL)
    assert budget.snapshot()['reserved_or_unknown_usd'] == .45
    with pytest.raises(TerraBudgetExceeded):
        budget.reserve(model=SOL_MODEL)
    usage = {'input_tokens': 1000, 'output_tokens': 100}
    budget.settle(sol, usage, model=SOL_MODEL)
    budget.settle(terra, usage, model=TERRA_MODEL)
    assert budget.snapshot()['estimated_spent_usd'] == .0045
    unknown = budget.reserve(model=SOL_MODEL)
    budget.settle(unknown, None, model=SOL_MODEL)
    assert budget.snapshot()['reserved_or_unknown_usd'] == .3
    with pytest.raises(ValueError):
        budget.reserve(model='unknown')


def test_sol_receives_ocr_images_and_type_advice_with_a_strict_contract():
    value, captured = problem(), []
    value['type_match'] = {'selected_type': GEOMETRY, 'is_provisional': True}
    value['visual_problem_package']['visual_conditions'] = [{'id': 'ocr-c1', 'statement': 'candidate'}]
    context = {'steps': [], 'has_work': False, 'visual_type_context': {'private_catalog': True},
               'previous_classification': {'candidate_topic_code': 'old'}}

    class Transport:
        def generate_response(self, payload):
            captured.append(payload)
            return {'model': SOL_MODEL, 'status': 'completed',
                    'text': json.dumps(complete_result(context)), 'usage': {}}

    solved = TerraVisualSolver(Transport(), model=SOL_MODEL).generate(value, context)
    payload, = captured
    content = payload['input'][0]['content']
    metadata = json.loads(content[0]['text'])
    assert metadata['problem_text'] == value['source_text']
    assert 'target_text' not in metadata
    assert 'review.item_reviews' not in payload['instructions']
    assert 'review.request_kind' not in payload['instructions']
    assert metadata['ocr_visual_conditions'] == value['visual_problem_package']['visual_conditions']
    assert metadata['type_reference']['selected_type'] == GEOMETRY
    assert 'visual_type_context' not in metadata and 'previous_classification' not in metadata
    assert sum(part['type'] == 'input_image' for part in content) == len(value['_visual_images'])
    assert all(part['image_url'].startswith('data:image/png;base64,') for part in content if part['type'] == 'input_image')
    schema = payload['text']['format']['schema']
    assert schema['properties']['classification']['type'] == 'null'

    def check(node):
        if isinstance(node, dict):
            if node.get('type') == 'object':
                assert set(node['required']) == set(node['properties'])
                assert node['additionalProperties'] is False
            for child in node.values():
                check(child)
        elif isinstance(node, list):
            for child in node:
                check(child)

    check(schema)
    assert solved['usage']['solver_identity']['model'] == SOL_MODEL


def test_visual_request_keeps_distinct_selected_subquestion_and_source():
    value = problem()
    value['source_text'] = TEXT + '\n(2) 직사각형의 넓이를 구하여라.'
    context = {'steps': [], 'has_work': False}

    class Transport:
        def generate_response(self, payload):
            metadata = json.loads(payload['input'][0]['content'][0]['text'])
            assert metadata['target_text'] == TEXT
            assert metadata['problem_text'] == value['source_text']
            return {'model': SOL_MODEL, 'status': 'completed',
                    'text': json.dumps(complete_result(context)), 'usage': {}}

    TerraVisualSolver(Transport(), model=SOL_MODEL).generate(value, context)


@pytest.mark.parametrize('failure', ['json', 'classification', 'condition', 'incomplete', 'model'])
def test_sol_invalid_output_cannot_reach_the_tutor(failure):
    context = {'steps': [], 'has_work': False}
    value = complete_result(context)
    if failure == 'classification':
        value['classification'] = observation().model_dump()
    if failure == 'condition':
        value['solution']['goals'][0]['condition_ids'] = ['invented']
    response = {'model': SOL_MODEL, 'status': 'completed', 'text': json.dumps(value), 'usage': {}}
    if failure == 'json':
        response['text'] = '{'
    if failure == 'incomplete':
        response['status'] = 'incomplete'
    if failure == 'model':
        response['model'] = TERRA_MODEL
    with pytest.raises(TutorModelError):
        TerraVisualSolver(SimpleNamespace(generate_response=lambda payload: response), model=SOL_MODEL).generate(problem(), context)


def test_terra_alone_classifies_and_reuses_type_advice_across_solver_changes(monkeypatch):
    value, solver, type_calls = visual_problem(), SolSolver(), []
    value['_visual_type_context'] = classification_context(value, bank())
    value['_visual_images'].append({**value['_visual_images'][0], 'id': 'ink-p1',
                                    'kind': 'student_work', 'source': 'student_handwriting'})

    def classify(problem, context, images):
        type_calls.append([image['id'] for image in images])
        return observation()

    monkeypatch.setattr('app.tutor.type_fallback.TerraTypeReviewer.from_env',
                        lambda: SimpleNamespace(classify=classify))
    first = run_turn(value, initial_state(), [], request(), visual_client=solver)
    saved_type = first['state']['_visual_type_review']
    assert saved_type['model'] == TERRA_MODEL
    assert saved_type['type_match']['selected_type'] == GEOMETRY
    assert 'ink-p1' not in type_calls[0]
    assert solver.calls[0][0]['type_match'] == saved_type['type_match']

    cached = run_turn(value, first['state'], [], request('answer'), visual_client=solver)
    assert len(solver.calls) == 1 and len(type_calls) == 1
    assert cached['response']['source'] == 'saved_visual_turn'

    # Treat a Terra solution or an old prompt as incompatible, retaining its type advice.
    old = deepcopy(first['state'])
    old['visual_solution']['solver_identity'] = solver_identity(model=TERRA_MODEL)
    changed = run_turn(value, old, [], request('answer'), visual_client=solver)
    assert solver.calls[-1][1]['previous_solution'] is None
    assert len(type_calls) == 1
    assert changed['state']['_visual_type_review'] == saved_type
    old = deepcopy(first['state'])
    old['visual_solution']['solver_identity']['prompt_sha256'] = 'old-prompt'
    run_turn(value, old, [], request('answer'), visual_client=solver)
    assert solver.calls[-1][1]['previous_solution'] is None


def test_photo_api_delivers_images_to_sol_and_keeps_private_cache_and_idempotency(tutor, monkeypatch):
    _, app, client, runner, _ = tutor
    solver = SolSolver()

    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': ocr_result()}

    monkeypatch.setattr('app.tutor.visual_service.create_problem_solver', lambda **kwargs: solver)
    monkeypatch.setattr(type(runner), '__call__', lambda self, p, s, e, r: run_turn(p, s, e, r))
    uploaded = client.post('/submissions/photo', files={'files': ('geometry.png', photo(), 'image/png')})
    assert uploaded.status_code == 201, uploaded.text
    sid = uploaded.json()['id']
    app.state.ocr_jobs.pipeline_factory = Pipeline
    assert client.post(f'/submissions/{sid}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(f'/submissions/{sid}/confirm', json={'content_text': TEXT, 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f'/submissions/{sid}/tutor-sessions', json={
        'target_text': TEXT, 'expected_input_version_number': confirmed.json()['latest_input']['version_number']})
    assert started.status_code == 201, started.text
    endpoint = f"/tutor-sessions/{started.json()['id']}/turns"
    body = {'request_id': 'native-sol-photo-001', 'expected_revision': 0, **request()}
    first = client.post(endpoint, json=body)
    assert first.status_code == 200, first.text
    snapshot = first.json()
    assert snapshot['events'][0]['response']['model'] == SOL_MODEL
    assert 'AB=12' not in json.dumps(snapshot, ensure_ascii=False)
    assert 'visual_solution' not in snapshot['state']
    assert solver.calls[0][0]['_visual_images'][0]['data']
    assert client.post(endpoint, json=body).status_code == 200
    assert len(solver.calls) == 1

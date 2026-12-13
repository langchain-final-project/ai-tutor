"""Test stored-photo help with synthetic images and a fake provider."""

from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from app.db.submissions import save_student_input_version, submission_connection
from app.tutor import session_service, vision_model
from app.tutor.session_model import TutorModelError
from scripts.setup_solution_flow import prepare
from test_visual_tutor import Solver
from test_web_problem_package import Backend, HEADERS, app_for, photo, upload_and_read


MULTIPLE = '다음 방정식을 풀어라.\n(1) x+2=3\n(2) x+5=9'
HELP = '사진을 보고 정리한 참고 풀이입니다.'


class TextOnlyLayout:
    def detect(self, image):
        width, height = image.size
        return {'status': 'detected', 'layout': {'image_size': [width, height], 'regions': [
            {'id': 'body', 'kind': 'text', 'bbox': [0, 0, width, height], 'reading_order': 0},
        ]}}


@pytest.fixture(autouse=True)
def disable_live_terra(monkeypatch):
    monkeypatch.setenv('DIDGO_TERRA_ENABLED', '0')
    monkeypatch.setenv('OPENAI_API_KEY', '')


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'photo-help.sqlite3'
    prepare(path, create_empty=True)
    return path


@pytest.fixture
def calls(monkeypatch):
    records = []

    def generate(image, problem_text, *, mode, settings):
        records.append((image, problem_text, mode))
        return HELP

    monkeypatch.setattr(vision_model, 'generate_visual_help', generate)
    return records


def _upload(client):
    response = client.post('/submissions/photo', headers=HEADERS,
                           files={'files': ('question.png', photo(), 'image/png')})
    assert response.status_code == 201, response.text
    return response.json()['id']


def _ask(client, sid, **payload):
    return client.post(f'/submissions/{sid}/visual-help', headers=HEADERS, json={'mode': 'explain', **payload})


def test_release_photo_explanation_routes_once_through_budgeted_solver(database, monkeypatch, tmp_path):
    from app.ocr.terra import TerraVisionClient
    from app.tutor.solver_config import SOL_MODEL
    from experiments.evaluate_tutor import timings
    from scripts.check_release import configure_runtime

    settings = {'DIDGO_VISION_PROVIDER': 'openai-compatible', 'DIDGO_VISION_MODEL': 'old',
                'DIDGO_SOLVER_API_KEY': 'solver-fixture', 'DIDGO_TERRA_BUDGET_PATH': str(tmp_path / 'budget.db')}
    configure_runtime(settings)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    calls, metrics = [], []

    def send(self, endpoint, payload):
        assert self.api_key == 'solver-fixture' and payload['model'] == SOL_MODEL
        calls.append(endpoint)
        if endpoint == '/responses/input_tokens':
            return {'input_tokens': 22}
        assert payload['store'] is False
        assert payload['input'][0]['content'][1]['type'] == 'input_image'
        return {'model': SOL_MODEL, 'status': 'completed', 'usage': {'input_tokens': 22, 'output_tokens': 9},
                'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': HELP}]}]}

    monkeypatch.setattr(TerraVisionClient, '_request', send)
    monkeypatch.setattr('app.performance.emit', metrics.append)
    monkeypatch.setattr(vision_model, 'generate_response', lambda **kw: pytest.fail('unbudgeted provider'))
    with TestClient(app_for(database, monkeypatch, Backend())) as client:
        sid = _upload(client)
        for _ in range(2):
            response = _ask(client, sid)
            assert response.status_code == 200 and response.json()['message'] == HELP
    assert calls == ['/responses/input_tokens', '/responses']
    item, = [event['counts'] for event in metrics if event['flow'] == 'visual-help']
    assert item['sol_calls'] == 1 and item['total_tokens'] == 31 and item['estimated_api_cost_nanos'] > 0
    log = tmp_path / 'timings.log'
    log.write_text(''.join('[didgo.timing] ' + json.dumps(event) + '\n' for event in metrics))
    summary = timings([log])['api/visual-help']
    counts = summary['counts']
    assert summary['n'] == counts['generation_calls'] == counts['sol_calls'] == 1
    assert counts['model_attempts'] == counts['input_token_calls'] == 1
    assert counts['reported_input_tokens'] + counts['reported_output_tokens'] == 31
    assert counts['estimated_api_cost_nanos'] == item['estimated_api_cost_nanos']


def _confirm(client, sid, saved, content=None):
    latest = saved['latest_input']
    response = client.post(f'/submissions/{sid}/confirm', headers=HEADERS, json={
        'content_text': content or latest['content_text'], 'expected_version_number': latest['version_number'],
    })
    assert response.status_code == 200, response.text
    return response.json()['latest_input']['version_number']


def test_whole_photo_help_before_ocr_and_only_for_owner(database, monkeypatch, calls):
    ocr = Backend()
    with TestClient(app_for(database, monkeypatch, ocr)) as client:
        sid = _upload(client)
        assert client.post(f'/submissions/{sid}/visual-help', json={'mode': 'explain'}).status_code == 401
        response = _ask(client, sid, expected_input_version_number=None)
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'no-store'
        assert response.json() == {
            'mode': 'explain', 'message': HELP, 'input_version_number': None,
            'target_choice_id': None, 'source': 'visual_reference',
        }
        assert _ask(client, sid, expected_input_version_number=None).json() == response.json()
        image_response = client.get(f'/submissions/{sid}/photo?corrected=true&selected=true', headers=HEADERS)
        assert image_response.status_code == 200
        assert image_response.content == photo()
        assert calls == [(image_response.content, '', 'explain')]
        assert not ocr.calls
        current = client.get(f'/submissions/{sid}', headers=HEADERS).json()
        assert current['latest_input'] is current['problem_package'] is None
        assert client.get('/tutor-sessions', headers=HEADERS).json() == []
    with TestClient(app_for(database, monkeypatch, Backend(), owner='other-student')) as other:
        assert _ask(other, sid).status_code == 404
    assert len(calls) == 1


def test_failed_ocr_leaves_whole_original_available(database, monkeypatch, calls):
    app = app_for(database, monkeypatch, Backend(finish='length'), alternate=Backend(finish='length'))
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        assert saved['latest_input'] is saved['problem_package'] is None
        response = _ask(client, sid, expected_input_version_number=None)
        assert response.status_code == 200, response.text
        assert calls == [(photo(), '', 'explain')]


def test_invalid_choice_and_stale_expected_version_never_call_provider(database, monkeypatch, calls):
    backend = Backend(MULTIPLE)
    app = app_for(database, monkeypatch, backend, rotation=90)
    region = {'coordinate_space': 'exif_transposed', 'image_size': [160, 120], 'bbox': [80, 0, 160, 120]}
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app, region)
        previous = saved['latest_input']['version_number']
        assert _ask(client, sid, target_choice_id='subquestion-2', expected_input_version_number=previous).status_code == 409
        version = _confirm(client, sid, saved, MULTIPLE + '\n[사진에서 확인한 조건]\n선택과 무관한 확인 메모')
        assert version > previous
        assert _ask(client, sid, target_choice_id='subquestion-2', expected_input_version_number=previous).status_code == 409
        assert _ask(client, sid, target_choice_id='subquestion-2').status_code == 409
        assert _ask(client, sid, target_choice_id='subquestion-9', expected_input_version_number=version).status_code == 422
        assert not calls
        assert _ask(client, sid, mode='hint', target_choice_id='subquestion-2',
            expected_input_version_number=version).status_code == 422
        response = _ask(client, sid, mode='hint', expected_input_version_number=version)
        assert response.status_code == 200, response.text
        assert response.json()['target_choice_id'] is None
        assert response.json()['input_version_number'] == version
        assert '조건' in response.json()['message']
        assert not calls
        assert client.get('/tutor-sessions', headers=HEADERS).json() == []


def test_discards_answer_when_source_changes_during_generation(database, monkeypatch):
    app = app_for(database, monkeypatch, Backend())
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = saved['latest_input']['version_number']

        def generate(image, problem_text, *, mode, settings):
            with submission_connection(database, write=True) as connection:
                save_student_input_version(connection, submission_id=sid, owner_id='student-A',
                                           content_text='이전과 다른 사진 본문', expected_version_number=version)
            return HELP

        monkeypatch.setattr(vision_model, 'generate_visual_help', generate)
        response = _ask(client, sid, expected_input_version_number=version)
        assert response.status_code == 409, response.text
        assert HELP not in response.text
        with submission_connection(database) as connection:
            assert connection.execute('SELECT COUNT(*) FROM problem_photo_help').fetchone()[0] == 0


@pytest.mark.parametrize('mode', ['independent', 'review'])
def test_assessment_link_blocks_photo_help(database, monkeypatch, calls, mode):
    text = '방정식 x+3=8을 풀어라.'
    app = app_for(database, monkeypatch, Backend(text))
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved)
        response = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            'expected_input_version_number': version, 'target_text': text,
        })
        assert response.status_code == 201, response.text
        session_id = response.json()['id']
        with submission_connection(database, write=True) as connection:
            cursor = connection.execute('''INSERT INTO learning_paths
                (source_session_id, type_code, type_name, phase, policy_version)
                VALUES (?, '7103048', '일차방정식', ?, 'test')''', (session_id, mode))
            path_id = cursor.lastrowid
            connection.execute('''INSERT INTO learning_activities
                (path_id, session_id, catalog_item_id, source_question_id, question_text, target_text,
                 mode, is_new_question, selection_reason, outcome_json)
                VALUES (?, ?, 'demo', 'demo', ?, ?, ?, 1, 'test only', '{}')''', (path_id, session_id, text, text, mode))
        response = _ask(client, sid, expected_input_version_number=version)
        assert response.status_code == 409, response.text
        assert not calls


def test_provider_message_is_not_forwarded_on_service_failure(database, monkeypatch):
    def unavailable(*args, **kwargs):
        raise TutorModelError('private provider text')

    monkeypatch.setattr(vision_model, 'generate_visual_help', unavailable)
    with TestClient(app_for(database, monkeypatch, Backend())) as client:
        sid = _upload(client)
        response = _ask(client, sid)
        assert response.status_code == 503
        assert 'private provider text' not in response.text
        monkeypatch.setattr(vision_model, 'generate_visual_help', lambda *_args, **_kwargs: HELP)
        assert _ask(client, sid).status_code == 200


@pytest.mark.parametrize('delay', [0, 121, 370])
def test_concurrent_reference_request_does_not_call_model_twice(database, monkeypatch, delay):
    from app.db import photo_help

    clock = Mock()
    clock.time.return_value = 1000
    monkeypatch.setattr(photo_help, 'time', clock)
    entered, release = Event(), Event()
    calls = []

    def generate(*_args, **_kwargs):
        calls.append('explain')
        entered.set()
        assert release.wait(5)
        return HELP

    monkeypatch.setenv('DIDGO_VISION_PROVIDER', 'solver')
    monkeypatch.setenv('DIDGO_SOLVER_TIMEOUT', '180')
    monkeypatch.setattr(vision_model, 'generate_visual_help', generate)
    with TestClient(app_for(database, monkeypatch, Backend())) as client, ThreadPoolExecutor(1) as executor:
        sid = _upload(client)
        future = executor.submit(_ask, client, sid)
        try:
            assert entered.wait(5)
            clock.time.return_value += delay
            assert _ask(client, sid).status_code == 409
        finally:
            release.set()
        assert future.result(timeout=5).status_code == 200
        assert _ask(client, sid).status_code == 200
        assert calls == ['explain']


def test_expired_photo_lease_can_be_reclaimed_only_by_a_new_owner(database, monkeypatch):
    from app.db import photo_help

    with TestClient(app_for(database, monkeypatch, Backend())) as client:
        sid = _upload(client)
    clock = Mock()
    clock.time.return_value = 1000
    monkeypatch.setattr(photo_help, 'time', clock)
    args = dict(submission_id=sid, revision='a', version=None, choice=None, mode='explain')
    with submission_connection(database, write=True) as connection:
        abandoned, _ = photo_help.reserve(connection, **args)
        clock.time.return_value += photo_help.EXPLANATION_LEASE_SECONDS + 1
        replacement, _ = photo_help.reserve(connection, **args)
        assert replacement and abandoned != replacement
        assert not photo_help.finish(connection, abandoned, 'late')
        assert photo_help.finish(connection, replacement, 'current')
        assert photo_help.reserve(connection, **args) == (None, 'current')


def test_explanation_cache_changes_with_model_provider_and_prompt_but_not_help_history(database, monkeypatch):
    body = '다음 방정식을 풀어라. 2x+6=12'
    generated = []

    def generate(_image, _text, *, mode, settings):
        generated.append((mode, settings.provider, settings.model))
        return f'사진 참고 풀이 {len(generated)}'

    monkeypatch.setattr(vision_model, 'generate_visual_help', generate)
    monkeypatch.delenv('DIDGO_VISION_URL', raising=False)
    monkeypatch.delenv('DIDGO_VISION_MODEL', raising=False)
    monkeypatch.delenv('DIDGO_VISION_PROVIDER', raising=False)
    with TestClient(app_for(database, monkeypatch, Backend(body))) as client:
        sid, saved = upload_and_read(client, client.app)
        version = _confirm(client, sid, saved)
        payload = {'expected_input_version_number': version}
        legacy = _ask(client, sid, **payload)
        assert legacy.status_code == 200, legacy.text
        hint = _ask(client, sid, mode='hint', **payload)
        assert hint.status_code == 200, hint.text

        monkeypatch.setenv('DIDGO_VISION_PROVIDER', 'openai')
        current = _ask(client, sid, **payload)
        assert current.status_code == 200, current.text
        assert current.json()['message'] != legacy.json()['message']
        monkeypatch.setenv('DIDGO_VISION_MODEL', 'gpt-6.2-sol')
        assert _ask(client, sid, **payload).json() == current.json()

        monkeypatch.setenv('DIDGO_VISION_MODEL', 'other-model')
        changed_model = _ask(client, sid, **payload)
        assert changed_model.status_code == 200, changed_model.text
        assert changed_model.json()['message'] != current.json()['message']

        monkeypatch.setenv('DIDGO_VISION_PROVIDER', 'anthropic')
        changed_provider = _ask(client, sid, **payload)
        assert changed_provider.status_code == 200, changed_provider.text
        assert changed_provider.json()['message'] != changed_model.json()['message']

        monkeypatch.setattr(vision_model, '_REFERENCE_PROMPT', '수정된 안내 문구')
        changed_prompt = _ask(client, sid, **payload)
        assert changed_prompt.status_code == 200, changed_prompt.text
        assert changed_prompt.json()['message'] != changed_provider.json()['message']
        assert _ask(client, sid, **payload).json() == changed_prompt.json()
        assert _ask(client, sid, mode='hint', **payload).json() == hint.json()

        started = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            **payload, 'target_text': '2x+6=12',
        })
        assert started.status_code == 201, started.text
        assert started.json()['state']['photo_explanations_viewed'] == 1
        assert started.json()['state']['photo_hint_count'] == 1
        assert started.json()['state']['assisted'] is True

    assert generated == [
        ('explain', '', ''), ('explain', 'openai', 'gpt-6.2-sol'),
        ('explain', 'openai', 'other-model'), ('explain', 'anthropic', 'other-model'),
        ('explain', 'anthropic', 'other-model'),
    ]


def test_photo_to_reference_to_recognized_and_checked_work(database, monkeypatch, calls):
    from app.tutor.work_photo import WorkPhotoLine

    body = '다음 방정식을 풀어라. 2x+6=12'
    app = app_for(database, monkeypatch, Backend(body), layout=TextOnlyLayout())
    work_calls = []

    def read_work(_backend, image):
        work_calls.append(image)
        return [
            WorkPhotoLine(text='x=5', state='deleted'),
            WorkPhotoLine(text='양변에서 6을 빼면 2x=6', state='active'),
            WorkPhotoLine(text='양변을 2로 나누면 x=3', state='active'),
        ]

    monkeypatch.setattr('app.submission_api.build_qwen_backend', lambda: object())
    monkeypatch.setattr('app.submission_api.read_student_work', read_work)
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved)
        reference = _ask(client, sid, expected_input_version_number=version)
        assert reference.status_code == 200, reference.text
        assert reference.json()['message'] == HELP

        started = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            'expected_input_version_number': version, 'target_text': '2x+6=12', 'subject': 'mathematics',
        })
        assert started.status_code == 201, started.text
        session = started.json()
        assert not session['events']
        assert session['state']['assisted']
        assert session['state']['photo_explanations_viewed'] == 1

        recognized = client.post(f"/tutor-sessions/{session['id']}/work-photo", headers=HEADERS,
                                 files={'file': ('pad.png', photo(), 'image/png')})
        assert recognized.status_code == 200, recognized.text
        assert work_calls == [photo()]
        steps = [dict(line, id=f'line-{index}') for index, line in enumerate(recognized.json()['lines'])]
        assert steps[0]['state'] == 'deleted'
        completed = client.post(f"/tutor-sessions/{session['id']}/turns", headers=HEADERS, json={
            'request_id': 'checked-photo-work', 'expected_revision': session['revision'],
            'intent': 'submit', 'steps': steps,
        })
        assert completed.status_code == 200, completed.text
        snapshot = completed.json()
        assert snapshot['state']['solved']
        assert snapshot['state']['learning_status'] == 'solved_with_help'
        checked = snapshot['events'][-1]['response']['verification']
        assert (checked['judgement'], checked['completion']) == ('correct', 'complete')
        assert checked['steps'][0]['skipped']
        endpoint = f"/tutor-sessions/{session['id']}/learning-evidence"
        assert client.get(endpoint).status_code == 401
        page = client.get(endpoint, headers=HEADERS).json()
        event, = page['events']
        assert event['schema_version'] == 'learning_evidence.v1'
        assert event['verification']['judgement'] == 'correct'
        assert event['problem_ref']['input_version_number'] == version
        assert event['help']['photo_explanations_viewed'] == 1
        assert event['help']['assisted'] is True
        assert not event['attempt']['independent_verified']
        assert event['attempt']['first_submit_verified'] is True
        assert 'student_text' not in event and 'steps' not in event
        assert not client.get(endpoint, params={'after_turn_id': page['next_after_turn_id']}, headers=HEADERS).json()['events']
    with TestClient(app_for(database, monkeypatch, Backend(), owner='other-student')) as other:
        assert other.get(endpoint, headers=HEADERS).status_code == 404


def test_pre_ocr_help_carries_into_confirmed_session(database, monkeypatch, calls):
    body = '다음 방정식을 풀어라. 2x+6=12'
    app = app_for(database, monkeypatch, Backend(body))
    with TestClient(app) as client:
        sid = _upload(client)
        assert _ask(client, sid, expected_input_version_number=None).status_code == 200
        region = {'coordinate_space': 'exif_transposed', 'image_size': [160, 120], 'bbox': [0, 0, 160, 120]}
        assert client.post(f'/submissions/{sid}/ocr', headers=HEADERS, json={'region': region}).status_code == 202
        app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
        saved = client.get(f'/submissions/{sid}', headers=HEADERS).json()
        version = _confirm(client, sid, saved)
        started = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            'expected_input_version_number': version, 'target_text': '2x+6=12', 'subject': 'mathematics',
        })
        assert started.status_code == 201, started.text
        assert started.json()['state']['photo_explanations_viewed'] == 1


def test_photo_equation_accepts_ocr_problem_number_without_punctuation(database, monkeypatch):
    body = '08 다음 방정식을 풀어라.\nx + (x + x/2) / 2 = 6x - 4'
    app = app_for(database, monkeypatch, Backend(body), layout=TextOnlyLayout())
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved)
        started = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            'expected_input_version_number': version, 'target_text': body,
        })
        assert started.status_code == 201, started.text
        session = started.json()
        endpoint = f"/tutor-sessions/{session['id']}/turns"
        first_line = {'id': 'first', 'text': '2x + x + x/2 = 12x - 8'}
        wrong = client.post(endpoint, headers=HEADERS, json={
            'request_id': 'numbered-equation-wrong', 'expected_revision': session['revision'], 'intent': 'submit',
            'steps': [first_line, {'id': 'second', 'text': '8 = 9x'}],
        })
        assert wrong.status_code == 200, wrong.text
        snapshot = wrong.json()
        outcome = snapshot['events'][-1]['response']
        assert outcome['action'] == 'retry' and outcome['reason'] == 'incorrect_work_without_hint'
        assert outcome['verification']['steps'][0]['judgement'] == 'correct'
        assert outcome['verification']['first_error_step_id'] == 'second'

        fixed = client.post(endpoint, headers=HEADERS, json={
            'request_id': 'numbered-equation-fixed', 'expected_revision': snapshot['revision'], 'intent': 'submit',
            'steps': [first_line, {'id': 'second', 'text': '8 = (17/2)x'}, {'id': 'answer', 'text': 'x = 16/17'}],
        })
        assert fixed.status_code == 200, fixed.text
        assert fixed.json()['events'][-1]['response']['action'] == 'complete'


def test_unverified_photo_does_not_export_incorrect_learning_evidence(database, monkeypatch):
    body = ('그림의 직사각형 ABCD에서 M은 CD의 중점이다. BM을 접는 선으로 하여 C가 E에 오도록 접었다. '
            'E에서 AD에 내린 수선의 발이 F일 때 △DEF의 넓이를 구하여라.')

    class FoldReview(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            result = generated['result']
            result['solution'].update(problem_summary='접은 직사각형의 삼각형 넓이',
                                      solution_summary='접기 전후의 거리를 비교해 넓이를 구합니다.',
                                      final_answer='1944/625')
            result['review'].update(judgement='incorrect', first_error_step_id='first')
            result['review']['steps'][0].update(judgement='incorrect', reason='넓이를 구한 근거를 보여 주세요.')
            return generated

    solver = FoldReview()
    run_turn = session_service.run_turn
    monkeypatch.setattr(session_service, 'run_turn',
                        lambda *args, **kwargs: run_turn(*args, visual_client=solver, **kwargs))
    app = app_for(database, monkeypatch, Backend(body))
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved, body + '\n[사진에서 확인한 조건]\nBC=4, CD=6, BM=5, DM=MC, EF⊥AD.')
        session = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            'expected_input_version_number': version, 'target_text': body,
        }).json()
        response = client.post(f"/tutor-sessions/{session['id']}/turns", headers=HEADERS, json={
            'request_id': 'unsupported-photo-fold', 'expected_revision': session['revision'],
            'intent': 'submit', 'steps': [{'id': 'first', 'text': '넓이=1944/625'}],
        })
        assert response.status_code == 200, response.text
        event, = client.get(f"/tutor-sessions/{session['id']}/learning-evidence", headers=HEADERS).json()['events']
        assert event['verification']['tool_supported'] is False
        assert event['verification']['judgement'] == 'undetermined'
        assert len(solver.contexts) == 1
        assert event['visual_observation']['judgement'] == 'incorrect'
        assert event['visual_observation']['verified'] is False
        assert event['verification']['reason_code'] == 'visual_ai_review_only'
        assert event['verification']['first_error_step_id'] is None
        assert event['verification']['verified_error_code'] is None
        assert not event['attempt']['independent_verified']
        with submission_connection(database, write=True) as connection:
            save_student_input_version(connection, submission_id=sid, owner_id='student-A',
                                       content_text='수정한 문제 본문', expected_version_number=version)
        assert client.get(f"/tutor-sessions/{session['id']}/learning-evidence", headers=HEADERS).status_code == 409


def test_evidence_counts_hint_only_after_explicit_request(database, monkeypatch):
    body = '다음 방정식을 풀어라. 2x+6=12'
    app = app_for(database, monkeypatch, Backend(body), layout=TextOnlyLayout())
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved)
        session = client.post(f'/submissions/{sid}/tutor-sessions', headers=HEADERS, json={
            'expected_input_version_number': version, 'target_text': '2x+6=12',
        }).json()
        payload = {'request_id': 'first-verified-error', 'expected_revision': session['revision'],
                   'intent': 'submit', 'steps': [{'id': 'first', 'text': '2x=8'}, {'id': 'second', 'text': 'x=4'}]}
        endpoint = f"/tutor-sessions/{session['id']}"
        for _ in range(2):
            response = client.post(f'{endpoint}/turns', headers=HEADERS, json=payload)
            assert response.status_code == 200, response.text
        hint = {**payload, 'request_id': 'requested-verified-hint',
                'expected_revision': response.json()['revision'], 'intent': 'hint'}
        for _ in range(2):
            response = client.post(f'{endpoint}/turns', headers=HEADERS, json=hint)
            assert response.status_code == 200, response.text
        submit_event, hint_event = client.get(f'{endpoint}/learning-evidence', headers=HEADERS).json()['events']
        assert submit_event['verification']['judgement'] == 'incorrect'
        assert submit_event['verification']['first_error_step_id'] == 'first'
        assert submit_event['help']['hint_requests'] == 0
        assert submit_event['help']['hints_delivered'] == 0
        assert submit_event['attempt']['submit_count'] == 1
        assert hint_event['intent'] == 'hint' and hint_event['verification'] is None
        assert hint_event['help']['hint_requests'] == 1
        assert hint_event['help']['hints_delivered'] == 1
        assert hint_event['attempt']['submit_count'] == 1

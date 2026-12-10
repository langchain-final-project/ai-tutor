"""Test stored-photo help with synthetic images and a fake provider."""

from fastapi.testclient import TestClient
import pytest

from app.db.submissions import save_student_input_version, submission_connection
from app.tutor import vision_model
from app.tutor.session_model import TutorModelError
from scripts.setup_solution_flow import prepare
from test_web_problem_package import Backend, HEADERS, app_for, photo, upload_and_read


MULTIPLE = '다음 방정식을 풀어라.\n(1) x+2=3\n(2) x+5=9'
HELP = '사진을 보고 정리한 참고 풀이입니다.'


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'photo-help.sqlite3'
    prepare(path, create_empty=True)
    return path


@pytest.fixture
def calls(monkeypatch):
    records = []

    def generate(image, problem_text, *, mode):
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
        response = _ask(client, sid, mode='hint', target_choice_id='subquestion-2', expected_input_version_number=version)
        assert response.status_code == 200, response.text
        assert response.json()['target_choice_id'] == 'subquestion-2'
        assert response.json()['input_version_number'] == version
        assert calls == [(backend.calls[0][0], 'x+5=9', 'hint')]
        assert client.get('/tutor-sessions', headers=HEADERS).json() == []


def test_discards_answer_when_source_changes_during_generation(database, monkeypatch):
    app = app_for(database, monkeypatch, Backend())
    with TestClient(app) as client:
        sid, saved = upload_and_read(client, app)
        version = saved['latest_input']['version_number']

        def generate(image, problem_text, *, mode):
            with submission_connection(database, write=True) as connection:
                save_student_input_version(connection, submission_id=sid, owner_id='student-A',
                                           content_text='이전과 다른 사진 본문', expected_version_number=version)
            return HELP

        monkeypatch.setattr(vision_model, 'generate_visual_help', generate)
        response = _ask(client, sid, expected_input_version_number=version)
        assert response.status_code == 409, response.text
        assert HELP not in response.text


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
        response = _ask(client, _upload(client))
        assert response.status_code == 503
        assert 'private provider text' not in response.text


def test_photo_to_reference_to_recognized_and_checked_work(database, monkeypatch, calls):
    from app.tutor.work_photo import WorkPhotoLine

    body = '다음 방정식을 풀어라. 2x+6=12'
    app = app_for(database, monkeypatch, Backend(body))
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
        checked = snapshot['events'][-1]['response']['verification']
        assert (checked['judgement'], checked['completion']) == ('correct', 'complete')
        assert checked['steps'][0]['skipped']

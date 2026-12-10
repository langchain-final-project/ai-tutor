import json
import sqlite3
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from app.db.student_store import bank_connection
from app.db.submissions import submission_connection
from app.tutor import bank_recommendations as bank
from app.tutor.visual_solver import input_key
from test_tutor_api import tutor, login
from test_visual_tutor import photo, ocr_result


SOURCE = (r'두 점 A, B는 이차함수 \(y=3x^2+1\), 두 점 C, D는 \(y=2x^2\) 위에 있다. '
          '좌표축과 평행한 정사각형 ABCD의 넓이를 구하여라.')
IDS = ['M3_1_04_00043_65655.png', 'M3_1_04_00043_65656.png', 'M3_1_04_00043_65657.png']


@pytest.fixture
def bank_source(tutor, tmp_path, monkeypatch):
    database, app, client, runner, owner = tutor
    bank_db = tmp_path / 'bank.sqlite3'
    with sqlite3.connect(bank_db) as connection:
        connection.execute('''CREATE TABLE questions(id TEXT,grade INTEGER,semester INTEGER,unit_code TEXT,
            source_topic_code TEXT,source_topic_name TEXT,question_text TEXT,question_filename TEXT)''')
        for index, ident in enumerate(IDS):
            connection.execute('INSERT INTO questions VALUES(?,?,?,?,?,?,?,?)',
                (ident, 3, 1, '04', '9104052', '이차함수의 그래프와 도형의 넓이',
                 f'두 이차함수 y=x²-{index+2}, y=-x²+{index+2} 사이의 정사각형 넓이는?', ident))
    monkeypatch.setattr(bank, 'bank_connection', lambda _: bank_connection(bank_db))
    monkeypatch.setattr(bank, 'question_asset', lambda ident: ('question-archive', ident))
    monkeypatch.setattr('app.tutor.bank_assets.question_image', lambda ident: photo())
    class Pipeline:
        def stream(self, image):
            yield {'type': 'result', 'result': {**ocr_result(), 'text': SOURCE}}

    app.state.ocr_jobs.pipeline_factory = Pipeline
    monkeypatch.setattr('app.ocr_jobs.read_problem_visuals', lambda content, result, **kwargs: {**result, 'visual_readings': []})
    uploaded = client.post('/submissions/photo', files={'files': ('source.png', photo(), 'image/png')})
    sid = uploaded.json()['id']
    assert client.post(f'/submissions/{sid}/ocr').status_code == 202
    app.state.ocr_jobs.executor.submit(lambda: None).result(timeout=10)
    confirmed = client.post(f'/submissions/{sid}/confirm', json={'content_text': SOURCE, 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f'/submissions/{sid}/tutor-sessions', json={
        'expected_input_version_number': confirmed.json()['latest_input']['version_number'], 'target_text': SOURCE,
        'grade': 3, 'semester': 1, 'unit_code': '04', 'topic_code': '9104052'})
    assert started.status_code == 201, started.text
    session_id = started.json()['id']
    with submission_connection(database, write=True) as connection:
        row = connection.execute('SELECT problem_json,state_json FROM tutor_sessions WHERE id=?', (session_id,)).fetchone()
        problem, state = map(json.loads, row)
        state['last_work_fingerprint'] = 'submitted-work'
        state['visual_tutoring'] = {'status': 'completed', 'input_key': input_key(problem),
                                    'work_fingerprint': 'submitted-work', 'source': 'ai_review', 'verified': False}
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), session_id))
    return database, app, client, owner, session_id, sid


def test_unsupported_visual_type_recommends_bank_practice_without_granting_mastery(bank_source):
    _, _, client, _, session_id, _ = bank_source
    response = client.get(f'/tutor-sessions/{session_id}/learning-availability')
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['available'] is False  # The old verified learning-cycle contract is unchanged.
    suggestions = result['bank_recommendations']
    assert suggestions['type_code'] == '9104052' and len(suggestions['items']) == 1
    assert suggestions['mastery_claim'] is False and suggestions['requires_input_confirmation'] is True
    assert all('answer' not in item for item in suggestions['items'])
    state = client.get(f'/tutor-sessions/{session_id}').json()['state']
    assert not state['solved'] and not state['independent_verified']


def test_open_recommendation_preserves_photo_requires_confirmation_and_reuses_retry(bank_source):
    _, _, client, _, session_id, _ = bank_source
    result = client.get(f'/tutor-sessions/{session_id}/learning-availability').json()
    ident = result['bank_recommendations']['items'][0]['question_id']
    url = f'/tutor-sessions/{session_id}/bank-recommendations/{ident}/open'
    opened = client.post(url, json={})
    assert opened.status_code == 200, opened.text
    submission_id = opened.json()['submission_id']
    assert client.post(url, json={}).json()['submission_id'] == submission_id
    submission = client.get(f'/submissions/{submission_id}').json()
    assert submission['input_kind'] == 'photo' and not submission['latest_input']['confirmed_at']
    assert client.get(f'/submissions/{submission_id}/photo').content == photo()
    assert submission['problem_package']['origin'] == 'problem_bank'
    assert submission['problem_package']['bank_reference']['source_session_id'] == session_id
    remaining = client.get(f'/tutor-sessions/{session_id}/learning-availability').json()
    assert len(remaining['bank_recommendations']['items']) == 1
    assert ident not in {item['question_id'] for item in remaining['bank_recommendations']['items']}
    confirmed = client.post(f'/submissions/{submission_id}/confirm', json={
        'content_text': submission['latest_input']['content_text'], 'expected_version_number': 1})
    assert confirmed.status_code == 200, confirmed.text
    started = client.post(f'/submissions/{submission_id}/tutor-sessions', json={
        'expected_input_version_number': confirmed.json()['latest_input']['version_number'],
        'target_text': submission['latest_input']['content_text']})
    assert started.status_code == 201, started.text
    assert started.json()['problem_visuals'] == [{'id': 'source', 'kind': 'source'}]


def test_recommendations_enforce_owner_current_version_and_completed_work(bank_source):
    database, app, client, _, session_id, submission_id = bank_source
    url = f'/tutor-sessions/{session_id}/bank-recommendations/{IDS[0]}/open'
    with TestClient(app) as other:
        assert other.post(url, json={}).status_code == 401
        login(other, 'bank-other@example.com')
        assert other.post(url, json={}).status_code == 404
    assert client.post(f'/tutor-sessions/{session_id}/bank-recommendations/M3_1_04_99999_99999.png/open', json={}).status_code == 422
    with submission_connection(database, write=True) as connection:
        state = json.loads(connection.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (session_id,)).fetchone()[0])
        state['visual_tutoring']['status'] = 'in_progress'
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), session_id))
    assert 'bank_recommendations' not in client.get(f'/tutor-sessions/{session_id}/learning-availability').json()
    assert client.post(url, json={}).status_code == 409
    assert client.post(f'/submissions/{submission_id}/confirm', json={
        'content_text': SOURCE + ' 추가 조건', 'expected_version_number': 1}).status_code == 200
    assert client.post(url, json={}).status_code == 409


def test_missing_original_images_are_not_offered(bank_source, monkeypatch):
    _, _, client, _, session_id, _ = bank_source
    monkeypatch.setattr(bank, 'question_asset', lambda ident: None)
    result = client.get(f'/tutor-sessions/{session_id}/learning-availability').json()
    assert 'bank_recommendations' not in result


def test_bank_assets_use_only_question_archives_and_reject_duplicate_names(tmp_path, monkeypatch):
    from app.tutor import bank_assets

    monkeypatch.setattr(bank_assets, 'DEFAULT_DATASET_ROOT', tmp_path)
    root = tmp_path / '3.개방데이터/1.데이터/Training/01.원천데이터/중3'
    root.mkdir(parents=True)
    with ZipFile(root / 'TS_2.모범답안_중학교_3학년.zip', 'w') as archive:
        archive.writestr('answers/' + IDS[0], photo())
    assert bank_assets.question_asset(IDS[0]) is None
    questions = root / 'TS_1.문제_중학교_3학년.zip'
    with ZipFile(questions, 'w') as archive:
        archive.writestr('questions/' + IDS[0], photo())
    assert bank_assets.question_image(IDS[0]) == photo()
    with ZipFile(questions, 'w') as archive:
        archive.writestr('one/' + IDS[0], photo())
        archive.writestr('two/' + IDS[0], photo())
    assert bank_assets.question_asset(IDS[0]) is None
    with pytest.raises(ValueError):
        bank_assets.question_image('../' + IDS[0])

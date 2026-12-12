import json
import sqlite3
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from app.db.student_store import bank_connection
from app.db.submissions import submission_connection
from app.tutor import bank_recommendations as bank
from app.tutor.visual_solver import input_key
from app.tutor.visual_classification import VisualClassification, original_reference, reconcile_classification
from test_tutor_api import tutor, login
from test_visual_tutor import photo, ocr_result


SOURCE = (r'두 점 A, B는 이차함수 \(y=3x^2+1\), 두 점 C, D는 \(y=2x^2\) 위에 있다. '
          '좌표축과 평행한 정사각형 ABCD의 넓이를 구하여라.')
IDS = ['M3_1_04_00043_65655.png', 'M3_1_04_00043_65656.png', 'M3_1_04_00043_65657.png']


def confirm_visual_type(problem, state):
    """A completed-image-review fixture; real provider reconciliation has API coverage."""
    selected = original_reference(problem)['selected_type']
    code = selected['source_topic_code']
    scope = {'grade': int(code[0])-6, 'semester': int(code[1]), 'unit_code': code[2:4], 'unit_name': '이차함수'}
    observation = VisualClassification(status='ready', representation='function_graph',
        grade=scope['grade'], semester=scope['semester'], unit_code=scope['unit_code'],
        concept_name='이차함수와 도형의 넓이', task='그래프 위의 도형 넓이를 구한다.',
        candidate_topic_code=code, evidence=['본문의 함수식과 그림의 도형 배치'], image_ids=['source'])
    reference = reconcile_classification(problem, observation, {'catalog_available': True,
        'candidate_types': [{**selected, 'scope': scope}]}, image_ids={'source'})
    state['_visual_type_review'] = {'input_key': input_key(problem), 'type_match': reference,
                                     'observation': observation.model_dump()}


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
        confirm_visual_type(problem, state)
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


@pytest.mark.parametrize('body', [{}, {'start_tutor': True}])
def test_recommendations_enforce_owner_current_version_and_completed_work(bank_source, body):
    database, app, client, _, session_id, submission_id = bank_source
    url = f'/tutor-sessions/{session_id}/bank-recommendations/{IDS[0]}/open'
    with TestClient(app) as other:
        assert other.post(url, json=body).status_code == 401
        login(other, 'bank-other@example.com')
        assert other.post(url, json=body).status_code == 404
    assert client.post(f'/tutor-sessions/{session_id}/bank-recommendations/M3_1_04_99999_99999.png/open', json=body).status_code == 422
    with submission_connection(database, write=True) as connection:
        state = json.loads(connection.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (session_id,)).fetchone()[0])
        state['visual_tutoring']['status'] = 'in_progress'
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), session_id))
    assert 'bank_recommendations' not in client.get(f'/tutor-sessions/{session_id}/learning-availability').json()
    assert client.post(url, json=body).status_code == 409
    assert client.post(f'/submissions/{submission_id}/confirm', json={
        'content_text': SOURCE + ' 추가 조건', 'expected_version_number': 1}).status_code == 200
    assert client.post(url, json=body).status_code == 409


@pytest.mark.parametrize('previously_opened', [False, True])
def test_direct_practice_starts_once_with_original_pixels_and_no_ocr_or_tutor_call(bank_source, monkeypatch, previously_opened):
    database, _, client, _, session_id, _ = bank_source
    ident = client.get(f'/tutor-sessions/{session_id}/learning-availability').json()['bank_recommendations']['items'][0]['question_id']
    url = f'/tutor-sessions/{session_id}/bank-recommendations/{ident}/open'
    if previously_opened:
        pending = client.post(url, json={})
        assert pending.status_code == 200
    with submission_connection(database) as connection:
        jobs_before = connection.execute('SELECT COUNT(*) FROM problem_ocr_jobs').fetchone()[0]
    def unexpected(*args, **kwargs):
        raise AssertionError('Opening bank practice must not run OCR or model inference')
    monkeypatch.setattr('app.ocr_jobs.OCRJobManager.start', unexpected)
    opened = client.post(url, json={'start_tutor': True})
    assert opened.status_code == 200, opened.text
    result = opened.json()
    assert result['review_required'] is False
    if previously_opened:
        assert result['submission_id'] == pending.json()['submission_id']
    assert client.post(url, json={'start_tutor': True}).json() == result
    target = client.get(f'/tutor-sessions/{result["session_id"]}').json()
    assert target['submission_id'] == result['submission_id']
    assert target['problem_visuals'] == [{'id': 'source', 'kind': 'source'}]
    assert target['type_match']['method'] == 'terra_visual_crosscheck'
    assert target['type_match']['crosscheck']['status'] == 'pending'
    assert target['type_match']['selected_type'] is None
    assert target['type_match']['classifier_reference']['method'] == 'problem_bank_label'
    assert target['type_match']['classifier_reference']['selected_type']['source_topic_code'] == '9104052'
    assert target['attempt_mode'] == 'practice' and target['state']['hint_count'] == 0
    assert not target['state']['solved'] and not target['state']['independent_verified']
    assert target['events'] == []
    assert client.get(f'/tutor-sessions/{result["session_id"]}/visuals/source').content == photo()
    with submission_connection(database) as connection:
        assert connection.execute('SELECT COUNT(*) FROM problem_ocr_jobs').fetchone()[0] == jobs_before
        saved = json.loads(connection.execute('SELECT problem_json FROM tutor_sessions WHERE id=?', (result['session_id'],)).fetchone()[0])
        assert saved['input_confirmation_source'] == 'problem_bank'
        assert saved['bank_reference']['question_id'] == ident
        assert 'learning_context' not in saved
        assert connection.execute('SELECT COUNT(*) FROM tutor_sessions WHERE submission_id=?', (result['submission_id'],)).fetchone()[0] == 1


def test_direct_practice_does_not_accept_unconfirmed_student_edits(bank_source):
    _, _, client, _, session_id, _ = bank_source
    url = f'/tutor-sessions/{session_id}/bank-recommendations/{IDS[0]}/open'
    opened = client.post(url, json={})
    assert opened.status_code == 200, opened.text
    submission_id = opened.json()['submission_id']
    source = client.get(f'/submissions/{submission_id}').json()
    changed = client.patch(f'/submissions/{submission_id}/input', json={
        'content_text': source['latest_input']['content_text'] + ' 추가한 조건', 'expected_version_number': 1,
    })
    assert changed.status_code == 200, changed.text
    result = client.post(url, json={'start_tutor': True})
    assert result.status_code == 200, result.text
    assert result.json() == {'submission_id': submission_id, 'review_required': True}
    source = client.get(f'/submissions/{submission_id}').json()
    assert not source['latest_input']['confirmed_at'] and source['latest_input']['version_number'] == 2


def test_direct_practice_preserves_target_selection_for_multi_question_bank_items(bank_source, tmp_path):
    _, _, client, _, session_id, _ = bank_source
    with sqlite3.connect(tmp_path / 'bank.sqlite3') as connection:
        connection.execute('DELETE FROM questions WHERE id<>?', (IDS[0],))
        connection.execute('UPDATE questions SET question_text=? WHERE id=?', (
            '공통 그림을 보고 답하시오.\n6\n선분의 길이를 구하시오.\n7\n도형의 넓이를 구하시오.', IDS[0]))
    url = f'/tutor-sessions/{session_id}/bank-recommendations/{IDS[0]}/open'
    opened = client.post(url, json={'start_tutor': True})
    assert opened.status_code == 200, opened.text
    result = opened.json()
    assert result['review_required'] is True and 'session_id' not in result
    source = client.get(f'/submissions/{result["submission_id"]}').json()
    assert not source['latest_input']['confirmed_at']
    choices = client.get(f'/submissions/{result["submission_id"]}/tutor-targets').json()
    assert choices['status'] == 'selection_required' and len(choices['choices']) == 2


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

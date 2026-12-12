import base64
from hashlib import sha256
from io import BytesIO
import json

from PIL import Image
import pytest

from app.db import tutor_sessions
from app.db.submissions import submission_connection
from app.tutor.completion import tutoring_status
from test_tutor_api import tutor, login, problem, start, turn
from test_bank_recommendations import bank_source


def ending(session, **changes):
    return {'request_id': 'student-ending-001', 'expected_revision': session['revision'],
            'student_text': '', 'steps': [], 'work_input_mode': 'keyboard', **changes}


def test_end_empty_tutor_persists_without_granting_correctness_or_calling_model(tutor):
    database, _, client, runner, _ = tutor
    session = start(client, problem(client))
    assert session['tutoring_status']['status'] == 'in_progress'
    body = ending(session)
    url = f"/tutor-sessions/{session['id']}/end"
    response = client.post(url, json=body)
    assert response.status_code == 200, response.text
    closed = response.json()
    assert closed['tutoring_status']['status'] == 'completed'
    assert closed['tutoring_status']['reason'] == 'student'
    assert not closed['state']['solved'] and not closed['state']['independent_verified']
    assert closed['state']['attempts'] == session['state']['attempts']
    assert closed['can_submit'] is False and runner.calls == [] and closed['events'] == []
    assert client.get(f"/tutor-sessions/{session['id']}").json()['tutoring_status'] == closed['tutoring_status']
    assert client.get('/tutor-sessions').json()[0]['tutoring_status'] == closed['tutoring_status']
    assert client.post(url, json=body).json()['revision'] == closed['revision']
    assert client.post(url, json={**body, 'student_text': 'changed'}).status_code == 409
    assert client.post(f"/tutor-sessions/{session['id']}/turns", json=turn(revision=closed['revision'])).status_code == 409
    with submission_connection(database) as connection:
        assert connection.execute('SELECT COUNT(*) FROM learning_paths').fetchone()[0] == 0


def test_end_retains_help_history_and_unreviewed_keyboard_draft(tutor):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    helped = client.post(f"/tutor-sessions/{session['id']}/turns", json=turn()).json()
    body = ending(helped, steps=[{'id': 'draft', 'text': 'x=999', 'state': 'active'}], student_text='여기까지 풀었어요')
    closed = client.post(f"/tutor-sessions/{session['id']}/end", json=body)
    assert closed.status_code == 200, closed.text
    state = closed.json()['state']
    assert state['last_steps'] == body['steps'] and state['last_student_text'] == body['student_text']
    assert closed.json()['events'] == helped['events'] and len(runner.calls) == 1
    assert state['hint_count'] == helped['state']['hint_count']
    assert state['session_end']['work_reviewed'] is False
    assert state['solved'] is False


def test_end_saves_original_notebook_without_ocr_and_keeps_it_owner_scoped(tutor):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    buffer = BytesIO()
    Image.new('RGB', (30, 40), 'white').save(buffer, format='PNG')
    content = buffer.getvalue()
    notebook = [{'id': 'page-1', 'sha256': sha256(content).hexdigest(), 'has_diagram': True,
                 'data_url': 'data:image/png;base64,' + base64.b64encode(content).decode()}]
    response = client.post(f"/tutor-sessions/{session['id']}/end", json=ending(session, notebook=notebook))
    assert response.status_code == 200, response.text
    saved = response.json()
    assert 'data:image/png' not in json.dumps(saved) and runner.calls == []
    image_url = saved['state']['last_notebook']['pages'][0]['image_url'].removeprefix('/api')
    assert client.get(image_url).content == content
    login(client, 'another-ending-owner@example.com')
    assert client.get(image_url).status_code == 404
    assert client.post(f"/tutor-sessions/{session['id']}/end", json=ending(session)).status_code == 404


def test_end_validates_revision_and_image_digest_before_saving(tutor):
    _, _, client, _, _ = tutor
    session = start(client, problem(client))
    url = f"/tutor-sessions/{session['id']}/end"
    assert client.post(url, json={**ending(session), 'expected_revision': 5}).status_code == 409
    assert client.post(url, json=ending(session, notebook=[{'id': 'page', 'sha256': '0' * 64,
        'data_url': 'data:image/png;base64,ZmFrZQ==', 'has_diagram': False}])).status_code == 422
    assert client.get(f"/tutor-sessions/{session['id']}").json()['tutoring_status']['status'] == 'in_progress'


def test_late_model_response_cannot_reopen_ended_tutor(tutor):
    database, _, client, runner, owner = tutor
    session = start(client, problem(client))
    request = turn()
    with submission_connection(database, write=True) as connection:
        reservation, _ = tutor_sessions.reserve(connection, owner_id=owner, session_id=session['id'], request=request)
    response = client.post(f"/tutor-sessions/{session['id']}/end", json=ending(session))
    assert response.status_code == 200, response.text
    result = runner(reservation['problem'], reservation['state'], reservation['events'], request)
    with submission_connection(database, write=True) as connection:
        assert tutor_sessions.finish(connection, owner_id=owner, session_id=session['id'], reservation=reservation, result=result) is False
    saved = client.get(f"/tutor-sessions/{session['id']}").json()
    assert saved['tutoring_status']['reason'] == 'student' and saved['events'] == [] and saved['pending_request'] is None


def test_student_ending_unlocks_one_bank_recommendation_without_mastery(bank_source):
    database, _, client, _, sid, _ = bank_source
    with submission_connection(database, write=True) as connection:
        state = json.loads(connection.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (sid,)).fetchone()[0])
        state.pop('visual_tutoring', None)
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), sid))
    session = client.get(f'/tutor-sessions/{sid}').json()
    closed = client.post(f'/tutor-sessions/{sid}/end', json=ending(session))
    assert closed.status_code == 200, closed.text
    availability = client.get(f'/tutor-sessions/{sid}/learning-availability').json()
    assert availability['available'] is False
    assert len(availability['bank_recommendations']['items']) == 1
    assert availability['bank_recommendations']['mastery_claim'] is False
    ident = availability['bank_recommendations']['items'][0]['question_id']
    opened = client.post(f'/tutor-sessions/{sid}/bank-recommendations/{ident}/open', json={'start_tutor': True})
    assert opened.status_code == 200, opened.text
    assert opened.json()['session_id'] != sid and not opened.json()['review_required']


def test_verified_and_ai_completion_remain_separate_from_student_ending():
    event = {'intent': 'submit', 'created_at': '2026-12-11', 'response': {'verification': {'judgement': 'correct', 'completion': 'complete'}}}
    assert tutoring_status({'solved': True}, [event])['reason'] == 'solved'
    assert tutoring_status({'solved': True}, [])['status'] == 'in_progress'
    assert tutoring_status({'solved': False, 'visual_tutoring': {'status': 'completed'}})['reason'] == 'solved'

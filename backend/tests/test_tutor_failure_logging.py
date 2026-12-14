"""Expose the failure stage to server logs without retaining student input."""
import logging
import sqlite3

from app.db import tutor_sessions as records
from app.tutor.inference import ModelBusy
from app.tutor.inference import TutorModelError
from test_tutor_api import tutor, problem, start


def body():
    return {'request_id': 'failure-diagnostic-001', 'expected_revision': 0,
            'intent': 'submit', 'student_text': 'private-student-input', 'steps': []}


def test_model_queue_failure_is_logged_and_leaves_retryable_input(tutor, caplog):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))

    def busy(*args):
        raise ModelBusy('튜터 요청이 많아요. 잠시 뒤 같은 요청으로 다시 시도해 주세요.')

    runner.hook = busy
    with caplog.at_level(logging.WARNING, logger='app.tutor_api'):
        response = client.post(f"/tutor-sessions/{session['id']}/turns", json=body())
    assert response.status_code == 503 and response.headers['Retry-After'] == '2'
    assert '튜터 모델 대기 한도 초과' in caplog.text
    assert 'private-student-input' not in caplog.text
    stored = client.get(f"/tutor-sessions/{session['id']}").json()
    assert stored['revision'] == 0 and stored['pending_request']['status'] == 'failed'


def test_storage_failure_is_logged_with_operation_without_student_input(tutor, monkeypatch, caplog):
    _, _, client, _, _ = tutor
    session = start(client, problem(client))

    def finish(*args, **kwargs):
        raise sqlite3.OperationalError('private-student-input')

    monkeypatch.setattr(records, 'finish', finish)
    with caplog.at_level(logging.ERROR, logger='app.tutor_api'):
        response = client.post(f"/tutor-sessions/{session['id']}/turns", json=body())
    assert response.status_code == 503
    assert 'operation=finish' in caplog.text and 'OperationalError' in caplog.text
    assert 'private-student-input' not in caplog.text


def test_invalid_ocr_claim_remains_unverified_and_retryable(tutor):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))

    def missing(*args):
        raise TutorModelError('invalid OCR claim') from ValueError('missing original')

    runner.hook = missing
    response = client.post(f"/tutor-sessions/{session['id']}/turns", json=body())
    assert response.status_code == 503
    stored = client.get(f"/tutor-sessions/{session['id']}").json()
    assert stored['revision'] == 0 and stored['events'] == []
    assert stored['pending_request']['status'] == 'failed'

"""Exercise the default tutor runner with a confirmed photo in temporary SQLite."""

from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from test_absolute_extrema import TARGET as ABS, WORK as ABS_WORK
from test_circumcenter_radius_work import TARGET as CIRCLE, WORK as CIRCLE_WORK
from test_frequency_step_review import TARGET as TABLE, WORK as TABLE_WORK, SELECTED
from test_notebook_tutor import page
from test_tutor_policy import request
from test_visual_help_api import _confirm, database, disable_live_terra
from test_visual_tutor import Solver
from test_web_problem_package import Backend, HEADERS, app_for, photo, upload_and_read


def _submit(database, monkeypatch, target, lines, **options):
    monkeypatch.setenv('DIDGO_TYPE_BANK_DATABASE', str(database))
    app = app_for(database, monkeypatch, Backend(target))
    with TestClient(app, headers=HEADERS) as client:
        sid, saved = upload_and_read(client, app)
        version = _confirm(client, sid, saved, target)
        started = client.post(f'/submissions/{sid}/tutor-sessions', json={
            'expected_input_version_number': version, 'target_text': target,
        })
        assert started.status_code == 201, started.text
        session = started.json()
        assert session['problem_visuals'] == [{'id': 'source', 'kind': 'source'}]

        # Count original-photo reads only during tutoring, after upload and OCR.
        load = Mock(return_value=photo())
        terra = Solver()
        unexpected = Mock(side_effect=AssertionError('Unexpected text model call'))
        monkeypatch.setattr('app.student_photo_r2.read_photo_bytes', load)
        monkeypatch.setattr('app.tutor.text_fallback.configured_terra_timeout', lambda: 30)
        monkeypatch.setattr('app.tutor.visual_service.TerraVisualSolver', lambda: terra)
        monkeypatch.setattr('app.tutor.visual_service.TerraTextSolver', unexpected)
        monkeypatch.setattr('app.tutor.session_service.create_tutor_client', unexpected)
        endpoint = f"/tutor-sessions/{session['id']}"
        body = dict(request('submit', *lines), request_id='selective-submit',
                    expected_revision=session['revision'], **options)
        posted = client.post(endpoint + '/turns', json=body)
        assert posted.status_code == 200, posted.text
        assert client.post(endpoint + '/turns', json=body).status_code == 200
        snapshot = client.get(endpoint).json()
        event, = snapshot['events']
        assert event['response'] == posted.json()['events'][0]['response']
        unexpected.assert_not_called()
        return snapshot['state'], event['response'], load, terra


@pytest.mark.parametrize('target,lines', [(ABS, ABS_WORK), (CIRCLE, CIRCLE_WORK)])
def test_confirmed_handwriting_verified_and_saved_without_original_or_model(database, monkeypatch, target, lines):
    notebook = page()
    state, response, load, terra = _submit(database, monkeypatch, target, lines,
                                           work_input_mode='handwriting', notebook=[notebook])
    load.assert_not_called()
    assert not terra.contexts
    assert state['last_notebook']['pages'][0]['sha256'] == notebook['sha256']
    assert state['solved'] and response['action'] == 'complete'
    assert response['tool_supported'] and response['verification']['judgement'] == 'correct'
    assert [step['judgement'] for step in response['verification']['steps']] == ['correct'] * 5


def test_unconfirmed_table_count_loads_original_once_and_keeps_ai_review_separate(database, monkeypatch):
    state, response, load, terra = _submit(database, monkeypatch, TABLE, TABLE_WORK)
    load.assert_called_once()
    problem, = terra.problems
    assert problem['_visual_images'][0]['id'] == 'source'
    assert not state['solved'] and response['verification']['action'] == 'unsupported'
    assert response['visual_review']['verified'] is False
    assert len(response['visual_review']['steps']) == 7


def test_confirmed_table_count_skips_original_and_verifies_all_seven_rows(database, monkeypatch):
    target = TABLE + '\n[사진에서 확인한 조건]\n' + SELECTED
    state, response, load, terra = _submit(database, monkeypatch, target, TABLE_WORK)
    load.assert_not_called()
    assert not terra.contexts and state['solved']
    assert response['action'] == 'complete'
    assert [step['judgement'] for step in response['verification']['steps']] == ['correct'] * 7

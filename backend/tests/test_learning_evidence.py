"""Public evidence boundaries and the local Terra integration."""

import json

from fastapi.testclient import TestClient

from app.db.learning_evidence import _GraphHistory, _visual_observation
from test_tutor_api import login, problem, start, tutor, turn
from test_visual_tutor import RECTANGLE_STEPS, RepairSolver, Solver, problem as visual_problem, request as visual_request
from app.tutor.session_service import run_turn


def test_evidence_api_is_owner_scoped_cursor_bound_and_rejects_stale_input(tutor):
    _, app, client, _, _ = tutor
    submission_id = problem(client)
    session = start(client, submission_id)
    url = f"/tutor-sessions/{session['id']}/learning-evidence"
    assert client.get(url).json() == {'events': [], 'next_after_turn_id': 0, 'has_more': False}
    for index, intent in enumerate(('hint', 'submit')):
        result = client.post(f"/tutor-sessions/{session['id']}/turns", json=turn(
            f'evidence-request-{index:03}', revision=index, intent=intent))
        assert result.status_code == 200, result.text
    first = client.get(url, params={'limit': 1})
    assert first.status_code == 200
    assert first.headers['cache-control'] == 'private, no-store'
    page = first.json()
    assert page['has_more']
    assert page['events'][0]['verification'] is None
    second = client.get(url, params={'after_turn_id': page['next_after_turn_id']}).json()
    assert not second['has_more']
    event, = second['events']
    assert event['verification'] is None  # The fixture runner makes no proof claims.
    assert event['help']['hint_requests'] == 1
    assert 'steps' not in json.dumps(event)
    assert client.get(url, params={'limit': 0}).status_code == 422
    with TestClient(app) as other:
        assert other.get(url).status_code == 401
        login(other, 'evidence-other@example.com')
        assert other.get(url).status_code == 404
    updated = client.patch(f'/submissions/{submission_id}/input', json={
        'content_text': '2x=8', 'expected_version_number': 1,
    })
    assert updated.status_code == 200, updated.text
    assert client.get(url).status_code == 409


def test_terra_completion_exports_ai_corrections_without_verified_mastery():
    result = run_turn(visual_problem(), {}, [], visual_request('submit', RECTANGLE_STEPS), visual_client=RepairSolver())
    observation = _visual_observation(result['response'])
    assert observation['verified'] is False
    assert observation['tutoring_completed']
    assert observation['corrections'] == [
        {'step_id': 's3', 'superseded_by_step_id': 's4'},
        {'step_id': 's6', 'superseded_by_step_id': 's8'},
    ]
    assert 'solution_summary' not in json.dumps(observation)
    event = {
        'event_id': 'tutor-turn:1', 'occurred_at': '2026-12-10T00:00:00Z',
        'learner_id': 'anonymous-student', 'session_id': 1, 'session_revision': 1,
        'intent': 'submit', 'attempt_mode': 'practice',
        'problem_ref': {'submission_id': 1, 'input_version_number': 1,
                        'target_choice_id': None, 'bank_question_id': None},
        'concept_mapping': {'status': 'unknown'},
        'verification': {'tool_supported': False, 'judgement': 'undetermined', 'completion': 'unknown'},
        'attempt': {'submit_count': 1, 'independent_verified': result['state']['independent_verified']},
        'help': {'hint_requests': 0, 'more_help_requests': 0, 'hints_delivered': 0,
                 'photo_explanations_viewed': 0, 'answer_revealed': False, 'assisted': False},
        'visual_observation': observation,
    }
    exported = _GraphHistory(None, None).project(event, response=result['response'], solved=result['state']['solved'])
    assert exported['performance'] == 'unknown'
    assert exported['verification']['verified_complete'] is False
    assert exported['attempt_history']['independent_verified'] is False
    assert exported['attempt_history']['verified_error_count'] == 0
    assert exported['visual_observation'] == observation


def test_visual_guidance_uses_the_same_escalation_and_completion_contract():
    first = run_turn(visual_problem(), {}, [], visual_request('hint'), visual_client=Solver())
    assert first['response']['guidance'] == {'kind': 'hint', 'next_hint_intent': 'more_help'}
    second = run_turn(visual_problem(), first['state'], [], visual_request('more_help'), visual_client=Solver())
    assert second['response']['guidance']['next_hint_intent'] is None

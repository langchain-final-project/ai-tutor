import json
import sqlite3

from app.db import learning_paths
from app.db.submissions import submission_connection
from app.tutor.problem_target import prepare_target
from app.tutor.proportion_context import DIRECT_PROPORTION
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn


learner = _learner_fixture


def test_confirmed_equation_stays_bound_and_obsolete_mismatched_target_cannot_submit(learner):
    database, _, client, source, _ = learner
    endpoint = f"/submissions/{source['submission_id']}/tutor-sessions"
    started = client.post(endpoint, json={'expected_input_version_number': 1, 'target_text': 'x=7'})
    assert started.status_code == 201
    assert started.json()['id'] == source['id']
    assert started.json()['target_text'] == source['target_text'] == '2x+3=17'

    with submission_connection(database, write=True) as connection:
        # Before target binding, a caller could store a different equation for this input version.
        saved = connection.execute('SELECT problem_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()
        problem = json.loads(saved[0])
        problem.update(target_text='x=7', target_input_text='x=7')
        legacy_id = connection.execute('''INSERT INTO tutor_sessions
            (submission_id,input_version_id,subject,target_text,target_sha256,problem_json,state_json)
            SELECT submission_id,input_version_id,subject,?,?,?,state_json FROM tutor_sessions WHERE id=?''',
            ('x=7', 'legacy-target-hash', json.dumps(problem), source['id'])).lastrowid
    rejected = client.post(f'/tutor-sessions/{legacy_id}/turns', json={
        'request_id': 'wrong-original-turn', 'expected_revision': 0, 'intent': 'submit',
        'student_text': '', 'steps': [{'id': 'line-1', 'text': 'x=7'}],
    })
    assert rejected.status_code == 409
    history = client.get(f'/tutor-sessions/{legacy_id}').json()
    assert history['revision'] == 0 and not history['can_submit']


def test_unknown_subquestion_cannot_be_sent_without_a_choice_id(learner):
    _, _, client, _, _ = learner
    text = '다음 방정식들을 풀어라.\n(1) 2x+3=17\n(2) x+2=5'
    source = client.post('/submissions/text', json={'content_text': text}).json()
    endpoint = f"/submissions/{source['id']}"
    assert client.post(endpoint + '/confirm', json={'content_text': text, 'expected_version_number': 1}).status_code == 200
    choices = client.get(endpoint + '/tutor-targets').json()['choices']
    assert len(choices) == 2
    unrelated = client.post(endpoint + '/tutor-sessions', json={'expected_input_version_number': 1, 'target_text': 'x=7'})
    assert unrelated.status_code == 422
    allowed = client.post(endpoint + '/tutor-sessions', json={
        'expected_input_version_number': 1, 'target_text': choices[1]['display_text'],
    })
    assert allowed.status_code == 201
    assert allowed.json()['target_text'] == choices[1]['target_text']


def test_public_independent_session_hides_strategy_and_certifies_input_without_help(learner):
    _, _, client, _, _ = learner
    source = new_tutor(client, '시속 48 km로 달리는 자동차가 x시간 동안 달린 거리를 y km라고 한다. '
                      '두 변수 사이의 관계를 말하고 x와 y 사이의 관계식을 구하여라.')
    path = next_activity(client, start(client, source))
    assert path['type']['code'] == DIRECT_PROPORTION
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    assert practice['type_match']['selected_type']['source_topic_code'] == DIRECT_PROPORTION
    problem = prepare_target(practice['target_text']).problem
    work = (f'y={problem.constant}x',)
    if problem.missing:
        work += tuple(f'x={x}, y={problem.constant * x}' for x in problem.missing)
    completed, _ = turn(client, practice['id'], lines=work)
    assert completed['state']['solved']
    active = next_activity(client, read(client, path))
    independent = client.get(f"/tutor-sessions/{active['active_session_id']}").json()
    assert independent['attempt_mode'] == 'independent'
    assert independent['type_match'] is None
    assert 'type_code' not in independent['learning_context']
    assert 'goal_concept' not in independent['state']
    assert 'work_instruction' not in independent['target_selection']
    assert '일정' not in independent['target_selection']['message']
    unresolved, _ = turn(client, independent['id'], lines=('?',))
    assert unresolved['state']['hint_count'] == 0 and not unresolved['state']['assisted']
    assert 'goal_concept' not in unresolved['events'][-1]['state_after']
    assert '나누' not in unresolved['events'][-1]['response']['message']


def test_failed_learning_finish_can_immediately_retry_same_turn(learner, monkeypatch):
    _, _, client, source, _ = learner
    path = next_activity(client, start(client, source))
    endpoint = f"/tutor-sessions/{path['active_session_id']}"
    request = {'request_id': 'finish-retry-once', 'expected_revision': 0, 'intent': 'submit',
               'student_text': '', 'steps': [{'id': 'line-1', 'text': 'x=999'}]}
    original = learning_paths.record_tutor_result

    def fail_first(*args, **kwargs):
        monkeypatch.setattr(learning_paths, 'record_tutor_result', original)
        raise sqlite3.OperationalError('simulated write failure')

    monkeypatch.setattr(learning_paths, 'record_tutor_result', fail_first)
    assert client.post(endpoint + '/turns', json=request).status_code == 503
    failed = client.get(endpoint).json()
    assert failed['revision'] == 0 and failed['events'] == []
    assert failed['pending_request']['status'] == 'failed'
    retried = client.post(endpoint + '/turns', json=request)
    assert retried.status_code == 200, retried.text
    assert retried.json()['revision'] == 1 and len(retried.json()['events']) == 1
    assert client.post(endpoint + '/turns', json=request).json() == retried.json()

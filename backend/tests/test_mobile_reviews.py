"""웹·모바일이 같은 검증, 자동 복습 예약과 기존 기록을 사용하는지 확인한다."""

from datetime import UTC, datetime, timedelta
import json

from fastapi.testclient import TestClient
import pytest

from app.db import learning_paths
from app.db.auth import metadata
from app.db.connection import build_engine
from app.db.solution_records import solution_connection
from app.student_api import create_student_app
from app.tutor.step_verifier import _equation
from test_learning_paths import equation_work, login, new_tutor, next_activity, no_pipeline, read, runner, setup, turn

_EMAIL = 'mobile-study@example.test'


def _app(database):
    return create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)


@pytest.fixture
def study(tmp_path, monkeypatch):
    database = tmp_path / 'mobile-study.sqlite3'
    setup.prepare(database, create_empty=True)
    engine = build_engine(f'sqlite:///{database}')
    metadata.create_all(engine)
    engine.dispose()
    clock = {'now': datetime(2026, 12, 7, 14, 20, tzinfo=UTC)}
    monkeypatch.setattr(learning_paths, '_now', lambda now=None: now or clock['now'])
    with TestClient(_app(database)) as client:
        login(client, _EMAIL)
        source = new_tutor(client, '2x+3=17')
        turn(client, source['id'], lines=('x=7',))
        path = client.post(f"/tutor-sessions/{source['id']}/learning-path", json={}).json()
        yield client, path, clock, database


def adopt(client, path):
    response = client.post(f"/mobile/learning-paths/{path['id']}/adopt", json={})
    assert response.status_code == 200, response.text
    return response.json()


def submit(client, path):
    session_id = path['active_session_id']
    target = client.get(f'/tutor-sessions/{session_id}').json()['target_text']
    answer = _equation(target, 'x')['root']
    lines = equation_work(target, answer)
    result, payload = turn(client, session_id, lines=lines)
    assert result['state']['solved'] is True, (target, lines, result['events'][-1]['response']['verification'])
    return read(client, path), payload


def independent(client, path):
    practice = next_activity(client, adopt(client, path))
    path, _ = submit(client, practice)
    return next_activity(client, path)


def complete(client, path, session_id, revision=None):
    return client.post(f"/mobile/learning-paths/{path['id']}/complete", json={
        'expected_revision': path['revision'] if revision is None else revision,
        'expected_session_id': session_id,
    })


def test_three_reviews_follow_submission_dates_and_end(study):
    client, path, clock, _ = study
    active = independent(client, path)
    sid = active['active_session_id']
    turn(client, sid, lines=('x=9999',))
    path, request = submit(client, read(client, active))
    assert path['status'] == 'review_scheduled'
    assert path['mobile_review']['pending_session_id'] is None
    assert path['mobile_review']['last_completed_session_id'] == sid
    assert learning_paths._time(path['review_due_at']) == clock['now'] + timedelta(days=1)
    assert path['review_count'] == 0
    assert not path['next_action']['available']
    assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']}).status_code == 409
    repeated = client.post(f'/tutor-sessions/{sid}/turns', json=request)
    assert repeated.status_code == 200, repeated.text
    assert read(client, path) == path
    for count, wait in [(1, 3), (2, 7), (3, None)]:
        clock['now'] = learning_paths._time(path['review_due_at']) + timedelta(days=2)
        active = next_activity(client, read(client, path))
        assert active['phase'] == 'review'
        sid = active['active_session_id']
        path, _ = submit(client, active)
        assert path['review_count'] == path['mobile_review']['review_count'] == count
        assert path['mobile_review']['last_completed_session_id'] == sid
        assert path['history'][-1]['completed_at'] == learning_paths._stamp(clock['now'])
        if wait:
            assert path['status'] == 'review_scheduled'
            assert learning_paths._time(path['review_due_at']) == clock['now'] + timedelta(days=wait)
        else:
            assert path['mobile_review']['status'] == 'completed'
            assert path['status'] == 'completed' and path['review_due_at'] is None
            assert not path['next_action']['available']
            assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']}).status_code == 409
        assert complete(client, path, sid, active['revision']).json() == path
        assert read(client, path) == path


@pytest.mark.parametrize('mode', ['independent', 'review'])
def test_assisted_completion_keeps_help_evidence_and_schedules_review(study, mode):
    client, path, clock, _ = study
    active = independent(client, path)
    if mode == 'review':
        path, _ = submit(client, active)
        clock['now'] = learning_paths._time(path['review_due_at'])
        path, _ = submit(client, next_activity(client, read(client, path)))
        clock['now'] = learning_paths._time(path['review_due_at'])
        active = next_activity(client, read(client, path))
    sid = active['active_session_id']
    turn(client, sid, intent='hint')
    path, _ = submit(client, active)
    outcome = path['history'][-1]['outcome']
    assert outcome['assisted'] is True and outcome['independent_verified'] is False
    if mode == 'review':
        assert outcome['code'] == 'review_assisted_complete'
        assert path['phase'] == 'review_due' and path['review_count'] == 2
        assert path['review_due_at'] == path['mobile_review']['due_at']
        assert complete(client,path,sid).status_code == 200
        return
    assert outcome['code'] == 'independent_assisted_complete'
    assert path['phase'] == 'review_due' and path['review_count'] == 0
    assert learning_paths._time(path['review_due_at']) == clock['now'] + timedelta(days=1)
    assert path['review_due_at'] == path['mobile_review']['due_at']
    assert not path['next_action']['available']
    assert complete(client, path, sid).status_code == 200


def test_answer_view_and_incorrect_work_cannot_schedule(study):
    client, path, _, _ = study
    active = independent(client, path)
    sid = active['active_session_id']
    turn(client, sid, intent='answer')
    turn(client, sid, lines=('x=9999',))
    path = read(client, path)
    assert path['phase'] == 'independent'
    assert path['review_due_at'] is path['mobile_review']['pending_session_id'] is None
    assert complete(client, path, sid).status_code == 409


def test_adoption_is_read_only_and_record_ownership_is_required(study):
    client, path, _, _ = study
    active = independent(client, path)
    path, _ = submit(client, active)
    assert adopt(client, path) == path
    records = client.get('/mobile/learning-records').json()
    assert records['paths'] == [path]
    # A path needs diagnostic state internally, but public assessment history
    # must expose exactly the same redacted information as individual reads.
    assert records['sessions'] == [client.get(f"/tutor-sessions/{s['id']}").json()
                                   for s in records['sessions']]
    assert client.get('/mobile/learning-records?before_session_id=0').json() == dict(records, sessions=[])
    assert client.get('/mobile/learning-records?before_path_id=0').json() == dict(records, paths=[])
    login(client, 'different-mobile-student@example.test')
    assert client.get('/mobile/learning-records').json() == {
        'sessions': [], 'paths': [], 'next_session_id': None, 'next_path_id': None}
    assert client.post(f"/mobile/learning-paths/{path['id']}/adopt", json={}).status_code == 404
    assert complete(client, path, active['active_session_id']).status_code == 404
    assert client.get('/learning-paths').json() == []


@pytest.mark.parametrize('legacy_result', ['verified', 'verified_review', 'assisted', 'unverified'])
def test_startup_recovers_only_active_previously_verified_submissions(study, legacy_result):
    client, path, clock, database = study
    active = independent(client, path)
    if legacy_result == 'verified_review':
        path, _ = submit(client, active)
        clock['now'] = learning_paths._time(path['review_due_at'])
        active = next_activity(client, read(client, path))
    sid = active['active_session_id']
    if legacy_result == 'assisted':
        turn(client, sid, intent='hint')
    if legacy_result == 'unverified':
        turn(client, sid, lines=('x=9999',))
        path = read(client, path)
    else:
        path, _ = submit(client, active)
    verified_at = clock['now']
    outcome = dict(path['history'][-1]['outcome'], code='awaiting_completion')
    with solution_connection(database, write=True) as connection:
        connection.execute('''CREATE TABLE mobile_review_cycles (
            path_id INTEGER PRIMARY KEY, pending_session_id INTEGER, status TEXT, updated_at TEXT
        )''')
        connection.execute("INSERT INTO mobile_review_cycles VALUES (?,?,?,?)",
                           (path['id'], sid, 'awaiting_review_finish' if active['phase'] == 'review' else 'awaiting_learning_finish',
                            learning_paths._stamp(verified_at)))
        connection.execute("UPDATE learning_activities SET status='active', completed_at=NULL, outcome_json=? WHERE session_id=?",
                           (json.dumps(outcome), sid))
        connection.execute('UPDATE learning_paths SET phase=?, review_due_at=NULL, review_count=? WHERE id=?',
                           (active['phase'], active['review_count'], path['id']))
    clock['now'] += timedelta(hours=4)
    states = []
    for _ in range(2):
        with TestClient(_app(database)) as restarted:
            login(restarted, _EMAIL, register=False)
            states.append(read(restarted, path))
    recovered = states[0]
    assert states[1] == recovered
    assert len(recovered['history']) == len(path['history'])
    if legacy_result in {'verified', 'verified_review'}:
        days = 3 if legacy_result == 'verified_review' else 1
        assert recovered['review_count'] == int(legacy_result == 'verified_review')
        assert recovered['phase'] == 'review_due'
        assert recovered['review_due_at'] == learning_paths._stamp(verified_at + timedelta(days=days))
        assert recovered['history'][-1]['completed_at'] == learning_paths._stamp(verified_at)
    elif legacy_result == 'assisted':
        assert recovered['phase'] == 'review_due'
        assert recovered['review_due_at'] == learning_paths._stamp(verified_at + timedelta(days=1))
        assert recovered['history'][-1]['outcome']['independent_verified'] is False
    else:
        assert recovered['phase'] == 'independent'
        assert recovered['review_due_at'] is None
        assert recovered['revision'] == path['revision']

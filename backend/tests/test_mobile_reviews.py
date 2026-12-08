"""앱 완료 버튼, 실제 완료일의 1·3·7일 간격, 기존 경로/계정의 보존을 검증한다."""
from datetime import timedelta
import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.db.auth import metadata
from app.db.connection import build_engine
from app.db import learning_paths
from app.student_api import create_student_app
from app.tutor.step_verifier import _equation
from test_learning_paths import Model, login, new_tutor, runner, no_pipeline, turn, next_activity, read, equation_work

spec = importlib.util.spec_from_file_location('mobile_setup', Path(__file__).resolve().parents[1] / 'scripts/setup_solution_flow.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


@pytest.fixture
def study(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    database = tmp_path / 'mobile-study.sqlite3'
    setup.prepare(database, create_empty=True)
    engine = build_engine(f'sqlite:///{database}')
    metadata.create_all(engine)
    engine.dispose()
    clock = {'now': datetime(2026, 12, 7, 14, 20, tzinfo=timezone.utc)}
    monkeypatch.setattr(learning_paths, '_now', lambda now=None: now or clock['now'])
    app = create_student_app(database, pipeline_factory=no_pipeline, tutor_runner=runner)
    with TestClient(app) as client:
        login(client, 'mobile-study@example.test')
        source = new_tutor(client, '2x+3=17')
        turn(client, source['id'], lines=('x=7',))
        path = client.post(f"/tutor-sessions/{source['id']}/learning-path", json={}).json()
        yield client, path, clock


def adopt(client, path):
    r = client.post(f"/mobile/learning-paths/{path['id']}/adopt", json={})
    assert r.status_code == 200, r.text
    return r.json()


def solve(client, path):
    session = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    answer = _equation(session['target_text'], 'x')['root']
    result, _ = turn(client, session['id'], lines=equation_work(session['target_text'], answer))
    assert result['state']['solved'] is True
    return read(client, path)


def independent(client, path):
    path = next_activity(client, adopt(client, path))
    path = solve(client, path)
    return next_activity(client, path)


def finish(client, path):
    body = {'expected_revision': path['revision'], 'expected_session_id': path['mobile_review']['pending_session_id']}
    r = client.post(f"/mobile/learning-paths/{path['id']}/complete", json=body)
    assert r.status_code == 200, r.text
    return r.json(), body


def test_three_reviews_follow_each_actual_finish_date_and_end(study):
    client, path, clock = study
    path = solve(client, independent(client, path))
    assert path['status'] == 'awaiting_completion'
    assert path['review_due_at'] is None
    clock['now'] += timedelta(days=2)  # A later completion-button date, not the verification date.
    path, _ = finish(client, path)
    first_due = clock['now'] + timedelta(days=1)
    assert learning_paths._time(path['review_due_at']) == first_due
    assert path['review_count'] == 0
    assert not path['next_action']['available']
    assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']}).status_code == 409
    for count, wait in [(1, 3), (2, 7), (3, None)]:
        clock['now'] = learning_paths._time(path['review_due_at']) + timedelta(days=2)
        path = next_activity(client, read(client, path))
        assert path['phase'] == 'review'
        path = solve(client, path)
        assert path['mobile_review']['review_count'] == count - 1
        assert path['mobile_review']['status'] == 'awaiting_review_finish'
        clock['now'] += timedelta(days=1)
        path, body = finish(client, path)
        assert path['review_count'] == count
        assert path['history'][-1]['completed_at'] == learning_paths._stamp(clock['now'])
        if wait:
            assert learning_paths._time(path['review_due_at']) == clock['now'] + timedelta(days=wait)
        else:
            assert path['mobile_review']['status'] == 'completed'
            assert path['status'] == 'completed' and path['review_due_at'] is None
            assert not path['next_action']['available']
            assert client.post(f"/learning-paths/{path['id']}/next", json={'expected_revision': path['revision']}).status_code == 409
        repeated = client.post(f"/mobile/learning-paths/{path['id']}/complete", json=body).json()
        assert repeated['revision'] == path['revision'] and repeated['review_count'] == count


def test_hinted_work_can_finish_but_never_becomes_independent(study):
    client, path, _ = study
    path = independent(client, path)
    turn(client, path['active_session_id'], intent='hint')
    path = solve(client, path)
    assert path['mobile_review']['status'] == 'awaiting_learning_finish'
    path, _ = finish(client, path)
    outcome = path['history'][-1]['outcome']
    assert outcome['assisted'] is True and outcome['independent_verified'] is False
    assert outcome['code'] == 'assisted_complete'
    assert path['mobile_review']['status'] == 'review_due'


def test_answer_view_and_incorrect_work_cannot_finish(study):
    client, path, _ = study
    path = independent(client, path)
    sid = path['active_session_id']
    turn(client, sid, intent='answer')
    path = read(client, path)
    body = {'expected_revision': path['revision'], 'expected_session_id': sid}
    assert client.post(f"/mobile/learning-paths/{path['id']}/complete", json=body).status_code == 409
    turn(client, sid, lines=('x=9999',))
    path = read(client, path)
    assert path['mobile_review']['pending_session_id'] is None


def test_changed_work_revokes_a_pending_completion(study):
    client, path, _ = study
    path = solve(client, independent(client, path))
    old = {'expected_revision': path['revision'], 'expected_session_id': path['active_session_id']}
    turn(client, path['active_session_id'], lines=('x=9999',))
    updated = read(client, path)
    assert updated['mobile_review']['status'] == 'learning'
    assert client.post(f"/mobile/learning-paths/{path['id']}/complete", json=old).status_code == 409


def test_adoption_keeps_existing_due_date_and_history(study):
    client, path, clock = study
    # Legacy paths retain their old automatic transition until explicitly selected in the app.
    path = next_activity(client, path)
    path = solve(client, path)
    path = solve(client, next_activity(client, path))
    assert path['status'] == 'review_scheduled' and path['mobile_review'] is None
    prior = (path['review_due_at'], path['review_count'], path['history'])
    clock['now'] += timedelta(hours=3)
    path = adopt(client, path)
    assert (path['review_due_at'], path['review_count'], path['history']) == prior
    assert adopt(client, path)['revision'] == path['revision']


def test_record_ownership_is_required_for_adoption_and_finish(study):
    client, path, _ = study
    login(client, 'different-mobile-student@example.test')
    assert client.post(f"/mobile/learning-paths/{path['id']}/adopt", json={}).status_code == 404
    assert client.post(f"/mobile/learning-paths/{path['id']}/complete", json={'expected_revision': 0, 'expected_session_id': 1}).status_code == 404
    assert client.get('/learning-paths').json() == []


@pytest.mark.parametrize('mode', ['independent', 'review'])
@pytest.mark.parametrize('intent,ready', [('submit', True), ('hint', False), ('more_help', False), ('answer', False)])
def test_only_current_submission_can_offer_mobile_completion(monkeypatch, mode, intent, ready):
    """Help responses cannot reuse a prior correct submission as a new completion."""
    import json
    from app.db import mobile_reviews
    writes = []

    class Connection:
        def execute(self, sql, values):
            writes.append((sql, values))

    verification = {'judgement': 'correct', 'completion': 'complete'}
    monkeypatch.setattr(mobile_reviews, 'cycle', lambda *args: {})

    def internal_snapshot(*args, **kwargs):
        raise AssertionError('Use the current result before the turn is persisted, not a prior submission.')

    monkeypatch.setattr(mobile_reviews.tutor_sessions, 'snapshot', internal_snapshot)
    assert mobile_reviews.record_result(Connection(), owner_id='student',
        activity={'id': 2, 'session_id': 3, 'mode': mode}, path={'id': 1}, intent=intent,
        result={'state': {'solved': True, 'independent_verified': True},
                'response': {'tool_supported': True, 'verification': verification}}) is True
    outcome = json.loads(writes[0][1][0])
    assert outcome['verified_complete'] is ready
    assert outcome['independent_verified'] is ready
    assert writes[1][1][1] == (3 if ready else None)

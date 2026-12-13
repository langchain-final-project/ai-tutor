"""No paid models: verify preparation ownership, races and private state boundaries."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event

import pytest

from app.db import tutor_sessions as records
from app.db.submissions import save_student_input_version, submission_connection
from app.tutor.preparation import TutorPreparation
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_solver import input_key
from test_tutor_api import problem as create_problem, start, tutor
from test_visual_tutor import Solver, problem, request


@pytest.fixture(autouse=True)
def enable_preparation(monkeypatch):
    monkeypatch.setenv('DIDGO_TUTOR_PREPARE_ENABLED', '1')


def test_prepared_hint_is_identical_without_recording_help_early():
    value, solver = problem(), Solver()
    original = initial_state()
    generated = run_turn(value, original, [], request(), visual_client=solver)
    prepared = deepcopy(original)
    prepared['visual_solution'] = deepcopy(generated['state']['visual_solution'])
    assert original == initial_state()
    assert prepared['hint_count'] == 0 and prepared['assisted'] is False
    shown = run_turn(value, prepared, [], request(), visual_client=solver)
    assert len(solver.contexts) == 1
    assert shown['response']['message'] == generated['response']['message']
    assert shown['response']['action'] == generated['response']['action']
    assert shown['state']['hint_count'] == generated['state']['hint_count'] == 1
    pen_request = {**request(), 'work_input_mode': 'handwriting', 'notebook_reset': True}
    pen_hint = run_turn(value, prepared, [], pen_request, visual_client=solver)
    assert len(solver.contexts) == 1
    assert pen_hint['response']['message'] == shown['response']['message']
    submitted = run_turn(value, prepared, [], request('submit', steps=[
        {'id': 'step-1', 'text': 'DM=3', 'state': 'active'}]), visual_client=solver)
    assert len(solver.contexts) == 2
    assert solver.contexts[-1]['previous_solution'] == prepared['visual_solution']['solution']
    assert solver.contexts[-1]['has_work'] is True
    assert submitted['state']['attempts'] == 1


def test_inflight_preparation_is_shared_and_bound_to_owner_revision_and_problem():
    entered, release = Event(), Event()
    value, calls = problem(), []
    cache = {'solution': {'status': 'ready', 'final_answer': 'private-answer'}}

    def prepare(session_id, owner_id):
        calls.append((session_id, owner_id))
        entered.set()
        assert release.wait(5)
        return {'problem_key': input_key(value), 'visual_solution': cache}

    service = TutorPreparation('unused', prepare=prepare)
    try:
        assert service.schedule(1, 'owner-a')
        assert entered.wait(2)
        assert not service.schedule(1, 'owner-a')
        reservation = {'revision': 0, 'problem': value}
        assert service.for_turn(1, 'owner-b', reservation) is None
        assert service.for_turn(1, 'owner-a', {**reservation, 'revision': 1}) is None
        with ThreadPoolExecutor(max_workers=1) as executor:
            waiting = executor.submit(service.for_turn, 1, 'owner-a', reservation)
            assert not waiting.done()
            release.set()
            result = waiting.result(timeout=3)
        assert result == cache
        result['solution']['final_answer'] = 'changed-copy'
        assert cache['solution']['final_answer'] == 'private-answer'
        changed = deepcopy(value)
        changed['input_version_number'] += 1
        assert service.for_turn(1, 'owner-a', {'revision': 0, 'problem': changed}) is None
        assert calls == [(1, 'owner-a')]
    finally:
        release.set()
        service.shutdown()


def test_queue_is_bounded_and_preparation_failure_is_optional(monkeypatch):
    release = Event()
    service = TutorPreparation('unused', prepare=lambda *_: release.wait(5))
    try:
        assert all(service.schedule(i, 'owner') for i in range(4))
        assert not service.schedule(5, 'owner')
        monkeypatch.setenv('DIDGO_TUTOR_PREPARE_ENABLED', '0')
        assert not service.schedule(6, 'owner')
    finally:
        release.set()
        service.shutdown()
    monkeypatch.delenv('DIDGO_TUTOR_PREPARE_ENABLED')

    def fail(*_):
        raise RuntimeError('provider unavailable')

    failed = TutorPreparation('unused', prepare=fail)
    try:
        assert failed.schedule(1, 'owner')
        assert failed.for_turn(1, 'owner', {'revision': 0, 'problem': problem()}) is None
    finally:
        failed.shutdown()


def test_foreground_request_skips_a_queued_warmup_for_another_session():
    entered, release = Event(), Event()
    calls = []

    def prepare(session_id, _owner):
        calls.append(session_id)
        entered.set()
        assert release.wait(5)

    service = TutorPreparation('unused', prepare=prepare)
    try:
        assert service.schedule(1, 'owner') and entered.wait(2)
        assert service.schedule(2, 'owner')
        assert service.for_turn(2, 'owner', {'revision': 0, 'problem': problem()}) is None
    finally:
        release.set()
        service.shutdown()
    assert calls == [1]


def test_actual_work_keeps_keyboard_and_handwriting_reviews_separate():
    value, solver = problem(), Solver()
    body = request('submit', steps=[{'id': 's1', 'text': 'DM=3', 'state': 'active'}])
    first = run_turn(value, initial_state(), [], {**body, 'work_input_mode': 'handwriting'}, visual_client=solver)
    run_turn(value, first['state'], [], {**body, 'work_input_mode': 'keyboard'}, visual_client=solver)
    assert len(solver.contexts) == 2


def test_private_plan_save_preserves_history_revision_and_assistance(tutor):
    database, _, client, _, owner = tutor
    session = start(client, create_problem(client))
    with submission_connection(database) as connection:
        captured = records.preparation_input(connection, session_id=session['id'], owner_id=owner)
    assert captured is not None
    cache = {'solution': {'status': 'ready', 'final_answer': 'private-answer'}}
    with submission_connection(database, write=True) as connection:
        assert records.save_preparation(connection, session_id=session['id'], owner_id=owner,
                                        captured=captured, visual_solution=cache)
    with submission_connection(database) as connection:
        row = records._session(connection, session['id'], owner)
        import json
        stored = json.loads(row['state_json'])
        assert stored.pop('visual_solution') == cache
        assert stored == captured['state']
        assert records.preparation_input(connection, session_id=session['id'], owner_id=owner) is None
    public = client.get(f"/tutor-sessions/{session['id']}").json()
    assert public['revision'] == session['revision'] == 0
    assert public['events'] == []
    assert public['state']['hint_count'] == 0
    assert 'private-answer' not in str(public)


@pytest.mark.parametrize('change', ['running', 'finished', 'source', 'owner'])
def test_late_preparation_cannot_overwrite_real_work_or_changed_source(tutor, change):
    database, _, client, _, owner = tutor
    ident = create_problem(client)
    session = start(client, ident)
    with submission_connection(database) as connection:
        captured = records.preparation_input(connection, session_id=session['id'], owner_id=owner)
    if change in {'running', 'finished'}:
        body = {'request_id': 'preparation-race-001', 'expected_revision': 0,
                'intent': 'submit', 'student_text': 'x=5', 'steps': []}
        with submission_connection(database, write=True) as connection:
            reserved, _ = records.reserve(connection, session_id=session['id'], owner_id=owner, request=body)
            if change == 'finished':
                records.finish(connection, session_id=session['id'], owner_id=owner, reservation=reserved,
                               result={'state': {**captured['state'], 'attempts': 1},
                                       'response': {'action': 'hint', 'message': 'saved work', 'usage': {}}})
    elif change == 'source':
        with submission_connection(database, write=True) as connection:
            save_student_input_version(connection, submission_id=ident, owner_id=owner,
                                       content_text='2x=8', expected_version_number=1)
    else:
        captured['owner_id'] = 'another-owner'
    with submission_connection(database, write=True) as connection:
        assert not records.save_preparation(connection, session_id=session['id'], owner_id=owner,
                                            captured=captured, visual_solution={'solution': {}})


def test_worker_saves_only_plan_and_never_calls_provider_for_local_problem(tutor, monkeypatch):
    database, _, client, _, owner = tutor
    session = start(client, create_problem(client))
    from app.tutor import text_fallback, session_service, visual_classification

    monkeypatch.setattr(text_fallback, 'configured_terra_timeout', lambda: 120)
    monkeypatch.setattr(visual_classification, 'needs_visual_classification', lambda _: False)
    service = TutorPreparation(database)
    called = []

    def fake_turn(*args, **kwargs):
        called.append(True)
        return {'state': {'hint_count': 99, 'assisted': True, 'attempts': 99,
                          'visual_solution': {'solution': {'status': 'ready', 'final_answer': 'private'}}},
                'response': {'usage': {}}}

    monkeypatch.setattr(session_service, 'run_turn', fake_turn)
    monkeypatch.setattr(text_fallback, 'select_route', lambda *a, **k: 'local')
    assert service._prepare(session['id'], owner) is None
    assert called == []
    monkeypatch.setattr(text_fallback, 'select_route', lambda *a, **k: 'text')
    assert service._prepare(session['id'], owner)['visual_solution']['solution']['status'] == 'ready'
    public = client.get(f"/tutor-sessions/{session['id']}").json()
    assert public['state']['hint_count'] == public['state']['attempts'] == 0
    assert not public['state']['assisted']
    assert public['events'] == [] and public['revision'] == 0


def test_start_and_real_turn_share_preparation_without_holding_the_database(tutor, monkeypatch):
    from fastapi.testclient import TestClient
    from app.student_api import create_student_app
    from app.tutor import session_service
    from test_tutor_api import login, no_pipeline

    database, _, _, runner, owner = tutor
    app = create_student_app(database, pipeline_factory=no_pipeline)
    service = app.state.tutor_preparation
    entered, release = Event(), Event()
    calls = []
    cache = {'solution': {'status': 'ready', 'final_answer': 'hidden-prepared-answer'}}

    def prepare(session_id, requested_owner):
        calls.append((session_id, requested_owner))
        with submission_connection(database) as connection:
            captured = records.preparation_input(connection, session_id=session_id, owner_id=requested_owner)
        entered.set()
        assert release.wait(5)
        return {'problem_key': input_key(captured['problem']), 'visual_solution': cache}

    service.prepare = prepare
    monkeypatch.setattr(session_service, 'run_turn', lambda *args, **_kwargs: runner(*args))
    waiting_started = Event()
    original_for_turn = service.for_turn

    def waiting_for_turn(*args):
        waiting_started.set()
        return original_for_turn(*args)

    monkeypatch.setattr(service, 'for_turn', waiting_for_turn)

    def inspect(_problem, state, _events, _request):
        assert state['visual_solution'] == cache
        assert state['attempts'] == 0 and state['hint_count'] == 0

    runner.hook = inspect
    try:
        with TestClient(app) as client:
            login(client, register=False)
            session = start(client, create_problem(client))
            assert entered.wait(2)
            # Reopening the same untouched session must not queue a second model.
            assert start(client, session['submission_id'])['id'] == session['id']
            with ThreadPoolExecutor(max_workers=1) as executor:
                pending = executor.submit(client.post, f"/tutor-sessions/{session['id']}/turns", json={
                    'request_id': 'prepared-real-turn-001', 'expected_revision': 0,
                    'intent': 'hint', 'steps': [], 'student_text': ''})
                assert waiting_started.wait(2)
                # Reading state while the model waits must remain possible.
                public = client.get(f"/tutor-sessions/{session['id']}")
                assert public.status_code == 200
                assert public.json()['events'] == []
                with submission_connection(database, write=True) as connection:
                    connection.execute('UPDATE users SET name=name WHERE id=?', (owner,))
                release.set()
                response = pending.result(timeout=5)
            assert response.status_code == 200, response.text
            assert len(response.json()['events']) == 1
            assert 'hidden-prepared-answer' not in response.text
            assert calls == [(session['id'], owner)]
            assert len(runner.calls) == 1
    finally:
        release.set()

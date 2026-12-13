"""Rehearse explicit policy conversion on disposable SQLite files only."""
from contextlib import closing
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db.learning_paths import PREVIOUS_CYCLE, unify_review_policy
from app.db.solution_records import solution_connection
from app.student_api import create_student_app
from app.tutor.learning_catalog import POLICY_VERSION
from app.tutor.review_planner import POLICY
from migrations.review_policy import migrate
from test_learning_paths import learner, next_activity, start, turn
from test_student_api import database, no_pipeline


def _copy(source, destination):
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original:
        with closing(sqlite3.connect(destination)) as target:
            original.backup(target)


def _snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return tuple(db.iterdump())


def test_review_policy_upgrade_rollback_backup_restore_and_reapply(learner, tmp_path):
    database, _, client, source, _ = learner
    assert database.parent == tmp_path
    turn(client, source['id'], lines=('x=7',))
    activity = next_activity(client, start(client, source))
    turn(client, activity['active_session_id'], intent='hint')
    rehearsal = tmp_path / 'rehearsal.sqlite3'
    backup = tmp_path / 'before-upgrade.sqlite3'
    _copy(database, rehearsal)

    # Recreate a resumable legacy review with an earlier completed round.
    due = '2026-11-23T00:00:00Z'
    plan = {'policy_version': POLICY, 'due_at': due, 'status': 'scheduled'}
    with solution_connection(rehearsal, write=True) as db:
        db.execute("""UPDATE learning_paths SET policy_version=?,phase='review',review_due_at=?,
                      review_count=1 WHERE id=?""", (POLICY, due, activity['id']))
        db.execute("UPDATE learning_activities SET mode='review' WHERE session_id=?", (activity['active_session_id'],))
        state = json.loads(db.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()[0])
        state['review_plan'] = plan
        db.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), source['id']))
        turns = db.execute('SELECT * FROM tutor_turns ORDER BY id').fetchall()
        assert len(turns) == 2

    before = _snapshot(rehearsal)
    _copy(rehearsal, backup)
    assert _snapshot(backup) == before
    with pytest.raises(RuntimeError, match='simulated migration failure'):
        with solution_connection(rehearsal, write=True) as db:
            assert unify_review_policy(db) == 1
            raise RuntimeError('simulated migration failure')
    assert _snapshot(rehearsal) == before

    def apply_and_verify():
        assert migrate(rehearsal, apply=True)['changed'] == 1
        with solution_connection(rehearsal, write=True) as db:
            assert unify_review_policy(db) == 0
            path = db.execute("""SELECT p.policy_version,p.review_count,a.session_id,a.status
                                 FROM learning_paths p JOIN learning_activities a ON a.id=p.current_activity_id
                                 WHERE p.id=?""", (activity['id'],)).fetchone()
            assert path == (POLICY_VERSION, 1, activity['active_session_id'], 'active')
            root = db.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()
            assert json.loads(root[0])['review_policy_migration']['previous_review_plan'] == plan
            assert db.execute('SELECT * FROM tutor_turns ORDER BY id').fetchall() == turns
        return _snapshot(rehearsal)

    after = apply_and_verify()
    assert after != before
    _copy(backup, rehearsal)
    assert _snapshot(rehearsal) == before
    # learner freezes the clock, so reapplying must reproduce the full migrated state.
    assert apply_and_verify() == after
    assert _snapshot(backup) == before


def _add_path(db, version):
    sid = db.execute("INSERT INTO problem_submissions(owner_id,input_kind) VALUES ('student','text')").lastrowid
    vid = db.execute("""INSERT INTO problem_input_versions(submission_id,version_number,origin,content_text)
                        VALUES (?,1,'student','2x=14')""", (sid,)).lastrowid
    tutor = db.execute("""INSERT INTO tutor_sessions(submission_id,input_version_id,subject,target_text,
                          target_sha256,problem_json,state_json) VALUES (?,?,'mathematics','2x=14','test','{}','{}')""",
                       (sid, vid)).lastrowid
    return db.execute("""INSERT INTO learning_paths(source_session_id,type_code,type_name,policy_version)
                         VALUES (?,'7103047','일차방정식',?)""", (tutor, version)).lastrowid


def test_startup_does_not_migrate_or_change_current_paths(database, caplog):
    with solution_connection(database, write=True) as db:
        for policy in (POLICY, PREVIOUS_CYCLE, POLICY_VERSION):
            _add_path(db, policy)
        current = db.execute('SELECT * FROM learning_paths WHERE policy_version=?', (POLICY_VERSION,)).fetchone()
    before = _snapshot(database)
    assert migrate(database)['pending_before'] == 2
    assert _snapshot(database) == before
    with TestClient(create_student_app(database, pipeline_factory=no_pipeline)):
        assert '복습 정책 전환 대기 2건' in caplog.text
        assert migrate(database)['before'] == {POLICY: 1, PREVIOUS_CYCLE: 1, POLICY_VERSION: 1}
    assert migrate(database, apply=True)['changed'] == 2
    assert migrate(database, apply=True)['changed'] == 0
    with solution_connection(database) as db:
        assert db.execute('SELECT * FROM learning_paths WHERE id=?', (current[0],)).fetchone() == current
        assert db.execute('SELECT revision FROM learning_paths ORDER BY id').fetchall() == [(1,), (1,), (0,)]


@pytest.mark.parametrize('other', ['didgo-learning-cycle-v25', 'didgo-learning-cycle-experimental', 'unknown'])
def test_mixed_unsupported_versions_block_all_writes(database, other):
    with solution_connection(database, write=True) as db:
        _add_path(db, POLICY)
        _add_path(db, PREVIOUS_CYCLE)
        _add_path(db, other)
    before = _snapshot(database)
    with pytest.raises(RuntimeError, match='지원하지 않는 복습 정책'):
        migrate(database, apply=True)
    with pytest.raises(RuntimeError, match='지원하지 않는 복습 정책'):
        with TestClient(create_student_app(database, pipeline_factory=no_pipeline)):
            pytest.fail('incompatible server must not accept requests')
    assert _snapshot(database) == before


def test_migration_rolls_back_legacy_changes_if_later_upgrade_fails(database):
    with solution_connection(database, write=True) as db:
        _add_path(db, POLICY)
        _add_path(db, PREVIOUS_CYCLE)
        db.execute("""CREATE TRIGGER stop_upgrade BEFORE UPDATE OF policy_version ON learning_paths
                      WHEN OLD.policy_version='didgo-learning-cycle-v23'
                      BEGIN SELECT RAISE(ABORT,'cannot finish upgrade'); END""")
    before = _snapshot(database)
    with pytest.raises(sqlite3.IntegrityError, match='cannot finish upgrade'):
        migrate(database, apply=True)
    assert _snapshot(database) == before


def test_pending_path_is_read_only_until_explicit_migration(learner):
    database, _, client, source, _ = learner
    active = next_activity(client, start(client, source))
    with solution_connection(database, write=True) as db:
        db.execute('UPDATE learning_paths SET policy_version=? WHERE id=?', (PREVIOUS_CYCLE, active['id']))
    before = _snapshot(database)
    path = client.get(f"/learning-paths/{active['id']}").json()
    assert path['status'] == 'unavailable' and path['active_session_id'] is None
    assert not path['next_action']['available']
    result = client.post(f"/learning-paths/{active['id']}/next", json={'expected_revision': active['revision']})
    assert result.status_code == 409 and '이전' in result.text
    sid = active['active_session_id']
    attempt = client.post(f'/tutor-sessions/{sid}/turns', json={
        'request_id': 'pending-legacy-turn', 'expected_revision': 0, 'intent': 'submit',
        'student_text': '', 'steps': [{'id': 'line-1', 'text': 'x=0', 'state': 'active'}]})
    assert attempt.status_code == 409 and '이전' in attempt.text
    assert _snapshot(database) == before
    assert migrate(database, apply=True)['changed'] == 1
    assert client.get(f"/learning-paths/{active['id']}").json()['active_session_id'] == active['active_session_id']

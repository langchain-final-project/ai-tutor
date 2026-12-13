"""Practice the startup policy conversion on disposable SQLite files only."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.db.learning_paths import unify_review_policy
from app.db.solution_records import solution_connection
from app.tutor.learning_catalog import POLICY_VERSION
from app.tutor.review_planner import POLICY
from test_learning_paths import learner, next_activity, start, turn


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
    with pytest.raises(RuntimeError, match='simulated startup failure'):
        with solution_connection(rehearsal, write=True) as db:
            assert unify_review_policy(db) == 1
            raise RuntimeError('simulated startup failure')
    assert _snapshot(rehearsal) == before

    def apply_and_verify():
        with solution_connection(rehearsal, write=True) as db:
            assert unify_review_policy(db) == 1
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

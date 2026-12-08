"""Carry forward verified submissions from the previous explicit completion flow."""

from contextlib import closing
import json

from app.db import learning_paths as paths, tutor_sessions
from app.db.solution_records import ConflictError
from app.db.student_store import query_all
from app.tutor.learning_state import has_received_help


def recover_verified_submissions(connection):
    with closing(connection.execute('PRAGMA table_info(mobile_review_cycles)')) as columns:
        if not columns.fetchall():
            return
    pending = query_all(connection, '''SELECT m.pending_session_id, m.updated_at, a.outcome_json, s.owner_id
        FROM mobile_review_cycles m
        JOIN learning_paths p ON p.id=m.path_id
        JOIN learning_activities a ON a.id=p.current_activity_id AND a.session_id=m.pending_session_id
        JOIN tutor_sessions t ON t.id=p.source_session_id
        JOIN problem_submissions s ON s.id=t.submission_id
        WHERE m.status IN ('awaiting_learning_finish','awaiting_review_finish')
          AND a.status='active' AND a.mode=p.phase AND a.mode IN ('independent','review')''')
    for item in pending:
        outcome = json.loads(item['outcome_json'])
        if outcome.get('code') != 'awaiting_completion' or outcome.get('verified_complete') is not True:
            continue
        owner_id, session_id = item['owner_id'], item['pending_session_id']
        try:
            attempt = paths.require_active_attempt(connection, owner_id=owner_id, session_id=session_id)
        except ConflictError:
            continue
        session = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
        state = session['state']
        if state.get('solved') is True:
            outcome['assisted'] = bool(outcome.get('assisted')) or has_received_help(state)
            outcome['independent_verified'] = (outcome.get('independent_verified') is True
                                               and state.get('independent_verified') is True and not outcome['assisted'])
            paths.persist_outcome(connection, *attempt, outcome, now=paths._time(item['updated_at']))

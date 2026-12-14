"""One transaction's owner-scoped history inputs. Never share projections across requests."""

from collections import defaultdict
import json

from app.db import photo_help, tutor_sessions
from app.db.student_store import query_all
from app.tutor.problem_target import prepare_session_target


def _placeholders(ids):
    return ','.join('?' for _ in ids)


_LATEST = """LEFT JOIN problem_input_versions v ON v.id=(
    SELECT i.id FROM problem_input_versions i WHERE i.submission_id=s.id
    ORDER BY i.version_number DESC LIMIT 1)"""


class TutorSessionPage:
    def __init__(self, connection, owner_id, session_ids, *, turn_session_ids=None, bank_database=None):
        self.connection, self.owner_id = connection, owner_id
        self.get_catalog = tutor_sessions.review_catalog(bank_database)
        self.rows, self.targets, self.activities, self.counts = {}, {}, {}, {}
        self.turns = defaultdict(list)
        ids = tuple(set(session_ids))
        if not ids:
            return
        rows = query_all(connection, f"""
            SELECT t.*, v.id AS latest_id, v.confirmed_at AS latest_confirmed_at
            FROM tutor_sessions t JOIN problem_submissions s ON s.id=t.submission_id
            {_LATEST} WHERE s.owner_id=? AND t.id IN ({_placeholders(ids)})""", (owner_id, *ids))
        if len(rows) != len(ids):
            raise LookupError('튜터 세션이 없거나 접근 권한이 없습니다.')
        from app.db.type_matches import load_type_matches
        approved = load_type_matches(connection, [row['input_version_id'] for row in rows
                                                  if tutor_sessions._needs_type_restore(row)])
        learning, photos = [], []
        for row in rows:
            tutor_sessions._restore_approved_type(connection, row, approved_types=approved)
            self.rows[row['id']] = row
            problem = json.loads(row['problem_json'])
            if problem.get('learning_context'):
                learning.append(row['id'])
            if (self.current(row) and problem.get('input_kind') == 'photo'
                    and problem.get('attempt_mode', 'practice') == 'practice'):
                photos.append(row['id'])
        self.counts = photo_help.session_counts(connection, photos)
        if learning:
            activities = query_all(connection, f"""
                SELECT a.session_id,a.id,a.status,a.mode,p.current_activity_id,p.phase,
                    original.input_version_id,v.id AS latest_id,v.confirmed_at AS latest_confirmed_at
                FROM learning_activities a JOIN learning_paths p ON p.id=a.path_id
                JOIN tutor_sessions original ON original.id=p.source_session_id
                JOIN problem_submissions s ON s.id=original.submission_id
                {_LATEST} WHERE s.owner_id=? AND a.session_id IN ({_placeholders(learning)})""",
                (owner_id, *learning))
            self.activities = {activity['session_id']: activity for activity in activities}
        # The home projection needs complete turn data only for path decisions.
        if turn_session_ids is not None:
            ids = tuple(set(ids).intersection(turn_session_ids))
            if not ids:
                return
        # Use the same pending-turn eligibility and notebook redaction as detail reads.
        request_sql = tutor_sessions._request_without_images(connection)
        turns = query_all(connection, f"""
            SELECT r.session_id,r.id,r.request_id,r.status,r.expected_revision,r.error,r.lease_expires_at,
                r.completed_at,CASE WHEN r.status='completed' THEN {request_sql} ELSE r.request_json END AS request_json,
                r.response_json,r.state_after_json
            FROM tutor_turns r JOIN tutor_sessions t ON t.id=r.session_id
            WHERE r.session_id IN ({_placeholders(ids)})
              AND (r.status IN ('completed','running') OR r.expected_revision=t.revision)
            ORDER BY r.session_id,r.id""", ids)
        for turn in turns:
            self.turns[turn['session_id']].append(turn)

    @staticmethod
    def current(row):
        return bool(row['latest_id'] == row['input_version_id'] and row['latest_confirmed_at'])

    def target(self, session_id, problem):
        if session_id not in self.targets:
            self.targets[session_id] = prepare_session_target(problem)
        return self.targets[session_id]

    def snapshot(self, session_id, *, include_diagnostics=False):
        # Public and internal views must never alias the same state or response.
        return tutor_sessions._snapshot(self.connection, self.rows[session_id], self.owner_id,
                                        include_diagnostics=include_diagnostics, page=self, get_catalog=self.get_catalog)

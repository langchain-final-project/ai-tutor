"""Read-only, owner-scoped history pages for the mobile notebook and analysis."""
from app.db import tutor_sessions, learning_paths


def _ids(connection, sql, owner_id, before, limit):
    if before == 0:
        return []
    return [row[0] for row in connection.execute(sql, (owner_id, before if before is not None else 9223372036854775807, limit + 1)).fetchall()]


def page(connection, *, owner_id, bank_database, limit=50, before_session_id=None, before_path_id=None):
    sessions = _ids(connection, '''SELECT t.id FROM tutor_sessions t
        JOIN problem_submissions s ON s.id=t.submission_id
        WHERE s.owner_id=? AND t.id<? ORDER BY t.id DESC LIMIT ?''', owner_id, before_session_id, limit)
    paths = _ids(connection, '''SELECT p.id FROM learning_paths p
        JOIN tutor_sessions t ON t.id=p.source_session_id
        JOIN problem_submissions s ON s.id=t.submission_id
        WHERE s.owner_id=? AND p.id<? ORDER BY p.id DESC LIMIT ?''', owner_id, before_path_id, limit)
    return {
        'sessions': [tutor_sessions.snapshot(connection, session_id=id, owner_id=owner_id) for id in sessions[:limit]],
        'paths': [learning_paths.snapshot(connection, path_id=id, owner_id=owner_id, bank_database=bank_database) for id in paths[:limit]],
        'next_session_id': sessions[limit - 1] if len(sessions) > limit else None,
        'next_path_id': paths[limit - 1] if len(paths) > limit else None,
    }

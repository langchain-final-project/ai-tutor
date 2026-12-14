"""Read-only, owner-scoped history pages for the mobile notebook and analysis."""
from collections import defaultdict

from app.db import learning_paths
from app.db.student_store import query_all
from app.db.tutor_session_page import TutorSessionPage
from app.tutor.learning_evidence import verified_submission
from app.tutor.learning_state import has_received_help


def _ids(connection, sql, owner_id, before, limit):
    if before == 0:
        return []
    return [row[0] for row in connection.execute(sql, (owner_id, before if before is not None else 9223372036854775807, limit + 1)).fetchall()]


def _snapshots(connection, owner_id, bank_database, session_ids, path_ids, *, view='full'):
    paths, activities = [], defaultdict(list)
    needed = set()
    if path_ids:
        placeholders = ','.join('?' for _ in path_ids)
        paths = query_all(connection, f'''SELECT p.* FROM learning_paths p
            JOIN tutor_sessions t ON t.id=p.source_session_id
            JOIN problem_submissions s ON s.id=t.submission_id
            WHERE s.owner_id=? AND p.id IN ({placeholders}) ORDER BY p.id DESC''', (owner_id, *path_ids))
        if len(paths) != len(path_ids):
            raise LookupError('학습 경로가 없거나 접근 권한이 없습니다.')
        current = {p['current_activity_id'] for p in paths}
        needed.update(p['source_session_id'] for p in paths)
        for activity in query_all(connection, f'''SELECT * FROM learning_activities
                WHERE path_id IN ({placeholders}) ORDER BY path_id,id''', path_ids):
            activities[activity['path_id']].append(activity)
            if activity['id'] in current:
                needed.add(activity['session_id'])
    sessions = TutorSessionPage(connection, owner_id, needed.union(session_ids), bank_database=bank_database,
                                turn_session_ids=needed if view == 'home' else None)
    context = learning_paths.page_context(connection, bank_database, owner_id) if paths else {}
    return ([_project(sessions.snapshot(key), view) for key in session_ids],
            [learning_paths._path_snapshot(connection, path, activities[path['id']], owner_id,
                                           bank_database, sessions=sessions, **context) for path in paths])


def _pick(data, *fields):
    return {key: data[key] for key in fields if key in data}


def _project(snapshot, view):
    """Project the public snapshot only. Always fetch a detail before opening or retrying."""
    if view == 'full':
        return snapshot
    result = _pick(snapshot, 'id', 'submission_id', 'input_version_number', 'subject', 'target_text',
                   'input_kind', 'attempt_mode', 'type_match', 'revision', 'created_at', 'updated_at',
                   'is_current', 'can_submit')
    result['learning_context'] = _pick(snapshot['learning_context'], 'mode', 'path_id') if snapshot.get('learning_context') else None

    def state(data):
        return _pick(data, 'solved', 'learning_status', 'assisted', 'answer_revealed', 'independent_verified', 'hint_count',
                     'photo_explanations_viewed', 'session_end', 'visual_tutoring')

    result.update(state=state(snapshot['state']), events=[])
    if view == 'home':
        return result
    result['tutoring_status'] = snapshot['tutoring_status']
    for event in snapshot['events']:
        response = event['response']
        check = response.get('verification')
        event_view = _pick(event, 'id', 'created_at', 'intent', 'steps')
        event_view['state_after'] = state(event['state_after'])
        if event['intent'] == 'submit':
            event_view['verified_complete'] = verified_submission(event['intent'], event['state_after'], response)
            event_view['state_after']['assisted'] = has_received_help(event['state_after'])
        event_view['response'] = _pick(response, 'action', 'message', 'tool_supported')
        event_view['response']['verification'] = _pick(check, 'judgement', 'completion',
            'first_error_step_id', 'earliest_unresolved_step_id') if check else None
        if check:
            # Keep display roles used by growth evidence, without the full verifier trace.
            event_view['response']['verification']['steps'] = [
                _pick(row, 'step_id', 'auxiliary', 'skipped') for row in check.get('steps') or ()
                if row.get('auxiliary') or row.get('skipped')
            ]
        result['events'].append(event_view)
    return result


def page(connection, *, owner_id, bank_database, limit=50, before_session_id=None, before_path_id=None, view='full'):
    sessions = _ids(connection, '''SELECT t.id FROM tutor_sessions t
        JOIN problem_submissions s ON s.id=t.submission_id
        WHERE s.owner_id=? AND t.id<? ORDER BY t.id DESC LIMIT ?''', owner_id, before_session_id, limit)
    paths = _ids(connection, '''SELECT p.id FROM learning_paths p
        JOIN tutor_sessions t ON t.id=p.source_session_id
        JOIN problem_submissions s ON s.id=t.submission_id
        WHERE s.owner_id=? AND p.id<? ORDER BY p.id DESC LIMIT ?''', owner_id, before_path_id, limit)
    session_views, path_views = _snapshots(connection, owner_id, bank_database, sessions[:limit], paths[:limit], view=view)
    return {
        'sessions': session_views,
        'paths': path_views,
        'next_session_id': sessions[limit - 1] if len(sessions) > limit else None,
        'next_path_id': paths[limit - 1] if len(paths) > limit else None,
    }

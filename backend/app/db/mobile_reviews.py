"""앱에서 선택한 학습 경로만 명시적 완료와 1·3·7일, 총 3회 복습을 적용한다."""
from datetime import timedelta
import json

from app.db import learning_paths as paths
from app.db import tutor_sessions
from app.db.solution_records import ConflictError

POLICY = 'mobile-review-1-3-7-v1'


def ensure_schema(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS mobile_review_cycles (
        path_id INTEGER PRIMARY KEY REFERENCES learning_paths(id),
        status TEXT NOT NULL CHECK(status IN ('learning','awaiting_learning_finish',
            'review_due','review_active','awaiting_review_finish','completed')),
        review_count INTEGER NOT NULL DEFAULT 0 CHECK(review_count BETWEEN 0 AND 3),
        due_at TEXT,
        pending_session_id INTEGER REFERENCES tutor_sessions(id),
        last_completed_session_id INTEGER REFERENCES tutor_sessions(id),
        completed_at TEXT,
        updated_at TEXT NOT NULL,
        policy_version TEXT NOT NULL
    )''')


def cycle(connection, path_id):
    # PRAGMA table_info is supported by the existing PostgreSQL adapter too.
    if not connection.execute('PRAGMA table_info(mobile_review_cycles)').fetchall():
        return None
    return paths._row(connection, 'SELECT * FROM mobile_review_cycles WHERE path_id=?', (path_id,))


def view(connection, path_id):
    value = cycle(connection, path_id)
    if value is None:
        return None
    return {key: value[key] for key in ('status', 'review_count', 'due_at', 'pending_session_id',
        'last_completed_session_id', 'completed_at', 'policy_version')} | {'max_reviews': 3}


def control(connection, path_id):
    value = cycle(connection, path_id)
    if not value:
        return None
    if value['status'] == 'completed':
        return ('completed', {'label': '복습 완료', 'reason': '세 번의 복습을 모두 마쳤어요.', 'available': False})
    if value['status'] in {'awaiting_learning_finish', 'awaiting_review_finish'}:
        label = '학습 완료' if value['status'] == 'awaiting_learning_finish' else '복습 완료'
        return ('awaiting_completion', {'label': label, 'reason': '확인한 풀이를 완료 버튼으로 마무리해 주세요.', 'available': False})
    return None


def adopt(connection, *, path_id, owner_id, bank_database, now=None):
    path = paths._owned(connection, path_id, owner_id)
    source = paths._source(connection, path, owner_id)
    if not source['is_current']:
        raise ConflictError('원본 문제가 변경되어 새 학습 경로에서 시작해야 해요.')
    ensure_schema(connection)
    if cycle(connection, path_id):
        return paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database, now=now)
    count = min(path['review_count'], 3)
    status, due, pending = 'learning', None, None
    active = paths._row(connection, 'SELECT * FROM learning_activities WHERE id=? AND path_id=?', (path['current_activity_id'], path_id))
    if count >= 3:
        status = 'completed'
    elif path['phase'] == 'review_due':
        status, due = 'review_due', path['review_due_at']
    elif active and active['mode'] in {'review', 'independent'}:
        outcome = json.loads(active['outcome_json'])
        session = tutor_sessions.snapshot(connection, session_id=active['session_id'], owner_id=owner_id, include_diagnostics=True)
        if not session['is_current']:
            raise ConflictError('학습 문항이 바뀌었어요. 최신 문제에서 다시 시작해 주세요.')
        if outcome.get('verified_complete') is True and session['state'].get('solved') is True:
            # Retain the old verified result; the student's next click acknowledges it.
            status = 'awaiting_review_finish' if active['mode'] == 'review' else 'awaiting_learning_finish'
            pending = active['session_id']
            connection.execute("UPDATE learning_activities SET status='active',completed_at=NULL WHERE id=?", (active['id'],))
            connection.execute('UPDATE learning_paths SET phase=? WHERE id=?', (active['mode'], path_id))
        elif path['phase'] == 'review':
            status, due = 'review_active', path['review_due_at']
    stamp = paths._stamp(paths._now(now))
    connection.execute('''INSERT INTO mobile_review_cycles
        (path_id,status,review_count,due_at,pending_session_id,completed_at,updated_at,policy_version)
        VALUES(?,?,?,?,?,?,?,?)''', (path_id, status, count, due, pending, stamp if status == 'completed' else None, stamp, POLICY))
    # Preserve existing due dates and history; never re-create old questions.
    connection.execute('''UPDATE learning_paths SET review_count=?,review_due_at=?,revision=revision+1,updated_at=? WHERE id=?''',
                       (count, due, stamp, path_id))
    return paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database, now=now)


def record_result(connection, *, owner_id, activity, path, result, intent='submit', now=None):
    value = cycle(connection, path['id'])
    if value is None or activity['mode'] == 'practice':
        return False
    state, response = result['state'], result['response']
    verification = response.get('verification') or {}
    complete = (intent == 'submit' and state.get('solved') is True and response.get('tool_supported') is True
                and verification.get('judgement') == 'correct' and verification.get('completion') == 'complete')
    session = tutor_sessions.snapshot(connection, session_id=activity['session_id'], owner_id=owner_id, include_diagnostics=True)
    last_submit = next((e for e in reversed(session['events']) if e['intent'] == 'submit'), None)
    submitted_complete = bool(last_submit and (last_submit['response'].get('verification') or {}).get('completion') == 'complete'
        and (last_submit['response'].get('verification') or {}).get('judgement') == 'correct')
    ready = complete and submitted_complete
    assisted = bool(state.get('assisted') or state.get('answer_revealed') or state.get('hint_count', 0))
    independent = complete and state.get('independent_verified') is True and not assisted
    status = ('awaiting_review_finish' if activity['mode'] == 'review' else 'awaiting_learning_finish') if ready else ('review_active' if activity['mode'] == 'review' else 'learning')
    code = 'awaiting_completion' if ready else 'incorrect' if verification.get('judgement') == 'incorrect' else 'undetermined' if verification.get('judgement') == 'undetermined' else 'in_progress'
    outcome = {'code': code, 'verified_complete': ready, 'assisted': assisted, 'independent_verified': independent, 'mastery_claim': False}
    connection.execute("UPDATE learning_activities SET status='active',outcome_json=?,completed_at=NULL WHERE id=?", (paths._json(outcome), activity['id']))
    stamp = paths._stamp(paths._now(now))
    connection.execute('UPDATE mobile_review_cycles SET status=?,pending_session_id=?,updated_at=? WHERE path_id=?',
                       (status, activity['session_id'] if ready else None, stamp, path['id']))
    connection.execute('UPDATE learning_paths SET revision=revision+1,updated_at=? WHERE id=?', (stamp, path['id']))
    return True


def finish(connection, *, path_id, owner_id, expected_revision, expected_session_id, bank_database, now=None):
    path = paths._owned(connection, path_id, owner_id)
    value = cycle(connection, path_id)
    if value is None:
        raise ConflictError('앱에서 학습 경로를 다시 열어 주세요.')
    # Repeating a confirmed button request after a lost response never adds another review.
    if value['last_completed_session_id'] == expected_session_id:
        return paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database, now=now)
    if path['revision'] != expected_revision:
        raise ConflictError('학습 상태가 달라졌어요. 최신 풀이를 확인해 주세요.')
    if value['status'] not in {'awaiting_learning_finish', 'awaiting_review_finish'} or value['pending_session_id'] != expected_session_id:
        raise ConflictError('풀이와 답을 먼저 확인한 뒤 완료할 수 있어요.')
    paths.require_active_attempt(connection, owner_id=owner_id, session_id=expected_session_id)
    session = tutor_sessions.snapshot(connection, session_id=expected_session_id, owner_id=owner_id, include_diagnostics=True)
    if session['state'].get('solved') is not True:
        raise ConflictError('현재 풀이의 정답을 먼저 확인해 주세요.')
    activity = paths._row(connection, 'SELECT * FROM learning_activities WHERE id=? AND session_id=?', (path['current_activity_id'], expected_session_id))
    if not activity:
        raise ConflictError('현재 학습 문제에서 완료해 주세요.')
    outcome = json.loads(activity['outcome_json'])
    if outcome.get('verified_complete') is not True:
        raise ConflictError('검증되지 않은 풀이를 완료할 수 없어요.')
    review = activity['mode'] == 'review'
    count = value['review_count'] + int(review)
    if count > 3:
        raise ConflictError('세 번의 복습을 모두 마쳤어요.')
    complete = count == 3
    current = paths._now(now)
    stamp = paths._stamp(current)
    days = 1 if count == 0 else 3 if count == 1 else 7
    due = None if complete else paths._stamp(current + timedelta(days=days))
    outcome['code'] = ('review_pass' if review else 'independent_pass') if outcome.get('independent_verified') else 'assisted_complete'
    connection.execute("UPDATE learning_activities SET status='completed',outcome_json=?,completed_at=? WHERE id=?", (paths._json(outcome), stamp, activity['id']))
    connection.execute('''UPDATE mobile_review_cycles SET status=?,review_count=?,due_at=?,pending_session_id=NULL,
        last_completed_session_id=?,completed_at=?,updated_at=? WHERE path_id=?''',
        ('completed' if complete else 'review_due', count, due, expected_session_id, stamp if complete else None, stamp, path_id))
    connection.execute("UPDATE learning_paths SET phase='review_due',review_count=?,review_due_at=?,revision=revision+1,updated_at=? WHERE id=?", (count, due, stamp, path_id))
    return paths.snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database, now=now)

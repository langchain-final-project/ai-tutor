"""Help-aware spaced reviews, stored in the existing path/activity tables."""
import json
import sqlite3

from app.db.solution_records import ConflictError
from app.db.student_store import query_one, query_all
from app.tutor.completion import tutoring_status
from app.tutor.review_planner import POLICY, plan_review, record_help
from app.tutor.visual_classification import classification_blocked


def is_help_path(path):
    return path['policy_version'] == POLICY


def type_reference(source, problem):
    if classification_blocked(problem, source.get('type_match') or problem.get('type_match')):
        return None, None
    selected = (source.get('type_match') or {}).get('selected_type') or {}
    code = selected.get('source_topic_code')
    if code and len(code) == 7 and code.isdigit():
        return code, selected.get('source_topic_name') or '같은 유형의 문제'
    from app.tutor.learning_profile import resolve_learning_profile
    from app.tutor.learning_catalog import TYPES
    try:
        code = resolve_learning_profile(problem).type_code
        return code, TYPES[code].name
    except (ValueError, KeyError):
        return None, None


def _save_state(connection, session_id, state, *, bump=False):
    from .learning_paths import _json, _stamp, _now
    connection.execute('UPDATE tutor_sessions SET state_json=?' + (',revision=revision+1,updated_at=?' if bump else '') + ' WHERE id=?',
        (_json(state), _stamp(_now()), session_id) if bump else (_json(state), session_id))


def _summary(source, code):
    if source['state'].get('help_summary'):
        return source['state']['help_summary']
    previous = {}
    for event in source.get('events', []):
        state = dict(event.get('state_after') or {})
        record_help(previous, state, event, event['response'], code)
        previous = state
    current = dict(source['state'])
    record_help(previous, current, {'intent': 'end', 'request_id': 'summary', 'steps': []}, {'message': ''}, code)
    return current['help_summary']


def _profile(connection, owner_id, source, summary):
    # Combine delivered-help evidence from recent attempts of this same type.
    counts = dict(summary.get('counts') or {})
    hints = summary.get('hint_count', 0)
    rows = query_all(connection, '''SELECT t.state_json FROM tutor_sessions t
        JOIN problem_submissions s ON s.id=t.submission_id WHERE s.owner_id=? AND t.id<>?
        AND json_extract(t.state_json,'$.help_summary.type_code')=? ORDER BY t.id DESC LIMIT 20''',
        (owner_id, source['id'], summary.get('type_code')))
    for row in rows:
        prior = json.loads(row['state_json']).get('help_summary') or {}
        for key, count in prior.get('counts', {}).items():
            counts[key] = counts.get(key, 0) + count
        hints += prior.get('hint_count', 0)
    return {'type_code': summary.get('type_code'), 'counts': counts, 'hint_count': hints,
            'mastery_claim': False, 'source': 'same_type_help_history'}


def on_session_saved(connection, *, session_id, owner_id, now=None):
    from . import tutor_sessions, learning_paths as paths
    source = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
    state = source['state']
    if not state.get('review_enabled') or source.get('learning_context'):
        return
    problem = tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id)
    code, name = type_reference(source, problem)
    summary = _summary(source, code)
    summary = {**summary, 'type_code': code}
    state['help_summary'] = summary
    previous = query_one(connection, 'SELECT * FROM learning_paths WHERE source_session_id=?', (session_id,))
    # Preserve learning cycles already assigned by the earlier verified policy.
    if previous and not is_help_path(previous):
        _save_state(connection, session_id, state)
        return
    completed = tutoring_status(state, source['events'])['status'] == 'completed'
    if not completed:
        if previous:
            if previous['review_count'] > 0:
                _save_state(connection, session_id, state)
                return  # Earlier completed reviews remain evidence of those attempts.
            state['review_plan'] = {**(state.get('review_plan') or {}), 'status': 'paused'}
            if previous['current_activity_id']:
                connection.execute("UPDATE learning_activities SET status='needs_support',outcome_json=? WHERE id=? AND status='active'",
                    (paths._json({'code':'source_reopened','review_passed':False,'mastery_claim':False}), previous['current_activity_id']))
            connection.execute("UPDATE learning_paths SET phase='remediation',current_activity_id=NULL,review_due_at=NULL,revision=revision+1 WHERE id=?", (previous['id'],))
        _save_state(connection, session_id, state)
        return
    if not code:
        if not previous:
            state['review_plan'] = {'status': 'needs_type', 'reason': '유형을 확인한 뒤 같은 유형의 복습을 준비해요.'}
        _save_state(connection, session_id, state)
        return
    if previous and (state.get('review_plan') or {}).get('status') != 'paused':
        _save_state(connection, session_id, state)
        return
    profile = _profile(connection, owner_id, source, summary)
    stamp = paths._stamp(paths._now(now))
    planned = plan_review(profile, round_number=1, anchor=stamp)
    if previous:
        path_id = previous['id']
        connection.execute("UPDATE learning_paths SET phase='review_due',review_due_at=?,current_activity_id=NULL,revision=revision+1 WHERE id=?", (planned['due_at'], path_id))
    else:
        cursor = connection.execute('''INSERT INTO learning_paths
            (source_session_id,type_code,type_name,phase,review_due_at,policy_version)
            VALUES(?,?,?,'review_due',?,?)''', (session_id, code, name, planned['due_at'], POLICY))
        path_id = cursor.lastrowid
    state['review_plan'] = {**planned, 'path_id': path_id, 'status': 'scheduled', 'summary': profile, 'anchor': stamp}
    _save_state(connection, session_id, state)


def _candidate(connection, path, source, owner_id, bank_database):
    from app.tutor.bank_recommendations import recommendations
    try:
        result = recommendations(connection, source, {}, owner_id, bank_database, limit=8)
        if result and result['items']:
            from app.tutor.problem_target import analyze_target
            for item in result['items']:
                if analyze_target(item['question_text'])['status'] != 'selection_required':
                    return dict(item, kind='bank')
    except (sqlite3.Error, OSError, ValueError):
        pass
    from app.tutor.learning_catalog import TYPES
    if path['type_code'] not in TYPES:
        return None
    from .learning_paths import _candidate as curated
    try:
        item, fresh, _, _, _ = curated(connection, path, source, 'review', bank_database, owner_id, require_fresh=True)
    except (sqlite3.Error, OSError, ValueError, KeyError):
        return None
    return dict(item, kind='curated') if item and fresh else None


def snapshot(connection, path, *, owner_id, bank_database, now=None):
    from . import tutor_sessions, learning_paths as paths
    source = tutor_sessions.snapshot(connection, session_id=path['source_session_id'], owner_id=owner_id)
    plan = source['state'].get('review_plan') or {}
    type_pending = classification_blocked({}, source.get('type_match'))
    activities = paths._activities(connection, path['id'])
    history = [{**row, 'outcome': json.loads(row['outcome_json']), 'is_new_question': bool(row['is_new_question'])} for row in activities]
    active = next((item for item in activities if path['phase'] == 'review' and item['id'] == path['current_activity_id'] and item['status'] == 'active'), None)
    completed = path['review_count'] >= 3
    status = 'completed' if completed else 'source_changed' if not source['is_current'] else 'source_in_progress' if plan.get('status') == 'paused' else 'in_progress' if active else 'review_scheduled'
    available = False
    reason = '예약한 날짜에 같은 유형의 새 문제로 복습해요.'
    if not type_pending and not completed and source['is_current'] and plan.get('status') != 'paused' and not active and path['review_due_at'] and paths._now(now) >= paths._time(path['review_due_at']):
        available = _candidate(connection, path, source, owner_id, bank_database) is not None
        status = 'review_due' if available else 'unavailable'
        reason = '같은 유형의 새 문제로 복습을 시작해요.' if available else '아직 같은 유형의 새 복습 문항을 준비하지 못했어요. 기존 기록은 유지돼요.'
    if type_pending:
        status, reason = 'needs_type', '문제의 유형을 확인한 뒤 같은 유형의 복습을 연결해요.'
        active = None
    last = next((item for item in reversed(history) if item['status'] == 'completed'), None)
    return {'id': path['id'], 'revision': path['revision'], 'source_session_id': path['source_session_id'],
        'type': {'code': path['type_code'], 'name': path['type_name']}, 'phase': path['phase'], 'status': status,
        'next_action': {'label': '유형 확인 중' if type_pending else '복습 시작하기', 'reason': reason, 'available': available, 'available_at': None if type_pending else path['review_due_at']},
        'active_session_id': active['session_id'] if active and source['is_current'] and not completed else None,
        'history': history, 'remediation': None, 'review_count': path['review_count'], 'review_due_at': None if type_pending else path['review_due_at'],
        'review_goal': plan.get('goal'), 'help_summary': plan.get('summary'),
        'mobile_review': {'status': 'learning' if type_pending else 'completed' if completed else 'review_active' if active else 'learning' if plan.get('status') == 'paused' else 'review_due',
            'review_count': path['review_count'], 'due_at': None if type_pending else path['review_due_at'], 'pending_session_id': None,
            'last_completed_session_id': last['session_id'] if last else None, 'completed_at': last['completed_at'] if completed and last else None,
            'policy_version': POLICY, 'max_reviews': 3},
        'policy_version': POLICY, 'mastery_claim': False, 'created_at': path['created_at'], 'updated_at': path['updated_at']}


def record_result(connection, activity, path, *, owner_id, state, response, intent, now=None, student_ended=False):
    from . import tutor_sessions, learning_paths as paths
    proof = response.get('verification') or {}
    complete = intent == 'submit' and (response.get('tool_supported') is True and state.get('solved') is True
        and proof.get('judgement') == 'correct' and proof.get('completion') == 'complete'
        or (state.get('visual_tutoring') or {}).get('status') == 'completed' and response.get('action') == 'tutor_complete')
    if not complete and not student_ended:
        return
    source = tutor_sessions.snapshot(connection, session_id=path['source_session_id'], owner_id=owner_id, include_diagnostics=True)
    root_state = source['state']
    plan = dict(root_state.get('review_plan') or {})
    stamp = paths._stamp(paths._now(now))
    assisted = bool((state.get('help_summary') or {}).get('hint_count') or state.get('assisted') or state.get('answer_revealed'))
    outcome = {'code': 'student_ended' if student_ended else 'review_complete_with_help' if assisted else 'review_pass',
               'tutoring_completed': True, 'review_passed': bool(complete and not student_ended),
               'verified_complete': bool(complete and response.get('tool_supported')), 'assisted': assisted,
               'independent_verified': bool(complete and state.get('independent_verified')), 'mastery_claim': False}
    connection.execute('UPDATE learning_activities SET status=?,outcome_json=?,completed_at=? WHERE id=?',
        ('needs_support' if student_ended else 'completed', paths._json(outcome), stamp, activity['id']))
    reviews = path['review_count'] + int(complete and not student_ended)
    if reviews < 3:
        planned = plan_review(plan.get('summary') or {}, round_number=reviews + 1, anchor=stamp, recent=state.get('help_summary'))
        # A student-ended review stays due in the same round; it is never a pass.
        due = path['review_due_at'] if student_ended else planned['due_at']
        plan.update(planned, status='scheduled', due_at=due, anchor=stamp)
    else:
        due = None
        plan.update(status='completed', due_at=None, goal=None)
    root_state['review_plan'] = plan
    _save_state(connection, path['source_session_id'], root_state, bump=True)
    connection.execute("""UPDATE learning_paths SET phase='review_due',current_activity_id=NULL,review_count=?,
        review_due_at=?,revision=revision+1,updated_at=? WHERE id=?""", (reviews, due, stamp, path['id']))


def on_student_end(connection, *, session_id, owner_id):
    from . import tutor_sessions, learning_paths as paths
    session = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
    code, _ = type_reference(session, tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id))
    summary = dict(_summary(session, code))
    summary.update(type_code=code, outcome='student_ended_unreviewed', solved_after_help=False)
    session['state']['help_summary'] = summary
    _save_state(connection, session_id, session['state'])
    row = query_one(connection, 'SELECT * FROM learning_activities WHERE session_id=?', (session_id,))
    if row:
        path = paths._owned(connection, row['path_id'], owner_id)
        if (is_help_path(path) and row['status'] == 'active'
                and path['current_activity_id'] == row['id'] and path['phase'] == 'review'):
            record_result(connection, row, path, owner_id=owner_id, state=session['state'], response={}, intent='end', student_ended=True)
    else:
        on_session_saved(connection, session_id=session_id, owner_id=owner_id)

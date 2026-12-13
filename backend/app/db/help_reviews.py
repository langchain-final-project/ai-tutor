"""Compatibility hooks for help evidence; scheduling belongs to learning_paths."""
import json

from app.tutor.review_planner import record_help
from app.tutor.visual_classification import classification_blocked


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


def on_session_saved(connection, *, session_id, owner_id, now=None):
    from . import tutor_sessions
    source = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
    state = source['state']
    if not state.get('review_enabled') or source.get('learning_context'):
        return
    problem = tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id)
    code, _ = type_reference(source, problem)
    summary = _summary(source, code)
    summary = {**summary, 'type_code': code}
    state['help_summary'] = summary
    # Help evidence is observational. Only completion of the independent activity
    # in learning_paths.persist_outcome may start the review schedule.
    _save_state(connection, session_id, state)


def on_student_end(connection, *, session_id, owner_id):
    from . import tutor_sessions
    session = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
    code, _ = type_reference(session, tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id))
    summary = dict(_summary(session, code))
    summary.update(type_code=code, outcome='student_ended_unreviewed', solved_after_help=False)
    session['state']['help_summary'] = summary
    _save_state(connection, session_id, session['state'])

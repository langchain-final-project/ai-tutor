"""Session completion is separate from a correct answer or independent mastery."""


def tutoring_status(state, events=()):
    ending = state.get('session_end') or {}
    if ending.get('reason') == 'student':
        return {'status': 'completed', 'reason': 'student', 'ended_at': ending['ended_at']}
    visual = state.get('visual_tutoring') or {}
    visual_complete = visual.get('status') == 'completed'
    verified = state.get('solved') is True and any(
        event.get('intent') == 'submit'
        and (event.get('response', {}).get('verification') or {}).get('judgement') == 'correct'
        and (event.get('response', {}).get('verification') or {}).get('completion') == 'complete'
        for event in events)
    if visual_complete or verified:
        last = next((event for event in reversed(events) if event.get('intent') == 'submit'), {})
        return {'status': 'completed', 'reason': 'solved', 'ended_at': last.get('created_at')}
    return {'status': 'in_progress', 'reason': None, 'ended_at': None}

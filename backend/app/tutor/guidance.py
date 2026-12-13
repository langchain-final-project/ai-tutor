"""Describe the final policy action consistently for web and mobile clients."""


def response_guidance(intent, response):
    action, reason = response['action'], response['reason']
    proof = response.get('verification') or {}
    follow_up = {'student_follow_up', 'verified_concept_follow_up'}
    if intent == 'answer' or not response['message'].strip():
        kind = None
    elif action in {'ask_confirmation', 'unsupported', 'request_attempt', 'retry',
                    'undetermined', 'select_target', 'tutor_complete', 'work_confirmation'}:
        kind = 'notice'
    elif intent in {'hint', 'more_help'} or action in {'error_hint', 'check_understanding'} or proof.get('judgement') == 'incorrect':
        kind = 'hint'
    elif proof.get('judgement') == 'correct':
        kind = {'next_step': 'hint', 'continue': 'notice'}.get(action) if proof.get('completion') == 'incomplete' else None
    elif action in {'next_step', 'scaffold'} and response.get('visual_review'):
        kind = 'hint'
    else:
        kind = 'notice'
    completed = action in {'complete', 'tutor_complete'} or (response.get('visual_tutoring') or {}).get('status') == 'completed'
    progressive = (response.get('help_progress') or {}).get('can_request_more') is True
    stopped = not progressive and (reason == 'scaffold_already_shown' or (action == 'scaffold' and reason not in follow_up))
    return {'kind': kind, 'next_hint_intent': None if completed or stopped else 'more_help' if kind == 'hint' else 'hint'}

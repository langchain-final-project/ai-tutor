"""Export only finalized, version-bound learning observations from tutor turns."""

from hashlib import sha256
import json
import re

from app.db.solution_records import ConflictError
from app.db.student_store import query_all, query_one
from app.db.tutor_sessions import _current, _session
from app.tutor.learning_catalog import concept_cards


def _identifier(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}', value) else None


def _verified_outcome(response, *, expose_diagnostics):
    proof = response.get('verification')
    if not isinstance(proof, dict):
        return None
    supported = response.get('tool_supported') is True
    judgement = proof.get('judgement') if supported else None
    completion = proof.get('completion') if supported else None
    if judgement not in ('correct', 'incorrect', 'undetermined'):
        judgement = 'undetermined'
    if completion not in ('complete', 'incomplete', 'no_work', 'unknown'):
        completion = 'unknown'
    first_error = (_identifier(proof.get('first_error_step_id'))
                   if expose_diagnostics and judgement == 'incorrect' else None)
    unresolved = _identifier(proof.get('earliest_unresolved_step_id')) if expose_diagnostics else None
    reason = _identifier(proof.get('reason_code')) or ('not_evaluated' if supported else 'unsupported_scope')
    evidence = response.get('evidence') or {}
    error = (_identifier(evidence.get('concept_error') or evidence.get('reason_code'))
             if expose_diagnostics and first_error and not unresolved else None)
    if not expose_diagnostics:
        reason = 'assessment_result' if supported else 'unsupported_scope'
    return {'tool_supported': supported, 'judgement': judgement, 'completion': completion, 'reason_code': reason,
            'first_error_step_id': first_error, 'earliest_unresolved_step_id': unresolved, 'verified_error_code': error}


def completed_events(connection, *, session_id, owner_id, after_turn_id=0, limit=100, expose_assessment_diagnostics=False):
    """Return an owner-scoped cursor page. Internal graph callers may use diagnostics."""
    session = _session(connection, session_id, owner_id)
    if not _current(connection, session, owner_id):
        raise ConflictError('문제 입력이 변경되어 이전 풀이의 학습 근거를 내보낼 수 없어요.')
    problem = json.loads(session['problem_json'])
    mode = problem.get('attempt_mode', 'practice')
    expose_diagnostics = mode == 'practice' or expose_assessment_diagnostics
    context = problem.get('learning_context') or {}
    reference = problem.get('type_match') or {}
    selected = reference.get('selected_type') or {}
    type_code = context.get('type_code') or selected.get('source_topic_code')
    concepts = [card['concept_id'] for card in concept_cards(type_code)] if type_code else []
    status = ('confirmed' if concepts and (context.get('type_code') or reference.get('is_provisional') is False)
              else 'provisional' if type_code else 'unknown')
    mapping = {'status': status, 'type_code': type_code, 'concept_ids': concepts, 'difficulty': None}
    bank_item = query_one(connection, 'SELECT source_question_id FROM learning_activities WHERE session_id=?', (session_id,))
    problem_ref = {'submission_id': session['submission_id'], 'input_version_number': problem['input_version_number'],
                   'target_choice_id': problem.get('target_choice_id'), 'source_family_id': None,
                   'bank_question_id': bank_item['source_question_id'] if bank_item else None}
    learner_id = sha256(f'didgo.learning_evidence.v1:{owner_id}'.encode()).hexdigest()
    rows = query_all(connection, '''SELECT id,expected_revision,completed_at,request_json,response_json,state_after_json
        FROM tutor_turns WHERE session_id=? AND status='completed' ORDER BY id''', (session_id,))
    events = []
    hint_requests = more_help_requests = 0
    first_submit_verified = None
    next_after_turn_id = after_turn_id
    has_more = False
    for turn in rows:
        if turn['id'] > after_turn_id and len(events) == limit:
            has_more = True
            break
        intent = json.loads(turn['request_json'])['intent']
        hint_requests += intent == 'hint'
        more_help_requests += intent == 'more_help'
        response = json.loads(turn['response_json'])
        state = json.loads(turn['state_after_json'])
        verification = _verified_outcome(response, expose_diagnostics=expose_diagnostics) if intent == 'submit' else None
        if intent == 'submit' and state.get('attempts', 0) > 0 and first_submit_verified is None:
            first_submit_verified = bool(verification and verification['judgement'] == 'correct'
                                         and verification['completion'] == 'complete')
        if turn['id'] <= after_turn_id:
            continue
        help_history = {'hint_requests': hint_requests, 'more_help_requests': more_help_requests,
                        'hints_delivered': state.get('hint_count', 0),
                        'photo_explanations_viewed': state.get('photo_explanations_viewed', 0),
                        'answer_revealed': bool(state.get('answer_revealed')), 'assisted': bool(state.get('assisted'))}
        events.append({
            'schema_version': 'learning_evidence.v1', 'event_id': f"tutor-turn:{turn['id']}", 'occurred_at': turn['completed_at'],
            'learner_id': learner_id, 'session_id': session_id, 'session_revision': turn['expected_revision'] + 1,
            'problem_ref': problem_ref, 'attempt_mode': mode, 'intent': intent, 'concept_mapping': mapping,
            'verification': verification, 'help': help_history,
            'attempt': {'submit_count': state.get('attempts', 0), 'first_submit_verified': first_submit_verified,
                        'independent_verified': bool(state.get('independent_verified')), 'active_elapsed_ms': None},
        })
        next_after_turn_id = turn['id']
    return {'events': events, 'next_after_turn_id': next_after_turn_id, 'has_more': has_more}

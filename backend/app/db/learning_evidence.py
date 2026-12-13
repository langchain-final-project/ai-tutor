"""Export only finalized, version-bound learning observations from tutor turns."""

from hashlib import sha256
import json
import re

from app.db.solution_records import ConflictError
from app.db.student_store import query_all, query_one
from app.db.tutor_sessions import _current, _session, _request_without_images
from app.tutor.learning_evidence import difficulty_mapping, independent_credit
from app.tutor.student_request import submit_requests_help
from app.tutor.learning_catalog import concept_cards
from app.tutor.learning_profile import resolve_learning_profile
from app.tutor.visual_classification import classification_blocked, with_saved_classification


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
    if judgement == 'correct' and (proof.get('first_error_step_id') or proof.get('earliest_unresolved_step_id')):
        # Reject an inconsistent historical result even if the public projection
        # omits its diagnostic fields.
        judgement, completion = 'undetermined', 'unknown'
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
    """Return the owner-scoped v1 cursor page."""
    return _completed_events(
        connection, session_id=session_id, owner_id=owner_id, after_turn_id=after_turn_id, limit=limit,
        expose_assessment_diagnostics=expose_assessment_diagnostics,
    )


def _visual_observation(response):
    """Export only public AI observations, never cached solutions or mastery claims."""
    review = response.get('visual_review')
    if not isinstance(review, dict):
        return None
    diagnosis = response.get('visual_diagnosis') or {}
    return {
        'source': 'ai_review', 'verified': False,
        'judgement': review.get('current_judgement', review.get('judgement')),
        'completion': review.get('current_completion', review.get('completion')),
        'error_kind': diagnosis.get('error_kind'), 'concept_name': diagnosis.get('concept_name'),
        'check_judgement': (response.get('visual_check') or {}).get('judgement'),
        'tutoring_completed': (response.get('visual_tutoring') or {}).get('status') == 'completed',
        'completion_outcome': (response.get('visual_tutoring') or {}).get('outcome'),
        'support_needs': [
            {key: need.get(key) for key in ('kind', 'name', 'source', 'verified', 'status',
                                           'support_received', 'independent_recall', 'application_source')}
            for need in response.get('visual_learning_support', [])
        ],
        'corrections': [
            {'step_id': _identifier(step.get('step_id')),
             'superseded_by_step_id': _identifier(step['superseded_by_step_id'])}
            for step in review.get('steps', []) if step.get('superseded_by_step_id')
        ] + [{'step_id': _identifier(item.get('step_id')),
              'superseded_by_step_id': _identifier(item.get('replacement_step_id')),
              'previous_work_fingerprint': _identifier(item.get('previous_work_fingerprint'))}
             for item in response.get('visual_revision_corrections', [])],
    }


def completed_graph_events(connection, *, session_id, owner_id, after_turn_id=0, limit=100):
    """Return a graph v2 cursor page for trusted server-side callers."""
    return _completed_events(
        connection, session_id=session_id, owner_id=owner_id, after_turn_id=after_turn_id, limit=limit,
        expose_assessment_diagnostics=True, graph=True,
    )


def _completed_events(connection, *, session_id, owner_id, after_turn_id, limit, expose_assessment_diagnostics, graph=False):
    session = _session(connection, session_id, owner_id)
    if not _current(connection, session, owner_id):
        raise ConflictError('문제 입력이 변경되어 이전 풀이의 학습 근거를 내보낼 수 없어요.')
    problem = with_saved_classification(json.loads(session['problem_json']), json.loads(session['state_json']))
    mode = problem.get('attempt_mode', 'practice')
    expose_diagnostics = mode == 'practice' or expose_assessment_diagnostics
    context = problem.get('learning_context') or {}
    reference = problem.get('type_match') or {}
    selected = reference.get('selected_type') or {}
    type_code = context.get('type_code') or selected.get('source_topic_code')
    confirmed_type = bool(context.get('type_code') or reference.get('is_provisional') is False)
    if classification_blocked(problem):
        type_code, confirmed_type = None, False
    if graph:
        try:
            profile = resolve_learning_profile(problem)
        except ValueError:
            confirmed_type = False
            mapping_source = 'reference' if type_code else None
        else:
            type_code = profile.type_code
            confirmed_type = profile.source != 'practice_focus'
            mapping_source = profile.source
    concepts = [card['concept_id'] for card in concept_cards(type_code)] if type_code else []
    status = ('confirmed' if concepts and confirmed_type
              else 'provisional' if type_code else 'unknown')
    mapping = {'status': status, 'type_code': type_code, 'concept_ids': concepts, **difficulty_mapping(context)}
    if graph:
        mapping['source'] = mapping_source
    bank_item = query_one(connection, '''SELECT id,path_id,source_question_id,is_new_question
        FROM learning_activities WHERE session_id=?''', (session_id,))
    graph_history = _GraphHistory(_review_round(connection, bank_item, mode), bank_item) if graph else None
    problem_ref = {'submission_id': session['submission_id'], 'input_version_number': problem['input_version_number'],
                   'target_choice_id': problem.get('target_choice_id'), 'source_family_id': None,
                   'bank_question_id': bank_item['source_question_id'] if bank_item else None}
    learner_id = sha256(f'didgo.learning_evidence.v1:{owner_id}'.encode()).hexdigest()
    rows = query_all(connection, f'''SELECT id,expected_revision,completed_at,
        {_request_without_images(connection)} AS request_json,response_json,state_after_json
        FROM tutor_turns WHERE session_id=? AND status='completed' ORDER BY id''', (session_id,))
    events = []
    hint_requests = more_help_requests = text_requests = answer_requests = 0
    previous_state = {}
    first_submit_verified = None
    next_after_turn_id = after_turn_id
    has_more = False
    for turn in rows:
        if turn['id'] > after_turn_id and len(events) == limit:
            has_more = True
            break
        request = json.loads(turn['request_json'])
        intent = request['intent']
        text_requests += submit_requests_help(request, previous_state)
        answer_requests += intent == 'answer'
        hint_requests += intent == 'hint'
        more_help_requests += intent == 'more_help'
        response = json.loads(turn['response_json'])
        state = json.loads(turn['state_after_json'])
        previous_state = state
        verification = _verified_outcome(response, expose_diagnostics=expose_diagnostics) if intent == 'submit' else None
        if intent == 'submit' and state.get('attempts', 0) > 0 and first_submit_verified is None:
            first_submit_verified = bool(verification and verification['judgement'] == 'correct'
                                         and verification['completion'] == 'complete')
        if not graph and turn['id'] <= after_turn_id:
            continue
        help_history = {'hint_requests': hint_requests, 'more_help_requests': more_help_requests,
                        'text_help_requests': text_requests, 'answer_requests': answer_requests,
                        'help_requested': bool(hint_requests or more_help_requests or text_requests or answer_requests),
                        'hints_delivered': state.get('hint_count', 0),
                        'photo_explanations_viewed': state.get('photo_explanations_viewed', 0),
                        'answer_revealed': bool(state.get('answer_revealed')), 'assisted': bool(state.get('assisted'))}
        event = {
            'schema_version': 'learning_evidence.v1', 'event_id': f"tutor-turn:{turn['id']}", 'occurred_at': turn['completed_at'],
            'learner_id': learner_id, 'session_id': session_id, 'session_revision': turn['expected_revision'] + 1,
            'problem_ref': problem_ref, 'attempt_mode': mode, 'intent': intent, 'concept_mapping': mapping,
            'verification': verification, 'help': help_history,
            'attempt': {'submit_count': state.get('attempts', 0), 'first_submit_verified': first_submit_verified,
                        'independent_verified': independent_credit(mode, intent, state, response), 'active_elapsed_ms': None},
        }
        if expose_diagnostics and (visual := _visual_observation(response)) is not None:
            event['visual_observation'] = visual
        if graph_history is not None:
            event = graph_history.project(event, response=response, solved=state.get('solved') is True)
        if turn['id'] > after_turn_id:
            events.append(event)
            next_after_turn_id = turn['id']
    return {'events': events, 'next_after_turn_id': next_after_turn_id, 'has_more': has_more}


def _review_round(connection, activity, mode):
    if mode != 'review' or activity is None:
        return None
    earlier = query_all(connection, """SELECT outcome_json FROM learning_activities
        WHERE path_id=? AND id<? AND mode='review' AND status='completed'""",
        (activity['path_id'], activity['id']))
    return 1 + sum(json.loads(item['outcome_json']).get('code') in {
        'review_pass', 'review_assisted_complete', 'review_tutoring_complete'} for item in earlier)


class _GraphHistory:
    def __init__(self, review_round, activity):
        self.review_round = review_round
        self.is_new_question = bool(activity['is_new_question']) if activity else None
        self.verified_error_count = 0
        self.error_codes = set()
        self.first_evaluable_submit = None
        self.last_counted_error_attempt = 0

    def project(self, event, *, response, solved):
        verification = event['verification'] or {}
        supported = verification.get('tool_supported') is True
        verified_error = (supported and verification.get('judgement') == 'incorrect'
                          and bool(verification.get('first_error_step_id'))
                          and not verification.get('earliest_unresolved_step_id'))
        verified_progress = (supported and verification.get('judgement') == 'correct'
                             and verification.get('completion') in {'incomplete', 'complete'}
                             and not verification.get('earliest_unresolved_step_id'))
        verified_complete = (verified_progress and verification['completion'] == 'complete' and solved)
        submit_count = event['attempt']['submit_count']
        # Unchanged work keeps its attempt number even when submitted with a new request ID.
        if verified_error and submit_count > self.last_counted_error_attempt:
            self.verified_error_count += 1
            self.last_counted_error_attempt = submit_count
            if code := verification.get('verified_error_code'):
                self.error_codes.add(code)
        if self.first_evaluable_submit is None and (verified_error or verified_progress):
            self.first_evaluable_submit = {
                'event_id': event['event_id'], 'judgement': verification['judgement'],
                'completion': verification['completion'],
            }

        help_history = event['help']
        assisted = bool(help_history['assisted'] or help_history['answer_revealed']
                        or help_history['hints_delivered'] or help_history['photo_explanations_viewed'])
        if help_history['answer_revealed']:
            performance = 'answer_seen'
        elif verified_complete:
            if assisted:
                performance = 'assisted'
            else:
                performance = 'self_corrected' if self.verified_error_count else 'independent'
        elif verified_error and self.verified_error_count >= 2:
            performance = 'repeated_error'
        else:
            performance = 'assisted' if assisted else 'unknown'

        problem = event['problem_ref']
        proof = response.get('verification') if verification else None
        return {
            'schema_version': 'learning_evidence.v2',
            'event_id': event['event_id'], 'occurred_at': event['occurred_at'],
            'student_id': event['learner_id'], 'session_id': str(event['session_id']),
            'session_revision': event['session_revision'], 'intent': event['intent'],
            'problem': {
                'id': str(problem['submission_id']), 'input_version': problem['input_version_number'],
                'subquestion_id': problem['target_choice_id'], 'bank_question_id': problem['bank_question_id'],
            },
            'mapping': event['concept_mapping'],
            'activity': {
                'mode': event['attempt_mode'], 'review_round': self.review_round,
                'is_new_question': self.is_new_question,
            },
            'verification': {**verification, 'verified_complete': verified_complete} if verification else None,
            'provenance': {
                'policy_version': _identifier(response.get('policy_version')),
                'response_source': _identifier(response.get('source')),
                'verifier_version': _identifier(proof.get('verifier_version')) if proof else None,
                'input_fingerprint': _identifier(proof.get('input_fingerprint')) if proof else None,
            },
            'attempt_history': {
                'verified_error_count': self.verified_error_count, 'error_codes': sorted(self.error_codes),
                'error_attribution_status': 'unknown', 'submit_count': submit_count,
                'first_evaluable_submit': self.first_evaluable_submit,
                'independent_verified': event['attempt']['independent_verified'],
            },
            'help': {
                'hint_request_count': help_history['hint_requests'],
                'more_help_request_count': help_history['more_help_requests'],
                'text_help_request_count': help_history.get('text_help_requests', 0),
                'answer_request_count': help_history.get('answer_requests', 0),
                'help_requested': help_history.get('help_requested', False),
                'hint_response_count': help_history['hints_delivered'], 'hint_display_count': None,
                'photo_explanations_viewed': help_history['photo_explanations_viewed'],
                'answer_revealed': help_history['answer_revealed'], 'assisted': assisted,
            },
            'performance': performance, 'active_solve_seconds': None,
            **({'visual_observation': event['visual_observation']} if 'visual_observation' in event else {}),
        }

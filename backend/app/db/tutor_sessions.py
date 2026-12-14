"""모델 호출 전후의 짧은 트랜잭션으로 튜터 세션과 공개 이력을 저장한다."""

import hashlib
import json
import os
import sqlite3
import time
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache

from app.db.photo_help import apply_assistance
from app.db.solution_records import ConflictError
from app.db.student_store import PostgresStore, query_all, query_one
from app.db.submissions import get_submission, get_submission_head
from app.tutor.concept_decisions import CONCEPT_DECISION_TYPES
from app.tutor.data_investigations import DATA_INVESTIGATION_TYPES
from app.tutor.geometry_curriculum import BASIC_GEOMETRY_REASONING_TYPES
from app.tutor.geometry_problem import GEOMETRY_TYPES
from app.tutor.graph_curves import CURVE_TYPES
from app.tutor.graph_drawing import AXIS_PARALLEL_LINE, DRAWING_TYPES
from app.tutor.learning_evidence import independent_credit, needs_alternative_practice
from app.tutor.problem_target import (
    analyze_target,
    prepare_session_target,
)
from app.tutor.proportion_context import PROPORTION_CONTEXT_TYPES
from app.tutor.radical_position import RADICAL_POSITION_TYPES
from app.tutor.statistical_inquiry import INQUIRY_TYPES
from app.tutor.statistics_drawing import STATISTICS_DRAWING_TYPES
from app.tutor.statistics_visual import STATISTICS_VISUAL_TYPES, VisualStatisticsProblem
from app.tutor.step_feedback import STEP_FEEDBACK_POLICY, attach_step_feedback
from app.tutor.triangle_construction import CONSTRUCTION_TYPES
from app.tutor.unit_type_matcher import (
    DEFAULT_BANK,
    classify_for_tutoring,
    get_unit_matcher,
)
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING, visual_context
from app.tutor.visual_input import attach_visual_package
from app.tutor.visual_service import public_state
from app.tutor.visual_classification import (METHOD as VISUAL_TYPE_METHOD, classification_blocked,
                                            matches_review, needs_visual_classification,
                                            recover_unmapped_type, reference_for_problem, whole_input,
                                            with_saved_classification)

_VERIFIED_DRAWING_TYPES = CONSTRUCTION_TYPES | RADICAL_POSITION_TYPES | CURVE_TYPES
_VERIFIED_DATA_TYPES = DATA_INVESTIGATION_TYPES | STATISTICS_DRAWING_TYPES | INQUIRY_TYPES
_VERIFIED_CONCEPT_TYPES = CONCEPT_DECISION_TYPES | BASIC_GEOMETRY_REASONING_TYPES | PROPORTION_CONTEXT_TYPES


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))


def _type_reference(value):
    if not isinstance(value, dict):
        return None
    # 참고 문항 본문·정답 대신 유형과 그 출처만 세션에 전달한다.
    output = {key: value[key] for key in (
        'status', 'scope', 'selected_type', 'is_provisional', 'reasons', 'method',
        'classifier_version', 'data_version', 'selection_policy_version',
        'crosscheck', 'classifier_reference',
    ) if key in value}
    output['candidates'] = [{key: candidate[key] for key in (
        'source_topic_code', 'source_topic_name', 'reasons',
    ) if key in candidate} for candidate in value.get('candidates', [])[:3]]
    return output


def _verified_type_reference(code, name, method, reason):
    return {'status': 'classified', 'method': method, 'is_provisional': True,
            'selected_type': {'source_topic_code': code, 'source_topic_name': name}, 'reasons': [reason]}


def _prepared_type_reference(prepared, problem):
    if needs_visual_classification(problem):
        return reference_for_problem(problem)
    reference = problem.get('type_match')
    if problem.get('learning_context') or (reference or {}).get('method') == 'manual':
        return reference
    code = prepared.learning_type_code
    if code == AXIS_PARALLEL_LINE:
        return _verified_type_reference(code, DRAWING_TYPES[code][1], 'verified_axis_line',
                                        '확인한 방정식과 그리기 요청으로 유형을 찾았어요.')
    for types, method, reason in (
        (_VERIFIED_DATA_TYPES, 'verified_data', '확인한 자료와 풀이 목표로 학습 유형을 찾았어요.'),
        (_VERIFIED_CONCEPT_TYPES, 'verified_concept', '확인한 조건과 판단할 내용으로 학습 유형을 찾았어요.'),
        (_VERIFIED_DRAWING_TYPES, 'verified_drawing', '확인한 조건과 그림 답안 요청으로 학습 유형을 찾았어요.'),
    ):
        if code in types:
            return _verified_type_reference(code, types[code][1], method, reason)
    if (problem.get('visual_context') or {}).get('confirmed_conditions') and isinstance(prepared.problem, VisualStatisticsProblem):
        return _verified_type_reference(code, STATISTICS_VISUAL_TYPES[code][1], 'verified_chart',
                                        '원본에서 확인한 그림과 물음에 맞는 학습 유형이에요.')
    # A complete set of confirmed measurements can distinguish two goals
    # that share the same shape words. Never overwrite a manual or bank label.
    if (code in GEOMETRY_TYPES and getattr(prepared.problem, 'type_code', None) == code
            and not prepared.clarification and problem.get('target_confirmed')
            and (problem.get('visual_context') or {}).get('confirmed_conditions')
            and not problem.get('bank_reference') and not (reference or {}).get('crosscheck')
            and ((reference or {}).get('selected_type') or {}).get('source_topic_code') != code):
        return _verified_type_reference(code, GEOMETRY_TYPES[code][1], 'verified_geometry',
                                        '확인한 도형 조건과 구할 값에 맞는 학습 유형이에요.')
    return reference


def _session(connection, session_id, owner_id):
    row = query_one(connection, '''SELECT t.* FROM tutor_sessions t
        JOIN problem_submissions s ON s.id=t.submission_id WHERE t.id=? AND s.owner_id=?''',
        (session_id, owner_id))
    if row is None:
        raise LookupError('튜터 세션이 없거나 접근 권한이 없습니다.')
    # Rebind the *read projection* after the student retries classification.
    # Never edit frozen inputs, previous turns, or the optimistic tutor revision.
    _restore_approved_type(connection, row)
    return row


def _needs_type_restore(row):
    problem = json.loads(row['problem_json'])
    if (not whole_input(problem) or problem.get('subject') != 'mathematics'
            or (problem.get('type_match') or {}).get('method') == 'manual'):
        return False
    current = with_saved_classification(problem, json.loads(row['state_json']))
    return classification_blocked(current) or not (current.get('type_match') or {}).get('selected_type')


def _restore_approved_type(connection, row, *, approved_types=None):
    from .type_matches import load_type_match
    from app.tutor.visual_classification import POLICY as TYPE_REVIEW_POLICY
    if not _needs_type_restore(row):
        return
    problem = json.loads(row['problem_json'])
    state = json.loads(row['state_json'])
    approved = (load_type_match(connection, row['input_version_id']) if approved_types is None
                else approved_types.get(row['input_version_id']))
    if (not approved or approved.get('status') != 'classified' or not approved.get('selected_type')
            or approved.get('input_version_number') != problem.get('input_version_number')):
        return
    if needs_visual_classification(problem) or approved.get('method') == VISUAL_TYPE_METHOD:
        if not matches_review(problem, approved) or classification_blocked(problem, approved):
            return
    elif (approved.get('method') != 'confirmed_problem_rule'
          or approved.get('type_review_policy_version') != TYPE_REVIEW_POLICY):
        return
    # A completed retry is newer than this session's pending local review.
    problem['type_match'] = _type_reference(approved)
    state.pop('_visual_type_review', None)
    if state.get('goal_concept_source') in (None, 'unassigned', 'visual_type_reference', 'type_reference'):
        state.update(goal_concept=approved['selected_type'].get('source_topic_name'),
                     goal_concept_source=('visual_type_reference' if needs_visual_classification(problem)
                                          else 'type_reference'), goal_concept_is_provisional=True)
    row.update(problem_json=_json(problem), state_json=_json(state), type_restored=True)


def _current(connection, row, owner_id):
    latest = get_submission_head(connection, submission_id=row['submission_id'], owner_id=owner_id)
    return bool(latest['latest_id'] == row['input_version_id'] and latest['confirmed_at'])


def saved_problem(connection, *, session_id, owner_id):
    row = _session(connection, session_id, owner_id)
    return with_saved_classification(json.loads(row['problem_json']), json.loads(row['state_json']))


def _problem_visual_assets(problem):
    package = problem.get('visual_problem_package')
    if not package:
        return []
    from app.ocr.problem_package import display_image_assets
    return display_image_assets(package)


def _target_info(text, subject='mathematics'):
    if subject == 'mathematics':
        return analyze_target(text)
    return {'status': 'open_problem', 'normalized_text': None, 'choices': [], 'message': ''}


def _resolve_confirmed_target(source, subject, requested, choice_id):
    source_target = _target_info(source, subject)
    choices = source_target['choices']
    if source_target['status'] == 'selection_required' or choice_id:
        matched = [choice for choice in choices if (not choice_id or choice['id'] == choice_id)
                   and requested in (choice['target_text'], choice['display_text'])]
        if len(matched) != 1:
            raise ValueError('확인한 원문에서 이번에 풀 소문항을 다시 선택해 주세요.')
        choice, = matched
        target = choice['target_text']
        return target, _target_info(target, subject), source_target, choice['id']
    return source.strip(), source_target, source_target, None


def _bound_saved_target(problem):
    source = problem.get('source_text', '').strip()
    target = problem['target_text'].strip()
    if target == source:
        return True
    if problem.get('input_kind') == 'photo':
        source = source.partition(VISUAL_CONDITIONS_HEADING)[0].strip()
        if target == source:
            return True
    try:
        expected, analysis, _, _ = _resolve_confirmed_target(
            source, problem.get('subject', 'mathematics'), problem.get('target_input_text') or target,
            problem.get('target_choice_id'))
    except ValueError:
        return False
    return target in (expected, analysis['normalized_text'])


def preview_target_options(connection, *, owner_id, submission_id, content_text, expected_input_version_number):
    source = get_submission(connection, submission_id=submission_id, owner_id=owner_id)
    latest = source['latest_input']
    if not latest or latest['version_number'] != expected_input_version_number:
        raise ConflictError('문제 내용이 변경되었습니다. 최신 내용을 불러와 주세요.')
    return {'submission_id': submission_id, 'input_version_number': latest['version_number'],
            'input_confirmed': False, 'saved_sessions': [], **analyze_target(content_text)}


def target_options(connection, *, owner_id, submission_id):
    source = get_submission(connection, submission_id=submission_id, owner_id=owner_id)
    latest = source['latest_input']
    if not latest:
        raise ConflictError('문제 내용을 먼저 입력하거나 인식을 완료해 주세요.')
    text = latest['content_text']
    target = analyze_target(text)
    saved_sessions = []
    if latest['confirmed_at'] and source['input_kind'] == 'photo':
        prepared = prepare_session_target({
            'input_kind': 'photo', 'target_text': text, 'source_text': text,
            'visual_context': visual_context(source, text),
        })
        if target['status'] != 'selection_required':
            if prepared.verification_target is not None:
                target = prepared.analysis
            if prepared.clarification:
                target = {**prepared.analysis, 'message': prepared.clarification}
        # 확인한 같은 사진 입력 버전에서 시작한 풀이만 이어갈 수 있게 표시한다.
        sessions = query_all(connection, '''SELECT id,target_text,problem_json
            FROM tutor_sessions
            WHERE submission_id=? AND input_version_id=? AND subject='mathematics'
            ORDER BY updated_at DESC,id DESC''', (submission_id, latest['id']))
        for session in sessions:
            problem = json.loads(session.pop('problem_json'))
            if _bound_saved_target(problem):
                if problem.get('target_choice_id'):
                    session['target_choice_id'] = problem['target_choice_id']
                saved_sessions.append(session)
    return {'submission_id': submission_id, 'input_version_number': latest['version_number'],
            'input_confirmed': bool(latest['confirmed_at']),
            'saved_sessions': saved_sessions,
            **target}


def _hide_assessment_diagnostics(response):
    # 학생에게는 입력 확인과 판정 위치만 공개한다. 풀이 단서는 도움을 요청할 때 제공한다.
    response.pop('step_feedback', None)
    response.pop('step_feedback_policy_version', None)
    response.pop('evidence', None)
    if response.get('visual_review') and response.get('tool_supported') is False:
        # Keep the public shape and the AI-review notice. A tentative AI guess,
        # including a per-item guess or a hidden goal, is not an assessment.
        response['visual_review'] = {
            'schema_version': 'visual-work-review-v1', 'verified': False,
            'judgement': 'undetermined', 'completion': 'unknown',
            'current_goal_id': None, 'next_goal_id': None, 'first_error_step_id': None,
            'steps': [], 'item_reviews': [],
        }
        for key in ('numeric_checks', 'text_verification', 'visual_answer_review', 'visual_diagnosis',
                    'visual_understanding', 'visual_check', 'visual_revision_corrections', 'visual_learning_support'):
            response.pop(key, None)
    verification = response.get('verification') or {}
    verification.pop('reason', None)
    confirmation = response.get('action') == 'ask_confirmation'
    if confirmation and response.get('reason') == 'unconfirmed_input':
        response['message'] = '풀이를 읽기 어려운 줄이 있어요. 원본과 비교해서 기호와 내용을 확인한 뒤 다시 제출해 주세요.'
    if not confirmation:
        verification.pop('reason_code', None)
    for step in verification.get('steps', []):
        step.pop('reason', None)
        step.pop('recovery_stage', None)
        if not confirmation or step.get('reason_code') != 'word_setup_unreadable':
            step.pop('reason_code', None)


def _visible_state(state, *, include_diagnostics, hide_diagnostics):
    if include_diagnostics:
        return state
    visible = public_state(state)
    if hide_diagnostics:
        for key in ('goal_concept', 'goal_concept_source', 'goal_concept_is_provisional', 'visual_progress',
                    'last_error_signature', 'consecutive_errors'):
            visible.pop(key, None)
    return visible


def _request_without_images(connection):
    # Notebook data URLs belong to the stored request for image reads and retries.
    # Do not transfer them from Neon for every previously completed turn.
    if isinstance(connection, PostgresStore):
        return "(request_json::jsonb - 'notebook')::text"
    return "json_remove(request_json, '$.notebook')"


def _turn_history(connection, row, *, include_diagnostics, hide_diagnostics=False, completed_only=False):
    """Read history of an already owner-checked session, keeping pending input for recovery."""
    request_sql = _request_without_images(connection)
    if completed_only:
        where, params = "status='completed'", (row['id'],)
    else:
        request_sql = f"CASE WHEN status='completed' THEN {request_sql} ELSE request_json END"
        where = "(status IN ('completed','running') OR expected_revision=?)"
        params = (row['id'], row['revision'])
    turns = query_all(connection, f'''SELECT id, request_id, status, expected_revision, error,
        lease_expires_at, completed_at, {request_sql} AS request_json, response_json, state_after_json
        FROM tutor_turns WHERE session_id=? AND {where} ORDER BY id''', params)
    return _turn_events(row, turns, include_diagnostics=include_diagnostics, hide_diagnostics=hide_diagnostics)


def _turn_events(row, turns, *, include_diagnostics, hide_diagnostics):
    events = []
    running, failed = [], []
    for turn in turns:
        request = json.loads(turn['request_json'])
        if turn['status'] == 'completed':
            response = json.loads(turn['response_json'])
            # Keep only a display role for already verified auxiliary arithmetic.
            # Assessment redaction below removes diagnostic reason codes.
            check = response.get('verification') or {}
            if (not include_diagnostics and request['intent'] == 'submit'
                    and response.get('tool_supported') is True
                    and check.get('judgement') == 'correct' and check.get('completion') == 'complete'):
                for step in check.get('steps') or ():
                    if step.get('reason_code') == 'verified_auxiliary_calculation':
                        step['auxiliary'] = True
            if hide_diagnostics and request['intent'] == 'submit':
                _hide_assessment_diagnostics(response)
            elif (not include_diagnostics and request['intent'] == 'submit'
                  and ('step_feedback' not in response or response.get('step_feedback_policy_version') != STEP_FEEDBACK_POLICY)):
                # 이전 세션도 당시 저장한 근거만 사용한다. 재채점하거나 기록을 변경하지 않는다.
                attach_step_feedback(response, request['steps'], mode=request.get('work_input_mode'))
            state = _visible_state(json.loads(turn['state_after_json']), include_diagnostics=include_diagnostics,
                                   hide_diagnostics=hide_diagnostics)
            events.append({
                'id': turn['id'], 'request_id': turn['request_id'], 'intent': request['intent'],
                'student_text': request['student_text'], 'steps': request['steps'],
                **({'work_input_mode': request['work_input_mode']} if request.get('work_input_mode') else {}),
                'response': response,
                'state_after': state, 'created_at': turn['completed_at'],
            })
        else:
            item = {'request_id': turn['request_id'], 'status': turn['status'],
                    'error': turn['error'], 'expected_revision': turn['expected_revision'],
                    'intent': request['intent'], 'student_text': request['student_text'],
                    'steps': request['steps'], 'lease_expires_at': turn['lease_expires_at']}
            if request.get('notebook'):
                item['notebook'] = request['notebook']
            if request.get('notebook_ref'):
                item['notebook_ref'] = request['notebook_ref']
            if request.get('notebook_reset'):
                item['notebook_reset'] = True
            if request.get('work_input_mode'):
                item['work_input_mode'] = request['work_input_mode']
            if request.get('schedule_review'):
                item['schedule_review'] = True
            if turn['status'] == 'running':
                running.append(item)
            elif turn['expected_revision'] == row['revision']:
                failed.append(item)
    # 오래된 요청의 재시도는 ID 순서와 다를 수 있으므로 실행 중 요청을 우선한다.
    pending = running[-1] if running else failed[-1] if failed else None
    return events, pending


def review_catalog(bank_database):
    """Lazy, request-local unit metadata only. Never load the whole bank for a history read."""
    @lru_cache(maxsize=32)
    def get_catalog(grade, semester, unit_code):
        from app.tutor.learning_catalog import type_options
        try:
            rows = type_options(bank_database, grade=grade, semester=semester, unit_code=unit_code)
        except (sqlite3.Error, OSError):
            return None  # An unavailable catalog must not prevent opening a saved notebook.
        entries = [{'source_topic_code': row['source_topic_code'], 'source_topic_name': row['source_topic_name'],
                    'scope': {k: row[k] for k in ('grade', 'semester', 'unit_code', 'unit_name')}}
                   for row in rows if row.get('source_topic_code') and row.get('source_topic_name')]
        return {'catalog_available': bool(entries), '_catalog_types': entries}
    return get_catalog if bank_database is not None else None


def snapshot(connection, *, session_id, owner_id, include_diagnostics=False, bank_database=None):
    row = _session(connection, session_id, owner_id)
    return _snapshot(connection, row, owner_id, include_diagnostics=include_diagnostics,
                     get_catalog=review_catalog(bank_database))


def _snapshot(connection, row, owner_id, *, include_diagnostics, page=None, get_catalog=None):
    session_id = row['id']
    stored_state = json.loads(row['state_json'])
    problem = with_saved_classification(json.loads(row['problem_json']), stored_state)
    assessment = problem.get('attempt_mode') in {'independent', 'review'}
    hide_diagnostics = assessment and not include_diagnostics
    if page is None:
        events, pending = _turn_history(connection, row, include_diagnostics=include_diagnostics,
                                        hide_diagnostics=hide_diagnostics)
        is_current = _current(connection, row, owner_id)
        target = prepare_session_target(problem)
    else:
        events, pending = _turn_events(row, page.turns[session_id], include_diagnostics=include_diagnostics,
                                       hide_diagnostics=hide_diagnostics)
        is_current = page.current(row)
        target = page.target(session_id, problem)
    target_selection = target.analysis
    # A text verifier can still need diagram conditions after a completed visual
    # review. Only the bank reference may be recovered, never a verified solution.
    if is_current and get_catalog and not assessment and target_selection['status'] != 'selection_required':
        recovered = recover_unmapped_type(problem, stored_state, get_catalog)
        if recovered:
            problem = {**problem, 'type_match': recovered}
            if stored_state.get('goal_concept_source') in (None, 'unassigned', 'type_reference', 'visual_type_reference'):
                stored_state.update(goal_concept=recovered['selected_type']['source_topic_name'],
                                    goal_concept_source='visual_type_reference', goal_concept_is_provisional=True)
    type_match = None if hide_diagnostics else _prepared_type_reference(target, problem)
    ended = (stored_state.get('session_end') or {}).get('reason') == 'student'
    can_submit = is_current and _bound_saved_target(problem) and not ended
    if problem.get('learning_context'):
        activity = page.activities.get(session_id) if page else query_one(connection, '''SELECT a.id,a.status,a.mode,p.current_activity_id,p.phase,
            original.submission_id,original.input_version_id
            FROM learning_activities a JOIN learning_paths p ON p.id=a.path_id
            JOIN tutor_sessions original ON original.id=p.source_session_id
            WHERE a.session_id=?''', (session_id,))
        # 문제 버전의 현재 여부와 학습 시도의 종료 여부를 화면에서도 구분한다.
        can_submit = bool(can_submit and activity and activity['status'] == 'active'
                          and activity['current_activity_id'] == activity['id']
                          and activity['phase'] == activity['mode']
                          and (page.current(activity) if page else _current(connection, activity, owner_id)))
    # 예전에 여러 소문항으로 시작한 세션도 기록은 남기고 대상 선택부터 다시 연결한다.
    can_submit = can_submit and target_selection['status'] != 'selection_required'
    drawing = target_selection.get('drawing') or {}
    if assessment and drawing.get('kind') == 'statistical_inquiry' and not drawing.get('inquiry_groups'):
        # 학생이 자료를 자유롭게 정하던 이전 독립 과제는 새 문항으로 교체한다.
        can_submit = False
    learning_context = problem.get('learning_context')
    if learning_context and not include_diagnostics:
        learning_context = {key: value for key, value in learning_context.items() if key != 'adaptive'}
    if hide_diagnostics:
        target_selection = {key: value for key, value in target_selection.items() if key in (
            'status', 'choices', 'normalized_text', 'drawing', 'supports_final_answer', 'question_items',
        )}
        target_selection['message'] = ('문제의 조건을 확인한 뒤 다시 제출해 주세요.' if target.clarification
                                       else '풀이와 답을 적어 주세요.')
        if learning_context:
            learning_context = {key: learning_context[key] for key in ('path_id', 'activity_id', 'mode')
                                if key in learning_context}
    state = _visible_state(stored_state, include_diagnostics=include_diagnostics, hide_diagnostics=hide_diagnostics)
    if is_current:
        state = apply_assistance(connection, problem, state, counts=page.counts.get(session_id) if page else None)

    from app.tutor.completion import tutoring_status
    return {
        'id': row['id'], 'submission_id': row['submission_id'],
        'input_version_number': problem['input_version_number'],
        'subject': row['subject'], 'target_text': row['target_text'],
        'source_text': problem['source_text'], 'input_kind': problem['input_kind'],
        'target_selection': target_selection,
        'target_input_text': problem.get('target_input_text', row['target_text']),
        'attempt_mode': problem.get('attempt_mode', 'practice'),
        'learning_context': learning_context,
        'review_goal': (problem.get('learning_context') or {}).get('review_goal'),
        'type_match': type_match, 'condition_extraction': problem.get('condition_extraction'),
        'visual_selection': problem.get('visual_selection'),
        'problem_visuals': [{"id": item["id"], "kind": item["kind"]} for item in _problem_visual_assets(problem)],
        'revision': row['revision'], 'state': state, 'step_sources': True,
        'created_at': row['created_at'], 'updated_at': row['updated_at'],
        'is_current': is_current, 'can_submit': can_submit, 'events': events, 'pending_request': None if ended else pending,
        'tutoring_status': tutoring_status(stored_state, events),
        **({'alternative_practice': True} if can_submit and not pending and
           needs_alternative_practice(state, events) else {}),
        **({'geometry_image': {'subquestion': diagram.get('subquestion')}}
           if (diagram := problem.get('geometry_image')) else {}),
    }


def learning_evidence(connection, *, session_id, owner_id):
    """Read actual completed turns with ownership enforced; no public diagnostics."""
    from app.tutor.learning_evidence import build_learning_evidence
    session = snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
    return build_learning_evidence(session, owner_id=owner_id)


def create(connection, *, owner_id, submission_id, expected_input_version_number, target_text,
           subject='mathematics', learning_context=None, manual_type=None, target_choice_id=None,
           geometry_image=None, bank_database=DEFAULT_BANK, bank_practice=False):
    from app.tutor.session_service import initial_state

    source = get_submission(connection, submission_id=submission_id, owner_id=owner_id)
    latest = source['latest_input']
    if not latest or latest['confirmed_at'] is None:
        raise ConflictError('문제 내용을 먼저 확인해 주세요.')
    if latest['version_number'] != expected_input_version_number:
        raise ConflictError('문제 내용이 변경되었습니다. 최신 문제를 확인해 주세요.')
    target_text = target_text.strip()
    if not target_text:
        raise ValueError('이번에 풀 문제 또는 소문항을 확인해 주세요.')
    source_body = latest['content_text']
    if source['input_kind'] == 'photo':
        # 확인 메모는 원문 버전에 묶어 두고, 풀이 대상은 본문과 그 소문항에서만 고른다.
        source_body = source_body.partition(VISUAL_CONDITIONS_HEADING)[0]
    target_text, target_selection, source_target, target_choice_id = _resolve_confirmed_target(
        source_body, subject, target_text, target_choice_id)
    target_input_text = target_text
    if target_selection['status'] == 'selection_required':
        raise ValueError(target_selection['message'])
    target_text = target_selection['normalized_text'] or target_text
    digest_text = target_text
    # 같은 식으로 정규화되는 독립 문항도 문제 번호별로 세션을 구분한다.
    if target_choice_id and sum(
            (_target_info(item['target_text'], subject)['normalized_text'] or item['target_text']) == target_text
            for item in source_target['choices']) > 1:
        digest_text = target_choice_id + '\n' + target_text
    digest = hashlib.sha256(digest_text.encode()).hexdigest()
    previous = query_one(connection, '''SELECT id FROM tutor_sessions
        WHERE input_version_id=? AND subject=? AND target_sha256=?''', (latest['id'], subject, digest))
    if previous:
        return snapshot(connection, session_id=previous['id'], owner_id=owner_id)
    problem = {
        'submission_id': submission_id, 'input_version_number': latest['version_number'],
        'source_text': latest['content_text'], 'target_text': target_text,
        'target_input_text': target_input_text,
        'subject': subject, 'input_kind': source['input_kind'],
        'target_confirmed': True, 'type_match': _type_reference(source.get('type_match')),
        'condition_extraction': source.get('condition_extraction'),
        'visual_selection': source.get('visual_selection'),
        'visual_context': visual_context(source, latest['content_text']),
    }
    attach_visual_package(problem, source)
    if target_choice_id:
        problem['target_choice_id'] = target_choice_id
    original_target = source_target['normalized_text'] or source_body.strip()
    if subject == 'mathematics' and target_text != original_target and manual_type is None:
        # 학생이 선택한 소문항도 같은 팀 분류기에 전달한다. 판정 프로필은 별도로 계산한다.
        try:
            problem['type_match'] = _type_reference(classify_for_tutoring(get_unit_matcher(bank_database), target_input_text))
        except (OSError, ValueError, sqlite3.Error):
            problem['type_match'] = None
    if manual_type is not None:
        problem['type_match'] = {
            'status': 'classified', 'method': 'manual', 'is_provisional': True,
            'scope': {key: manual_type[key] for key in ('grade', 'semester', 'unit_code', 'unit_name')},
            'selected_type': {key: manual_type[key] for key in ('source_topic_code', 'source_topic_name')},
            'reasons': ['이번 풀이에서 학생이 선택한 참고 유형이에요.'],
        }
    elif learning_context is None:
        problem['type_match'] = _prepared_type_reference(prepare_session_target(problem), problem)
    if learning_context is not None:
        # 학습 시도 종류는 학습 경로가 서버에서 정한다. 학생 요청으로 독립 평가를 위조하지 않는다.
        if learning_context.get('mode') not in {'practice', 'independent', 'review'}:
            raise ValueError('지원하지 않는 학습 시도입니다.')
        problem['attempt_mode'] = learning_context['mode']
        problem['learning_context'] = dict(learning_context)
        if geometry_image is not None:
            problem['geometry_image'] = dict(geometry_image)
        if learning_context.get('type_code') and learning_context.get('type_name'):
            problem['type_match'] = {
                'status': 'curated_reference', 'is_provisional': True,
                'selected_type': {'source_topic_code': learning_context['type_code'],
                                  'source_topic_name': learning_context['type_name']},
                'reasons': [('개념 연결과 출제 규칙에 따라 생성하고 계산으로 검증한 문항입니다. 개념 숙달 판정은 아닙니다.'
                             if learning_context.get('adaptive') else '기존 문제은행 유형에 연결한 검수 문항입니다. 개념 숙달 판정은 아닙니다.')],
            }
    if bank_practice:
        package = source.get('problem_package') or {}
        if package.get('origin') != 'problem_bank' or not isinstance(package.get('bank_reference'), dict):
            raise ValueError('문제은행 자료의 출처를 확인해 주세요.')
        reference = package['bank_reference']
        problem['input_confirmation_source'] = 'problem_bank' if latest['origin'] == 'ocr' else 'student_review'
        problem['bank_reference'] = dict(reference)
        code = reference.get('type_code')
        if latest['origin'] == 'ocr' and isinstance(code, str) and len(code) == 7 and code.isascii() and code.isdigit():
            problem['type_match'] = {'status': 'classified', 'method': 'problem_bank_label', 'is_provisional': True,
                'selected_type': {'source_topic_code': code,
                                  'source_topic_name': reference.get('type_name') or '문제은행의 같은 유형'},
                'reasons': ['문제은행에 저장된 유형을 추가 연습의 참고 정보로 사용합니다.']}
    if needs_visual_classification(problem):
        problem['type_match'] = reference_for_problem(problem)
    state = apply_assistance(connection, problem, initial_state())
    selected_type = (problem['type_match'] or {}).get('selected_type') or {}
    if selected_type.get('source_topic_name'):
        state.update(goal_concept=selected_type['source_topic_name'], goal_concept_source='type_reference',
                     goal_concept_is_provisional=True)
    cursor = connection.execute('''INSERT INTO tutor_sessions
        (submission_id,input_version_id,subject,target_text,target_sha256,problem_json,state_json)
        VALUES (?,?,?,?,?,?,?)''', (submission_id, latest['id'], subject, target_text, digest,
                                   _json(problem), _json(state)))
    session_id = cursor.lastrowid
    cursor.close()
    return snapshot(connection, session_id=session_id, owner_id=owner_id)


def preparation_input(connection, *, session_id, owner_id):
    """Capture an untouched practice session; preparation never reserves a turn."""
    row = _session(connection, session_id, owner_id)
    state = json.loads(row['state_json'])
    problem = with_saved_classification(json.loads(row['problem_json']), state)
    if (row['revision'] != 0 or not _current(connection, row, owner_id)
            or not _bound_saved_target(problem) or state.get('visual_solution')
            or state.get('session_end') or state.get('last_steps')
            or problem.get('attempt_mode', 'practice') != 'practice'
            or problem.get('learning_context')
            or _target_info(row['target_text'], row['subject'])['status'] == 'selection_required'
            or query_one(connection, "SELECT 1 FROM tutor_turns WHERE session_id=? AND status IN ('running','completed') LIMIT 1", (session_id,))):
        return None
    return {'session_id': session_id, 'owner_id': owner_id, 'revision': row['revision'],
            'problem': problem, 'state': state,
            'problem_json': row['problem_json'], 'state_json': row['state_json']}


def save_preparation(connection, *, session_id, owner_id, captured, visual_solution):
    """Store only the private plan, without changing revision, help counts or history."""
    if captured['session_id'] != session_id or captured['owner_id'] != owner_id:
        return False
    row = _session(connection, session_id, owner_id)
    if (row['revision'] != captured['revision'] or row['problem_json'] != captured['problem_json']
            or row['state_json'] != captured['state_json'] or not _current(connection, row, owner_id)
            or query_one(connection, "SELECT 1 FROM tutor_turns WHERE session_id=? AND status IN ('running','completed') LIMIT 1", (session_id,))):
        return False
    state = json.loads(row['state_json'])
    state['visual_solution'] = deepcopy(visual_solution)
    cursor = connection.execute('''UPDATE tutor_sessions SET state_json=?
        WHERE id=? AND revision=? AND problem_json=? AND state_json=?''',
        (_json(state), session_id, captured['revision'], captured['problem_json'], captured['state_json']))
    saved = cursor.rowcount == 1
    cursor.close()
    return saved


def list_sessions(connection, *, owner_id, limit=50, bank_database=None):
    rows = query_all(connection, '''SELECT t.id FROM tutor_sessions t JOIN problem_submissions s
        ON s.id=t.submission_id WHERE s.owner_id=? ORDER BY t.updated_at DESC,t.id DESC LIMIT ?''',
        (owner_id, limit))
    get_catalog = review_catalog(bank_database)
    return [_snapshot(connection, _session(connection, row['id'], owner_id), owner_id,
                      include_diagnostics=False, get_catalog=get_catalog) for row in rows]


def reserve(connection, *, owner_id, session_id, request):
    row = _session(connection, session_id, owner_id)
    if not _current(connection, row, owner_id):
        raise ConflictError('원본 문제가 바뀌었습니다. 확인한 최신 문제에서 새 튜터를 시작해 주세요.')
    from app.tutor.notebook_input import resolve_notebook
    notebook, notebook_source_id = resolve_notebook(connection, session_id=session_id, request=request)
    request = dict(request)
    request['steps'] = list(request['steps'])
    for index, page in enumerate(notebook):
        identifier = 'ink-image-' + page['id']
        if page['has_diagram'] and not any(step['id'] == identifier for step in request['steps']):
            request['steps'].append({'id': identifier, 'state': 'active', 'text': f'학생 필기 {index + 1}페이지의 도형·그래프'})
    if len(request['steps']) > 100:
        raise ValueError('풀이를 100단계 이내로 나누어 확인해 주세요.')
    payload = _json(request)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    prior = query_one(connection, 'SELECT id, request_sha256, status FROM tutor_turns WHERE session_id=? AND request_id=?',
                 (session_id, request['request_id']))
    if prior and prior['request_sha256'] != digest:
        raise ConflictError('같은 요청 번호로 다른 내용을 전송할 수 없습니다.')
    if prior and prior['status'] == 'completed':
        return None, snapshot(connection, session_id=session_id, owner_id=owner_id)
    if (json.loads(row['state_json']).get('session_end') or {}).get('reason') == 'student':
        raise ConflictError('학생이 종료한 튜터링이에요. 저장된 풀이를 확인하거나 비슷한 문제를 풀어 주세요.')
    if _target_info(row['target_text'], row['subject'])['status'] == 'selection_required':
        raise ConflictError('여러 소문항이 함께 있어요. 이번에 풀 소문항을 선택한 뒤 새 튜터로 이어가 주세요.')
    problem = json.loads(row['problem_json'])
    if not _bound_saved_target(problem):
        raise ConflictError('확인한 원문과 이 풀이 대상이 달라요. 원래 문제에서 튜터를 다시 시작해 주세요.')
    if problem.get('input_kind') == 'photo':
        # Upgrade earlier sessions using the same confirmed input version.
        source = get_submission(connection, submission_id=row['submission_id'], owner_id=owner_id)
        attach_visual_package(problem, source)
        if problem != json.loads(row['problem_json']):
            connection.execute('UPDATE tutor_sessions SET problem_json=? WHERE id=?', (_json(problem), session_id))
    if problem.get('learning_context'):
        from app.db.learning_paths import require_active_attempt
        require_active_attempt(connection, owner_id=owner_id, session_id=session_id)
    if row['revision'] != request['expected_revision']:
        raise ConflictError('다른 요청으로 학습 기록이 바뀌었습니다. 최신 기록을 확인해 주세요.')
    now = time.time()
    # 프로세스 종료로 남은 요청만 유예 시간 뒤 재시도할 수 있다.
    connection.execute('''UPDATE tutor_turns SET status='failed',error=?
        WHERE session_id=? AND status='running' AND lease_expires_at < ?''',
        ('이전 응답이 완료되지 않았습니다. 같은 요청으로 다시 시도할 수 있어요.', session_id, now))
    running = query_one(connection, "SELECT id FROM tutor_turns WHERE session_id=? AND status='running'", (session_id,))
    if running:
        if prior and prior['id'] == running['id']:
            return None, snapshot(connection, session_id=session_id, owner_id=owner_id)
        raise ConflictError('진행 중인 도움 요청이 있습니다. 완료 후 다시 요청해 주세요.')
    lease = uuid.uuid4().hex
    timeout = min(300, max(10, float(os.getenv('DIDGO_TUTOR_TIMEOUT', '90'))))
    # A repeated scaffold may regenerate once. Keep a lease for both calls
    # so a concurrent retry cannot take ownership during that second response.
    if request['intent'] == 'more_help':
        timeout *= 2
    if problem.get('visual_problem_package') or any(page['has_diagram'] for page in notebook):
        # Keep the existing allowance for image loading as well as model calls.
        timeout = max(timeout, 390)
    if problem.get('visual_problem_package') or notebook or problem.get('subject', 'mathematics') == 'mathematics':
        from app.tutor.text_fallback import configured_terra_timeout
        if (terra_timeout := configured_terra_timeout()) is not None:
            # Each generation counts tokens, then makes the response request.
            # A repeated hint can require one additional generation.
            timeout = max(timeout, 4 * terra_timeout)
    if prior:
        if prior['status'] == 'stale':
            raise ConflictError('이 요청은 이전 문제 상태에 속합니다. 최신 기록을 확인해 주세요.')
        connection.execute('''UPDATE tutor_turns SET status='running',lease_token=?,lease_expires_at=?,
            error=NULL WHERE id=?''', (lease, now + timeout + 30, prior['id']))
        turn_id = prior['id']
    else:
        cursor = connection.execute('''INSERT INTO tutor_turns
            (session_id,request_id,request_sha256,expected_revision,request_json,status,lease_token,lease_expires_at)
            VALUES (?,?,?,?,?,'running',?,?)''',
            (session_id, request['request_id'], digest, request['expected_revision'], payload, lease, now + timeout + 30))
        turn_id = cursor.lastrowid
        cursor.close()
    # We already checked the session, input version and active learning attempt.
    # The runner does not need a public snapshot or its own pending image upload.
    state = json.loads(row['state_json'])
    state = apply_assistance(connection, with_saved_classification(problem, state), state)
    events, _ = _turn_history(connection, row, include_diagnostics=True, completed_only=True)
    return {'turn_id': turn_id, 'lease': lease, 'revision': row['revision'],
            'problem': problem, 'state': state, 'events': events,
            'notebook': notebook, 'notebook_source_id': notebook_source_id, 'request': request}, None


def finish(connection, *, owner_id, session_id, reservation, result):
    row = _session(connection, session_id, owner_id)
    turn = query_one(connection, f'''SELECT id, lease_token, status, {_request_without_images(connection)} AS request_json
        FROM tutor_turns WHERE id=? AND session_id=?''', (reservation['turn_id'], session_id))
    if not turn or turn['lease_token'] != reservation['lease'] or turn['status'] != 'running':
        return False
    if row['revision'] != reservation['revision'] or not _current(connection, row, owner_id):
        connection.execute("UPDATE tutor_turns SET status='stale',error=? WHERE id=?",
                           ('응답을 기다리는 동안 문제가 바뀌어 이 도움은 공개하지 않았어요.', turn['id']))
        return False
    request = json.loads(turn['request_json'])
    problem = with_saved_classification(json.loads(row['problem_json']), result['state'])
    type_review = result['state'].get('_visual_type_review') or {}
    if row.get('type_restored'):
        # A concurrent type retry may have completed while this turn ran.
        result['state'].pop('_visual_type_review', None)
        problem = json.loads(row['problem_json'])
    if (not row.get('type_restored') and type_review.get('type_match') and whole_input(problem)
            and matches_review(problem, type_review['type_match'])
            and type_review != json.loads(row['state_json']).get('_visual_type_review')
            and not (classification_blocked(problem, type_review['type_match'])
                     and not classification_blocked(json.loads(row['problem_json'])))):
        from .type_matches import save_type_match
        # Publish the same version-bound review to the OCR confirmation screen.
        latest = query_one(connection, 'SELECT * FROM problem_input_versions WHERE id=?', (row['input_version_id'],))
        if latest:
            reference = dict(type_review['type_match'])
            from app.tutor.visual_classification import POLICY as TYPE_REVIEW_POLICY
            reference['type_review_policy_version'] = TYPE_REVIEW_POLICY
            reference['crosscheck'] = {**reference['crosscheck'], 'observation':{
                k:v for k,v in (type_review.get('observation') or {}).items() if k in {'concept_name','task','representation'}}}
            original = reference.get('classifier_reference') or {}
            for field in ('classifier_version', 'data_version', 'selection_policy_version'):
                reference[field] = original.get(field)
            save_type_match(connection, latest, reference)
    from app.tutor.review_planner import POLICY, record_help
    if request.get('schedule_review') or result['state'].get('review_enabled') or (problem.get('learning_context') or {}).get('review_policy') == POLICY:
        from .help_reviews import type_reference
        result['state']['review_enabled'] = True
        code, _ = type_reference({'type_match': problem.get('type_match')}, problem)
        record_help(json.loads(row['state_json']), result['state'], request, result['response'], code)
        if classification_blocked(problem):
            result['state']['help_summary']['type_code'] = None
    result['state'] = apply_assistance(connection, problem, result['state'])
    if result['state'].get('independent_verified'):
        result['state']['independent_verified'] = independent_credit(
            problem.get('attempt_mode'), request['intent'], result['state'], result['response'])
    if problem.get('learning_context'):
        from app.db.learning_paths import record_tutor_result
        try:
            # 같은 트랜잭션에서 시도가 유효한지 확인하고 다음 학습 상태를 저장한다.
            record_tutor_result(connection, owner_id=owner_id, session_id=session_id,
                                intent=request['intent'], result=result,
                                type_pending=classification_blocked(problem))
        except ConflictError:
            # 원본 경로가 바뀐 동안 도착한 응답도 완료 처리하거나 다시 공개하지 않는다.
            connection.execute("UPDATE tutor_turns SET status='stale',error=? WHERE id=?",
                               ('학습 경로가 바뀌어 이전 응답을 공개하지 않았어요.', turn['id']))
            return False
    connection.execute('''UPDATE tutor_turns SET status='completed',response_json=?,state_after_json=?,
        completed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?''',
        (_json(result['response']), _json(result['state']), turn['id']))
    connection.execute('''UPDATE tutor_sessions SET state_json=?,revision=revision+1,
        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?''', (_json(result['state']), session_id))
    if request['intent'] == 'submit' and result['state'].get('review_enabled'):
        from .help_reviews import on_session_saved
        on_session_saved(connection, session_id=session_id, owner_id=owner_id)
    return True


def fail(connection, *, session_id, reservation):
    connection.execute('''UPDATE tutor_turns SET status='failed',error=?
        WHERE id=? AND session_id=? AND lease_token=? AND status='running' ''',
        ('도움을 생성하지 못했어요. 입력을 보존했으니 같은 요청으로 다시 시도해 주세요.',
         reservation['turn_id'], session_id, reservation['lease']))


def end_session(connection, *, owner_id, session_id, request):
    """Save unreviewed work and close atomically, without OCR or a tutor call."""
    from app.tutor.notebook_input import manifest, resolve_notebook
    row = _session(connection, session_id, owner_id)
    state = json.loads(row['state_json'])
    payload_hash = hashlib.sha256(_json(request).encode()).hexdigest()
    previous = state.get('_session_end')
    if previous:
        if previous['request']['request_id'] == request['request_id'] and previous['request_sha256'] != payload_hash:
            raise ConflictError('같은 종료 요청 번호로 다른 내용을 저장할 수 없습니다.')
        return snapshot(connection, session_id=session_id, owner_id=owner_id)
    if not _current(connection, row, owner_id) or row['revision'] != request['expected_revision']:
        raise ConflictError('튜터 기록이 변경됐어요. 최신 기록을 확인한 뒤 종료해 주세요.')
    pages, _ = resolve_notebook(connection, session_id=session_id, request=request)
    saved = dict(request, notebook=pages)
    state['_session_end'] = {'request': saved, 'request_sha256': payload_hash}
    ended_at = datetime.now(timezone.utc).isoformat()
    state.update(session_end={'reason': 'student', 'ended_at': ended_at,
                              'request_id': request['request_id'], 'work_reviewed': False,
                              'work_input_mode': request.get('work_input_mode', 'keyboard')},
                 last_steps=request['steps'], last_student_text=request['student_text'],
                 solved=False, independent_verified=False)
    from app.tutor.review_planner import POLICY as REVIEW_POLICY
    if (request.get('schedule_review') or state.get('review_enabled')
            or (json.loads(row['problem_json']).get('learning_context') or {}).get('review_policy') == REVIEW_POLICY):
        state['review_enabled'] = True
    state.pop('visual_tutoring', None)
    if pages:
        state['last_notebook'] = manifest(pages, request['request_id'], session_id)
    elif request.get('notebook_reset'):
        state.pop('last_notebook', None)
    updated = connection.execute('''UPDATE tutor_sessions SET state_json=?,revision=revision+1,
        updated_at=? WHERE id=? AND revision=?''',
        (_json(state), ended_at, session_id, row['revision']))
    if updated.rowcount != 1:
        raise ConflictError('튜터 기록이 변경됐어요. 최신 기록을 확인한 뒤 종료해 주세요.')
    connection.execute("""UPDATE tutor_turns SET status='stale',error=?
        WHERE session_id=? AND status IN ('running','failed')""",
        ('학생이 튜터링을 종료해 이전 요청을 중단했어요.', session_id))
    if state.get('review_enabled'):
        from .help_reviews import on_student_end
        on_student_end(connection, session_id=session_id, owner_id=owner_id)
    return snapshot(connection, session_id=session_id, owner_id=owner_id)

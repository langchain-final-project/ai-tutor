"""Connect image reasoning to the existing hint levels and learning history."""

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import re

from .learning_state import WORK_CONFIRMATION_MESSAGE, has_received_help, record_response
from .student_request import asks_for_help, current_request_text
from .response_math import terminal_answer_claim
from .session_model import TutorModelError, _student_message
from .guidance import response_guidance
from .answer_format import (FRACTION_MESSAGE, FRACTION_REASON, check_visual_final_fraction,
                            correct_equivalent_visual_final)
from .progressive_help import help_context, plan_help, repeated_hint, save_help_progress
from .notebook_input import manifest, notebook_key
from .problem_target import prepare_session_target
from .visual_solver import (SCHEMA, input_key, validate_result,
                            create_problem_solver, solver_identity)
from .solver_config import SOL_MODEL, TERRA_MODEL
from .visual_classification import (classification_context, needs_visual_classification,
                                    reconcile_classification, reference_for_problem,
                                    with_saved_classification, classification_blocked)
from .visual_policy import (apply_diagnosis, current_diagnosis, current_review, learning_context,
                            numeric_checks, record_corrections, record_notebook_corrections, record_formula_support, select_action)


POLICY_VERSION = "visual-tutor-policy-v13"
TEXT_POLICY_VERSION = 'terra-text-tutor-policy-v4'
PRIVATE_STATE_KEYS = {"visual_solution", "visual_diagnosis", "visual_learning", "_session_end", "_help_progress", "_visual_type_review"}
logger = logging.getLogger(__name__)


def _prepare_terra_type(problem, current, updated, context):
    """Only Terra may update the type reference; solver changes do not invalidate it."""
    problem = with_saved_classification(problem, current)
    key = input_key(problem)
    previous = current.get('_visual_type_review') or {}
    reference = reference_for_problem(problem)
    observation = previous.get('observation')
    already_attempted = (previous.get('input_key') == key and previous.get('model') == TERRA_MODEL
                         and previous.get('attempted'))
    if classification_blocked(problem, reference) and not already_attempted:
        from .type_fallback import TerraTypeReviewer

        images = [image for image in problem.get('_visual_images', [])
                  if image.get('kind') != 'student_work' and image.get('source') != 'student_handwriting']
        try:
            classified = TerraTypeReviewer.from_env().classify(problem, context['visual_type_context'], images)
            reference = reconcile_classification(problem, classified, context['visual_type_context'],
                                                  image_ids={image['id'] for image in images})
            observation = classified.model_dump()
            if classified.status == 'ready' and reference['crosscheck']['status'] in {'agreed','corrected','unmapped'}:
                reference['crosscheck']['observation'] = classified.model_dump(include={'concept_name','task','representation'})
        except (RuntimeError, ValueError, OSError, KeyError):
            # Missing type advice must not turn a solver opinion into a classified type.
            logger.warning('Terra 유형 보완을 완료하지 못해 참고 유형을 보류합니다.')
    updated['_visual_type_review'] = {'input_key': key, 'type_match': reference,
                                     'observation': observation, 'model': TERRA_MODEL, 'attempted': True}
    selected = reference.get('selected_type') or {}
    updated.update(goal_concept=selected.get('source_topic_name'),
                   goal_concept_source='visual_type_reference' if selected else 'unassigned',
                   goal_concept_is_provisional=True)
    return {**problem, 'type_match': reference}


def public_state(state):
    """Never expose the cached answer or future-step hints in a session snapshot."""
    return {key: value for key, value in state.items() if key not in PRIVATE_STATE_KEYS}


def _answer_leak(message, answer, target):
    if terminal_answer_claim(message, target, include_unlabeled=True):
        return True
    normalize = lambda value: re.sub(r"[\s\\${}]|(?:left|right)", "", value)
    expected = normalize(answer or "")
    return len(expected) >= 3 and expected in normalize(message)


def run_visual_turn(problem, state, events, request, *, client=None, input_mode='visual', observation=None):
    from .session_service import _evidence, initial_state

    current = initial_state()
    current.update(deepcopy(state))
    identity = solver_identity(text_only=input_mode == 'text', model=getattr(client, 'model', None))
    old_solution = current.get('visual_solution') or {}
    if old_solution and old_solution.get('solver_identity') != identity:
        # Keep student input, assistance history and Terra type advice, but never reuse another solver's plan.
        for field in ('visual_solution','visual_learning','visual_diagnosis','visual_tutoring',
                      'visual_progress','visual_help_fingerprint','_help_progress'):
            current.pop(field, None)
    key = input_key(problem)
    text_mode = input_mode == 'text'
    policy_version = TEXT_POLICY_VERSION if text_mode else POLICY_VERSION
    items = prepare_session_target(problem).analysis.get('question_items', [])
    if current.get("visual_learning") and current["visual_learning"].get("input_key") != key:
        current.update(last_work_fingerprint=None, last_error_signature=None, consecutive_errors=0,
                       goal_concept=None, goal_concept_source="unassigned", goal_concept_is_provisional=True)
    updated = deepcopy(current)
    # AI opinions cannot be promoted to verified independent completion.
    updated.update(solved=False, independent_verified=False)
    intent = request["intent"]
    steps = deepcopy(request.get("steps", []) if intent == "submit" or request.get('notebook_reset')
                     else request.get("steps") or current.get("last_steps", []))
    text = request.get("student_text", "").strip()
    if text_mode and intent == 'submit' and text and not steps:
        steps = [{'id': 'response', 'text': text, 'state': 'active'}]
    student_image_ids = {image['id'] for image in problem.get('_visual_images', [])
                         if image.get('kind') == 'student_work'}
    visual_pages = [page for page in notebook_key(request) if 'student-' + page['id'] in student_image_ids]
    if request.get('work_input_mode') != 'keyboard':
        # A page review lets the model distinguish a bad OCR denominator from a
        # student's actual work, without a separate transcription request.
        for page in visual_pages:
            marker = 'ink-image-' + page['id']
            if not any(step['id'] == marker for step in steps):
                steps.append({'id': marker, 'text': '학생 필기 원본 대조', 'state': 'active'})
    active = [step for step in steps if step["state"] == "active" and step["text"].strip()]
    has_work = bool(active or (text and intent == "submit"))
    help_plan = plan_help(problem, current, request, events)
    submitted = intent == "submit"
    observed = observation if observation is not None else _evidence({"problem": problem, "state": current, "request": request})["observation"]
    text_verification = observed["verification"] if observed["tool_supported"] else None
    fingerprint_data = {"steps": steps, "text": text}
    if visual_pages:
        fingerprint_data['notebook'] = visual_pages
        fingerprint_data['text_source'] = request.get('work_input_mode') or 'handwriting'
    fingerprint = sha256(json.dumps(fingerprint_data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if request.get('notebook'):
        updated['last_notebook'] = manifest(request['notebook'], request.get('notebook_source_id') or request.get('request_id'),
                                            problem.get('session_id'))
    elif request.get('notebook_reset'):
        updated.pop('last_notebook', None)
    completion = current.get("visual_tutoring") or {}
    if (completion.get("input_key") != key or completion.get("work_fingerprint") != fingerprint
            or items and (current.get('visual_solution') or {}).get('schema_version') != SCHEMA):
        completion = {"status": "in_progress", "input_key": key, "work_fingerprint": fingerprint,
                      "source": "ai_review", "verified": False}
    updated["visual_tutoring"] = deepcopy(completion)
    new_submission = submitted and has_work and fingerprint != current.get("last_work_fingerprint")
    if new_submission:
        updated["attempts"] += 1
        updated["last_work_fingerprint"] = fingerprint
    if request.get("steps") or submitted or request.get('notebook_reset'):
        updated.update(last_steps=steps, last_student_text=text)
    from .review_planner import POLICY as REVIEW_POLICY
    assessment = (problem.get("attempt_mode") in {"independent", "review"} and submitted
                  and (problem.get('learning_context') or {}).get('review_policy') != REVIEW_POLICY)
    action = ("answer" if intent == "answer" else "scaffold" if intent == "more_help"
              else "first_hint" if not has_work and intent == "hint" else "guide")
    if intent == "hint" and (help_plan['step'] > 1 or current.get("help_level", 0) >= 1 and fingerprint == current.get("visual_help_fingerprint")):
        action = "scaffold"
    message, reason, generated = None, "visual_model_guidance", None
    if not problem.get("target_confirmed", True) or problem.get("needs_confirmation"):
        action, reason, message = "ask_confirmation", "unconfirmed_input", "문제 본문과 수식을 먼저 확인해 주세요." if text_mode else "문제 본문과 원본 그림을 먼저 확인해 주세요."
    elif any(step["state"] == "uncertain" for step in steps) and not visual_pages:
        action, reason, message = "ask_confirmation", "uncertain_step", "읽기 어려운 풀이 줄을 원본과 비교해 확인해 주세요."
    elif completion.get("status") == "completed" and intent in {"hint", "more_help", "submit"}:
        action, reason, message = "tutor_complete", "already_completed", "이번 문제의 튜터링을 마쳤어요. 풀이를 수정하면 다시 검토할 수 있고, 새 문제로 이어갈 수 있어요."

    review = None
    answer_format = None
    ocr_ids = set()
    revision_corrections = []
    checks = numeric_checks(steps, text if submitted else "")
    learning = learning_context(current, key)
    old_steps = {step['id']: step for step in current.get('last_steps', [])}
    changed_step_ids = [step['id'] for step in steps if step['id'] in old_steps
                        and (step['text'], step['state']) != (old_steps[step['id']]['text'], old_steps[step['id']]['state'])]
    pending = learning.get('pending_check') or {}
    if changed_step_ids and (not pending.get('step_id') or pending['step_id'] in changed_step_ids):
        # An amended claim replaces the old clarification target. Appended
        # answers to a still-current question remain available for assessment.
        learning['pending_check'] = None
    if (goal := (problem.get('learning_context') or {}).get('review_goal')):
        learning['review_goal'] = goal
    updated["visual_learning"] = learning
    if message is None:
        cache = current.get("visual_solution") or {}
        previous = cache.get("solution") if cache.get("input_key") == key and cache.get("schema_version") == SCHEMA else None
        cached_turn = cache.get("turn") or {}
        context = {"question_items": items, "review_goal": learning.get('review_goal'), "selected_action": action, "help_level": 3 if action == "answer" else 2 if action == "scaffold" else 1,
                   **help_context(help_plan),
                   "assessment_submission": assessment, "has_work": has_work, "steps": steps,
                   "student_text": text, "previous_solution": previous,
                   "student_request_text": current_request_text(request, current), "request_intent": intent,
                   "progress": current.get("visual_progress") if previous else None,
                   "text_verification": text_verification,
                   "numeric_checks": checks, "pending_check": learning.get("pending_check"),
                   "changed_step_ids": changed_step_ids,
                   "student_notebook": visual_pages,
                   "student_text_source": request.get('work_input_mode') or ('handwriting' if visual_pages else 'keyboard'),
                   "recent_dialogue": [{"action": (event.get("response") or {}).get("action"),
                                        "message": str((event.get("response") or {}).get("message", ""))[:2000]}
                                       for event in events[-6:]]}
        if needs_visual_classification(problem):
            context['visual_type_context'] = problem.get('_visual_type_context') or classification_context(problem)
            previous_type = current.get('_visual_type_review') or {}
            if previous_type.get('input_key') == key:
                context['previous_classification'] = previous_type.get('observation')
        reused = (previous is not None and cached_turn.get("work_fingerprint") == fingerprint
                  and cache.get('policy_version') == policy_version
                  and all(field in cached_turn for field in ("review", "diagnosis", "guidance", "message"))
                  and intent == 'answer')
        if reused:
            generated = {"result": {"solution": previous, 'classification': cached_turn.get('classification'),
                                     **{field: cached_turn[field] for field in ("review", "diagnosis", "guidance", "message")}},
                         "model": cache["model"], "source": "saved_text_turn" if text_mode else "saved_visual_turn",
                         "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                                   "model_request_seconds": 0, "cache_hit": True}}
        else:
            provider = client or create_problem_solver(text_only=text_mode)
            if getattr(provider, 'model', None) == SOL_MODEL and needs_visual_classification(problem):
                problem = _prepare_terra_type(problem, current, updated, context)
            generated = provider.generate(problem, context)
            if intent in {'hint', 'more_help'} and help_plan['step'] > 1:
                candidate = (generated.get('result', {}).get('guidance') or {}).get('scaffold', '')
                if repeated_hint(candidate, help_plan):
                    context['rejected_repeated_hint'] = candidate
                    generated = provider.generate(problem, context)
                    candidate = (generated.get('result', {}).get('guidance') or {}).get('scaffold', '')
                    if repeated_hint(candidate, help_plan):
                        raise TutorModelError('새로운 추가 설명을 받지 못했어요. 입력은 보존했으니 다시 시도해 주세요.')
        images = problem.get("_visual_images") or []
        try:
            result = validate_result(generated["result"], image_ids={image["id"] for image in images},
                                     student_image_ids={image['id'] for image in images if image.get('kind') == 'student_work'},
                                     allow_ocr_candidates=context['student_text_source'] == 'handwriting',
                                     active_steps={step["id"] for step in active}, has_work=has_work,
                                     step_order=[step["id"] for step in active], checked_steps=checks, expected_items=items)
        except (ValueError, KeyError, TypeError) as error:
            raise TutorModelError("풀이의 단계·근거를 확인하지 못했습니다.") from error
        solution, review = result.solution, result.review
        if needs_visual_classification(problem) and generated['model'] != SOL_MODEL:
            reference = reconcile_classification(problem, result.classification, context.get('visual_type_context'),
                image_ids={image['id'] for image in images if image.get('kind') != 'student_work'
                           and image.get('source') != 'student_handwriting'})
            if result.classification and result.classification.status == 'ready' and reference['crosscheck']['status'] in {'agreed','corrected','unmapped'}:
                reference['crosscheck']['observation'] = result.classification.model_dump(include={'concept_name','task','representation'})
            updated['_visual_type_review'] = {'input_key': key, 'type_match': reference,
                'observation': result.classification.model_dump() if result.classification else None}
            selected_type = reference.get('selected_type') or {}
            updated.update(goal_concept=selected_type.get('source_topic_name'),
                           goal_concept_source='visual_type_reference' if selected_type else 'unassigned',
                           goal_concept_is_provisional=True)
        review, equivalent_finals = correct_equivalent_visual_final(
            review, solution.final_answer, {step['id']: step['text'] for step in active})
        policy_review = current_review(review, [step["id"] for step in active],
                                       {step["id"]: step["text"] for step in active},
                                       image_work_ids={'ink-image-' + page['id'] for page in visual_pages})
        review, answer_format = check_visual_final_fraction(
            review, policy_review, {step['id']: step['text'] for step in active})
        if answer_format:
            policy_review = current_review(review, [step['id'] for step in active],
                                           {step['id']: step['text'] for step in active},
                                           image_work_ids={'ink-image-' + page['id'] for page in visual_pages})
        final_step = next((step for step in reversed(policy_review.steps) if step.role == "final_answer"), None)
        diagnosis = current_diagnosis(result.diagnosis, review, completed_review=policy_review)
        if (equivalent_finals and policy_review.judgement == 'correct'
                and diagnosis.error_kind != 'visual_reading'
                and (diagnosis.step_id is None or diagnosis.step_id in equivalent_finals)):
            diagnosis = diagnosis.model_copy(update={
                'error_kind': 'none', 'step_id': None, 'condition_ids': [], 'concept_id': None,
                'concept_name': None, 'student_interpretation': None, 'check_question': None,
                'check_id': None, 'check_judgement': 'not_answered',
                'reason': '분수와 소수의 동치값을 비교해 최종 답의 값을 확인했어요.',
            })
        if answer_format:
            diagnosis = diagnosis.model_copy(update={
                'error_kind': 'answer_format', 'step_id': answer_format['step_id'], 'condition_ids': [],
                'student_interpretation': None, 'concept_id': None, 'concept_name': None,
                'reason': FRACTION_MESSAGE, 'check_question': None, 'check_id': None,
                'check_judgement': 'not_answered',
            })
        historical_ids = {step.step_id for step in review.steps if step.superseded_by_step_id is not None}
        ocr_ids = {step.step_id for step in review.steps if step.role == 'ocr_candidate'}
        policy_checks = [check for check in checks if check["step_id"] not in historical_ids | ocr_ids]
        updated["visual_diagnosis"] = {"input_key": key, "verified": False, **result.diagnosis.model_dump()}
        updated["visual_solution"] = {"schema_version": SCHEMA, "input_key": key,
                                      'solver_identity': identity,
                                      "policy_version": policy_version,
                                      "input_version_number": problem.get("input_version_number"),
                                      "model": generated["model"], "content_accuracy_verified": False,
                                      "updated_at": datetime.now(timezone.utc).isoformat(),
                                      "solution": solution.model_dump(),
                                      "turn": {"work_fingerprint": fingerprint, **result.model_dump(exclude={"solution"})}}
        message = _student_message(result.message)
        uncertain = [condition for condition in solution.conditions if condition.uncertain]
        if solution.status == "needs_confirmation" or uncertain:
            action, reason = "ask_confirmation", "visual_input_uncertain"
            message = ("문제 조건에서 확인이 필요해요. " if text_mode else "원본 그림에서 확인이 필요해요. ") + (solution.uncertain[0] if solution.uncertain else "본문의 수식과 조건을 확인해 주세요." if text_mode else "점 이름과 수치·표식을 다시 확인해 주세요.")
        else:
            decision = apply_diagnosis(updated, key=key, diagnosis=diagnosis, review=policy_review,
                                       fingerprint=fingerprint, new_submission=new_submission,
                                       has_work=has_work, assessment=assessment, checks=policy_checks)
            record_corrections(updated, review, fingerprint=fingerprint, submitted=submitted)
            revision_corrections = record_notebook_corrections(updated, current, policy_review, steps,
                                                               fingerprint=fingerprint, submitted=submitted)
            policy_intent = "more_help" if intent == "hint" and action == "scaffold" else intent
            help_requested = (intent in {'hint', 'more_help'} or policy_review.request_kind == 'help'
                              or policy_review.request_kind == 'none' and asks_for_help(context['student_request_text']))
            if (policy_review.request_kind == 'confirmation' and context['student_request_text'].strip()
                    and not asks_for_help(context['student_request_text'])
                    and policy_review.judgement == 'correct' and policy_review.completion == 'incomplete'):
                policy_intent, help_requested = 'submit', False
            action = select_action(intent=policy_intent, has_work=has_work, assessment=assessment,
                                   review=policy_review, decision=decision, help_requested=help_requested)
            if action == 'work_confirmation':
                reason, message = 'correct_incomplete_without_help', WORK_CONFIRMATION_MESSAGE
            elif action == 'ask_confirmation':
                reason, message = 'student_input_uncertain', decision['question']
            elif action == "check_understanding":
                reason, message = "concept_check_requested", decision["question"]
            elif action == 'retry' and decision['error_kind'] == 'answer_format':
                reason, message = FRACTION_REASON, FRACTION_MESSAGE
            elif action in type(result.guidance).model_fields:
                reason, message = "visual_policy_guidance", getattr(result.guidance, action)
            elif action == "ai_review":
                reason, message = "visual_complete_ai_review", "입력한 풀이를 AI가 검토했어요. 정답과 개념 이해의 자동 확정은 아직 보류했어요."
            elif action == "undetermined":
                reason, message = "visual_partial_review", "풀이를 저장했지만 일부 줄의 AI 검토를 확정하지 못해 전체 판정을 보류했어요. 힌트를 요청하거나 풀이를 보완해 이어갈 수 있어요."
            elif action == "tutor_complete":
                reason, message = "visual_tutoring_complete", "최종 답과 현재 풀이를 AI 검토 기준으로 확인했어요. 이번 문제의 튜터링을 마쳤어요."
                if has_received_help(updated):
                    message = "도움을 받아 풀이와 답을 올바르게 완성했어요. 이번 문제의 튜터링을 마쳤어요."
                if historical_ids:
                    message = "이전에 잘못 쓴 부분을 뒤에서 올바르게 수정했어요. 최종 답과 수정된 풀이를 AI 검토 기준으로 확인했고, 이번 문제의 튜터링을 마쳤어요."
                updated["visual_tutoring"].update(status="completed")
                updated["visual_learning"]["pending_check"] = None
                updated["needs_independent_check"] = True
                updated.update(consecutive_errors=0, last_error_signature=None)
            if any(check["judgement"] == "incorrect" for check in policy_checks) and action in {"error_hint", "scaffold"}:
                reason, message = "numeric_calculation_error", "적어 둔 숫자 등식에서 양쪽 계산값이 달라요. 해당 줄의 사칙연산을 다시 계산해 볼까요?"
            if (final_step and final_step.judgement == "correct"
                    and not any(check["step_id"] == final_step.step_id and check["judgement"] == "incorrect" for check in policy_checks)
                    and action in {"error_hint", "scaffold", "check_understanding"}):
                message = "마지막 답은 맞아요. 다만 풀이 과정에 확인할 부분이 남아 있어요. " + message
        if action == "answer":
            if not solution.final_answer or not solution.solution_summary:
                action, reason, message = "ask_confirmation", "visual_answer_unavailable", "문제 조건만으로 답을 확정하지 못했어요. 원본 조건을 확인해 주세요."
            else:
                message = f"{solution.final_answer}\n\n{solution.solution_summary}"
                reason = "visual_answer_requested"
        elif assessment and action not in {"ask_confirmation", "tutor_complete", "work_confirmation"}:
            action, reason = "undetermined", "visual_assessment_ai_review"
            message = "입력한 풀이의 AI 검토를 기록했어요. 자동 검증에 의한 정오·독립 풀이 판정은 아직 확인되지 않았어요."
        elif action != "ask_confirmation":
            if _answer_leak(message, solution.final_answer, problem["target_text"]):
                action, reason = "request_attempt", "visual_answer_leak_blocked"
                message = "정답을 바로 공개하지 않고 이어갈게요. 지금 사용하려는 조건과 다음에 할 한 단계를 적어 주세요."
        if not message or len(message) > 16000:
            raise TutorModelError("학생에게 보여줄 풀이 안내를 받지 못했습니다.")
        if action != "answer" and _answer_leak(message, solution.final_answer, problem["target_text"]):
            # Confirmation descriptions are also untrusted model output.
            action, reason = "ask_confirmation", "visual_answer_leak_blocked"
            message = "문제의 조건과 현재 풀이를 확인해 주세요. 정답은 답·해설 요청에서 확인할 수 있어요."
        if action != "check_understanding":
            pending = updated["visual_learning"].get("pending_check")
            previous_pending = learning.get("pending_check")
            if pending and (not previous_pending or pending["id"] != previous_pending["id"]):
                updated["visual_learning"]["pending_check"] = None
        updated["visual_progress"] = {"current_goal_id": policy_review.current_goal_id, "next_goal_id": policy_review.next_goal_id,
                                      "completion": policy_review.completion, "verified": False,
                                      "item_reviews": [item.model_dump(exclude={'reason'}) for item in policy_review.item_reviews]}
        updated["visual_help_fingerprint"] = fingerprint

    if action == "ask_confirmation":
        updated["visual_tutoring"]["status"] = "in_progress"
    response = {"action": action, "reason": reason, "policy_version": policy_version, "message": message,
                'review_mode': input_mode,
                "verification": {"judgement": "undetermined", "completion": "unknown", "action": "unsupported",
                                 "reason_code": "text_ai_review_only" if text_mode else "visual_ai_review_only", "steps": [], "first_error_step_id": None},
                "tool_supported": False, "evidence": {}, "source": generated.get("source", "visual_model") if generated else "policy",
                "model": generated["model"] if generated else None, "usage": generated.get("usage", {}) if generated else {},
                "output_verification": {"scope": "text_model" if text_mode else "visual_model", "status": "ai_review", "prose_verified": False}}
    if review is not None:
        # Store the current-work review with the turn. Do not publish hidden goal explanations.
        response["visual_review"] = {"schema_version": "visual-work-review-v1", "verified": False,
                                     "input_key": key, **review.model_dump(),
                                     "current_judgement": policy_review.judgement,
                                     "current_completion": policy_review.completion,
                                     "current_first_error_step_id": policy_review.first_error_step_id}
        if action != "answer":
            for item in response['visual_review']['item_reviews']:
                # A per-item explanation can leak an unanswered item's answer
                # even when the full final-answer string is absent.
                item['reason'] = {'correct': '제출한 답을 확인했어요.', 'incorrect': '수정할 부분이 있어요.',
                                  'not_answered': '아직 답하지 않은 물음이에요.',
                                  'undetermined': '이 물음의 판단을 보류했어요.'}[item['judgement']]
            for step in response["visual_review"]["steps"]:
                if _answer_leak(step["reason"], result.solution.final_answer, problem["target_text"]):
                    step["reason"] = "이 줄의 관계를 원본 조건과 다시 확인해 주세요."
        if assessment:
            response["visual_review"]["steps"] = []
            response["visual_review"]["item_reviews"] = []
        else:
            if final_step:
                response["visual_answer_review"] = {"step_id": final_step.step_id,
                                                     "judgement": final_step.judgement, "verified": False}
            def safe(value):
                return "원본 조건과 다시 비교해 주세요." if value and action != "answer" and _answer_leak(value, solution.final_answer, problem["target_text"]) else value

            wrong_numeric = next((check for check in policy_checks if check["judgement"] == "incorrect"), None)
            response["visual_diagnosis"] = {
                "verified": False, "error_kind": "insufficient_evidence" if uncertain or solution.status == "needs_confirmation" else "calculation" if wrong_numeric else diagnosis.error_kind,
                "step_id": wrong_numeric["step_id"] if wrong_numeric else diagnosis.step_id,
                "concept_name": None if uncertain or solution.status == "needs_confirmation" else safe(diagnosis.concept_name),
                "reason": ("문제 조건이 불확실하여 학생 개념 진단을 보류했어요." if text_mode else "그림 판독이 불확실하여 학생 개념 진단을 보류했어요.") if uncertain or solution.status == "needs_confirmation" else "숫자 등식의 양쪽 계산값이 서로 다릅니다." if wrong_numeric else safe(diagnosis.reason),
                "student_interpretation": safe(diagnosis.student_interpretation),
                "conditions": [{**condition.model_dump(), "statement": safe(condition.statement),
                                "evidence": safe(condition.evidence), "status": "uncertain" if condition.uncertain else "model_read"}
                               for condition in solution.conditions],
            }
            response["visual_understanding"] = [
                {"name": safe(concept["name"]), "status": concept["status"],
                 "observation_count": concept["observation_count"], "check_count": concept["check_count"], "verified": False}
                for concept in updated["visual_learning"]["concepts"].values()
            ]
            latest = (updated["visual_learning"]["evidence"] or [None])[-1]
            if new_submission and latest and latest["kind"] == "check_response" and latest["work_fingerprint"] == fingerprint:
                response["visual_check"] = {"judgement": latest["judgement"], "verified": False}
    if text_verification is not None:
        response["text_verification"] = {"scope": "ocr_transcription_only" if visual_pages else "confirmed_text_only", **text_verification}
    if checks:
        response["numeric_checks"] = [
            {**check, **({'input_source': 'ocr_transcription', 'ignored_as_ocr_mismatch': check['step_id'] in ocr_ids}
                         if visual_pages else {})} for check in checks
        ]
    if answer_format:
        response['answer_format'] = answer_format
    if revision_corrections and not assessment:
        response['visual_revision_corrections'] = [
            {key: item[key] for key in ('step_id', 'replacement_step_id', 'previous_work_fingerprint', 'work_fingerprint', 'verified')}
            for item in revision_corrections
        ]
    updated = record_response(updated, action=action, submitted_work=submitted,
                              attempt_mode=problem.get("attempt_mode", "practice"), previously_solved=current["solved"])
    if updated["visual_tutoring"]["status"] == "completed":
        updated["learning_status"] = "tutoring_complete_ai_review"
        updated["visual_tutoring"].update(
            outcome="completed_with_help" if has_received_help(updated) else "completed_without_recorded_help",
            hints_delivered=updated["hint_count"],
            first_attempt_correct=updated['attempts'] == 1 and not has_received_help(updated),
        )
    if not assessment:
        response["visual_learning_support"] = record_formula_support(
            updated, problem=problem, steps=steps, student_text=text, review=review,
            action=action, message=message, fingerprint=fingerprint,
        )
    response["visual_tutoring"] = deepcopy(updated["visual_tutoring"])
    save_help_progress(updated, help_plan, response)
    response['guidance'] = response_guidance(intent, response)
    return {"state": updated, "response": response}

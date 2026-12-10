"""시각 진단 후보를 공통 튜터 도움 정책에 연결한다. 모델 호출·숙달 승인은 하지 않는다."""

from copy import deepcopy
from hashlib import sha256
import re

from .learning_state import error_help_action, initial_help_action
from .step_verifier import expression_value, normalize_math_text


def numeric_checks(steps, student_text=""):
    """학생이 직접 쓴 숫자 등식만 기존 Fraction 파서로 확인한다. 도형 조건은 검증하지 않는다."""
    checks = []
    observations = list(steps)
    if student_text and not any(step["text"].strip() == student_text.strip() for step in steps if step["state"] == "active"):
        observations.append({"id": None, "text": student_text, "state": "active"})
    for step in observations:
        if step["state"] != "active" or len(step["text"]) > 512:
            continue
        try:
            text = normalize_math_text(step["text"])
            if not re.fullmatch(r"[\d\s+*/()=.\-]+", text):
                continue
            sides = text.split("=")
            if not 2 <= len(sides) <= 12 or any(not side.strip() for side in sides):
                continue
            values = [expression_value(side, "x")[1] for side in sides]
        except (ValueError, ArithmeticError, RecursionError):
            continue
        checks.append({"step_id": step["id"], "judgement": "correct" if len(set(values)) == 1 else "incorrect",
                       "scope": "numeric_equality_only", "verified": True})
    return checks


def learning_context(state, key):
    saved = state.get("visual_learning") or {}
    return deepcopy(saved) if saved.get("input_key") == key else {
        "schema_version": "visual-learning-v1", "input_key": key, "concepts": {},
        "pending_check": None, "evidence": [], "mastery_verified": False,
    }


def current_review(review, step_order):
    """원래 판독은 보존하고 현재 질문·수정 전 오류를 제외한 정책용 검토를 만든다."""
    positions = {step_id: index for index, step_id in enumerate(step_order)}
    steps = sorted((step for step in review.steps if step.role != "question" and step.superseded_by_step_id is None),
                   key=lambda step: positions.get(step.step_id, len(positions)))
    errors = [step for step in steps if step.judgement == "incorrect"]
    unknown = [step for step in steps if step.judgement == "undetermined"]
    final = steps[-1] if steps and steps[-1].role == "final_answer" else None
    judgement = "incorrect" if errors else "undetermined" if unknown or not steps else "correct"
    held = review.judgement == "undetermined" and review.completion == "unknown"
    if held:
        judgement = "undetermined"
    complete = (judgement == "correct" and final is not None and final.judgement == "correct"
                and any(step.role == "work" for step in steps) and review.completion == "complete")
    return review.model_copy(update={"steps": steps, "judgement": judgement,
                                     "completion": "complete" if complete else "unknown" if unknown or held else "incomplete" if steps else review.completion,
                                     "first_error_step_id": errors[0].step_id if errors else None})


def current_diagnosis(diagnosis, review):
    historical = {step.step_id for step in review.steps if step.superseded_by_step_id is not None or step.role == "question"}
    if diagnosis.step_id not in historical:
        return diagnosis
    return diagnosis.model_copy(update={"error_kind": "none", "step_id": None, "condition_ids": [],
                                        "concept_id": None, "concept_name": None, "student_interpretation": None,
                                        "reason": "이전 오류는 뒤의 풀이에서 수정되어 현재 오류에서 제외했어요.",
                                        "check_question": None})


def record_corrections(state, review, *, fingerprint, submitted):
    """수정 전 오류와 수정 제출의 연결을 보관하고 개념 상태는 잠정 진전까지만 갱신한다."""
    if not submitted:
        return
    learning = state["visual_learning"]
    corrections = [step for step in review.steps if step.superseded_by_step_id]
    prior_evidence = list(learning["evidence"])
    for step in corrections:
        if any(item.get("kind") == "corrected_error" and item.get("step_id") == step.step_id
               and item.get("replacement_step_id") == step.superseded_by_step_id for item in prior_evidence):
            continue
        concept_ids = {item.get("concept_id") for item in prior_evidence
                       if item.get("kind") == "error_candidate" and item.get("step_id") == step.step_id}
        for concept_id in concept_ids:
            concept = learning["concepts"].get(concept_id)
            if concept:
                concept["status"] = "provisional_progress"
                concept["correction_count"] = concept.get("correction_count", 0) + 1
                if (learning.get("pending_check") or {}).get("concept_id") == concept_id:
                    learning["pending_check"] = None
        learning["evidence"].append({"kind": "corrected_error", "step_id": step.step_id,
                                    "replacement_step_id": step.superseded_by_step_id,
                                    "work_fingerprint": fingerprint, "source": "terra", "verified": False})
    learning["evidence"] = learning["evidence"][-30:]


def apply_diagnosis(state, *, key, diagnosis, review, fingerprint, new_submission, has_work, assessment, checks):
    """확인 질문과 추가 제출을 연결하되 AI 정답 의견을 개념 숙달로 승인하지 않는다."""
    learning = learning_context(state, key)
    concepts, pending = learning["concepts"], learning["pending_check"]
    answered = False
    check_judgement = None
    if new_submission and pending and diagnosis.check_id == pending["id"] and diagnosis.check_judgement != "not_answered":
        judgement = diagnosis.check_judgement
        check_judgement = judgement
        concept = concepts.get(pending["concept_id"])
        if concept:
            concept["check_count"] += 1
            concept["status"] = {"correct": "provisional_progress", "incorrect": "recheck_needed"}.get(judgement, "needs_check")
        learning["evidence"].append({"kind": "check_response", "check_id": pending["id"],
                                    "concept_id": pending["concept_id"], "judgement": judgement,
                                    "work_fingerprint": fingerprint, "source": "terra", "verified": False})
        answered = True
        if judgement != "undetermined":
            learning["pending_check"] = None

    wrong_numeric = next((item for item in checks if item["judgement"] == "incorrect"), None)
    kind = "calculation" if wrong_numeric else diagnosis.error_kind
    if check_judgement == "incorrect" and kind == "none" and pending["concept_id"]:
        kind = "concept_application"
    error_step = wrong_numeric["step_id"] if wrong_numeric else diagnosis.step_id
    signature = f"{kind}:{diagnosis.concept_id or (pending or {}).get('concept_id', '')}"
    if new_submission:
        if kind not in {"none", "insufficient_evidence"}:
            state["consecutive_errors"] = state.get("consecutive_errors", 0) + 1 if state.get("last_error_signature") == signature else 1
            state["last_error_signature"] = signature
        elif review.judgement == "correct":
            state.update(consecutive_errors=0, last_error_signature=None)

    concept_id = diagnosis.concept_id
    question = pending["question"] if check_judgement == "undetermined" else None
    if (new_submission and concept_id and kind in {"visual_reading", "concept_application"}
            and not answered):
        if len(concepts) < 20 or concept_id in concepts:
            concept = concepts.setdefault(concept_id, {"name": diagnosis.concept_name, "status": "needs_check",
                                                       "observation_count": 0, "check_count": 0, "verified": False})
            concept.update(status="needs_check", observation_count=concept["observation_count"] + 1)
            state.update(goal_concept=diagnosis.concept_name, goal_concept_source="visual_diagnosis",
                         goal_concept_is_provisional=True)
            learning["evidence"].append({"kind": "error_candidate", "concept_id": concept_id,
                                        "error_kind": kind, "step_id": error_step,
                                        "condition_ids": diagnosis.condition_ids,
                                        "work_fingerprint": fingerprint, "source": "terra", "verified": False})
            if diagnosis.check_question and has_work and not assessment and state.get("consecutive_errors", 0) < 2:
                question = diagnosis.check_question
                check_id = sha256(f"{key}:{concept_id}:{fingerprint}".encode()).hexdigest()[:24]
                learning["pending_check"] = {"id": check_id, "concept_id": concept_id, "question": question}
    # 원인을 아직 구분하지 못해도 질문은 가능하다. 이 단계에서는 개념 부족을 기록하지 않는다.
    if (new_submission and not answered and not question and not concept_id and diagnosis.check_question
            and kind in {"visual_reading", "concept_application", "insufficient_evidence"}
            and review.judgement != "correct" and has_work and not assessment and not wrong_numeric):
        question = diagnosis.check_question
        check_id = sha256(f"{key}:clarify:{fingerprint}".encode()).hexdigest()[:24]
        learning["pending_check"] = {"id": check_id, "concept_id": None, "question": question}
    learning["evidence"] = learning["evidence"][-30:]
    state["visual_learning"] = learning
    return {"question": question, "error_kind": kind, "step_id": error_step,
            "repeated_error": state.get("consecutive_errors", 0) >= 2, "check_answered": answered}


def select_action(*, intent, has_work, assessment, review, decision):
    """행동은 서버가 결정하고 Terra는 각 도움 수준에 맞는 문장 후보만 제공한다."""
    if intent == "answer":
        return "answer"
    if assessment:
        return "undetermined"
    if (intent == "submit" and review.judgement == "correct" and review.completion == "complete"
            and decision["error_kind"] == "none"):
        return "tutor_complete"
    if intent == "more_help":
        return "scaffold"
    if decision["question"] and not decision["repeated_error"]:
        return "check_understanding"
    if decision["error_kind"] not in {"none", "insufficient_evidence"} or review.judgement == "incorrect":
        return error_help_action(decision["repeated_error"])
    if intent == "submit" and review.judgement == "undetermined" and review.completion == "unknown":
        return "undetermined"
    if intent == "submit" and review.completion == "complete":
        return "ai_review"
    if has_work and review.judgement == "correct":
        return "next_step"
    return initial_help_action(has_work)

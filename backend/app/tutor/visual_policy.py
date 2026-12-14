"""시각 진단 후보를 공통 튜터 도움 정책에 연결한다. 모델 호출·숙달 승인은 하지 않는다."""

from copy import deepcopy
from hashlib import sha256
import re

from .question_items import item_parts
from .learning_state import HINT_ACTIONS, error_help_action, initial_help_action
from .step_verifier import expression_value, normalize_math_text


def _numeric_equality(text):
    text = normalize_math_text(text)
    if not re.fullmatch(r"[\d\s+*/()=.\-]+", text):
        label, separator, remainder = text.partition("=")
        # Check the numeric chain in '넓이 = 10 * 30 = 300', never an
        # arbitrary expression embedded in prose or a variable equation.
        if not separator or not re.fullmatch(r"[가-힣A-Za-z_\s]{1,40}", label):
            return None
        text = remainder.strip()
        if not re.fullmatch(r"[\d\s+*/()=.\-]+", text):
            return None
    return text


def numeric_checks(steps, student_text="", *, items=()):
    """학생이 직접 쓴 숫자 등식만 기존 Fraction 파서로 확인한다. 도형 조건은 검증하지 않는다."""
    checks = []
    observations = list(steps)
    if student_text and not any(step["text"].strip() == student_text.strip() for step in steps if step["state"] == "active"):
        observations.append({"id": None, "text": student_text, "state": "active"})
    for step in observations:
        if step["state"] != "active" or len(step["text"]) > 512:
            continue
        for line in step['text'].splitlines():
            for item_id, part in item_parts(line, items):
                try:
                    text = _numeric_equality(part)
                    if text is None:
                        continue
                    sides = text.split("=")
                    if not 2 <= len(sides) <= 12 or any(not side.strip() for side in sides):
                        continue
                    values = [expression_value(side, "x")[1] for side in sides]
                except (ValueError, ArithmeticError, RecursionError):
                    continue
                checks.append({"step_id": step["id"], "judgement": "correct" if len(set(values)) == 1 else "incorrect",
                               "scope": "numeric_equality_only", "verified": True,
                               **({"item_id": item_id} if item_id else {})})
    return checks


def reconcile_review(review, checks, steps, items, *, diagnosis):
    """Apply deterministic counterexamples before deciding completion, without granting mastery."""
    active = {s['id']: s['text'] for s in steps if s['state'] == 'active'}
    ignored = {s.step_id for s in review.steps if s.superseded_by_step_id or s.role == 'ocr_candidate'}
    checks = [c for c in checks if c['step_id'] not in ignored]
    wrong = [c for c in checks if c['judgement'] == 'incorrect']
    wrong_ids = {c['step_id'] for c in wrong}
    bad_items = {c.get('item_id') for c in wrong}
    labels = {key: {i for i, part in item_parts(text, items) if i and part}
              for key, text in active.items()}
    rows = []
    for step in review.steps:
        if step.step_id in wrong_ids:
            step = step.model_copy(update={'judgement': 'incorrect', 'role': 'work' if step.role == 'question' else step.role,
                                           'reason': '숫자 등식의 양쪽 계산값이 서로 달라요.'})
        rows.append(step)
    decisions = []
    for item in review.item_reviews:
        ids = [i for i in item.step_ids if i not in ignored and (not labels.get(i) or item.item_id in labels[i])]
        if item.item_id in bad_items or any(c['step_id'] in ids and not c.get('item_id') for c in wrong):
            ids += [c['step_id'] for c in wrong if c.get('item_id') == item.item_id and c['step_id'] in active
                    and c['step_id'] not in ids]
            item = item.model_copy(update={'judgement': 'incorrect', 'complete': False,
                                           'reason': '숫자 등식을 다시 확인해 주세요.'})
        elif item.step_ids and not ids:
            item = item.model_copy(update={'judgement': 'not_answered', 'complete': False,
                                           'reason': '이 물음의 현재 풀이가 없어요.'})
        decisions.append(item.model_copy(update={'step_ids': ids}))
    update = {'steps': rows, 'item_reviews': decisions}
    if wrong:
        update.update(judgement='incorrect', completion='incomplete', first_error_step_id=next(
            (key for key in active if key in wrong_ids), None))
    elif any(not item.complete for item in decisions) and review.completion == 'complete':
        update['completion'] = 'incomplete'
    # A valid operation only establishes arithmetic, not its applicability to the problem.
    # Do not convert a model's contradictory judgement into proof of the whole solution.
    conflict = (not wrong and diagnosis.error_kind == 'calculation' and
                any(c['step_id'] == diagnosis.step_id for c in checks))
    if conflict:
        update.update(judgement='undetermined', completion='unknown', first_error_step_id=None)
        update['steps'] = [step.model_copy(update={'judgement': 'undetermined',
                            'reason': '계산값은 맞아요. 이 식에 적용한 조건을 확인해 주세요.'})
                           if step.step_id == diagnosis.step_id else step for step in rows]
        update['item_reviews'] = [item.model_copy(update={'judgement': 'undetermined', 'complete': False})
                                  if diagnosis.step_id in item.step_ids else item for item in decisions]
    return review.model_copy(update=update), checks, conflict


def reconcile_verified_steps(review, verification, active, diagnosis, *, unconfirmed_ids):
    """A confirmed counterexample blocks completion. A valid line proves only its own scope."""
    if not verification or verification.get('judgement') not in {'correct', 'incorrect'}:
        return review, set()
    texts = {step['id']: step['text'] for step in active}
    verified = {row['step_id']: row['judgement'] for row in verification['steps']
                if row.get('state') == 'active' and not row.get('skipped')
                and row.get('text') == texts.get(row['step_id'])}
    changes = {}
    for step in review.steps:
        if step.superseded_by_step_id or step.role == 'ocr_candidate':
            continue
        checked = verified.get(step.step_id)
        transcription = step.step_id in unconfirmed_ids
        if checked == 'incorrect' and (step.judgement != 'incorrect' or step.role == 'question'):
            changes[step.step_id] = step.model_copy(update={
                'judgement': 'undetermined' if transcription else 'incorrect',
                'role': 'work' if step.role == 'question' else step.role,
                'reason': '인식한 식을 원본과 대조해 주세요.' if transcription else '입력한 식이 확인한 문제 조건과 맞지 않아요.'})
        elif checked == 'correct' and (step.judgement == 'incorrect' or (
                diagnosis.step_id == step.step_id and diagnosis.error_kind in {'calculation', 'concept_application'})):
            # A diagram may supply an additional condition. A model disagreement
            # is not by itself evidence against an independently checked equation.
            changes[step.step_id] = step.model_copy(update={
                'judgement': 'undetermined',
                'reason': '인식한 식을 원본과 대조해 주세요.' if transcription else '식은 맞지만 원본 조건과의 관계를 더 확인해야 해요.'})
    if not changes:
        return review, set()
    rows = [changes.get(step.step_id, step) for step in review.steps]
    wrong = {step.step_id for step in rows if step.judgement == 'incorrect'
             and not step.superseded_by_step_id and step.role not in {'question', 'ocr_candidate'}}
    items = [item.model_copy(update={
        'judgement': 'incorrect' if wrong.intersection(item.step_ids) else 'undetermined', 'complete': False})
        if changes.keys() & set(item.step_ids) else item for item in review.item_reviews]
    return review.model_copy(update={
        'steps': rows, 'item_reviews': items, 'judgement': 'incorrect' if wrong else 'undetermined',
        'completion': 'incomplete' if wrong else 'unknown',
        'first_error_step_id': next((key for key in texts if key in wrong), None),
    }), set(changes)


def learning_context(state, key):
    saved = state.get("visual_learning") or {}
    return deepcopy(saved) if saved.get("input_key") == key else {
        "schema_version": "visual-learning-v1", "input_key": key, "concepts": {},
        "pending_check": None, "evidence": [], "mastery_verified": False,
    }


def _contains_calculation(text):
    """Recognize written working, without treating its syntax as a correctness proof."""
    if len(text) > 512:
        return False
    try:
        text = re.sub(r'\\(?:cdot|times)(?![A-Za-z])', '*', text)
        text = re.sub(r'\\div(?![A-Za-z])', '/', text)
        text = normalize_math_text(text)
    except (ValueError, ArithmeticError, RecursionError):
        return False
    # Read the expression before the result in V = (1/3)*pi*3^2*4 = 12pi.
    sides = text.split('=')
    if len(sides) < 2:
        return False
    expression = sides[-2].strip().replace(r'\pi', 'π').replace(r'\sqrt', '√')
    expression = expression.translate(str.maketrans({'²': '^2', '³': '^3', '·': '*', '⋅': '*'}))
    if not re.fullmatch(r'[\dA-Za-zπ√\s+*/^().{}\[\]\-]+', expression):
        return False
    return bool(re.search(r'\d', expression) and re.search(
        r'(?:\d|[A-Za-zπ]|[)}\]])\s*[+*/^\-]\s*(?:\d|[A-Za-zπ√]|[({\[])', expression))


def current_review(review, step_order, step_texts=None, *, image_work_ids=()):
    """원래 판독은 보존하고 현재 질문·수정 전 오류를 제외한 정책용 검토를 만든다."""
    positions = {step_id: index for index, step_id in enumerate(step_order)}
    steps = sorted((step for step in review.steps if step.role not in {"question", "ocr_candidate"} and step.superseded_by_step_id is None),
                   key=lambda step: positions.get(step.step_id, len(positions)))
    errors = [step for step in steps if step.judgement == "incorrect"]
    unknown = [step for step in steps if step.judgement == "undetermined"]
    finals = [step for step in steps if step.role == "final_answer"]
    item_errors = [item for item in review.item_reviews if item.judgement == 'incorrect']
    item_unknown = any(item.judgement == 'undetermined' for item in review.item_reviews)
    items_complete = bool(review.item_reviews) and all(
        item.judgement == 'correct' and item.complete for item in review.item_reviews)
    judgement = "incorrect" if errors else "undetermined" if unknown or not steps else "correct"
    if item_errors:
        judgement = 'incorrect'
    elif item_unknown:
        judgement = 'undetermined'
    held = ((review.judgement == "undetermined" and review.completion == "unknown")
            or (review.judgement == 'incorrect' and not errors and not item_errors
                and not any(step.superseded_by_step_id or step.role == 'question' and step.judgement == 'incorrect'
                            for step in review.steps)))
    if held:
        judgement = "undetermined"
    # An explanation may follow the answer. A calculated answer can contain
    # its own working, so a separate UI row is not a completion requirement.
    reasoning = any(step.role == "work" for step in steps) or any(
        final.step_id in image_work_ids and final.image_ids for final in finals)
    for final in finals:
        text = (step_texts or {}).get(final.step_id, "")
        if not reasoning:
            reasoning = _contains_calculation(text)
    complete = (judgement == "correct" and ((bool(finals) and reasoning) or items_complete)
                and review.completion == "complete"
                and (not review.item_reviews or items_complete))
    return review.model_copy(update={"steps": steps, "judgement": judgement,
                                     "completion": "complete" if complete else "unknown" if unknown or held else "incomplete" if steps else review.completion,
                                     "current_goal_id": None if complete else review.current_goal_id,
                                     "next_goal_id": None if complete else review.next_goal_id,
                                     "first_error_step_id": errors[0].step_id if errors else None})


def record_formula_support(state, *, problem, steps, student_text, review, action, message, fingerprint):
    """Record explicit recall difficulty separately from concept-error candidates."""
    learning = state["visual_learning"]
    needs = learning.setdefault("support_needs", [])
    question_ids = {step.step_id for step in review.steps if step.role == "question"} if review else set()
    observations = [(step["id"], step["text"]) for step in steps
                    if step["state"] == "active" and step["id"] in question_ids]
    if student_text:
        observations.append((None, student_text))
    question_only = bool(review and review.steps) and all(step.role == "question" for step in review.steps)
    if action in HINT_ACTIONS and (question_only or "공식" in message):
        for step_id, text in observations:
            compact = re.sub(r"\s+", "", text)
            recall = r"(?:기억(?:이|은|가)?(?:안|않|못)|생각(?:이|가)?안|잊|까먹|뭐(?:더라|였|지))"
            if not re.search(rf"공식.{{0,60}}{recall}|{recall}.{{0,60}}공식", compact):
                continue
            evidence_id = sha256(f"{step_id}:{text}".encode()).hexdigest()[:24]
            if any(need["id"] == evidence_id for need in needs) or len(needs) >= 20:
                continue
            target = problem.get("target_text", "")
            name = ("도수분포다각형의 넓이 공식" if "도수분포다각형" in target and "넓이" in target
                    else "문제 풀이에 필요한 공식")
            needs.append({"id": evidence_id, "kind": "formula_recall", "name": name,
                          "source": "student_report", "verified": False,
                          "status": "help_received", "support_received": True,
                          "independent_recall": "not_checked", "application_source": None})
            learning["evidence"].append({"kind": "formula_recall_help", "support_id": evidence_id,
                                        "step_id": step_id, "work_fingerprint": fingerprint,
                                        "source": "student_report", "verified": False})
    if state["visual_tutoring"]["status"] == "completed":
        for need in needs:
            if need["status"] == "help_received":
                need.update(status="applied_with_help", application_source="ai_review")
                learning["evidence"].append({"kind": "formula_application_after_help", "support_id": need["id"],
                                            "work_fingerprint": fingerprint, "source": "ai_review", "verified": False})
    learning["evidence"] = learning["evidence"][-30:]
    return deepcopy(needs)


def current_diagnosis(diagnosis, review, *, completed_review=None):
    if (completed_review is not None and completed_review.judgement == 'correct'
            and completed_review.completion == 'incomplete' and diagnosis.error_kind != 'none'
            and diagnosis.step_id is not None
            and any(step.step_id == diagnosis.step_id and step.judgement == 'correct'
                    for step in completed_review.steps)):
        return diagnosis.model_copy(update={
            'error_kind': 'insufficient_evidence', 'concept_id': None, 'concept_name': None,
            'student_interpretation': None, 'check_question': None, 'check_id': None,
            'check_judgement': 'not_answered',
            'reason': '현재 줄의 검토와 오류 진단이 달라 정오와 개념 판단을 보류했어요.',
        })
    if (completed_review is not None and completed_review.judgement == 'undetermined'
            and diagnosis.error_kind == 'visual_reading'):
        return diagnosis.model_copy(update={
            'error_kind': 'insufficient_evidence', 'concept_id': None, 'concept_name': None,
            'student_interpretation': None,
        })
    if (completed_review is not None and completed_review.judgement == 'correct'
            and completed_review.completion == 'incomplete'
            and diagnosis.error_kind in {'none', 'insufficient_evidence', 'concept_application'}
            and diagnosis.step_id is None and diagnosis.check_judgement != 'incorrect'):
        return diagnosis.model_copy(update={
            'error_kind': 'none', 'condition_ids': [], 'concept_id': None, 'concept_name': None,
            'student_interpretation': None, 'check_question': None, 'check_id': None,
            'check_judgement': 'not_answered',
            'reason': '현재까지 올바른 풀이이며 추가 개념 설명은 요구하지 않습니다.',
        })
    if (completed_review is not None and completed_review.judgement == 'correct'
            and completed_review.completion == 'complete'
            and diagnosis.error_kind in {'none', 'concept_application', 'insufficient_evidence'}):
        # A general concept-check suggestion cannot contradict correct, complete
        # current work. Concrete visual/calculation errors still need resolution.
        return diagnosis.model_copy(update={
            'error_kind': 'none', 'step_id': None, 'condition_ids': [],
            'concept_id': None, 'concept_name': None, 'student_interpretation': None,
            'reason': '현재 풀이와 최종 답이 맞아 추가 개념 설명은 완료 조건이 아닙니다.',
            'check_question': None, 'check_id': None, 'check_judgement': 'not_answered',
        })
    historical = {step.step_id for step in review.steps if step.superseded_by_step_id is not None or step.role in {"question", "ocr_candidate"}}
    question_only = bool(review.steps) and all(step.role == "question" for step in review.steps)
    if diagnosis.step_id not in historical and not question_only:
        return diagnosis
    return diagnosis.model_copy(update={"error_kind": "none", "step_id": None, "condition_ids": [],
                                        "concept_id": None, "concept_name": None, "student_interpretation": None,
                                        "reason": "질문 자체는 풀이 오류가 아닙니다." if question_only else "이전 오류는 뒤의 풀이에서 수정되어 현재 오류에서 제외했어요.",
                                        "check_question": None})


def record_corrections(state, review, *, fingerprint, submitted, source="terra"):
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
                                    "work_fingerprint": fingerprint, "source": source, "verified": False})
    learning["evidence"] = learning["evidence"][-30:]


def record_notebook_corrections(state, previous, review, steps, *, fingerprint, submitted):
    """Keep revisions as history; an OCR-only change is not student self-correction."""
    before = previous.get('last_notebook') or {}
    after = state.get('last_notebook') or {}
    if (not submitted or not before.get('pages') or not after.get('pages')
            or (previous.get('visual_solution') or {}).get('input_key') != (state.get('visual_solution') or {}).get('input_key')
            or [page['sha256'] for page in before['pages']] == [page['sha256'] for page in after['pages']]):
        return []
    old_review = ((previous.get('visual_solution') or {}).get('turn') or {}).get('review') or {}
    old_pages = {page['id']: page['sha256'] for page in before['pages']}
    changed_pages = {page['id'] for page in after['pages']
                     if page['id'] in old_pages and page['sha256'] != old_pages[page['id']]}
    old_errors = {step['step_id'] for step in old_review.get('steps', [])
                  if step['judgement'] == 'incorrect' and step.get('role') not in {'question', 'ocr_candidate'}
                  and not step.get('superseded_by_step_id')}
    old_text = {step['id']: step['text'] for step in previous.get('last_steps', [])}
    new_text = {step['id']: step['text'] for step in steps}
    learning, recorded = state['visual_learning'], []
    for step in review.steps:
        source_pages = {page_id for page_id in old_pages
                        if step.step_id.startswith('ink-' + page_id + '-') or step.step_id == 'ink-image-' + page_id}
        if source_pages and not source_pages & changed_pages:
            continue
        if not source_pages and not (len(before['pages']) == len(after['pages']) == 1 and changed_pages):
            continue
        if (step.step_id not in old_errors or step.judgement != 'correct' or step.role in {'question', 'ocr_candidate'}
                or old_text.get(step.step_id) == new_text.get(step.step_id)):
            continue
        if any(item.get('kind') == 'corrected_error' and item.get('step_id') == step.step_id
               and item.get('work_fingerprint') == fingerprint for item in learning['evidence']):
            continue
        record = {'kind': 'corrected_error', 'step_id': step.step_id, 'replacement_step_id': step.step_id,
                  'previous_work_fingerprint': previous.get('last_work_fingerprint'), 'work_fingerprint': fingerprint,
                  'source': 'ai_review_revision', 'verified': False}
        concepts = {candidate.get('concept_id') for candidate in learning['evidence']
                    if candidate.get('kind') == 'error_candidate' and candidate.get('step_id') == step.step_id}
        for concept_id in concepts:
            concept = learning['concepts'].get(concept_id)
            if concept:
                concept.update(status='provisional_progress', correction_count=concept.get('correction_count', 0) + 1)
        learning['evidence'].append(record)
        recorded.append(record)
    learning['evidence'] = learning['evidence'][-30:]
    return recorded


def apply_diagnosis(state, *, key, diagnosis, review, fingerprint, new_submission, has_work, assessment, checks, source="terra"):
    """확인 질문과 추가 제출을 연결하되 AI 정답 의견을 개념 숙달로 승인하지 않는다."""
    learning = learning_context(state, key)
    concepts, pending = learning["concepts"], learning["pending_check"]
    if (review.judgement == 'correct' and review.completion in {'complete', 'incomplete'}
            and diagnosis.error_kind == 'none'
            and not any(item['judgement'] == 'incorrect' for item in checks)):
        # Close an optional check using completed work rather than issuing another
        # question or inferring a concept deficit from an unnecessary answer.
        if pending:
            concept = concepts.get(pending.get('concept_id'))
            if concept:
                concept['status'] = 'provisional_progress'
            learning['evidence'].append({
                'kind': 'check_closed_by_completed_work' if review.completion == 'complete' else 'check_closed_by_correct_work', 'check_id': pending['id'],
                'work_fingerprint': fingerprint, 'source': source, 'verified': False,
            })
        learning['pending_check'] = None
        learning['evidence'] = learning['evidence'][-30:]
        state['visual_learning'] = learning
        state.update(consecutive_errors=0, last_error_signature=None)
        return {'question': None, 'error_kind': 'none', 'step_id': None,
                'repeated_error': False, 'check_answered': False}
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
                                    "work_fingerprint": fingerprint, "source": source, "verified": False})
        answered = True
        if judgement != "undetermined":
            learning["pending_check"] = None

    wrong_numeric = next((item for item in checks if item["judgement"] == "incorrect"), None)
    kind = "calculation" if wrong_numeric else diagnosis.error_kind
    if review.judgement == 'undetermined' and kind == 'visual_reading':
        kind = 'insufficient_evidence'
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
                                        "work_fingerprint": fingerprint, "source": source, "verified": False})
            if diagnosis.check_question and has_work and not assessment and state.get("consecutive_errors", 0) < 2:
                question = diagnosis.check_question
                check_id = sha256(f"{key}:{concept_id}:{fingerprint}".encode()).hexdigest()[:24]
                learning["pending_check"] = {"id": check_id, "concept_id": concept_id, "question": question,
                                             "step_id": error_step, "work_fingerprint": fingerprint}
    # 원인을 아직 구분하지 못해도 질문은 가능하다. 이 단계에서는 개념 부족을 기록하지 않는다.
    if (new_submission and not answered and not question and not concept_id and diagnosis.check_question
            and kind in {"visual_reading", "concept_application", "insufficient_evidence"}
            and review.judgement != "correct" and has_work and not assessment and not wrong_numeric):
        question = diagnosis.check_question
        check_id = sha256(f"{key}:clarify:{fingerprint}".encode()).hexdigest()[:24]
        learning["pending_check"] = {"id": check_id, "concept_id": None, "question": question,
                                     "step_id": error_step, "work_fingerprint": fingerprint}
    learning["evidence"] = learning["evidence"][-30:]
    state["visual_learning"] = learning
    return {"question": question, "error_kind": kind, "step_id": error_step,
            "repeated_error": state.get("consecutive_errors", 0) >= 2, "check_answered": answered}


def select_action(*, intent, has_work, assessment, review, decision, help_requested=False):
    """행동은 서버가 결정하고 Terra는 각 도움 수준에 맞는 문장 후보만 제공한다."""
    if intent == "answer":
        return "answer"
    if assessment:
        return "undetermined"
    if not has_work:
        return "scaffold" if intent == "more_help" else "first_hint"
    if intent == 'submit' and decision['error_kind'] == 'answer_format':
        return 'retry'
    if (intent == "submit" and review.judgement == "correct" and review.completion == "complete"
            and decision["error_kind"] == "none"):
        return "tutor_complete"
    if (intent == 'submit' and has_work and review.judgement == 'correct'
            and review.completion == 'incomplete' and decision['error_kind'] == 'none'
            and not help_requested):
        return 'work_confirmation'
    if assessment:
        return "undetermined"
    if intent == 'submit' and not help_requested and (
            review.judgement == 'incorrect' or decision['error_kind'] not in {'none', 'insufficient_evidence'}):
        return 'retry'
    if intent == "more_help":
        return "scaffold"
    if decision['question'] and review.judgement == 'undetermined' and decision['error_kind'] == 'insufficient_evidence':
        return 'ask_confirmation'
    if decision["question"] and not decision["repeated_error"]:
        return "check_understanding"
    if decision["error_kind"] not in {"none", "insufficient_evidence"} or review.judgement == "incorrect":
        return error_help_action(decision["repeated_error"])
    if intent == "submit" and review.judgement == "undetermined" and not help_requested:
        return "undetermined"
    if intent == "submit" and review.completion == "complete":
        return "ai_review"
    if has_work and review.judgement == "correct":
        if intent == 'submit' and not help_requested:
            return 'undetermined'
        return "next_step"
    return initial_help_action(has_work)

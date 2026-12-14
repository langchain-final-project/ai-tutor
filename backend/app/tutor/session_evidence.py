"""확인된 문제와 풀이에서 공통 검증 근거를 만든다. 모델 호출 및 세션 저장은 하지 않는다."""

from copy import deepcopy
import hashlib
import json
import re

from . import guided_feedback, step_verifier
from .coordinate_problem import CoordinateProblem
from .expression_recovery import RECOVERY_STATUS
from .frequency_problem import FrequencyTableTotal
from .frequency_percentage import FREQUENCY_PERCENTAGE_STATUS, FrequencyTablePercentage
from .linear_function import GRAPH_STATUS
from .linear_system import EqualAxisTriangleIntersection
from .linear_transform import TRANSFORM_STATUS
from .linear_inequality import INEQUALITY_STATUS
from .number_problem import verify_number_problem
from .number_theory import NUMBER_THEORY_STATUS
from .problem_target import ARITHMETIC_STATUSES, STRUCTURED_REASONING_STATUS, prepare_session_target
from .reciprocal_problem import ReciprocalPointProblem
from .response_math import output_notation, read_output_math
from .answer_format import FRACTION_REASON, check_verified_final_fraction, requires_reduced_fraction
from .visual_problem import axis_triangle_has_reasoning
from .word_problem import (
    ConsecutiveSum, check_consecutive_answer, check_setup, consecutive_setup, integer_answer,
    mark_setup_issue,
)


_PROFILES = {
    "integer_arithmetic": step_verifier.INTEGER_PROFILE,
    "rational_arithmetic": step_verifier.RATIONAL_PROFILE,
    "linear_expression": step_verifier.EXPRESSION_PROFILE,
    "substitution": step_verifier.SUBSTITUTION_PROFILE,
    "rational_order": step_verifier.ORDER_PROFILE,
    RECOVERY_STATUS: step_verifier.RECOVERY_PROFILE,
    TRANSFORM_STATUS: step_verifier.TRANSFORM_PROFILE,
    INEQUALITY_STATUS: step_verifier.INEQUALITY_PROFILE,
    GRAPH_STATUS: step_verifier.GRAPH_PROFILE,
    FREQUENCY_PERCENTAGE_STATUS: step_verifier.FREQUENCY_PERCENTAGE_PROFILE,
    NUMBER_THEORY_STATUS: step_verifier.NUMBER_THEORY_PROFILE,
    STRUCTURED_REASONING_STATUS: step_verifier.STRUCTURED_REASONING_PROFILE,
}


def _generic_verification(reason="unsupported_scope"):
    return {"judgement": "undetermined", "completion": "unknown", "action": "unsupported",
            "reason_code": reason, "first_error_step_id": None,
            "earliest_unresolved_step_id": None, "steps": []}


def _variable_denominator_in_stem(text):
    """객관식 보기 앞의 단일 등식에서 채점 보류 이유만 확인한다."""
    stem = re.split(r"[①-⑳]", text, maxsplit=1)[0]
    if len(stem) > step_verifier.MAX_TEXT:
        return False
    equations, _, _ = read_output_math(output_notation(stem))
    if len(equations) != 1:
        return False
    equation = equations[0]
    letters = set(re.findall(r"[A-Za-z]", equation))
    if len(letters) != 1:
        return False
    try:
        step_verifier._equation(equation, next(iter(letters)))
    except step_verifier._ExpressionIssue as error:
        return error.code == "variable_denominator"
    return False


def _is_inline_work(student_text, analysis, parsed):
    """직접 입력한 한 줄도 steps와 같은 표기 규칙으로 검사하되 원문은 보존한다."""
    if analysis.get('question_items'):
        return False
    if not student_text:
        return False
    status = analysis['status']
    if status in {'single_equation', 'linear_expression'} | ARITHMETIC_STATUSES:
        try:
            target = analysis.get('normalized_text') or ''
            variable = re.search(r'[a-zA-Z]', target) if status == 'single_equation' else None
            math, _ = step_verifier.split_linear_work(student_text, variable[0] if variable else None)
        except step_verifier._ExpressionIssue:
            # 모호한 수식도 검증기에 전달해야 확인할 기호를 안내할 수 있다.
            return bool(re.fullmatch(r"[\dA-Za-z\s+*/()=.\-\[\]{}$\\]+",
                                     step_verifier.normalize_math_operators(student_text)))
        if re.fullmatch(r"[\dA-Za-z\s+*/()=.\-\[\]{}]+", math):
            return status != 'single_equation' or '=' in math
    original = student_text
    if status in {'substitution', INEQUALITY_STATUS}:
        try:
            student_text = step_verifier.normalize_linear_work(original)
        except step_verifier._ExpressionIssue:
            # 모호한 원문은 줄 검증기에서 다시 확인한다.
            student_text = original
    else:
        student_text = step_verifier.normalize_math_operators(original)
    if '=' in student_text and re.fullmatch(r"[\dA-Za-z\s+*/()=.\-]+", student_text):
        return True
    graph = parsed if status == GRAPH_STATUS else None
    if isinstance(parsed, ConsecutiveSum) and integer_answer(student_text) is not None:
        return True
    if analysis.get("number_type_code") and re.fullmatch(r"(?:답\s*[:：]\s*)?[\dA-Za-z.\s+*/()=\-−‒×÷（）＝□\[\]{}]+", student_text):
        return True
    if status == "substitution" and re.fullmatch(r"[\dA-Za-z\s+*/()=.,\-−‒×÷（）＝\[\]{}$\\]+", student_text):
        return True
    if status in {"rational_order", INEQUALITY_STATUS} and re.fullmatch(r"(?:답\s*[:：]\s*)?[\dA-Za-z\s+*/()=.,，\-−‒×÷（）＝<>≤≥＜＞≦≧\[\]{}$\\]+", student_text):
        return True
    if status == RECOVERY_STATUS and re.fullmatch(r"(?:답\s*[:：]\s*)?[\dA-Za-z\s+*/()=.\-−‒×÷（）＝□\[\]{}$\\]+", student_text):
        return True
    if graph and re.fullmatch(r'(?:답\s*[:：]?\s*)?(?:(?:[xy]\s*절편|기울기)|[\dxy m\s+*/()=.,，:：\-−‒×÷（）＝\[\]{}$\\])+', student_text):
        return True
    if isinstance(graph, CoordinateProblem) and re.fullmatch(
        r'(?:답\s*[:：]?\s*)?(?:(?:제?\s*[1-4]\s*사분면|[양음]수|원점|[xy]\s*축\s*위)|[\d\s+*/()=.,，<>\-−‒])+', student_text
    ):
        return True
    if graph and isinstance(graph, EqualAxisTriangleIntersection) and re.fullmatch(
        r'(?:답\s*[:：]?\s*)?P\s*(?:=\s*)?\([^()]+\)', student_text
    ):
        return True
    if isinstance(parsed, (FrequencyTableTotal, FrequencyTablePercentage)) and parsed.is_work(student_text):
        return True
    if status == NUMBER_THEORY_STATUS and re.fullmatch(r'(?:답|최대공약수|공약수)?[:：]?\s*[0-9*×·^{}=,，\s]+', student_text):
        return True
    if status == STRUCTURED_REASONING_STATUS and parsed:
        return parsed.is_work(original) or (original != student_text and parsed.is_work(student_text))
    return False


def _only_unsupported_notation(verification):
    """해석할 수 있는 줄이 하나라도 있거나 고칠 기호가 특정되면 줄별 확인을 유지한다."""
    rows = [row for row in verification["steps"] if not row.get("skipped")]
    return bool(rows) and all(row["reason_code"] == "unsupported_notation" for row in rows)


_CONCEPT_SIDES = {
    step_verifier.GRAPH_PROFILE: 'graph',
    step_verifier.NUMBER_THEORY_PROFILE: 'number_theory',
    step_verifier.STRUCTURED_REASONING_PROFILE: STRUCTURED_REASONING_STATUS,
}


def _error_evidence(source, work, verification, *, table, number_problem):
    """첫 오류가 확인된 범위에 한해 유형별 사유를 공통 피드백 형식으로 변환한다."""
    profile = source['profile']
    if profile == 'linear-equation-v1' and table is None:
        if number_problem or verification['reason_code'].startswith('word_setup_'):
            return {}
        return guided_feedback.error_evidence(source, work, verification)

    preceding, error = guided_feedback.verified_hint_steps(verification)
    if not error:
        return {}
    code = error['reason_code']
    common = {'step_id': error['step_id'], 'reason_code': code}
    if table or profile in _CONCEPT_SIDES:
        return {**common, 'target_side': 'table' if table else _CONCEPT_SIDES[profile], 'concept_error': code}
    if profile == step_verifier.INEQUALITY_PROFILE:
        if code in {'inequality_direction', 'inequality_boundary', 'inequality_inclusion'}:
            common['concept_error'] = code
        return {**common, 'target_side': 'inequality'}
    if profile == step_verifier.TRANSFORM_PROFILE and code in {'transform_setup', 'transform_solve', 'transform_first_error'}:
        return {**common, 'target_side': 'equation'}
    if profile == step_verifier.RECOVERY_PROFILE and code in {'recovery_inverse', 'recovery_apply'}:
        return {**common, 'target_side': 'expression', 'concept_error': code}
    if profile == step_verifier.EXPRESSION_PROFILE:
        return guided_feedback.expression_error_evidence(
            preceding['text'] if preceding else source['equation'], error['text'], source['variable'])
    return {}


def collect_evidence(turn):
    """한 번 분석한 문제와 학생 풀이를 라우팅, 학습 정책, 모델이 함께 사용한다."""
    request, problem, state = turn["request"], turn["problem"], turn["state"]
    steps = deepcopy(request.get("steps", []) if request["intent"] == "submit"
                     else request.get("steps") or state.get("last_steps", []))
    student_text = request.get("student_text", "").strip()
    raw_target = problem["target_text"].strip()
    is_math = problem.get("subject", "mathematics") == "mathematics"
    prepared = prepare_session_target(problem)
    target_analysis, parsed_problem = prepared.analysis, prepared.problem
    problem_confirmed = bool(problem.get('target_confirmed', True) and not problem.get('needs_confirmation'))
    expression = target_analysis["status"] == "linear_expression"
    assessment = problem.get('attempt_mode') in {'independent', 'review'}
    table = parsed_problem if isinstance(parsed_problem, (FrequencyTableTotal, FrequencyTablePercentage)) else None
    percentage = isinstance(table, FrequencyTablePercentage)
    frequency_total = isinstance(table, FrequencyTableTotal)
    recovery = parsed_problem if target_analysis["status"] == RECOVERY_STATUS else None
    transform = parsed_problem if target_analysis["status"] == TRANSFORM_STATUS else None
    inequality = parsed_problem if target_analysis["status"] == INEQUALITY_STATUS else None
    graph = parsed_problem if target_analysis['status'] == GRAPH_STATUS else None
    number_theory = parsed_problem if target_analysis['status'] == NUMBER_THEORY_STATUS else None
    structured = parsed_problem if target_analysis['status'] == STRUCTURED_REASONING_STATUS else None
    numeric = target_analysis["status"] in ARITHMETIC_STATUSES
    substitution = parsed_problem if target_analysis["status"] == "substitution" else None
    order = parsed_problem if target_analysis["status"] == "rational_order" else None
    number_problem = parsed_problem if target_analysis.get("number_type_code") else None
    word_problem = parsed_problem if target_analysis["status"] == "word_problem" else None
    consecutive = isinstance(word_problem, ConsecutiveSum)
    inline_work = (not steps and request['intent'] == 'submit'
                   and _is_inline_work(student_text, target_analysis, parsed_problem))
    if inline_work:
        steps = [{"id": "response", "text": student_text, "state": "active"}]
    target = prepared.verification_target or target_analysis["normalized_text"] or raw_target
    anchor, setup_issue = None, None
    if number_problem is not None:
        letters = next((set(re.findall(r'[A-Za-z]', step['text'])) for step in steps
                        if step['state'] == 'active' and re.search(r'[=＝]', step['text'])
                        and re.search(r'[A-Za-z]', step['text'])), set())
        target = number_problem.equation.replace('x', next(iter(letters)) if len(letters) == 1 else 'x')
    if word_problem is not None:
        first = next((step for step in steps if step["state"] != "deleted"), None)
        first_letters = set(re.findall(r"[A-Za-z]", first["text"])) if first else set()
        variable = next(iter(first_letters)) if len(first_letters) == 1 else "x"
        if consecutive:
            if first and first["state"] == "active":
                anchor, setup_issue = consecutive_setup(word_problem, first["text"], variable)
            target = word_problem.equation(anchor or 0, variable)
        else:
            target = word_problem.equation.replace("x", variable)
    letters = set(re.findall(r"[A-Za-z]", target))
    verification = _generic_verification()
    evidence, source, observed, solution = {}, None, None, None
    supported = False
    variable = next(iter(letters)) if len(letters) == 1 else None
    if numeric or substitution or order or recovery or graph or percentage or number_theory or structured:
        variable = 'x'
    if transform:
        variable = transform.variable
    elif inequality:
        variable, target = inequality.variable, inequality.source_text
    if (target_analysis["status"] != "selection_required" and is_math and problem_confirmed and not prepared.clarification
            and variable is not None and (len(target) <= step_verifier.MAX_TEXT or substitution or order or inequality or percentage or number_theory or structured)):
        profile = _PROFILES.get(target_analysis["status"], "linear-equation-v1")
        source = {
            "schema_version": "verification-problem-v1", "id": str(problem.get("id", "tutor")),
            "revision": str(problem.get("input_version_number", "1")), "equation": target,
            "variable": variable, "domain": "real", "confirmed": True, "profile": profile,
        }
        observed = {"schema_version": "verification-work-v1", "problem_id": source["id"],
                    "problem_revision": source["revision"], "steps": [
                        # Provenance belongs to the transcript. The strict verifier
                        # only consumes math, identity and readability.
                        {**{key: step[key] for key in ('id', 'text', 'state')},
                         'confirmed': step["state"] != "uncertain"} for step in steps
                    ]}
        try:
            # 학생이 쓴 줄을 해석할 수 없어도 확인한 단일 등식의 해는 그대로다.
            if frequency_total:
                solution = table.answer
            elif target_analysis['status'] == 'single_equation' or number_problem or word_problem:
                solution = step_verifier._equation(target, variable)['root']
            if number_problem is None:
                verification = step_verifier.verify(source, observed, prepared_problem=parsed_problem,
                                                    prepared_target=prepared,
                                                    require_reasoning=assessment and word_problem is None)
            else:
                verification = verify_number_problem(number_problem, source, observed)
                verification['input_fingerprint'] = step_verifier.input_fingerprint(source, observed)
                raw_lines = {step['id']: step['text'] for step in steps}
                for row in verification['steps']:
                    row['text'] = raw_lines[row['step_id']]
            supported = verification["action"] != "unsupported"
            if consecutive and setup_issue and supported:
                mark_setup_issue(verification, setup_issue, "연속하는 수를 나타낸 첫 식을 확인해 주세요.")
            elif word_problem is not None and not consecutive and supported:
                check_setup(word_problem, source["variable"], verification)
            if supported:
                evidence = _error_evidence(source, observed, verification, table=table, number_problem=number_problem)
                if consecutive and anchor is not None:
                    check_consecutive_answer(word_problem, anchor, verification)
            else:
                # 정상적인 다른 종류의 문제를 등호 누락 등 입력 오류로 안내하지 않는다.
                code = verification["reason_code"]
                verification = _generic_verification(code if code == "variable_denominator" else "unsupported_problem")
        except ValueError:
            verification = _generic_verification("unsupported_observation")
            evidence, supported = {}, False
    if supported and assessment and verification['judgement'] == 'correct' and verification['completion'] == 'complete':
        rows = verification['steps']
        if ((table and not table.has_reasoning(rows))
                or (isinstance(graph, ReciprocalPointProblem) and not graph.has_reasoning(rows))
                or (isinstance(graph, EqualAxisTriangleIntersection) and not axis_triangle_has_reasoning(graph, rows))):
            verification.update(completion='incomplete', reason_code=step_verifier.ASSESSMENT_REASONING_REQUIRED)
    if (is_math and target_analysis["status"] == "open_problem"
            and verification["reason_code"] in {"unsupported_scope", "unsupported_problem"}
            and _variable_denominator_in_stem(raw_target)):
        verification["reason_code"] = "variable_denominator"
    uncertain = any(step["state"] == "uncertain" for step in steps)
    if (supported and not uncertain and verification["action"] == "ask_confirmation"
            and source["profile"] in {"linear-equation-v1", step_verifier.INTEGER_PROFILE, step_verifier.RATIONAL_PROFILE}
            and _only_unsupported_notation(verification)):
        # 학생이 확인한 표현을 도구가 읽지 못하는 경우와 OCR 확인 필요를 구분한다.
        verification.update(action="unsupported", judgement="undetermined", reason_code="unsupported_observation",
                            reason="현재 풀이 표현은 자동 검증 범위 밖이에요. 오답으로 판단하지 않았어요.")
        evidence, supported = {}, False
    if uncertain and not supported:
        verification.update(action="ask_confirmation", reason_code="uncertain_step",
                            earliest_unresolved_step_id=next(step["id"] for step in steps if step["state"] == "uncertain"))
    answer_format = None
    if supported and request['intent'] == 'submit':
        verification, answer_format = check_verified_final_fraction(
            verification, required=requires_reduced_fraction(problem))
        if answer_format and answer_format['required']:
            evidence = {'reason_code': FRACTION_REASON, 'error_kind': 'answer_format',
                        'value_judgement': 'correct', 'step_id': answer_format['step_id']}
    problem_supported = (problem_confirmed and not prepared.clarification and source is not None and (
        solution is not None or parsed_problem is not None or expression or numeric
    ))
    fingerprint = hashlib.sha256(json.dumps({"steps": steps, "text": student_text},
                                ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {"steps": steps, "student_text": student_text, "verification": verification,
            "answer_format": answer_format,
            "evidence": evidence, "tool_supported": supported, "source": source,
            "problem_confirmed": problem_confirmed, "problem_supported": problem_supported,
            "target_analysis": target_analysis, "word_problem": word_problem, "number_problem": number_problem,
            "recovery": recovery,
            "transform": transform,
            "inequality": inequality, "graph": graph,
            "visual_question": prepared.clarification, "table": table, "number_theory": number_theory,
            "structured_reasoning": structured,
            "substitution": substitution, "order": order, "solution": solution, "fingerprint": fingerprint,
            "help_comment": bool(re.search(r"모르겠|힌트|어떻게|막혔|도와", student_text)) and not inline_work}

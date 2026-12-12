"""학습 상태와 풀이 근거에 따라 다음 도움을 선택하는 공통 튜터 흐름."""

from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import guided_feedback, step_verifier
from .coordinate_problem import CoordinateProblem
from .expression_recovery import RECOVERY_STATUS
from .frequency_problem import FrequencyTableTotal
from .frequency_percentage import FREQUENCY_PERCENTAGE_STATUS, FrequencyTablePercentage
from .learning_state import HINT_ACTIONS, error_help_action, has_received_help, initial_help_action, record_response
from .linear_function import GRAPH_STATUS, LINEAR_FUNCTION_TYPE, SLOPE_TYPE, graph_follow_up, graph_help, slope_progress
from .linear_system import EqualAxisTriangleIntersection
from .linear_transform import TRANSFORM_STATUS
from .linear_inequality import INEQUALITY_STATUS, inequality_answer_exposed, read_inequality_step
from .number_problem import CORRECTION_TYPE, verify_number_problem
from .number_theory import NUMBER_THEORY_STATUS
from .problem_target import ARITHMETIC_STATUSES, STRUCTURED_REASONING_STATUS, prepare_session_target, arithmetic_operation, product_operation
from .linear_transform import INEQUALITY_TRANSFORM_TYPES, PROPORTIONAL_POINT_TYPE, SHARED_RANGE_TYPE, TRANSPOSITION_TYPE
from .rational_order import INTEGER_COUNT_TYPES, NUMBER_ORDER_HELP, PAIR_TYPE, RANGE_TYPE
from .reciprocal_problem import ReciprocalPointProblem
from .response_math import (
    additive_transition_mismatch, conflicting_conclusions, is_zero_form_of_solution, linear_answer_in_prose,
    output_notation, preliminary_question,
    read_output_math, scaling_checks,
    substitution_claims, substitution_mismatch, terminal_answer_claim,
)
from .visual_context import visual_confirmation_question
from .guidance import response_guidance
from .answer_format import (FRACTION_MESSAGE, FRACTION_REASON, FRACTION_SUGGESTION,
                            check_verified_final_fraction, requires_reduced_fraction)
from .progressive_help import help_context, plan_help, repeated_hint, save_help_progress
from .visual_problem import axis_triangle_has_reasoning
from .scaffold_help import additional_scaffold, equation_step, product_help
from .session_model import create_tutor_client, TutorModelError, _student_message
from .word_problem import (
    ConsecutiveSum, check_consecutive_answer, check_setup, consecutive_setup, integer_answer,
    mark_setup_issue,
)


POLICY_VERSION = "didgo-tutor-policy-v43"
REQUEST_ATTEMPT_MESSAGE = "방금 안내에서 시도한 한 줄이나 아직 어려운 부분을 적어 주세요. 거기서 이어서 도와줄게요."
_FOLLOW_UP_REASONS = {'student_follow_up', 'verified_concept_follow_up'}
_HELP_QUESTION = re.compile(r'[?？]|왜|이유|어떻게|무엇|(?:나요|까요)\s*[.!。]?\s*$')
_SUBMITTED_QUESTION = re.compile(
    r'^(?:왜|어떻게|무엇을|무엇이)\s|[?？]\s*$|(?:나요|까요|궁금해요|설명해\s*주세요|알려\s*주세요)\s*[.!。]?\s*$'
)


def initial_state():
    return {
        "goal_concept": None, "goal_concept_source": "unassigned", "goal_concept_is_provisional": True,
        "attempts": 0, "help_level": 0, "max_help_level": 0, "hint_count": 0,
        "answer_revealed": False, "assisted": False, "solved": False,
        "independent_verified": False, "needs_independent_check": False,
        "learning_status": "not_started", "last_steps": [], "last_student_text": "",
        "last_work_fingerprint": None, "last_error_signature": None, "consecutive_errors": 0,
    }


class Turn(TypedDict, total=False):
    problem: dict
    state: dict
    events: list
    request: dict
    model_client: object
    observation: dict
    response: dict
    context: dict
    needs_model: bool
    submitted_work: bool
    help_plan: dict
    precomputed_observation: dict


def _generic_verification(reason="unsupported_scope"):
    return {"judgement": "undetermined", "completion": "unknown", "action": "unsupported",
            "reason_code": reason, "first_error_step_id": None,
            "earliest_unresolved_step_id": None, "steps": []}


def _linear_text(coefficient, constant, variable):
    """정확한 Fraction 값을 기존 검증기가 읽을 수 있는 평문 일차식으로 쓴다."""
    if not coefficient:
        return str(constant)
    magnitude = abs(coefficient)
    if magnitude == 1:
        term = variable
    elif magnitude.denominator == 1:
        term = f"{magnitude}{variable}"
    else:
        term = f"({magnitude})*{variable}"
    output = ("-" if coefficient < 0 else "") + term
    if constant:
        output += ("+" if constant > 0 else "-") + str(abs(constant))
    return output


def _verified_scaffold(observed):
    """양변에 문자가 남은 올바른 등식에서 한 번의 같은 연산만 시연한다."""
    result, source = observed["verification"], observed["source"]
    if (not observed["tool_supported"] or result["judgement"] != "correct"
            or result["completion"] != "incomplete" or source is None):
        return None
    preceding, _ = guided_feedback.verified_hint_steps(result)
    if not preceding:
        return None
    variable = source["variable"]
    try:
        (left_coefficient, left_constant), (right_coefficient, right_constant) = guided_feedback._sides(preceding["text"], variable)
        if not left_coefficient or not right_coefficient:
            return None
        equation = (_linear_text(0, left_constant, variable) + "="
                    + _linear_text(right_coefficient - left_coefficient, right_constant, variable))
        checked = step_verifier.verify(source, {
            "schema_version": "verification-work-v1", "problem_id": source["id"],
            "problem_revision": source["revision"], "steps": [
                {"id": "verified-scaffold", "text": equation, "state": "active", "confirmed": True}
            ],
        })
    except ValueError:
        return None
    # 답 형태가 되는 변형은 힌트로 공개하지 않는다.
    if checked["judgement"] != "correct" or checked["completion"] != "incomplete":
        return None
    term = _linear_text(abs(left_coefficient), 0, variable)
    operation = "빼면" if left_coefficient > 0 else "더하면"
    particle = "에서" if left_coefficient > 0 else "에"
    return (f"양변{particle} {term}를 {operation} {equation}이 돼요. "
            f"이제 {variable}를 혼자 남기려면 양변에 어떤 같은 계산을 할까요?")


def _constant_removal_hint(constant, other_value, side, *, show_calculation=False):
    amount = abs(constant)
    direction = "에 각각" if constant < 0 else "에서 각각"
    operation = "더해" if constant < 0 else "빼"
    other_side = "오른쪽" if side == 0 else "왼쪽"
    hint = f"문자항과 함께 있는 상수항을 없애려면 양변{direction} {amount}만큼 {operation}야 해요."
    if show_calculation:
        symbol = "+" if constant < 0 else "-"
        return f"{hint} {other_side}은 {other_value} {symbol} {amount}, 그 값을 계산해 볼까요?"
    return f"{hint} {other_side}은 어떻게 바뀔까요?"


def _verified_first_hint(observed):
    """검산된 분수 계수 방정식에서 먼저 할 연산 하나를 정한다."""
    source = observed["source"]
    if not observed["tool_supported"] or source is None:
        return None
    equation, variable = source["equation"], source["variable"]
    grouped_fraction = (observed['target_analysis']['status'] == 'single_equation'
                        and re.search(r'\)\s*/\s*\d+', equation))
    # 문자항이 괄호 안에 있는 식에는 먼저 전개할 기회를 남긴다.
    if re.search(rf"\([^=]*{variable}[^=]*\)", equation):
        if grouped_fraction and any(term.denominator > 1 for side in guided_feedback._sides(equation, variable)
                                    for term in side):
            return "분모를 없애려면 양변에 어떤 같은 수를 곱하면 좋을까요?"
        return None
    sides = guided_feedback._sides(equation, variable)
    for side, (coefficient, constant) in enumerate(sides):
        other_coefficient, other_value = sides[1 - side]
        if coefficient.denominator > 1 and constant and not other_coefficient:
            return _constant_removal_hint(constant, other_value, side)
    return None


def _verified_error_hint(observed, *, show_calculation):
    """확인된 최초 오류 앞뒤의 식에서 학생이 다시 할 계산을 고른다."""
    result, source = observed["verification"], observed["source"]
    if not observed["tool_supported"] or source is None or result["first_error_step_id"] is None:
        return None
    variable = source["variable"]
    correct_step, error_step = guided_feedback.verified_hint_steps(result)
    if error_step is None:
        return None
    if error_step["reason_code"] in {"stated_operation_mismatch", "noninvertible_operation",
                                     "auxiliary_calculation_mismatch"}:
        return error_step["reason"]
    preceding = correct_step["text"] if correct_step else source["equation"]
    error_text = error_step["text"]
    try:
        previous_equation, _ = step_verifier.split_linear_work(preceding)
        error_equation, _ = step_verifier.split_linear_work(error_text)
        before = guided_feedback._sides(previous_equation, variable)
        after = guided_feedback._sides(error_equation, variable)
    except ValueError:
        return None

    for side, (coefficient, constant) in enumerate(before):
        other = 1 - side
        if not coefficient or before[other][0]:
            continue
        if constant and not after[other][0] and after[side] == (coefficient, 0):
            return _constant_removal_hint(constant, before[other][1], side, show_calculation=show_calculation)
        if not constant and coefficient != 1 and step_verifier._equation(error_equation, variable)["complete"]:
            # 검증기가 오답으로 확인한 학생 식을 그대로 인용한다.
            hint = (f"적은 식 ‘{error_text}’을 다시 볼까요? "
                    f"양변을 같은 수로 나눠 문자를 혼자 남겨 보세요. 나눌 수는 {coefficient}입니다.")
            if show_calculation:
                hint += f" 문자항이 없는 쪽은 {before[other][1]} ÷ ({coefficient})로 계산해 보세요."
            return hint

    if error_step['reason_code'] == 'solution_set_changed':
        for anchor in (0, 1):
            other = 1 - anchor
            if not before[anchor][0]:
                continue
            factor = after[anchor][0] / before[anchor][0]
            # Compare observed coefficients and constants exactly. Do not claim
            # to know which operation the student intended or supply the answer.
            if (factor not in (0, 1)
                    and after[anchor][1] == factor * before[anchor][1]
                    and after[other][0] == factor * before[other][0]
                    and after[other][1] != factor * before[other][1]):
                label = '왼쪽' if other == 0 else '오른쪽'
                hint = (f'처음 틀린 줄을 앞줄과 비교해 보세요. 문자항의 계수는 {factor}배로 바뀌었어요. '
                        f'{label} 상수항에도 같은 배수가 적용됐는지 확인해 볼까요?')
                if show_calculation:
                    hint += f' {label} 상수항은 ({before[other][1]}) × ({factor})로 계산해 보세요.'
                return hint

    side_name = observed["evidence"].get("target_side")
    if side_name not in {"lhs", "rhs"}:
        return None
    side = 0 if side_name == "lhs" else 1
    if not before[side][0] or before[side][0] != after[side][0]:
        return None
    # 반대쪽과 문자항이 유지되고, 괄호 전개로 달라진 상수항만 확인한다.
    before_text = previous_equation.split("=")[side]
    after_text = error_equation.split("=")[side]
    product = guided_feedback.distribution_product(before_text, variable)
    if product is None or re.search(r"[()（）]", after_text):
        return None
    factor, inner = product
    label = "왼쪽" if side == 0 else "오른쪽"
    if show_calculation:
        _, inner_constant = step_verifier.expression_value(inner, variable)
        return f"{label}의 괄호 안 상수항에도 {factor}를 곱해요. ({factor}) × ({inner_constant})의 값은 얼마일까요?"
    return f"{label} 괄호를 풀 때, 괄호 앞의 {factor}를 안쪽 상수항에도 곱했는지 확인해 볼까요?"


def _evidence(turn):
    if turn.get('precomputed_observation') is not None:
        return {'observation': turn['precomputed_observation']}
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
    # 확인한 원문은 보존하고 평문 풀이만 관찰 줄로 옮긴다.
    inline_text = student_text
    if target_analysis["status"] == "single_equation" and not steps and request["intent"] == "submit":
        try:
            inline_text, _ = step_verifier.split_linear_work(student_text)
        except step_verifier._ExpressionIssue:
            pass
    inline_work = (expression or numeric or "=" in inline_text or "＝" in inline_text) and re.fullmatch(
        r"[\dA-Za-z\s+*/()=\.\-−‒﹣－×÷（）＝\[\]{}]+" if expression or numeric else r"[\dA-Za-z\s+*/()=\.\-−×÷（）＝]+", inline_text,
    )
    if consecutive and integer_answer(student_text) is not None:
        inline_work = True
    if number_problem and re.fullmatch(r"(?:답\s*[:：]\s*)?[\dA-Za-z.\s+*/()=\-−‒×÷（）＝□\[\]{}]+", student_text):
        inline_work = True
    if substitution and re.fullmatch(r"[\dA-Za-z\s+*/()=.,\-−‒×÷（）＝\[\]{}$\\]+", student_text):
        inline_work = True
    if (order or inequality) and re.fullmatch(r"(?:답\s*[:：]\s*)?[\dA-Za-z\s+*/()=.,，\-−‒×÷（）＝<>≤≥＜＞≦≧\[\]{}$\\]+", student_text):
        inline_work = True
    if recovery and re.fullmatch(r"(?:답\s*[:：]\s*)?[\dA-Za-z\s+*/()=.\-−‒×÷（）＝□\[\]{}$\\]+", student_text):
        inline_work = True
    if graph and re.fullmatch(r'(?:답\s*[:：]?\s*)?(?:(?:[xy]\s*절편|기울기)|[\dxy m\s+*/()=.,，:：\-−‒×÷（）＝\[\]{}$\\])+', student_text):
        inline_work = True
    if isinstance(graph, CoordinateProblem) and re.fullmatch(
        r'(?:답\s*[:：]?\s*)?(?:(?:제?\s*[1-4]\s*사분면|[양음]수|원점|[xy]\s*축\s*위)|[\d\s+*/()=.,，<>\-−‒])+', student_text
    ):
        inline_work = True
    if graph and isinstance(graph, EqualAxisTriangleIntersection) and re.fullmatch(
        r'(?:답\s*[:：]?\s*)?P\s*(?:=\s*)?\([^()]+\)', student_text
    ):
        inline_work = True
    if table and table.is_work(student_text):
        inline_work = True
    if number_theory and re.fullmatch(r'(?:답|최대공약수|공약수)?[:：]?\s*[0-9*×·^{}=,，\s]+', student_text):
        inline_work = True
    if structured and structured.is_work(student_text):
        inline_work = True
    if not steps and request["intent"] == "submit" and inline_work:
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
    variable = "x" if numeric or substitution or order or recovery or graph or percentage or number_theory or structured else next(iter(letters)) if len(letters) == 1 else None
    if transform:
        variable = transform.variable
    elif inequality:
        variable, target = inequality.variable, inequality.source_text
    if (target_analysis["status"] != "selection_required" and is_math and problem_confirmed
            and variable is not None and (len(target) <= 512 or substitution or order or inequality or percentage or number_theory or structured)):
        profile = {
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
        }.get(target_analysis["status"], "linear-equation-v1")
        source = {
            "schema_version": "verification-problem-v1", "id": str(problem.get("id", "tutor")),
            "revision": str(problem.get("input_version_number", "1")), "equation": target,
            "variable": variable, "domain": "real", "confirmed": True, "profile": profile,
        }
        observed = {"schema_version": "verification-work-v1", "problem_id": source["id"],
                    "problem_revision": source["revision"], "steps": [
                        dict(step, confirmed=step["state"] != "uncertain") for step in steps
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
            preceding, error = guided_feedback.verified_hint_steps(verification)
            if supported and (graph or table or number_theory or structured):
                if error:
                    code = error['reason_code']
                    evidence = {'step_id': error['step_id'], 'reason_code': code,
                                'target_side': ('table' if table else 'graph' if graph else
                                                'number_theory' if number_theory else STRUCTURED_REASONING_STATUS),
                                'concept_error': code}
            elif supported and inequality:
                if error:
                    evidence = {'step_id': error['step_id'], 'reason_code': error['reason_code'], 'target_side': 'inequality'}
                    if error['reason_code'] in {'inequality_direction', 'inequality_boundary', 'inequality_inclusion'}:
                        evidence['concept_error'] = error['reason_code']
            elif supported and transform:
                if error and error['reason_code'] in {'transform_setup', 'transform_solve', 'transform_first_error'}:
                    evidence = {'step_id': error['step_id'], 'target_side': 'equation', 'reason_code': error['reason_code']}
            elif supported and recovery:
                if error and error['reason_code'] in {'recovery_inverse', 'recovery_apply'}:
                    evidence = {'step_id': error['step_id'], 'reason_code': error['reason_code'],
                                'target_side': 'expression', 'concept_error': error['reason_code']}
            elif supported and expression:
                if error:
                    evidence = guided_feedback.expression_error_evidence(
                        preceding['text'] if preceding else target, error['text'], source['variable'])
            elif supported and not (numeric or substitution or order):
                if number_problem is None and not verification["reason_code"].startswith("word_setup_"):
                    evidence = guided_feedback.error_evidence(source, observed, verification)
                if consecutive and anchor is not None:
                    check_consecutive_answer(word_problem, anchor, verification)
            elif not supported:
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
    if supported and not (expression or substitution or order or recovery or transform or inequality or graph or number_theory or structured) and not uncertain and verification["action"] == "ask_confirmation":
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
    return {"observation": {"steps": steps, "student_text": student_text, "verification": verification,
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
                            "help_comment": bool(re.search(r"모르겠|힌트|어떻게|막혔|도와", student_text)) and not inline_work}}


def _expression_help(observed, action):
    """검증된 항을 바탕으로 일차식의 다음 한 단계만 안내한다."""
    source, evidence = observed["source"], observed["evidence"]
    if action == "answer":
        value = step_verifier.expression_value(source["equation"], source["variable"])
        return f"정리한 식은 {_linear_text(*value, source['variable'])}이에요. 괄호를 풀고 문자항끼리, 상수항끼리 각각 더하거나 빼면 돼요.", "verified_answer"
    if distribution := evidence.get("distribution"):
        return (f"괄호 앞의 {distribution['factor']}를 상수항에도 곱해요. "
                f"({distribution['factor']}) × ({distribution['constant']})의 부호는 무엇일까요?", "verified_error_hint")
    if evidence.get("constant_changed") and not evidence.get("coefficient_changed"):
        return "문자항의 계수는 맞아요. 표시된 줄에서 상수항끼리 계산할 때 부호를 다시 확인해 볼까요?", "verified_error_hint"
    if evidence.get("coefficient_changed"):
        return "표시된 줄에서 문자항의 계수가 달라졌어요. 같은 문자가 있는 항의 계수를 다시 모아 볼까요?", "verified_error_hint"
    return "괄호가 남아 있으면 먼저 풀어 보세요. 같은 문자끼리, 숫자끼리 각각 어떤 항을 모을 수 있을까요?", "verified_scaffold"


def _arithmetic_help(observed, action):
    equation = observed["source"]["equation"]
    _, operators, terms, operands = arithmetic_operation(equation)
    integer = observed["source"]["profile"] == step_verifier.INTEGER_PROFILE
    if product_operation(equation):
        prefix = observed['verification'].get('valid_prefix_until_step_id') if action != 'answer' else None
        current = next((row['text'] for row in observed['verification']['steps'] if row['step_id'] == prefix), equation)
        message = product_help(current.split('=')[-1], detailed=action == 'scaffold')
    elif len(set(operators)) > 1:
        message = "뺄셈을 반대 부호의 수를 더하는 식으로 바꾸고, 계산하기 편한 항끼리 모아 볼까요?"
    elif operators[0] == "-" and (integer or any(value < 0 for value in operands[1:])):
        message = "뺄셈은 빼는 수의 부호를 바꿔 더할 수 있어요. 빼는 수가 음수라면 어떤 부호로 바뀔까요?"
        if all(value >= 0 for value in operands[1:]):
            message = "빼는 수를 반대 부호로 바꿔 더하는 식으로 적어 보세요."
    elif any('/' in term for term in terms):
        message = "먼저 분모를 비교해 보세요. 분모가 같으면 분자끼리 계산하고, 다르면 통분해 볼까요?"
    elif not integer:
        message = "소수점의 자리를 맞춘 뒤, 각 수의 부호를 확인하고 더하거나 빼 볼까요?"
    elif min(operands) < 0 < max(operands):
        message = "부호가 다른 두 수를 더할 때는 절댓값의 차를 구해요. 절댓값이 큰 수의 부호는 무엇인가요?"
    else:
        message = "같은 부호의 수끼리 더할 때는 절댓값을 더해요. 결과에는 어떤 부호가 붙을까요?"
    if action == "answer":
        _, value = step_verifier.expression_value(equation, "x")
        return f"계산한 답은 {value}예요. {message} {equation} = {value}입니다.", "verified_answer"
    if observed["verification"]["judgement"] == "correct":
        form = "정수" if integer else "정수, 분수 또는 소수"
        return f"여기까지 같은 값을 유지하고 있어요. 계산을 끝내고 마지막 값을 {form}로 적어 주세요.", "verified_scaffold"
    source = "verified_error_hint" if observed["verification"]["judgement"] == "incorrect" else "verified_first_hint"
    return message, source


def _word_setup_help(verification, word_problem, *, give_hint):
    code = verification["reason_code"]
    if code == "word_setup_unreadable":
        return "첫 식에서 문자 한 개와 등호 하나를 써서 양쪽 값을 적어 주세요."
    if isinstance(word_problem, ConsecutiveSum):
        if code == "word_setup_required" or not give_hint:
            return "연속하는 수를 각각 나타내고, 그 수들의 합을 첫 줄에 등식으로 적어 주세요."
        if code == "word_setup_total":
            return "나타낸 수들을 더한 값이 문제에서 주어진 합과 같은지 확인해 볼까요?"
        return f"수 하나를 문자로 놓고 이웃한 {word_problem.kind} 사이의 간격을 확인해 보세요. 나머지 수를 그 문자로 어떻게 나타낼 수 있을까요?"
    if code == "word_setup_required":
        return "답을 구하기 전에 문장에서 비교한 두 값을 첫 줄에 식으로 적어 주세요."
    if give_hint and code == "word_setup_mismatch":
        direction = "작아야" if word_problem.difference < 0 else "커야"
        return f"문장에서 첫 번째 값은 비교 기준보다 {abs(word_problem.difference)}만큼 {direction} 해요. 적은 첫 식에서도 두 값이 그 관계인지 확인해 볼까요?"
    if give_hint:
        return "어떤 수를 문자로 두고 두 값을 각각 적어 보세요. ‘보다’ 앞의 값이 비교 기준이에요. 크거나 작다는 차이를 어느 쪽에 반영해야 할까요?"
    return "문장에서 비교한 두 값을 첫 줄의 식으로 확인해 주세요."


def _work_signature(steps):
    return tuple((step.get('state', 'active'), ''.join(text.split())) for step in steps
                 if step.get('state') != 'deleted' and isinstance(text := step.get('text'), str) and text.strip())


def _events_for_work(turn):
    """다른 풀이가 작성되기 전까지 실제로 사용한 같은 풀이의 응답을 읽는다."""
    observed = turn["observation"]
    fingerprint = observed["verification"].get("input_fingerprint")
    current = _work_signature(observed['steps'])
    for event in reversed(turn['events']):
        previous = (event.get('response') or {}).get('verification') or {}
        if fingerprint and fingerprint == previous.get('input_fingerprint'):
            yield event
            continue
        payload = event.get('request') or event
        prior_steps = previous.get('steps') or payload.get('steps') or (event.get('state_after') or {}).get('last_steps', [])
        if _work_signature(prior_steps) != current:
            break
        yield event


def _input_check_message(observed, *, neutral=False):
    """채점에 앞서 확인할 줄과 표기만 안내한다."""
    result = observed["verification"]
    unresolved = result["earliest_unresolved_step_id"]
    if unresolved is None and result["reason_code"] == "word_setup_unreadable":
        unresolved = next((row["step_id"] for row in result["steps"]
                           if row["reason_code"] == "word_setup_unreadable"), None)
    line = next(((index, step) for index, step in enumerate(observed["steps"], 1)
                 if step["id"] == unresolved), None)
    if line is None:
        return None
    index, step = line
    prefix = f"풀이 {index}번째 줄"
    if step["state"] == "uncertain":
        return (f"{prefix}이 아직 ‘확인 필요’예요. 사진과 대조해 수정한 뒤 ‘사용’을 선택해 주세요. "
                "아래 줄에 다시 적었다면 원래 줄을 ‘지운 줄’로 바꾸고 제출해 주세요.")
    row = next((row for row in result["steps"] if row["step_id"] == unresolved), {})
    code = row.get("reason_code")
    if (code == "unsupported_variable"
            and observed["target_analysis"]["status"] not in ARITHMETIC_STATUSES | {
                RECOVERY_STATUS, FREQUENCY_PERCENTAGE_STATUS, "substitution", "rational_order",
            }):
        variable = observed["source"]["variable"] if observed["source"] else None
        if variable:
            return f"{prefix}에 다른 문자가 있어요. 같은 미지수라면 대소문자까지 ‘{variable}’로 맞춰 주세요."
    if code in {"invalid_syntax", "ambiguous_notation", "ambiguous_division", "word_setup_unreadable"}:
        return f"{prefix}의 수식을 읽기 어려워요. 괄호와 연산 기호를 확인하고, 생략한 곱셈은 × 또는 *로 적어 주세요."
    if neutral:
        return f"{prefix}의 입력을 확인하기 어려워요. 기호와 표기를 확인한 뒤 다시 제출해 주세요."
    if code in {"order_notation", "order_values", "inequality_notation", "frequency_step_notation", "unreadable_structured_step"}:
        return f"{prefix}을 확인해 주세요. {row['reason']}"
    return f"{prefix}의 수식을 자동으로 확인하기 어려워요. 숫자와 기호를 확인한 뒤 다시 제출해 주세요."


def _substitution_help(observed, action, *, additional=False):
    problem = observed["substitution"]
    verification = observed["verification"]
    bad_line = next((row for row in verification["steps"]
                     if row["step_id"] == verification["first_error_step_id"]), None)
    if action == "answer":
        return f"정답은 {problem.answer}예요. {problem.condition}을 식에 넣으면 {problem.substituted}이고, 이 식을 계산한 값이에요."
    if additional:
        return f"주어진 값을 넣으면 {problem.substituted}예요. 다음으로 어떤 연산을 먼저 할 수 있을까요?"
    if bad_line and bad_line["reason_code"] == "substitution_value_changed":
        return f"표시한 줄에서 문자에 넣은 값을 확인해 볼까요? 문제에서 {problem.condition}이에요. 음수나 분수는 괄호로 묶어 넣어 보세요."
    if bad_line:
        return "표시한 줄의 계산 순서와 부호를 살펴보세요. 대입한 식에서 괄호 안이나 곱셈·나눗셈부터 다시 계산해 볼까요?"
    if verification["valid_prefix_until_step_id"]:
        return "여기까지 적은 식을 확인했어요. 대입을 마친 식의 값까지 계산해 마지막 줄에 적어 볼까요?"
    return f"문제에서 {problem.condition}이에요. 식에서 각 문자가 나오는 자리에 그 값을 넣어 볼까요?"


def _order_help(observed, action, *, additional=False):
    problem, verification = observed["order"], observed["verification"]
    bad_line = next((row for row in verification["steps"]
                     if row["step_id"] == verification["first_error_step_id"]), None)
    if problem.type_code in NUMBER_ORDER_HELP:
        guide = NUMBER_ORDER_HELP[problem.type_code]
        if action == 'answer':
            unit = '개' if problem.type_code in INTEGER_COUNT_TYPES else ''
            return f'정답은 {problem.answer}{unit}예요. {guide}'
        if additional:
            if problem.type_code in INTEGER_COUNT_TYPES:
                return '범위에 들어가는 첫 정수와 마지막 정수를 찾아 보세요. 둘 다 셀 때 빼먹지 않으려면 어떻게 계산할까요?'
            return '먼저 기준 수와 차이를 각각 적어 보세요. 음수를 빼는 경우에는 어떤 덧셈으로 바꿀 수 있을까요?'
        return bad_line['reason'] if bad_line else guide
    if action == "answer":
        if problem.type_code == PAIR_TYPE:
            left, right = problem.values
            explanation = "두 수가 같은 값이에요." if problem.answer == "=" else "부등호의 벌어진 쪽을 더 큰 수에 두어요."
            return f"정답은 {left} {problem.answer} {right}예요. {explanation}"
        if problem.type_code == RANGE_TYPE:
            return f"정답은 {problem.answer}예요. 문장에서 주어진 양쪽 경계를 놓고, 경계값을 포함하는 곳에 등호를 붙여요."
        return f"요청한 순서대로 적으면 {problem.answer}이에요. 이웃한 수를 한 쌍씩 비교해 보세요."
    if additional:
        if problem.type_code == RANGE_TYPE:
            return "양쪽 경계를 따로 보세요. ‘이상·이하’에는 경계값이 포함되고 ‘초과·미만’에는 경계값이 포함되지 않아요."
        return "부호가 같은 두 수라면 절댓값을 비교해 보세요. 둘 다 음수일 때는 절댓값이 큰 수가 수직선에서 더 왼쪽이에요."
    if bad_line:
        return bad_line["reason"]
    if problem.type_code == RANGE_TYPE:
        return "아래쪽 경계와 위쪽 경계를 먼저 찾아보세요. 각 경계값 자체가 포함되는지도 문장에서 확인해 볼까요?"
    if problem.type_code == PAIR_TYPE:
        return "두 수의 부호부터 살펴보세요. 수직선에서 어느 수가 더 오른쪽에 놓이는지 생각해 볼까요?"
    direction = "작은" if problem.ascending else "큰"
    return f"{direction} 수부터 적는 문제예요. 아직 적지 않은 수 중 다음에 넣을 수를 한 번에 하나씩 골라 볼까요?"


def _recovery_help(observed, *, additional=False):
    verification = observed['verification']
    error = observed['evidence'].get('reason_code')
    last = next((row for row in reversed(verification['steps']) if not row.get('skipped')), {})
    if error == 'recovery_apply' or (not error and last.get('recovery_stage') == 'apply'):
        if additional:
            return '되찾은 식을 괄호로 묶고 원문에서 원래 해야 했던 연산을 적어 보세요. 뺄셈이라면 빼는 식의 각 항 부호도 확인해요.'
        return '되돌리는 단계는 맞았어요. 이제 문제에서 원래 하라고 한 덧셈이나 뺄셈을 적용해 볼까요?'
    if last.get('reason_code') == 'recovery_show_work' and not error:
        return '마지막 식의 값은 맞아요. 잘못된 연산을 어떻게 되돌렸는지 계산 과정도 적어 주세요.'
    if observed['recovery'].corrected_template is None:
        if additional:
            return '빈칸을 남기도록 양변에 같은 연산을 해 보세요. 빼는 식은 괄호로 묶고 각 항의 부호를 확인해요.'
        return '빈칸과 함께 있는 항을 어떻게 없앨 수 있을까요? 표시된 식을 보고 반대 연산을 확인해 보세요.'
    if additional:
        return '잘못 더했다면 빼서 되돌리고, 잘못 뺐다면 더해서 되돌려 보세요. 두 일차식의 문자항과 상수항을 각각 계산해요.'
    return '잘못 계산한 과정에서 어떤 연산을 했나요? 그 연산을 되돌려 먼저 빠진 식을 찾아보세요.'


def _transform_help(observed, *, additional=False):
    problem = observed['transform']
    verification = observed['verification']
    error = observed['evidence'].get('reason_code')
    last = next((row for row in reversed(verification['steps']) if not row.get('skipped')), {})
    if error == 'transform_solve' or (not error and last.get('reason_code') in {'transform_setup', 'transform_solve'}):
        if additional:
            return '남은 미지수의 항을 한쪽에 모아 보세요. 한쪽에서 더하거나 뺀 항을 반대쪽에도 같은 방식으로 계산해요.'
        return '첫 등식은 확인했어요. 표시된 줄에서 양변에 같은 연산을 했는지 살펴보세요.'
    if problem.type_code == TRANSPOSITION_TYPE:
        return ('양변의 같은 문자항을 한쪽으로 옮긴 뒤 문제에 적힌 형태와 항을 비교해 보세요.'
                if additional else '원래 등식의 문자항을 한쪽에 모으려면 양변에서 어떤 항을 빼야 할까요?')
    if problem.type_code == PROPORTIONAL_POINT_TYPE:
        return ('첫째 좌표를 x에 넣은 식과 둘째 좌표를 등호로 이어요. 대입한 등식을 적어 볼까요?'
                if additional else '점이 그래프에 있다면 첫째 좌표를 함수에 넣었을 때 어떤 값이 나와야 할까요?')
    if problem.type_code in INEQUALITY_TRANSFORM_TYPES:
        if problem.type_code == SHARED_RANGE_TYPE and not additional and not verification['steps']:
            return '미지수가 없는 부등식을 먼저 풀어서 해가 바뀌는 경계값을 찾아 볼까요?'
        return ('경계값을 x 자리에 모두 넣고 양변을 등호로 이어요. 그 식에 남은 문자는 무엇인가요?'
                if additional else '해의 범위가 바뀌는 경계에서는 부등식 양변의 값이 같아요. 그 경계를 확인해 볼까요?')
    if problem.type_code == LINEAR_FUNCTION_TYPE:
        label, value = problem.given
        if additional:
            return f'{label}의 자리에 {value}를 놓아 보세요. 어떤 문자에 대한 등식을 풀어야 할까요?'
        return f'문제에서 {label}의 값이 {value}예요. 그 값과 함수식을 등호로 이어 볼까요?'
    if problem.given:
        name, value = problem.given
        preceding, _ = guided_feedback.verified_hint_steps(verification)
        if problem.first_equation and (preceding or {}).get('reason_code') != 'transform_given':
            if error == 'transform_setup':
                return f'두 식에서 {name}의 해가 같아요. 먼저 {problem.first_equation}의 해를 확인해 보세요.'
            if additional or error == 'transform_first_error':
                return f'{problem.first_equation}에서 {name}을 혼자 남기려면 양변에 어떤 같은 연산을 할까요?'
            return f'상수가 들어 있지 않은 식 {problem.first_equation}부터 풀어 볼까요?'
        if additional:
            return f'{name}이 들어 있는 자리를 모두 찾아 ({value})로 바꿔 보세요. 구하려는 문자 {problem.variable}는 남겨 두세요.'
        return f'주어진 해 {name}={value}를 원래 식의 어느 자리에 넣어야 할까요? 대입한 등식을 적어 보세요.'
    if additional:
        return '왼쪽 비의 앞 항과 오른쪽 비의 뒤 항을 곱해요. 나머지 두 항의 곱도 구해서 두 식을 등호로 이어 보세요.'
    return '비례식에서 내항끼리, 외항끼리 곱한 값은 같아요. 어떤 항끼리 곱해야 하는지 첫 줄을 확인해 보세요.'


def _inequality_help(observed, *, additional=False):
    problem = observed['inequality']
    preceding, error = guided_feedback.verified_hint_steps(observed['verification'])
    code = error['reason_code'] if error else None
    before = read_inequality_step(preceding['text'], problem.variable) if preceding else problem.original
    left, right = before.left, before.right
    if code == 'inequality_direction':
        after = read_inequality_step(error['text'], problem.variable)
        if before.coefficient * after.coefficient < 0 and before.boundary == after.boundary and (
                left.coefficient * after.left.coefficient < 0 or right.coefficient * after.right.coefficient < 0):
            if additional:
                return '양변에 같은 음수를 곱하거나 나누면 수의 순서가 뒤집혀요. 이 줄의 부등호를 반대 방향으로 써 볼까요?'
            return '표시된 줄에서 양변을 음수로 곱하거나 나눌 때 부등호가 어느 방향을 가리켜야 할까요?'
        return '표시된 줄과 바로 앞 식에 같은 수를 넣어 비교해 보세요. 두 식에서 같은 쪽의 값들이 해가 되나요?'
    if code == 'inequality_boundary':
        after = read_inequality_step(error['text'], problem.variable)
        if left.coefficient and right.coefficient:
            if not after.left.coefficient and after.right.coefficient != right.coefficient - left.coefficient:
                left_term = _linear_text(left.coefficient, 0, problem.variable)
                right_term = _linear_text(right.coefficient, 0, problem.variable)
                return f'문자를 오른쪽에 모으려면 양변에서 {left_term}를 빼요. 오른쪽의 {right_term}에서 {left_term}를 빼면 몇 {problem.variable}가 남을까요?'
            if not after.right.coefficient and after.left.coefficient != left.coefficient - right.coefficient:
                left_term = _linear_text(left.coefficient, 0, problem.variable)
                right_term = _linear_text(right.coefficient, 0, problem.variable)
                return f'문자를 왼쪽에 모으려면 양변에서 {right_term}를 빼요. 왼쪽의 {left_term}에서 {right_term}를 빼면 몇 {problem.variable}가 남을까요?'
        for label, old_side, new_side, old_other, new_other in (
            ('왼쪽', left, after.left, right, after.right),
            ('오른쪽', right, after.right, left, after.left),
        ):
            if (old_other.coefficient, old_other.constant) != (new_other.coefficient, new_other.constant):
                continue
            if old_side.coefficient - new_side.coefficient == new_side.constant - old_side.constant:
                return f'{label}에서 문자항과 상수항이 함께 달라졌어요. 숫자를 바꾸어 적을 때 {problem.variable}가 붙은 항에 문자도 그대로 남겼는지 확인해 볼까요?'
        return ('문자항을 한쪽, 상수항을 다른 쪽에 모은 식에서 양쪽이 같아지는 값을 다시 구해 보세요.' if additional else
                '표시된 줄에서 경계값이 달라졌어요. 양변에 같은 계산을 했는지 확인해 볼까요?')
    if code == 'inequality_inclusion':
        return ('양변이 같아지는 값을 원래 부등식에 대입해 보세요. 그때 등호가 허용되는지 확인해 볼까요?' if additional else
                '표시된 줄에서 부등호에 붙은 등호가 바뀌었어요. 경계값이 원래 부등식도 만족하는지 확인해 보세요.')
    if error:
        return error['reason']
    if not additional and not preceding:
        if '/' in problem.expression or re.search(r'\.\d+', problem.expression):
            return '분모나 소수 자릿수를 확인해 보세요. 양변에 어떤 양수를 곱하면 계산을 정수로 시작할 수 있을까요?'
        if '(' in problem.expression:
            return '먼저 괄호 앞의 수를 안쪽의 각 항에 곱해 보세요. 그다음 문자항을 한쪽에 모아 볼까요?'
        return '문자항을 한쪽에 모으려면 양변에서 어떤 항을 빼거나 더하면 될까요?'
    if left.coefficient and right.coefficient:
        return '아직 양변에 문자항이 있어요. 어느 쪽에 모을지 먼저 정하고, 양변에 어떤 같은 계산을 할지 골라 볼까요?'
    side = 0 if left.coefficient else 1
    term, other = (left, right) if side == 0 else (right, left)
    if term.constant:
        return _constant_removal_hint(term.constant, other.constant, side, show_calculation=additional)
    if term.coefficient == 1:
        return '문자는 이미 한쪽에 있어요. 반대쪽 수를 계산해 다음 줄에 정리해 볼까요?'
    sign = '양수' if term.coefficient > 0 else '음수'
    label = '왼쪽' if side == 0 else '오른쪽'
    return f'{label} 문자항의 계수는 {sign} {term.coefficient}예요. 그 계수로 양변을 나누면 부등호의 방향은 어떻게 될까요?'


def _verified_type_hint(observed, action, *, explicit_more_help=False):
    """선택된 행동에 맞는 유형별 문구를 만들고 도움 이력은 정책에서 처리한다."""
    if not (observed['tool_supported'] or (action == 'answer' and observed['problem_supported'])):
        return None
    verification = observed['verification']
    if graph := observed['graph']:
        return graph_help(graph, verification, action)
    if table := observed['table']:
        return table.help(verification, action)
    if problem := observed['number_theory'] or observed['structured_reasoning']:
        return problem.help(verification, action)
    if observed['order']:
        return _order_help(observed, action, additional=explicit_more_help)
    if observed['substitution']:
        return _substitution_help(observed, action, additional=explicit_more_help)
    additional = action == 'scaffold'
    if observed['recovery']:
        return _recovery_help(observed, additional=additional)
    if observed['transform']:
        return _transform_help(observed, additional=additional)
    if observed['inequality']:
        return _inequality_help(observed, additional=additional)
    return None


def _verified_concept_explanation(observed):
    if not observed['problem_supported']:
        return None
    question = observed['student_text']
    if observed['graph']:
        return graph_follow_up(observed['graph'], question)
    word = observed['word_problem']
    if (word and not isinstance(word, ConsecutiveSum) and observed['tool_supported']
            and observed['verification']['reason_code'].startswith('word_setup_')
            and re.search(r'어느|어떤|무엇', question)
            and re.search(r'빼' if word.difference < 0 else r'더하|더해', question)
            and set(re.findall(r'\d+', question)) <= {str(abs(word.difference))}):
        return additional_scaffold(observed)
    same_amount = re.search(r'같은\s*(?:0이\s*아닌\s*)?(?:수|값|항)', question)
    multiplies = re.search(r'나누|나눠|곱[하해]', question)
    adds = (same_amount or re.search(r'(?:문자|상수)항', question)) and re.search(r'빼|더[하해]|이항', question)
    if observed['inequality']:
        if re.search(r'왜|이유', question) and re.search(r'(?:경계|끝점).{0,24}(?:포함|넣|빠지|빼|들어가)', question):
            return ('경계값을 넣으면 부등식의 양변이 같아져요. '
                    '부등호에 등호가 붙어 있으면 두 값이 같은 경우도 허용하고, 등호가 없으면 그 값은 범위에서 빠져요.')
        if (same_amount and multiplies) or re.search(r'(?:부등호|순서|방향).{0,10}(?:바뀌|바꾸|뒤집)', question):
            return ('같은 양수로 곱하거나 나누면 수직선에서 두 값의 순서가 그대로예요. '
                    '같은 음수로 곱하거나 나누면 양수 배를 한 다음 원점을 기준으로 대칭시킨 셈이라 순서가 뒤집혀요.')
        if adds:
            return '양변에서 같은 항을 빼거나 같은 항을 더하면 두 식의 차가 그대로라서 대소 관계도 유지돼요.'
    if observed['target_analysis']['status'] == 'single_equation':
        source = observed['source']
        if (re.search(r'왜|이유', question) and re.search(r'전개|괄호를\s*풀', question)
                and not re.search(r'[\d=]|틀렸|틀린|잘못|오류', question)
                and any(guided_feedback.distribution_product(side, source['variable'])
                        for side in source['equation'].split('='))):
            return ('분배법칙으로 괄호를 풀면 식의 값은 그대로이고, 같은 문자항과 상수항을 찾기 쉬워요. '
                    '등식이 유지되는 다른 연산부터 해도 같은 해를 얻어요.')
        if same_amount and multiplies:
            return ('등식 양변을 같은 0이 아닌 수로 곱하거나 나누면 양쪽 값이 계속 같아요. '
                    '반대 연산으로 원래 등식으로 돌아갈 수도 있어서 해가 그대로예요.')
        if adds:
            return '등식의 양변에서 같은 항을 빼거나 같은 항을 더해도 양쪽 값은 여전히 같아요.'
    return None


def _policy(turn):
    request, previous, observed = turn["request"], turn["state"], turn["observation"]
    state = deepcopy(previous)
    verification = observed["verification"]
    intent = request['intent']
    active = [step for step in observed["steps"] if step["state"] != "deleted" and step["text"].strip()]
    needs_selection = observed["target_analysis"]["status"] == "selection_required"
    mode = turn["problem"].get("attempt_mode", "practice")
    assessment = mode in {"independent", "review"}
    student_text = observed['student_text']
    question_only_submission = (intent == 'submit' and not assessment and not active
                                and bool(_SUBMITTED_QUESTION.search(student_text)))
    submitted_work = intent == 'submit' and not question_only_submission
    explicit_question = intent in {'hint', 'more_help'} and bool(
        _HELP_QUESTION.search(student_text) or re.search(r'궁금|(?:어느|어떤)\s+.+모르겠', student_text))
    concept_help_requested = question_only_submission or explicit_question
    has_work = bool(active or (student_text and not (concept_help_requested or observed['help_comment'])))
    new_attempt = (submitted_work and has_work and not needs_selection
                   and observed["fingerprint"] != state.get("last_work_fingerprint"))
    if new_attempt:
        state["attempts"] += 1
        state["last_work_fingerprint"] = observed["fingerprint"]
    if not question_only_submission and (request.get("steps") or submitted_work):
        state["last_steps"] = deepcopy(observed["steps"])
        state["last_student_text"] = observed["student_text"]
    requires_submission = assessment or bool(turn['problem'].get('learning_context'))
    verified_complete = (observed["tool_supported"] and verification["judgement"] == "correct"
                         and verification["completion"] == "complete")
    completed = verified_complete and (not requires_submission or request["intent"] == "submit")
    state["solved"] = previous["solved"] if question_only_submission else completed
    state["independent_verified"] = False
    response_source = "policy"
    grounded = observed['tool_supported'] or (intent == 'answer' and observed['problem_supported'])
    expression = grounded and observed['target_analysis']['status'] == 'linear_expression'
    recovery = grounded and observed['recovery'] is not None
    transform = grounded and observed['transform'] is not None
    inequality = observed['inequality'] if grounded else None
    graph = observed['graph'] if grounded else None
    table = observed['table'] if grounded else None
    number_theory = observed['number_theory'] if grounded else None
    structured = observed['structured_reasoning'] if grounded else None
    numeric = grounded and observed['target_analysis']['status'] in ARITHMETIC_STATUSES
    word_problem = grounded and observed['target_analysis']['status'] == 'word_problem'
    number_problem = observed['number_problem'] if grounded else None
    visual = turn['problem'].get('visual_context')
    correction = number_problem is not None and number_problem.type_code == CORRECTION_TYPE
    consecutive = observed["word_problem"] if isinstance(observed["word_problem"], ConsecutiveSum) else None
    fresh_follow_up = False
    target_confirmation_needed = (not observed['problem_confirmed']
                                  and (intent == 'answer' or turn['problem'].get('input_kind') == 'photo'
                                       or turn['problem'].get('needs_confirmation')))
    if needs_selection:
        # 여러 문항의 풀이를 한 문제의 연속 과정으로 추측하거나 첫 문제를 대신 고르지 않는다.
        action, reason, needs_model = "select_target", "multiple_subquestions", False
        message = observed["target_analysis"]["message"] or "여러 소문항이 있어요. 이번에 풀 소문항 하나를 먼저 선택해 주세요."
    elif target_confirmation_needed:
        action, reason, needs_model = 'ask_confirmation', 'unconfirmed_input', False
        message = '확인한 문제 조건을 검토한 뒤 다시 제출해 주세요.'
    elif (verification['action'] == 'ask_confirmation' and not concept_help_requested
          and not (intent == 'answer' and observed['problem_supported'])):
        action, reason = "ask_confirmation", "unconfirmed_input"
        message = _input_check_message(observed, neutral=assessment) or '풀이 기호를 확인한 뒤 다시 제출해 주세요.'
        needs_model = False
    elif observed['visual_question'] or (visual and not observed['problem_supported'] and not visual['confirmed_conditions']):
        action, reason, needs_model = 'ask_confirmation', 'visual_conditions_missing', False
        message = observed['visual_question'] or visual_confirmation_question(visual)
    elif request["intent"] == "answer":
        action, reason, message, needs_model = "answer", "explicit_answer_request", "", True
        if consecutive is not None and word_problem:
            equation = consecutive.equation(0, "x")
            numbers = ", ".join(map(str, consecutive.numbers))
            answer = ", ".join(map(str, consecutive.answer))
            message = f"가장 작은 수를 x로 두면 {equation}이에요. 이 식에서 x={consecutive.numbers[0]}이고, 연속하는 수는 {numbers}예요. 문제에서 묻는 답은 {answer}예요."
            needs_model, response_source = False, "verified_answer"
        elif word_problem:
            message = f"문장의 관계를 식으로 쓰면 {observed['source']['equation']}이에요. " + _verified_answer(observed)
            needs_model, response_source = False, "verified_answer"
        elif (not table and turn['problem'].get('input_kind') == 'photo' and observed['solution'] is not None
              and observed['target_analysis']['status'] == 'single_equation'):
            message = _verified_answer(observed)
            needs_model, response_source = False, 'verified_answer'
        elif inequality:
            step = inequality.original
            isolated = _linear_text(step.coefficient, 0, inequality.variable)
            direction = '부등호의 방향을 바꿔요' if step.coefficient < 0 else '부등호의 방향을 유지해요'
            message = (f"문자항과 상수항을 나누어 모으면 {isolated} {step.original_relation} {-step.constant}이에요. "
                       f"양변을 {step.coefficient}(으)로 나누면 {direction}. "
                       f"따라서 해는 {inequality.variable} {step.relation} {step.boundary}예요.")
            needs_model, response_source = False, 'verified_answer'
        elif transform:
            problem = observed['transform']
            operation = ('해의 경계값을 대입해 양변을 등호로 연결하면' if problem.type_code in INEQUALITY_TRANSFORM_TYPES else
                         '점의 좌표를 함수식에 대입하면' if problem.type_code == PROPORTIONAL_POINT_TYPE else
                         '정리한 등식에 원래 방정식의 해를 대입하면' if problem.type_code == TRANSPOSITION_TYPE else
                         '주어진 함숫값을 넣으면' if problem.type_code == LINEAR_FUNCTION_TYPE else
                         '주어진 해를 대입하면' if problem.given else '내항과 외항의 곱을 등식으로 쓰면')
            message = f"{operation} {problem.equation}이에요. 이 등식을 풀면 {problem.variable}={problem.answer}예요."
            if problem.type_code in INEQUALITY_TRANSFORM_TYPES:
                message += ' 이 값을 원래 부등식에 넣으면 경계값과 해의 범위가 일치해요.'
            elif problem.type_code == TRANSPOSITION_TYPE:
                name, value = problem.given
                message = f'원래 방정식의 해는 {name}={value}예요. ' + message
            elif problem.first_equation:
                name, value = problem.given
                message = f"먼저 {problem.first_equation}을 풀면 공통인 해는 {name}={value}예요. " + message.replace('주어진 해를', '이 해를', 1)
            if problem.divisors:
                message += " 이 값을 넣었을 때 두 비에서 나누는 수도 모두 0이 아니에요."
            needs_model, response_source = False, "verified_answer"
        elif recovery:
            problem = observed['recovery']
            recovered = _linear_text(*problem.recovered, problem.variable)
            answer = _linear_text(*problem.answer, problem.variable)
            message = f"주어진 등식 {problem.equation}에서 빈칸에 들어갈 식은 {recovered}예요."
            if problem.corrected_template:
                calculation = problem.corrected_template.replace('□', f'({recovered})')
                message += f" 원래 요구한 연산을 하면 {calculation}={answer}예요."
            needs_model, response_source = False, "verified_answer"
        elif number_theory or structured:
            message = (number_theory or structured).help(verification, action)
            needs_model, response_source = False, "verified_answer"
        elif number_problem:
            if correction:
                message = (f"잘못 계산한 식은 {observed['source']['equation']}이고, 처음 수는 {observed['solution']}이에요. "
                           f"그 수에 ({number_problem.adjustment})를 더하면 바르게 계산한 답은 {number_problem.answer}예요.")
            else:
                message = _verified_answer(observed)
            needs_model, response_source = False, "verified_answer"
    elif intent == 'submit' and (observed.get('answer_format') or {}).get('required'):
        action, reason, message = 'retry', FRACTION_REASON, FRACTION_MESSAGE
        needs_model, response_source = False, 'answer_format_policy'
    elif request["intent"] == "submit" and verification["judgement"] == "incorrect":
        # Preserve verification/line evidence without generating or counting a hint.
        action, reason, needs_model = "retry", "incorrect_work_without_hint", False
        message = "다시 확인할 풀이가 있어요."
    elif assessment and request["intent"] == "submit":
        # 독립·복습 평가는 도움을 요청하기 전까지 모델이나 자동 힌트를 호출하지 않는다.
        needs_model = False
        if completed:
            action, reason = "complete", "verified_assessment_work"
            message = "지원 범위에서 현재 문제의 풀이와 답을 확인했어요."
        elif verification["judgement"] == "incorrect":
            action, reason = "retry", "assessment_retry_without_hint"
            message = "다시 확인할 풀이가 있어요. 도움 없이 다시 시도하거나 필요한 도움을 요청할 수 있어요."
        elif observed["tool_supported"] and verification["judgement"] == "correct":
            action, reason = "continue", "assessment_incomplete_without_hint"
            message = ("답은 맞아요. 답을 구한 식이나 근거를 함께 적어 주세요."
                       if verification['reason_code'] == step_verifier.ASSESSMENT_REASONING_REQUIRED
                       else "여기까지 입력한 풀이를 확인했어요. 마지막 답까지 작성해 주세요.")
        else:
            action, reason = "undetermined", "assessment_not_verified"
            message = (_input_check_message(observed, neutral=True)
                       or "이 문제는 자동 판정 범위 밖이라 이번 독립 수행은 판정을 보류했어요.")
    elif requires_submission and verified_complete and request['intent'] != 'submit' and not concept_help_requested:
        action, reason, needs_model = "request_attempt", "assessment_requires_submission", False
        message = "입력한 풀이를 제출해 주세요. 제출한 풀이를 확인한 뒤 다음으로 이어갈 수 있어요."
    elif completed and not concept_help_requested:
        action, reason, needs_model = "complete", "verified_current_work", False
        message = ("입력한 풀이가 원래 식과 같은 값을 유지했고, 문자항과 상수항을 정리했어요."
                   if expression else "입력한 활성 풀이와 마지막 답이 확인한 등식의 해를 유지해요. 다른 문제를 도움 없이 푸는 독립 확인은 별도로 진행해요.")
        if word_problem:
            message = "문장의 조건을 담은 식과 마지막 답을 모두 확인했어요."
        elif recovery:
            message = "주어진 조건을 되돌리는 과정과 마지막 식을 확인했어요."
        elif transform:
            message = "주어진 조건을 등식으로 옮긴 과정과 마지막 해를 확인했어요."
        elif inequality:
            message = "입력한 풀이와 마지막 답이 원래 부등식과 같은 해의 범위를 유지해요."
        elif graph:
            message = '문제에서 요구한 값과 입력한 풀이를 확인했어요.'
        elif table:
            message = '표의 도수와 상대도수의 관계를 이용한 풀이와 답을 확인했어요.'
        elif number_theory:
            message = '주어진 자연수와 입력한 풀이를 확인했어요.'
        elif structured:
            message = '문제에서 요구한 답과 적어 준 계산을 확인했어요.'
        elif number_problem:
            message = ("처음 수를 구한 식과 바르게 계산한 최종 답을 확인했어요." if correction
                       else "빈칸에 넣은 수가 원래 등식을 만족해요.")
        elif numeric or observed['substitution']:
            message = "계산한 줄과 마지막 답이 원래 식의 값과 같아요."
        elif observed['order']:
            message = "문제에서 요구한 수의 비교와 답을 확인했어요."
        state.update(help_level=0, needs_independent_check=True)
    elif (request["intent"] == "submit" and not concept_help_requested
          and observed["tool_supported"] and verification["judgement"] == "correct" and active):
        # Confirming correct work is not a request for the next mathematical operation.
        # Do not call the model, show a scaffold, or mark this submission as assisted.
        action, reason, needs_model = "continue", "correct_work_without_hint", False
        message = "여기까지 입력한 풀이가 맞아요. 다음 풀이를 입력해 주세요."
        state.update(consecutive_errors=0, last_error_signature=None)
    elif concept_help_requested:
        repeated_question = any(
            (event.get('response') or {}).get('reason') in _FOLLOW_UP_REASONS
            and student_text.split() == (event.get('request') or event).get('student_text', '').split()
            for event in _events_for_work(turn)
        )
        if repeated_question:
            action, reason, needs_model = 'request_attempt', 'scaffold_already_shown', False
            message = REQUEST_ATTEMPT_MESSAGE
        else:
            action, reason, needs_model, message = 'scaffold', 'student_follow_up', True, ''
            fresh_follow_up = True
            if explanation := _verified_concept_explanation(observed):
                message = explanation
                if graph and not verified_complete:
                    progress = slope_progress(graph, verification) if graph.type_code == SLOPE_TYPE else None
                    if hint := graph_help(graph, verification, action, progress=progress):
                        message = f'{explanation} {hint}'
                reason, response_source, needs_model = 'verified_concept_follow_up', 'verified_scaffold', False
    elif request["intent"] == "more_help":
        # 유형별 첫 힌트보다 학생의 추가 도움 요청을 먼저 반영한다.
        action, reason = "scaffold", "additional_help_requested"
        message = _verified_type_hint(observed, action, explicit_more_help=True)
        if message is None:
            message = _verified_scaffold(observed) or additional_scaffold(observed)
        needs_model = message is None
        if not needs_model:
            reason, response_source = "verified_one_step_scaffold", "verified_scaffold"
    elif correction and verification["reason_code"].startswith("word_setup_"):
        action, reason, needs_model = "retry", verification["reason_code"], False
        message = "잘못 계산한 식을 첫 줄에 적어 주세요."
        if request["intent"] != "submit" or verification["judgement"] == "incorrect":
            action, response_source = "error_hint", "verified_error_hint"
            message += "처음 수에 실제로 더하거나 뺀 수와 그 결과를 확인해 볼까요?"
    elif word_problem and (verification["reason_code"].startswith("word_setup_") or verification["completion"] == "no_work"):
        reason = verification["reason_code"]
        incorrect = verification["judgement"] == "incorrect"
        give_hint = request["intent"] != "submit" or incorrect
        action, message, needs_model = "retry", _word_setup_help(verification, observed["word_problem"], give_hint=give_hint), False
        if give_hint:
            action = "error_hint" if incorrect else "first_hint"
            response_source = "verified_" + action
    elif verification["reason_code"] in {"word_answer_required", "word_answer_mismatch"}:
        reason = verification["reason_code"]
        action, response_source = "scaffold", "verified_scaffold"
        message = "세운 식을 확인했어요. 미지수가 나타내는 수를 확인한 뒤, 문제에서 묻는 수를 마지막 줄에 적어 주세요."
        if correction:
            message = additional_scaffold(observed) or message
        needs_model = False
    elif request["intent"] == "submit" and verification["action"] == "unsupported" and has_work:
        # 풀이를 자동 확인할 수 없으면 저장 사실을 알리고 도움 요청은 학생에게 맡긴다.
        action, reason, needs_model = "undetermined", "submitted_work_not_verified", False
        detail = _input_check_message(observed) or {
            "variable_denominator": "원래 식의 분모에 문자가 있어 현재 자동 채점할 수 없어요.",
            "unsupported_observation": "입력한 풀이 표현을 현재 자동 채점으로 확인하기 어려워요.",
        }.get(verification["reason_code"], "이 문제는 현재 자동 채점 범위 밖이에요.")
        message = detail + " 이번 풀이의 판정은 보류했어요."
    elif verification["judgement"] == "incorrect":
        stage_error = recovery or transform or inequality or graph or table or number_theory or structured
        signature = (observed['evidence'].get('reason_code') if stage_error else None) or str(
            observed['evidence'].get('target_side', 'unknown'))
        if new_attempt:
            state["consecutive_errors"] = state["consecutive_errors"] + 1 if signature == state.get("last_error_signature") else 1
            state["last_error_signature"] = signature
        repeated = state["consecutive_errors"] >= 2
        action, reason, message, needs_model = error_help_action(repeated), "verified_error", "", True
    elif verification["judgement"] == "correct" and active:
        action, reason, message, needs_model = "next_step", "correct_incomplete_work", "", True
        state.update(consecutive_errors=0, last_error_signature=None)
    else:
        action = initial_help_action(bool(active or observed["student_text"]))
        reason, message, needs_model = ("no_work" if action == "first_hint" else "model_guidance_without_tool_proof"), "", True
    use_work_scaffold = needs_model and not fresh_follow_up
    if use_work_scaffold and (type_hint := _verified_type_hint(observed, action)) is not None:
        message = type_hint
        response_source, needs_model = 'verified_' + action, False
    elif use_work_scaffold and numeric:
        message, response_source = _arithmetic_help(observed, action)
        needs_model = False
    elif use_work_scaffold and expression:
        message, response_source = _expression_help(observed, action)
        needs_model = False
    elif use_work_scaffold and number_problem:
        if correction and not active:
            message = "처음 수를 문자로 두고, 실제로 잘못 계산한 과정을 등식으로 적어 볼까요?"
        elif not active:
            message = "빈칸을 문자로 두고, 문자 없이 계산할 수 있는 항부터 정리해 볼까요?"
        else:
            message = "양변에 같은 계산을 했는지 확인해 보세요. 미지수를 혼자 남기려면 어떤 연산을 할까요?"
        needs_model, response_source = False, "verified_error_hint" if verification["judgement"] == "incorrect" else "verified_scaffold"
    elif (use_work_scaffold and action == 'answer' and turn['problem'].get('input_kind') == 'photo'
          and observed['target_analysis']['status'] == 'single_equation' and observed['solution'] is not None):
        message = _verified_answer(observed)
        needs_model, response_source = False, 'verified_answer'
    elif use_work_scaffold and action == "first_hint":
        verified_hint = _verified_first_hint(observed)
        if verified_hint is not None:
            message, needs_model = verified_hint, False
            response_source = "verified_first_hint"
    elif use_work_scaffold and action in {"error_hint", "scaffold"} and verification["judgement"] == "incorrect":
        verified_hint = _verified_error_hint(observed, show_calculation=action == "scaffold")
        if verified_hint is not None:
            message, needs_model = verified_hint, False
            response_source = "verified_error_hint"
    if needs_model and word_problem and not fresh_follow_up:
        message = ("표시된 줄이 그 앞의 식과 같은 해를 갖는지, 양변에 한 계산을 확인해 보세요."
                   if verification["judgement"] == "incorrect" else
                   "세운 식은 문장의 조건과 맞아요. 양변에 같은 계산을 해서 문자를 혼자 남겨 보세요.")
        needs_model, response_source = False, "verified_scaffold"
    if needs_model and request["intent"] == "more_help" and observed["tool_supported"] and not fresh_follow_up:
        message = _replacement_hint(observed)
        needs_model, response_source, reason = False, 'verified_scaffold', 'verified_one_step_scaffold'
    help_plan = turn.get('help_plan')
    # A finer model hint is appropriate when the text policy already needs a model.
    # Preserve verified explanations, assessment decisions, and explicit questions.
    progressive = bool(help_plan and help_plan['step'] > 1 and intent in {'hint', 'more_help'}
                       and not assessment and not concept_help_requested
                       and not observed['problem_supported'] and not observed['tool_supported']
                       and needs_model and action in HINT_ACTIONS)
    if action in HINT_ACTIONS and not concept_help_requested and not new_attempt and not progressive:
        prior_responses = (event.get('response') or {} for event in _events_for_work(turn))
        if any(prior.get('action') in HINT_ACTIONS and prior.get('reason') not in _FOLLOW_UP_REASONS
               and (prior['action'] == 'scaffold' or action != 'scaffold' or (message and prior.get('message') == message))
               for prior in prior_responses):
            action, response_source, reason = "request_attempt", "policy", "scaffold_already_shown"
            message, needs_model = REQUEST_ATTEMPT_MESSAGE, False
    if action == "answer" and needs_model and observed["solution"] is None:
        action, reason = "scaffold", "answer_not_verified"
    if progressive:
        action, reason, response_source, needs_model = 'scaffold', 'progressive_help', 'model', True
        message = ''
    history = []
    for event in turn["events"][-6:]:
        response = event.get("response") or {}
        event_request = event.get("request") or {}
        history.append({"student_text": str(event.get("student_text", event_request.get("student_text", "")))[:1500],
                        "action": response.get("action"), "message": str(response.get("message", ""))[:2000]})
    # 수정된 풀이가 확인됐으면 예전 오답 문구를 모델에 다시 주지 않는다.
    # 과거 도움 이력은 상태에 남기되 현재 정오 판단의 근거는 새 풀이로 한정한다.
    if action == "next_step" or fresh_follow_up:
        history = [{"action": item["action"], "status": "historical_help_not_current_work"} for item in history]
    elif action == "answer":
        # 이전 소크라테스식 힌트의 문체가 명시적인 해설 요청을 덮어쓰지 않도록 분리한다.
        history = []
    if not has_work:
        work_status = 'not_submitted'
    elif verification['action'] == 'ask_confirmation':
        work_status = 'needs_confirmation'
    elif observed['tool_supported'] and verification['judgement'] == 'correct':
        work_status = 'verified_correct_complete' if verified_complete else 'verified_correct_incomplete'
    elif observed['tool_supported'] and verification['judgement'] == 'incorrect':
        work_status = 'verified_incorrect'
    else:
        work_status = 'unverified'
    context = {
        "selected_action": action, "reason": reason,
        "current_work_status": work_status,
        "problem_evidence": {'confirmed': observed['problem_confirmed'], 'verified_target': observed['problem_supported']},
        "student_text": observed["student_text"] if action != 'answer' else '',
        "steps": observed["steps"] if action != 'answer' else [],
        "verification": verification if action != 'answer' else {},
        "error_evidence": observed["evidence"] if action != 'answer' else {},
        "tool_supported": observed["tool_supported"],
        "attempt_mode": mode,
        "learning_state": {key: state.get(key) for key in (
            "attempts", "help_level", "hint_count", "answer_revealed", "assisted",
            "goal_concept", "goal_concept_source", "goal_concept_is_provisional",
        )},
        "recent_dialogue": history,
    }
    if needs_model and help_plan and intent in {'hint', 'more_help'} and not concept_help_requested:
        context.update(help_context(help_plan))
    if needs_model and observed['tool_supported'] and action != 'answer':
        preceding, first_error = guided_feedback.verified_hint_steps(verification)
        if preceding or first_error:
            context["verified_work_reference"] = {"last_correct_step": preceding, "first_error_step": first_error}
        if action == 'next_step' and preceding and observed['target_analysis']['status'] == 'single_equation':
            preceding_equation, _ = step_verifier.split_linear_work(preceding['text'])
            context['grounded_next_operation'] = equation_step(preceding_equation, observed['source']['variable'])
    if observed['problem_supported'] and observed["target_analysis"]["status"] == "single_equation":
        context["normalized_target_text"] = observed["target_analysis"]["normalized_text"]
    if action == "next_step":
        context["historical_error_status"] = "superseded_by_current_verified_work"
    # 정답 공개를 요청했을 때만 입력에서 직접 계산한 해를 모델의 해설 근거로 제공한다.
    if action == "answer" and needs_model:
        context["verified_solution"] = {"variable": observed["source"]["variable"], "value": str(observed["solution"])}
        context["required_output"] = "final_answer_first_then_worked_explanation_and_check"
    return {"state": state, "context": context, "needs_model": needs_model, "submitted_work": submitted_work,
            "response": {"action": action, "reason": reason,
                         "policy_version": POLICY_VERSION,
                         "message": message, "verification": verification,
                         "tool_supported": observed["tool_supported"], "evidence": observed["evidence"],
                         "target_analysis": observed["target_analysis"],
                         "model": None, "usage": {}, "source": response_source}}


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


def _verified_answer(observed):
    variable = observed["source"]["variable"]
    (left, constant), (right, other) = guided_feedback._sides(observed["source"]["equation"], variable)
    coefficient, result = left - right, other - constant
    solution = observed["solution"]
    collected = _linear_text(coefficient, 0, variable) + "=" + str(result)
    message = f"정답은 {variable}={solution}이에요. 문자항을 왼쪽에, 상수항을 오른쪽에 모으면 {collected}"
    if coefficient == 1:
        message += "이에요."
    else:
        message += f"이고, 양변을 {coefficient}로 나누면 이 답을 얻어요."
    return message + f" 원래 식에 대입하면 양변은 모두 {left * solution + constant}이에요."


_UNCONFIRMED_WORK_PROMPT = "막힌 부분이나 지금까지 계산한 한 줄을 적어 볼까요?"
_ANSWER_NOT_VERIFIED = "이 문제의 답은 아직 확인하지 못했어요."


def _replacement_hint(observed):
    """모델 문장을 보내지 못할 때 확인된 풀이에서 이어갈 계산을 고른다."""
    result, source = observed["verification"], observed["source"]
    if not observed["tool_supported"] or source is None or result["action"] == "ask_confirmation":
        return _UNCONFIRMED_WORK_PROMPT
    if observed['inequality'] and result['completion'] != 'complete':
        return _inequality_help(observed, additional=True)
    side = None
    if (result["judgement"] == "incorrect" and observed["solution"] is not None
            and not result["reason_code"].startswith("word_")):
        if hint := _verified_error_hint(observed, show_calculation=False):
            return hint
        side = observed["evidence"].get("target_side")
    if hint := additional_scaffold(observed):
        return hint
    if observed["solution"] is None or result["completion"] == "complete":
        return _UNCONFIRMED_WORK_PROMPT
    preceding, _ = guided_feedback.verified_hint_steps(result)
    current = preceding["text"] if preceding else source["equation"]
    variable = source["variable"]
    sides = current.replace("＝", "=").split("=")
    if side in {"lhs", "rhs"}:
        index, label = (0, "왼쪽") if side == "lhs" else (1, "오른쪽")
        if product := guided_feedback.distribution_product(sides[index], variable):
            factor, _ = product
            return f"표시된 줄의 {label}을 다시 볼까요? 괄호 앞의 {factor}를 안쪽의 각 항에 곱해 보세요."
        return f"표시된 줄의 {label} 식이 앞 식과 같은 의미인지 확인해 볼까요?"
    for expression in sides:
        if product := guided_feedback.distribution_product(expression, variable):
            factor, _ = product
            return f"‘{expression}’에서 괄호 앞의 {factor}를 안쪽의 각 항에 곱해 볼까요?"
    return equation_step(current, variable)


def _without_checked_student_quote(text, observed):
    """오답 첫 줄을 그대로 인용해 확인을 요청한 문장만 수식 주장 검사에서 뺀다."""
    result, source = observed["verification"], observed["source"]
    first_error = result.get("first_error_step_id")
    if not observed["tool_supported"] or source is None or first_error is None:
        return text
    row = next((row for row in result["steps"] if row["step_id"] == first_error), None)
    if row is None or row["state"] != "active" or row["judgement"] != "incorrect":
        return text
    variable = source["variable"]
    try:
        original = step_verifier._tokens(row["text"], variable)
    except ValueError:
        return text

    def remove_quote(match):
        try:
            equation = match["equation"]
            quoted = step_verifier._tokens(equation, variable)
            if quoted == original and not step_verifier._equation(equation, variable)["complete"]:
                return ""
        except ValueError:
            pass
        return match[0]

    # 인용 밖의 문장과 등식은 그대로 두어 뒤에 붙인 새 주장과 답 공개도 검사한다.
    return re.sub(r"(?m)^[ \t]*(?:현재 식|학생이 적은 식)\s+"
                  r"(?P<quote>[\x60\x22])(?P<equation>[^\x60\x22\n]+)(?P=quote)"
                  r"\s*(?:을|를)\s*(?:다시\s*)?확인해\s*(?:보세요[.]|볼까요[?])(?=\s|$)",
                  remove_quote, text)


def _guard_output(response, observed, *, target_text=None):
    """모델 문장의 권위보다 지원 수식의 계산 근거와 답 공개 정책을 우선한다."""
    # 응답 검사용 사본에서만 줄 첫 목록 기호를 제거하고, 수식·코드 블록의 부호는 보존한다.
    check_text = re.sub(
        r"(?m)(?P<literal>^[ \t]*```[^\n]*\n[\s\S]*?^[ \t]*```[ \t]*\r?$"
        r"|\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\))|^[ \t]*-[ \t]+",
        lambda match: match.group("literal") or "",
        response["message"],
    )
    # 굵게 표시한 문장의 장식만 제거하고 수식·코드 안의 곱셈 기호는 보존한다.
    check_text = re.sub(
        r"(?P<literal>```[\s\S]*?```|`[^`\n]*`|\$\$[\s\S]*?\$\$|\$[^$\n]+\$"
        r"|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\))"
        r"|(?<![\w*])\*\*(?P<strong>\S(?:[\s\S]*?\S)?)\*\*(?!\*)",
        lambda match: match.group("literal") or match.group("strong"),
        check_text,
    )
    showing_answer = response["action"] == "answer"
    if not showing_answer:
        check_text = _without_checked_student_quote(check_text, observed)
    given_target = target_text if not showing_answer and not observed["tool_supported"] else None
    supported = observed["solution"] is not None
    output_text = output_notation(check_text)
    equation_text, substitution = (substitution_claims(output_text)
                                   if supported and showing_answer else (output_text, []))
    equations, claims, expansions = read_output_math(equation_text, given_target=given_target)
    verified_final, verified_work, mismatch, rearranged_solution = False, False, False, False
    if supported:
        source = observed["source"]
        variable = source["variable"]
        original = step_verifier._tokens(source["equation"], variable)
        for before, after in expansions:
            try:
                mismatch = mismatch or step_verifier.expression_value(before, variable) != step_verifier.expression_value(after, variable)
            except ValueError:
                mismatch = True
        for text in equations:
            try:
                sides = step_verifier._equation_sides(text, variable)
                parsed = step_verifier._equation_result(*sides)
                valid = (parsed["root"] == observed["solution"] if parsed["coefficient"]
                         else parsed["constant"] == 0)
                mismatch = mismatch or not valid
                verified_final = verified_final or (valid and parsed["complete"])
                if showing_answer and valid and parsed["coefficient"] and not parsed["complete"]:
                    verified_work = verified_work or step_verifier._tokens(text, variable) != original
                if not showing_answer and valid and is_zero_form_of_solution(sides):
                    rearranged_solution |= step_verifier._tokens(text, variable) != original
            except ValueError:
                mismatch = True
        for label, value in claims:
            try:
                valid = (set(re.findall(r"[A-Za-z]", label)) <= {variable}
                         and step_verifier._equation(variable + "=" + value, variable)["root"] == observed["solution"])
                mismatch = mismatch or not valid
                verified_final = verified_final or valid
            except (ValueError, ZeroDivisionError):
                mismatch = True
        if substitution:
            mismatch = mismatch or substitution_mismatch(substitution, observed)
            verified_work = verified_work or {side for side, _ in substitution} == {0, 1}
        checked_scaling, wrong_scaling = scaling_checks(equation_text, observed)
        mismatch = mismatch or wrong_scaling
        if showing_answer and not mismatch and observed['target_analysis']['status'] == 'single_equation':
            mismatch = additive_transition_mismatch(equation_text, observed)
        if showing_answer and (mismatch or not (verified_final and verified_work)):
            response.update(message=_verified_answer(observed), source="verified_answer",
                            output_guard="generated_answer_replaced")
        elif mismatch:
            replacement = _replacement_hint(observed)
            response.update(message=replacement,
                            source="guarded_model", output_guard="generated_math_not_verified")
            if replacement == _UNCONFIRMED_WORK_PROMPT:
                response.update(action="request_attempt", reason="generated_math_not_verified")
        checked = equations or claims or expansions or substitution or checked_scaling
        response["output_verification"] = {"scope": "displayed_linear_equations_and_answer", "prose_verified": False,
                                           "expansions_checked": bool(expansions),
                                           "status": "replaced" if response.get("output_guard") else "checked" if checked else "no_math_claim"}
    else:
        response["output_verification"] = {"scope": "unsupported", "status": "not_verified", "prose_verified": False}
        if conflicting_conclusions(check_text):
            response.update(
                message="해설에서 같은 값이 서로 다르게 나왔어요. 확인된 조건을 바탕으로 어떤 양을 구해야 하는지부터 살펴볼까요?",
                action="request_attempt", reason="contradictory_model_conclusions",
                source="guarded_model", output_guard="contradictory_conclusions",
                output_verification={"scope": "conclusion_consistency", "status": "replaced", "prose_verified": False},
            )
            return response
    # 분수·역방향·자연어 답 표기도 공개로 읽되, 차단한 내용은 공개 이력에 넣지 않는다.
    if not showing_answer:
        terminal = bool(claims) or terminal_answer_claim(
            output_text, target_text, include_unlabeled=not observed['problem_supported'],
        )
        if supported:
            terminal = terminal or rearranged_solution or linear_answer_in_prose(
                output_text, observed['solution'], observed['source']['variable'])
        if observed['inequality']:
            terminal = terminal or inequality_answer_exposed(output_text, observed['inequality'])
        for text in equations:
            try:
                variable = observed["source"]["variable"] if supported else next(iter(set(re.findall(r"[A-Za-z]", text))))
                terminal = terminal or step_verifier._equation(text, variable)["complete"]
            except (ValueError, StopIteration):
                pass
        if terminal:
            replacement = _replacement_hint(observed)
            response.update(message=replacement,
                            source="guarded_model", output_guard="terminal_answer_removed", answer_exposure_blocked=True)
            if replacement == _UNCONFIRMED_WORK_PROMPT:
                response.update(action="request_attempt", reason="terminal_answer_blocked")
            response["output_verification"]["status"] = "replaced"
        if response.get("reason") == "answer_not_verified" and not preliminary_question(output_text):
            response.update(action="request_attempt", reason="guidance_not_verified", source="guarded_model",
                            message=_UNCONFIRMED_WORK_PROMPT, output_guard="unverified_guidance_removed")
            response["output_verification"]["status"] = "replaced"
    return response


def _without_repeated_hint(turn, response):
    if response['reason'] == 'progressive_help':
        if response['action'] in HINT_ACTIONS and repeated_hint(response['message'], turn['help_plan']):
            raise TutorModelError('새로운 추가 설명을 받지 못했어요. 입력은 보존했으니 다시 시도해 주세요.')
        return response
    if response["action"] in HINT_ACTIONS and response["reason"] not in _FOLLOW_UP_REASONS:
        prior_responses = (event.get("response") or {} for event in _events_for_work(turn))
        message = response["message"].split()
        if any(prior.get("action") in HINT_ACTIONS and prior.get("reason") not in _FOLLOW_UP_REASONS
               and (prior.get("message") or "").split() == message for prior in prior_responses):
            response.update(action="request_attempt", reason="scaffold_already_shown", message=REQUEST_ATTEMPT_MESSAGE,
                            source="policy", output_guard="repeated_hint_replaced")
            response.pop("output_verification", None)
    return response


def _guidance(intent, response):
    """Describe final server guidance so both clients route the same next help action."""
    action, reason = response['action'], response['reason']
    proof = response.get('verification') or {}
    if intent == 'answer' or not response['message'].strip():
        kind = None
    elif action in {'ask_confirmation', 'unsupported', 'request_attempt', 'retry', 'undetermined', 'select_target'}:
        kind = 'notice'
    elif intent in {'hint', 'more_help'} or action == 'error_hint' or proof.get('judgement') == 'incorrect':
        kind = 'hint'
    elif proof.get('judgement') == 'correct':
        incomplete_kinds = {'next_step': 'hint', 'continue': 'notice'}
        kind = incomplete_kinds.get(action) if proof.get('completion') == 'incomplete' else None
    else:
        kind = 'notice'
    if reason == 'scaffold_already_shown' or (action == 'scaffold' and reason not in _FOLLOW_UP_REASONS):
        return {'kind': kind, 'next_hint_intent': None}
    return {'kind': kind, 'next_hint_intent': 'more_help' if kind == 'hint' else 'hint'}


def _generate(turn):
    response = dict(turn["response"])
    observed = turn["observation"]
    if response["action"] == "next_step" and (operation := turn["context"].get("grounded_next_operation")):
        response.update(message=operation, source="verified_next_step")
        return {"response": _without_repeated_hint(turn, response)}
    try:
        client = turn.get("model_client") or create_tutor_client()
        generated = client.generate(turn["problem"], turn["context"], response["action"])
        if response['reason'] == 'progressive_help' and repeated_hint(generated.get('message', ''), turn['help_plan']):
            context = {**turn['context'], 'rejected_repeated_hint': generated.get('message', '')}
            generated = client.generate(turn['problem'], context, response['action'])
            if repeated_hint(generated.get('message', ''), turn['help_plan']):
                raise TutorModelError('새로운 추가 설명을 받지 못했어요. 입력은 보존했으니 다시 시도해 주세요.')
        message = generated.get("message", "")
        message = _student_message(message) if isinstance(message, str) else ""
        if not message or len(message) > 16000:
            raise TutorModelError("학생에게 보여줄 튜터 답변을 받지 못했어요.")
    except TutorModelError:
        if response["action"] == "answer" and observed["solution"] is not None:
            response.update(message=_verified_answer(observed), source="verified_answer",
                            output_guard="generated_answer_replaced")
            return {"response": response}
        if response["reason"] == "answer_not_verified":
            response.update(action="request_attempt", message=f"{_ANSWER_NOT_VERIFIED} {_UNCONFIRMED_WORK_PROMPT}")
            return {"response": response}
        if response['action'] in {'first_hint', 'error_hint'} and observed['tool_supported']:
            hint = _replacement_hint(observed)
            if hint == _UNCONFIRMED_WORK_PROMPT:
                response.update(action='request_attempt')
            response.update(message=hint, source='policy', reason='model_hint_unavailable')
            return {"response": _without_repeated_hint(turn, response)}
        if response["reason"] != "student_follow_up" or not observed["problem_supported"]:
            raise
        response.update(
            action="request_attempt", reason="follow_up_unavailable", source="policy",
            message="질문에 대한 설명을 바로 확인하기 어려워요. 궁금한 식이나 조건을 한 가지 짚어 주면 함께 확인할게요.",
        )
        return {"response": response}
    response.update(message=message, model=generated.get("model"), usage=generated.get("usage", {}), source="model")
    if response["action"] == "next_step" and observed["tool_supported"] and observed["verification"]["judgement"] == "correct":
        normalized_message = re.sub(r"\\(?:left|right)|[\s\\${}]", "", message).replace("−", "-")
        current_texts = {re.sub(r"\s+", "", step["text"]).replace("−", "-") for step in observed["steps"]}
        old_errors = []
        for event in turn["events"]:
            previous_verification = (event.get("response") or {}).get("verification") or {}
            for step in previous_verification.get("steps", []):
                text = re.sub(r"\s+", "", step.get("text", "")).replace("−", "-")
                if step.get("judgement") == "incorrect" and text and text not in current_texts:
                    old_errors.append(text)
        contradicts_current = bool(re.search(r"틀|잘못|오류|다시\s*계산|맞지\s*않|옳지\s*않", message))
        repeats_old_error = any(text in normalized_message for text in old_errors)
        if contradicts_current or repeats_old_error:
            variable = observed["source"]["variable"]
            response.update(
                message=f"여기까지 입력한 식은 확인됐어요. {variable}를 혼자 남기려면 다음으로 양변에 어떤 같은 계산을 할 수 있을까요?",
                source="guarded_model", output_guard="current_verified_work_preserved",
            )
        elif turn["events"]:
            previous_message = (turn["events"][-1].get("response") or {}).get("message", "")
            if previous_message and re.sub(r"\s+", "", message) == re.sub(r"\s+", "", previous_message):
                # 이미 수행한 단계를 똑같이 요구하면 검증된 다음 발판이나 고정 질문으로 바꾼다.
                follow_up = _verified_scaffold(observed)
                response.update(
                    message=follow_up or "여기까지 입력한 식은 확인됐어요. 마지막 식에서 문자를 혼자 남기는 다음 한 줄을 적어 볼까요?",
                    source="guarded_model", output_guard="repeated_hint_replaced",
                )
    problem = turn["problem"]
    target_text = problem["target_text"] if problem.get("target_confirmed", True) and not problem.get("needs_confirmation") else None
    response = _guard_output(response, observed, target_text=target_text)
    if turn["response"]["reason"] == "answer_not_verified":
        response["message"] = f"{_ANSWER_NOT_VERIFIED} {response['message']}"
    return {"response": _without_repeated_hint(turn, response)}


@lru_cache(maxsize=1)
def _graph():
    graph = StateGraph(Turn)
    graph.add_node("evidence", _evidence)
    graph.add_node("policy", _policy)
    graph.add_node("model", _generate)
    graph.add_edge(START, "evidence")
    graph.add_edge("evidence", "policy")
    graph.add_conditional_edges("policy", lambda turn: "model" if turn["needs_model"] else "done",
                               {"model": "model", "done": END})
    graph.add_edge("model", END)
    return graph.compile()


def run_turn(problem: dict, state: dict, events: list, request: dict, *, model_client=None, visual_client=None, text_client=None) -> dict:
    """호출 실패 시 상태를 저장하지 않도록 복사본에서 한 교육 행동만 실행한다."""
    if request.get("intent") not in {"hint", "submit", "more_help", "answer"}:
        raise ValueError("지원하지 않는 튜터 요청입니다.")
    if not isinstance(problem.get("target_text"), str) or not problem["target_text"].strip():
        raise ValueError("튜터와 풀 문제를 먼저 확인해 주세요.")
    from .notebook_input import notebook_images
    from .text_fallback import configured_terra_timeout, needs_terra_text
    from .visual_classification import has_curated_reference, needs_visual_classification

    assessment_submission = request['intent'] == 'submit' and problem.get('attempt_mode') in {'independent', 'review'}
    notebook = request.get('notebook', [])
    fraction_steps = ()
    if (notebook and request.get('work_input_mode') != 'keyboard' and not assessment_submission
            and not has_curated_reference(problem) and (visual_client is not None or configured_terra_timeout() is not None)):
        fraction_steps = (request.get('steps', []) if request['intent'] == 'submit' or request.get('notebook_reset')
                          else request.get('steps') or state.get('last_steps', []))
    student_images = notebook_images(notebook, fraction_steps)
    inferred_geometry = problem.get('geometry_image') and needs_visual_classification(problem)
    if problem.get('visual_problem_package') or inferred_geometry or student_images:
        from .visual_service import run_visual_turn
        visual_problem = deepcopy(problem)
        known_images = {image['id'] for image in visual_problem.get('_visual_images', [])}
        visual_problem['_visual_images'] = [*visual_problem.get('_visual_images', []),
            *[image for image in student_images if image['id'] not in known_images]]
        return run_visual_turn(visual_problem, state, events, request, client=visual_client)
    current = initial_state()
    current.update(deepcopy(state))
    current["assisted"] = has_received_help(current)
    if request.get('notebook_reset'):
        current.update(last_steps=[], last_student_text='', solved=False, independent_verified=False)
        current.pop('last_notebook', None)
        current.pop('visual_tutoring', None)
    observed = None
    # Preserve an explicitly supplied legacy text client; production falls back to
    # Terra only when neither the problem nor the current work has tool support.
    if not assessment_submission and (model_client is None or text_client is not None):
        observed = _evidence({'problem': problem, 'state': current, 'request': request})['observation']
        if needs_terra_text(problem, observed) and (text_client is not None or configured_terra_timeout() is not None):
            from .visual_service import run_visual_turn
            return run_visual_turn(deepcopy(problem), current, events, request,
                                   client=text_client, input_mode='text', observation=observed)
    result = _graph().invoke({"problem": deepcopy(problem), "state": current,
                             'precomputed_observation': observed,
                             "events": deepcopy(events),
                             "help_plan": plan_help(problem, current, request, events),
                             "request": deepcopy({key: value for key, value in request.items()
                                                  if key not in {'notebook', 'notebook_ref', 'notebook_source_id', 'notebook_reset'}}),
                             "model_client": model_client})
    response = result["response"]
    if (answer_format := result['observation'].get('answer_format')):
        response['answer_format'] = answer_format
        if not answer_format['required'] and response['verification'].get('completion') == 'complete':
            response['message'] = (response['message'] + ' ' + FRACTION_SUGGESTION).strip()
    save_help_progress(result['state'], result['help_plan'], response,
                       can_request_more=response['reason'] == 'progressive_help')
    response['guidance'] = response_guidance(request['intent'], response)
    state = record_response(result["state"], action=response["action"], submitted_work=result["submitted_work"],
                            attempt_mode=problem.get("attempt_mode", "practice"), previously_solved=current["solved"])
    if request.get('notebook'):
        from .notebook_input import manifest
        state['last_notebook'] = manifest(request['notebook'], request.get('notebook_source_id') or request.get('request_id'),
                                          problem.get('session_id'))
    elif request.get('notebook_reset'):
        state.pop('last_notebook', None)
    return {"response": response, "state": state}

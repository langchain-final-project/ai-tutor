"""학습 상태와 풀이 근거에 따라 다음 도움을 선택하는 공통 튜터 흐름."""

from copy import deepcopy
from functools import lru_cache
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import guided_feedback, step_verifier
from .inference import measure_turn, measured_generate
from .learning_state import (
    HINT_ACTIONS, error_help_action, has_received_help, initial_help_action, record_response,
)
from .linear_function import (
    LINEAR_FUNCTION_TYPE, LINE_EQUATION_TYPES, SLOPE_TYPE, graph_follow_up, graph_help,
    slope_progress,
)
from .linear_inequality import inequality_answer_exposed, read_inequality_step
from .number_problem import CORRECTION_TYPE
from .problem_target import ARITHMETIC_STATUSES, arithmetic_operation
from .linear_transform import (
    INEQUALITY_TRANSFORM_TYPES, PROPORTIONAL_POINT_TYPE, SHARED_RANGE_TYPE, TRANSPOSITION_TYPE,
)
from .rational_order import INTEGER_COUNT_TYPES, NUMBER_ORDER_HELP, PAIR_TYPE, RANGE_TYPE
from .response_math import (
    equation_transition_mismatch, conflicting_conclusions, is_zero_form_of_solution,
    linear_answer_in_prose, output_notation, preliminary_question, read_output_math,
    scaling_checks, substitution_claims, substitution_mismatch, terminal_answer_claim,
)
from .visual_context import visual_confirmation_question
from .guidance import response_guidance
from .judgement_guard import contradicts_judgement, verified_notice
from .help_intent import asks_only_for_answer, explicit_help_request, question_kind
from .answer_format import FRACTION_SUGGESTION
from .concept_reference import asks_to_rephrase, definition_only, simpler_example
from .submission_policy import can_explain_equation, decide_verification, input_check_message, question_only_submission
from .progressive_help import help_context, plan_help, repeated_hint, save_help_progress
from .scaffold_help import (
    additional_scaffold, arithmetic_concept_help, decimal_scale, denominator_scale,
    equation_step, equation_term_help, product_help,
)
from .session_model import create_tutor_client, TutorModelError, _student_message
from .word_problem import ConsecutiveSum
from .student_request import asks_for_confirmation, current_request_text, submit_requests_help
from .learning_state import WORK_CONFIRMATION_MESSAGE
from .session_evidence import collect_evidence
from .step_feedback import attach_step_feedback
from .tutor_hint_guard import unsafe_hint
from .visual_answer_guard import exposes_answer
from .verified_scaffold import next_setup


POLICY_VERSION = "didgo-tutor-policy-v51"
REQUEST_ATTEMPT_MESSAGE = "방금 안내에서 시도한 한 줄이나 아직 어려운 부분을 적어 주세요. 거기서 이어서 도와줄게요."
_FOLLOW_UP_REASONS = {'student_follow_up', 'verified_concept_follow_up'}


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


def _evidence(turn):
    """기존 튜터 호출부에서 사용하는 관찰 결과 형식."""
    return {'observation': collect_evidence(turn)}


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
    """검산된 일차방정식에서 먼저 할 연산 하나를 정한다."""
    source = observed["source"]
    if not observed["tool_supported"] or source is None:
        return None
    equation, variable = source["equation"], source["variable"]
    if observed['target_analysis']['status'] == 'single_equation' and not observed['table']:
        if decimal_scale(source):
            return '괄호가 있으면 먼저 전개하고 같은 항끼리 모아 보세요. 소수를 모두 정수로 바꾸려면 양변에 어떤 수를 곱하면 될까요?'
        if re.search(rf'-\s*(?:\d+\s*\*?\s*)?\([^()=]*{re.escape(variable)}[^()=]*\)', equation):
            return '괄호 앞의 음수는 부호까지 함께 곱해요. 괄호 안의 각 항에 곱하면 부호가 어떻게 바뀔까요?'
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
        previous_equation, _ = step_verifier.split_linear_work(preceding, variable)
        error_equation, _ = step_verifier.split_linear_work(error_text, variable)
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
        if all(old[0] == new[0] for old, new in zip(before, after)):
            changes = [new[1] - old[1] for old, new in zip(before, after)]
            if all(changes) and changes[0] != changes[1]:
                def change_text(delta):
                    return f"{abs(delta)}만큼 {'줄었' if delta < 0 else '늘었'}어요"
                return (f"왼쪽 상수항은 {change_text(changes[0])}. 오른쪽 상수항은 {change_text(changes[1])}. "
                        "등식이 유지되도록 양변에 같은 수를 더하거나 빼 볼까요?")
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
    operation = arithmetic_operation(equation)
    integer = observed["source"]["profile"] == step_verifier.INTEGER_PROFILE
    if operation:
        _, operators, terms, operands = operation
    if operation is None:
        message = "괄호 안을 먼저 계산하고, 곱셈과 나눗셈을 왼쪽부터 한 뒤 덧셈과 뺄셈을 해요."
    elif operators[0] in {'*', '/'}:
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
    if observed['target_analysis']['status'] in ARITHMETIC_STATUSES:
        return arithmetic_concept_help(observed['source'], question)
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
        if not observed['table'] and (explanation := equation_term_help(source, question)):
            return explanation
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
    question_only = question_only_submission(intent, student_text, assessment=assessment, has_steps=bool(active))
    submitted_work = intent == 'submit' and not question_only
    explicit_question = intent in {'hint', 'more_help'} and explicit_help_request(student_text)
    confirmation_requested = asks_for_confirmation(current_request_text(request, previous))
    submitted_help = submit_requests_help(request, previous)
    concept_help_requested = question_only or explicit_question or submitted_help
    # A hint must not become an answer reveal by following the student's wording.
    if intent in {'hint', 'more_help'} and observed['tool_supported'] and asks_only_for_answer(student_text):
        concept_help_requested = False
        intent = 'more_help'
    has_work = bool(active or (submitted_work and student_text and not observed['help_comment']))
    new_attempt = (submitted_work and has_work and not needs_selection
                   and observed["fingerprint"] != state.get("last_work_fingerprint"))
    if new_attempt:
        state["attempts"] += 1
        state["last_work_fingerprint"] = observed["fingerprint"]
    if not question_only and (request.get("steps") or submitted_work):
        state["last_steps"] = deepcopy(observed["steps"])
        state["last_student_text"] = observed["student_text"]
    requires_submission = assessment or bool(turn['problem'].get('learning_context'))
    verified_complete = (observed["tool_supported"] and verification["judgement"] == "correct"
                         and verification["completion"] == "complete")
    completed = verified_complete and (not requires_submission or request["intent"] == "submit")
    state["solved"] = previous["solved"] if question_only else completed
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
        message = input_check_message(observed, neutral=assessment) or '풀이 기호를 확인한 뒤 다시 제출해 주세요.'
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
        elif can_explain_equation(observed):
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
    elif ((intent == 'submit' or confirmation_requested) and not assessment
          and observed['tool_supported'] and active
          and verification['judgement'] == 'correct' and verification['completion'] == 'incomplete'
          and (not concept_help_requested or confirmation_requested)):
        action, reason, needs_model = 'work_confirmation', 'correct_incomplete_without_help', False
        message = WORK_CONFIRMATION_MESSAGE
        state.update(consecutive_errors=0, last_error_signature=None)
    elif decision := decide_verification(observed, intent=intent, assessment=assessment,
                                         requires_submission=requires_submission,
                                         concept_help=concept_help_requested, has_work=has_work):
        action, reason, message = decision.action, decision.reason, decision.message
        needs_model, response_source = False, decision.source
        if action == 'complete' and not assessment:
            state.update(help_level=0, needs_independent_check=True)
        elif action == 'continue' and not assessment:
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
            if (not has_work and observed['tool_supported'] and (structured or graph or table or number_theory)
                    and (definition := definition_only(student_text) or simpler_example(student_text, _follow_up_history(turn)))
                    and not unsafe_hint(definition, observed)):
                message, needs_model = definition, False
                reason, response_source = 'verified_concept_follow_up', 'concept_reference'
            elif explanation := _verified_concept_explanation(observed):
                message = explanation
                if graph and not verified_complete:
                    progress = slope_progress(graph, verification) if graph.type_code == SLOPE_TYPE else None
                    if hint := graph_help(graph, verification, action, progress=progress):
                        message = f'{explanation} {hint}'
                reason, response_source, needs_model = 'verified_concept_follow_up', 'verified_scaffold', False
    elif intent == "more_help":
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
    if needs_model and intent == "more_help" and observed["tool_supported"] and not fresh_follow_up:
        message = _replacement_hint(observed)
        needs_model, response_source, reason = False, 'verified_scaffold', 'verified_one_step_scaffold'
    help_plan = turn.get('help_plan')
    if (intent == 'more_help' and action == 'scaffold' and help_plan and not has_work
            and not assessment and not concept_help_requested and not needs_model
            and observed['tool_supported'] and repeated_hint(message, help_plan)):
        task = observed['structured_reasoning'] or observed['graph'] or observed['table'] or observed['number_theory']
        message = next_setup(task) or message
    # A finer model hint is appropriate when the text policy already needs a model.
    # Preserve verified explanations, assessment decisions, and explicit questions.
    progressive = bool(help_plan and help_plan['step'] > 1 and intent in {'hint', 'more_help'}
                       and not assessment and not concept_help_requested
                       and not observed['problem_supported'] and not observed['tool_supported']
                       and needs_model and action in HINT_ACTIONS)
    if action in HINT_ACTIONS and not concept_help_requested and not new_attempt and not progressive:
        prior_responses = (event.get('response') or {} for event in _events_for_work(turn))
        if (help_plan and message and repeated_hint(message, help_plan)) or any(
               prior.get('action') in HINT_ACTIONS and prior.get('reason') not in _FOLLOW_UP_REASONS
               and (prior['action'] == 'scaffold' or action != 'scaffold' or (message and prior.get('message') == message))
               for prior in prior_responses):
            action, response_source, reason = "request_attempt", "policy", "scaffold_already_shown"
            message, needs_model = REQUEST_ATTEMPT_MESSAGE, False
    if action == "answer" and needs_model and observed["solution"] is None:
        action, reason = "scaffold", "answer_not_verified"
    if progressive:
        action, reason, response_source, needs_model = 'scaffold', 'progressive_help', 'model', True
        message = ''
    if (needs_model and action == 'next_step' and observed['tool_supported']
            and observed['target_analysis']['status'] == 'single_equation'):
        preceding, _ = guided_feedback.verified_hint_steps(verification)
        if preceding:
            variable = observed['source']['variable']
            equation, _ = step_verifier.split_linear_work(preceding['text'], variable)
            message, response_source, needs_model = equation_step(equation, variable), 'verified_next_step', False
    context = (_model_context(turn, state, action, reason, has_work=has_work, fresh_follow_up=fresh_follow_up,
                              concept_help_requested=concept_help_requested) if needs_model else {})
    response = {"action": action, "reason": reason, "policy_version": POLICY_VERSION,
                "message": message, "verification": verification,
                "tool_supported": observed["tool_supported"], "evidence": observed["evidence"],
                "target_analysis": observed["target_analysis"], "model": None, "usage": {}, "source": response_source}
    if response_source == 'verified_next_step':
        response = _without_repeated_hint(turn, response)
    return {"state": state, "context": context, "needs_model": needs_model, "submitted_work": submitted_work,
            "response": response}


def _follow_up_history(turn):
    """직전 설명을 가리키는 질문을 위해 같은 문항과 풀이에 속한 도움만 연결한다."""
    plan = turn.get('help_plan') or {}
    previous = turn['state'].get('_help_progress') or {}
    if previous and previous.get('problem_key') != plan.get('problem_key'):
        return []
    if previous and previous.get('work_key') != plan.get('work_key'):
        # 첫 도움 직후 새 줄을 써서 되묻는 경우에는 학생 풀이를 평가하지 않은
        # 첫 힌트만 남긴다. 지우거나 바꾼 풀이에 대한 진단은 다시 전달하지 않는다.
        last = (turn['events'][-1].get('response') or {}) if turn['events'] else {}
        if (last.get('action') == 'first_hint' and last.get('message')
                and not (last.get('verification') or {}).get('steps')):
            return [{'action': 'first_hint', 'message': last['message']}]
        return []
    if not turn['events']:
        # 입력이 바뀌면 plan_help에서 이전 풀이를 제외한다.
        return [] if turn['state'].get('answer_revealed') else plan.get('history', [])[-2:]
    recent = []
    for event in _events_for_work(turn):
        response = event.get('response') or {}
        action = response.get('action')
        if action == 'answer':
            break
        if action not in HINT_ACTIONS or not response.get('message'):
            continue
        item = {'action': action, 'message': response['message']}
        if response.get('reason') in _FOLLOW_UP_REASONS:
            item['student_text'] = (event.get('request') or event).get('student_text', '')
        recent.append(item)
        if len(recent) == 2:
            break
    return recent[::-1]


def _model_context(turn, state, action, reason, *, has_work, fresh_follow_up, concept_help_requested):
    observed = turn['observation']
    verification = observed['verification']
    intent = turn['request']['intent']
    help_plan = turn.get('help_plan')
    if action == "next_step":
        # 수정된 풀이가 확인됐으면 예전 오답 문구를 모델에 다시 주지 않는다.
        history = [{"action": (event.get("response") or {}).get("action"), "status": "historical_help_not_current_work"}
                   for event in turn["events"][-6:]]
    elif action == "answer":
        # 이전 소크라테스식 힌트의 문체가 명시적인 해설 요청을 덮어쓰지 않도록 분리한다.
        history = []
    else:
        history = _follow_up_history(turn)
    if not has_work:
        work_status = 'not_submitted'
    elif verification['action'] == 'ask_confirmation':
        work_status = 'needs_confirmation'
    elif observed['tool_supported'] and verification['judgement'] == 'correct':
        work_status = 'verified_correct_complete' if verification["completion"] == "complete" else 'verified_correct_incomplete'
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
        "attempt_mode": turn["problem"].get("attempt_mode", "practice"),
        "learning_state": {key: state.get(key) for key in (
            "attempts", "help_level", "hint_count", "answer_revealed", "assisted",
            "goal_concept", "goal_concept_source", "goal_concept_is_provisional",
        )},
        "recent_dialogue": history,
    }
    if help_plan and intent in {'hint', 'more_help'} and not concept_help_requested:
        context.update(help_context(help_plan))
    elif help_plan and fresh_follow_up and history:
        # 같은 풀이에서 계속 질문하면 이미 보여 준 설명보다 더 구체적으로 돕는다.
        strategy = help_plan['strategy']
        if not has_work and asks_to_rephrase(observed['student_text']):
            strategy = '직전 질문의 핵심 용어를 한 번 쓰고 그 뜻이나 이유를 일상적인 말로 풀어 주세요. 문제 풀이는 진행하지 마세요.'
        elif not has_work and observed['tool_supported'] and question_kind(observed['student_text']) == 'direction':
            # Keep a single safe next operation, never the worked solution.
            step = _verified_type_hint(observed, 'first_hint') or _replacement_hint(observed)
            if step != _UNCONFIRMED_WORK_PROMPT and not repeated_hint(step, help_plan):
                context['grounded_next_operation'] = step
                strategy = '직전 개념이 grounded_next_operation에 어떻게 쓰이는지 한 문장으로 연결하세요. 계산하기 전에 멈추세요.'
        context.update(must_add_support=True, scaffold_strategy=strategy)
    if observed['tool_supported'] and action != 'answer':
        preceding, first_error = guided_feedback.verified_hint_steps(verification)
        if preceding or first_error:
            context["verified_work_reference"] = {"last_correct_step": preceding, "first_error_step": first_error}
    if observed['problem_supported'] and observed["target_analysis"]["status"] == "single_equation":
        context["normalized_target_text"] = observed["target_analysis"]["normalized_text"]
    if action == "next_step":
        context["historical_error_status"] = "superseded_by_current_verified_work"
    # 정답 공개를 요청했을 때만 입력에서 직접 계산한 해를 모델의 해설 근거로 제공한다.
    if action == "answer":
        context["verified_solution"] = {"variable": observed["source"]["variable"], "value": str(observed["solution"])}
        if observed["target_analysis"]["status"] == "single_equation":
            context["verified_explanation"] = _verified_answer(observed)
        context["required_output"] = "final_answer_first_then_worked_explanation_and_check"
    return context


def _verified_answer(observed):
    variable = observed["source"]["variable"]
    original = observed["source"]["equation"]
    sides = guided_feedback._sides(original, variable)
    (left, constant), (right, other) = sides
    solution = observed["solution"]
    coefficient, result = left - right, other - constant
    scale = denominator_scale(sides)
    message = f"정답은 {variable}={solution}입니다. "
    if '(' in original and scale == 1:
        simplified = '='.join(_linear_text(a, b, variable) for a, b in sides)
        message += f"양변을 각각 정리하면 {simplified}입니다. "
    collected = _linear_text(coefficient, 0, variable) + "=" + str(result)
    if right or constant:
        message += f"문자항을 왼쪽에, 상수항을 오른쪽에 모으면 {collected}입니다. "
    if 1 < scale <= 1_000_000:
        coefficient *= scale
        scaled = _linear_text(coefficient, 0, variable) + "=" + str(result * scale)
        message += f"양변을 {scale}배 해서 분모를 없애면 {scaled}입니다. "
    if coefficient != 1:
        message += f"문자항의 계수가 {coefficient}이므로 양변을 이 수로 나눠요. "
    return message + f"원래 식에 대입하면 양변은 모두 {left * solution + constant}입니다."


_UNCONFIRMED_WORK_PROMPT = "막힌 부분이나 지금까지 계산한 한 줄을 적어 볼까요?"
_ANSWER_NOT_VERIFIED = "이 문제의 답은 아직 확인하지 못했어요."


def _replacement_hint(observed):
    """모델 문장을 보내지 못할 때 확인된 풀이에서 이어갈 계산을 고른다."""
    result, source = observed["verification"], observed["source"]
    if observed["tool_supported"] and result['completion'] == 'no_work':
        task = observed['structured_reasoning'] or observed['graph'] or observed['table'] or observed['number_theory']
        if task and (hint := next_setup(task) or _verified_type_hint(observed, 'scaffold', explicit_more_help=True)):
            return hint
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
            mismatch = equation_transition_mismatch(equation_text, observed)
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
        try:
            conflict = conflicting_conclusions(check_text)
        except step_verifier._ExpressionIssue:
            response.update(message=_UNCONFIRMED_WORK_PROMPT, action='request_attempt',
                            reason='generated_math_not_verified', source='guarded_model',
                            output_guard='generated_math_not_verified')
            return response
        if conflict:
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
        if observed['target_analysis'].get('question_items'):
            terminal = terminal or exposes_answer(check_text, None, target_text)
        if supported:
            terminal = terminal or rearranged_solution or linear_answer_in_prose(
                output_text, observed['solution'], observed['source']['variable'])
        if observed['inequality']:
            terminal = terminal or inequality_answer_exposed(output_text, observed['inequality'])
        line_task = observed['graph'] and observed['graph'].type_code in LINE_EQUATION_TYPES
        if line_task:
            # A numeric equation for the entire line also gives the answer in rearranged form.
            for text in equations:
                letters = set(re.findall(r'[A-Za-z]', re.sub(r'f\s*\(\s*x\s*\)', 'y', text)))
                if letters == {'x', 'y'}:
                    terminal = True
                    break
        for text in equations:
            try:
                variable = observed["source"]["variable"] if supported else next(iter(set(re.findall(r"[A-Za-z]", text))))
                terminal = terminal or step_verifier._equation(text, variable)["complete"]
            except (ValueError, StopIteration):
                pass
        extra_guard = None if terminal or response.get('output_guard') else unsafe_hint(check_text, observed)
        if terminal or extra_guard:
            replacement = _replacement_hint(observed)
            if line_task and replacement == _UNCONFIRMED_WORK_PROMPT:
                replacement = '같은 직선을 나타내는 식은 여러 형태로 쓸 수 있어요. y만 한쪽에 남기면 기울기와 y절편이 어떻게 보일까요?'
            guard = extra_guard or 'terminal_answer_removed'
            response.update(message=replacement, source="guarded_model", output_guard=guard)
            if guard == 'terminal_answer_removed':
                response['answer_exposure_blocked'] = True
            if replacement == _UNCONFIRMED_WORK_PROMPT:
                response.update(action="request_attempt",
                                reason="terminal_answer_blocked" if guard == 'terminal_answer_removed' else guard)
            response["output_verification"]["status"] = "replaced"
        if response.get("reason") == "answer_not_verified" and not preliminary_question(output_text):
            response.update(action="request_attempt", reason="guidance_not_verified", source="guarded_model",
                            message=_UNCONFIRMED_WORK_PROMPT, output_guard="unverified_guidance_removed")
            response["output_verification"]["status"] = "replaced"
    return response


def _without_repeated_hint(turn, response):
    if response['action'] in HINT_ACTIONS and response.get('output_guard') and repeated_hint(
            response['message'], turn['help_plan']):
        # Two different unsafe outputs can resolve to the very same safe hint.
        # Compare the final student-visible text, after all replacements.
        observed = turn['observation']
        alternative = (_verified_type_hint(observed, 'first_hint')
                       if observed['verification']['completion'] == 'no_work' else None)
        if alternative and not repeated_hint(alternative, turn['help_plan']):
            response.update(message=alternative, source='verified_scaffold')
        else:
            response.update(action='request_attempt', reason='scaffold_already_shown',
                            message=REQUEST_ATTEMPT_MESSAGE, source='policy')
        return response
    if response["action"] in HINT_ACTIONS and response["reason"] not in _FOLLOW_UP_REASONS:
        if response['reason'] == 'progressive_help':
            repeated = repeated_hint(response['message'], turn['help_plan'])
        else:
            prior_responses = (event.get("response") or {} for event in _events_for_work(turn))
            message = response["message"].split()
            repeated = any(prior.get("action") in HINT_ACTIONS and prior.get("reason") not in _FOLLOW_UP_REASONS
                           and (prior.get("message") or "").split() == message for prior in prior_responses)
        if repeated:
            response.update(action="request_attempt", reason="scaffold_already_shown", message=REQUEST_ATTEMPT_MESSAGE,
                            source="policy", output_guard="repeated_hint_replaced")
            response.pop("output_verification", None)
    return response


def _generate_message(client, turn, context):
    generated = measured_generate('tutor', client, turn['problem'], context, turn['response']['action'])
    raw = generated.get('message')
    message = _student_message(raw) if isinstance(raw, str) else ''
    if not message or len(message) > 16000:
        raise TutorModelError('학생에게 보여줄 튜터 답변을 받지 못했어요.')
    return generated, message


def _generate(turn):
    response = dict(turn["response"])
    observed = turn["observation"]
    try:
        client = turn.get("model_client") or create_tutor_client()
        generated, message = _generate_message(client, turn, turn['context'])
        # 질문에 같은 힌트를 돌려준 경우에도 한 번만 다시 요청한다.
        if response['reason'] in {'student_follow_up', 'progressive_help'}:
            plan = turn['help_plan']
            if response['reason'] == 'student_follow_up':
                plan = {'history': turn['context']['recent_dialogue']}
            if repeated_hint(message, plan):
                context = {**turn['context'], 'rejected_repeated_hint': message}
                generated, message = _generate_message(client, turn, context)
                if repeated_hint(message, plan):
                    response.update(action="request_attempt", reason="scaffold_already_shown",
                                    message=REQUEST_ATTEMPT_MESSAGE, source="policy",
                                    output_guard="repeated_hint_replaced")
                    return {"response": response}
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
        contradicts_current = contradicts_judgement(message, 'correct') or bool(re.search(r'다시\s*계산', message))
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
    if (response['source'] == 'model' and response['action'] != 'answer' and observed['tool_supported']
            and contradicts_judgement(response['message'], observed['verification']['judgement'])):
        response.update(message=verified_notice(observed['verification']), action='request_attempt',
                        reason='current_verified_work_preserved', source='guarded_model',
                        output_guard='current_verified_work_preserved')
        response['output_verification']['status'] = 'replaced'
    if turn["response"]["reason"] == "answer_not_verified":
        response["message"] = f"{_ANSWER_NOT_VERIFIED} {response['message']}"
    return {"response": _without_repeated_hint(turn, response)}


@lru_cache(maxsize=1)
def _graph():
    graph = StateGraph(Turn)
    graph.add_node("policy", _policy)
    graph.add_node("model", _generate)
    graph.add_edge(START, "policy")
    graph.add_conditional_edges("policy", lambda turn: "model" if turn["needs_model"] else "done",
                               {"model": "model", "done": END})
    graph.add_edge("model", END)
    return graph.compile()


@measure_turn
def run_turn(problem: dict, state: dict, events: list, request: dict, *, model_client=None,
             visual_client=None, text_client=None, load_problem_images=None) -> dict:
    """호출 실패 시 상태를 저장하지 않도록 복사본에서 한 교육 행동만 실행한다."""
    if request.get("intent") not in {"hint", "submit", "more_help", "answer"}:
        raise ValueError("지원하지 않는 튜터 요청입니다.")
    if not isinstance(problem.get("target_text"), str) or not problem["target_text"].strip():
        raise ValueError("튜터와 풀 문제를 먼저 확인해 주세요.")
    from .handwriting_math import needs_fraction_review, needs_original_review
    from .notebook_input import notebook_images
    from .step_source import original_steps
    from .text_fallback import configured_terra_timeout, select_route
    from .visual_classification import has_curated_reference

    assessment_submission = request['intent'] == 'submit' and problem.get('attempt_mode') in {'independent', 'review'}
    notebook = request.get('notebook', [])
    current = initial_state()
    current.update(deepcopy(state))
    current["assisted"] = has_received_help(current)
    if request.get('notebook_reset'):
        current.update(last_steps=[], last_student_text='', solved=False, independent_verified=False)
        current.pop('last_notebook', None)
        current.pop('visual_tutoring', None)
    observed = collect_evidence({'problem': problem, 'state': current, 'request': request})
    configured = None
    fraction_steps = ()
    # 정답을 확인할 때는 문제의 조건만 쓴다. 풀이 검토·질문에서는 손글씨 원본을 보존한다.
    answer_from_problem = request['intent'] == 'answer' and can_explain_equation(observed)
    handwritten = original_steps(observed['steps'], request.get('work_input_mode') or 'handwriting')
    if (notebook and handwritten and not assessment_submission
            and not answer_from_problem and not has_curated_reference(problem)
            and (needs_fraction_review(handwritten)
                 or observed['verification']['judgement'] != 'correct'
                 and any(needs_original_review(step) for step in handwritten))):
        if visual_client is None:
            configured = configured_terra_timeout() is not None
        if visual_client is not None or configured:
            fraction_steps = handwritten
    student_images = notebook_images(notebook, fraction_steps)
    route = select_route(problem, observed, student_images=student_images,
                         is_submission=request['intent'] == 'submit',
                         assessment_submission=assessment_submission, configured=configured,
                         allow_text_fallback=model_client is None or text_client is not None,
                         text_client_available=text_client is not None)
    if route != 'local' and notebook and request.get('work_input_mode') != 'keyboard':
        # Any handwritten line can be misread, including a simple equation.
        # Keep local tool checks fast, but give AI reviews every submitted original.
        student_images = notebook_images(notebook, include_all=True)
        route = 'visual'
    if route != 'local':
        from .visual_service import run_visual_turn
        review_problem = deepcopy(problem)
        if route == 'visual':
            waiting_for_input = not student_images and any(step['state'] == 'uncertain' for step in observed['steps'])
            if (load_problem_images and problem.get('visual_problem_package')
                    and observed['problem_confirmed'] and not waiting_for_input):
                review_problem['_visual_images'] = load_problem_images(review_problem)
            images = review_problem.setdefault('_visual_images', [])
            known_images = {image['id'] for image in images}
            images.extend(image for image in student_images if image['id'] not in known_images)
        return run_visual_turn(review_problem, current, events, request, input_mode=route,
                               client=visual_client if route == 'visual' else text_client, observation=observed)
    if request['intent'] == 'submit':
        current.pop('visual_tutoring', None)
    result = _graph().invoke({"problem": deepcopy(problem), "state": current,
                             'observation': observed,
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
                       question=request.get('student_text', '') if response['reason'] in _FOLLOW_UP_REASONS else '',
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
    if request['intent'] == 'submit' and not assessment_submission:
        attach_step_feedback(response, observed['steps'], mode=request.get('work_input_mode'))
    return {"response": response, "state": state}

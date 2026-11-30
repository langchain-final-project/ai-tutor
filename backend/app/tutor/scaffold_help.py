"""학생이 다시 도움을 요청하면 검증된 현재 식에서 다음 한 걸음을 고른다."""

from math import lcm
import re

from .guided_feedback import _sides
from .number_problem import CORRECTION_TYPE
from .problem_target import ARITHMETIC_STATUSES, arithmetic_operation, product_operation
from .step_verifier import expression_notation
from .word_problem import ConsecutiveSum


def product_help(text, *, detailed=False):
    """확인된 첫 두 수에서 부호·약분·역수 중 다음 계산을 안내한다."""
    operation = product_operation(text)
    if operation is None:
        return f"‘{text}’에서 아직 계산하지 않은 곱셈이나 나눗셈 한 곳을 골라 볼까요?"
    _, operators, terms, operands, division = operation
    if not detailed:
        if division:
            return "곱셈과 나눗셈은 왼쪽부터 계산해요. 나눗셈을 나누는 수의 역수를 곱하는 식으로 바꿔 볼까요?"
        return "음수인 인수의 개수로 결과의 부호를 정해요. 분자와 분모에서 약분할 수 있는 수도 찾아볼까요?"
    first, second = terms[:2]
    if operators[0] == '/':
        return f"{first}를 {second}로 나누는 부분부터 보세요. 나누는 수 {second}의 역수 ({1 / operands[1]})를 곱하는 식으로 바꿔 볼까요?"
    sign = "같으므로 양수" if operands[0] * operands[1] > 0 else "다르므로 음수"
    if not operands[0] or not operands[1]:
        return f"첫 두 수 {first}, {second} 중 0이 있어요. 0과 다른 수를 곱하면 어떻게 될까요?"
    return f"첫 두 수 {first}, {second}의 부호가 {sign}예요. 두 수를 분수로 쓰고 분자와 분모에서 약분한 곱을 다음 줄에 적어 볼까요?"


def _arithmetic_step(text):
    operation = arithmetic_operation(text)
    if operation is None:
        return f"‘{text}’에서 먼저 계산할 부분 하나를 골라, 그 부분의 계산만 다음 줄에 적어 볼까요?"
    _, operators, terms, operands = operation
    if product_operation(text):
        return product_help(text, detailed=True)
    first, second = terms[:2]
    if operators[0] == "-":
        return f"처음 두 항 {first} − ({second})에서 빼는 수는 {second}예요. 두 번째 수의 부호를 바꾸고 덧셈으로 다시 써 볼까요?"
    if "/" in first or "/" in second:
        if "/" in first and "/" in second and first.split("/")[-1] == second.split("/")[-1]:
            denominator = first.split("/")[-1]
            return f"두 수 {first}, {second}의 분모는 이미 {denominator}로 같아요. 분모를 그대로 두고 두 분자를 부호째 더하는 식을 써 볼까요?"
        common = lcm(operands[0].denominator, operands[1].denominator)
        return f"처음 두 수({first}, {second})를 분모가 {common}인 분수로 각각 써 보세요. 두 분자를 어떤 부호로 더할까요?"
    if "." in first or "." in second:
        return f"{first}와 {second}의 소수점을 세로로 맞춰 보세요. 두 수의 부호를 보면 절댓값을 더할까요, 뺄까요?"
    return f"먼저 {first}와 {second}의 부호를 비교해 보세요. 같은 부호면 절댓값을 더하고, 다르면 큰 절댓값에서 작은 절댓값을 빼요. 어느 쪽인가요?"


def equation_step(text, variable):
    try:
        left, right = _sides(text, variable)
    except ValueError:
        return f"마지막으로 확인된 등식에서 {variable}가 있는 쪽을 찾아보세요. 그 양변에 같은 계산을 한 줄로 적어 볼까요?"
    if left[0] and right[0]:
        return f"오른쪽 문자항의 계수는 {right[0]}이에요. 양변에서 ({right[0]})×{variable}를 빼면 왼쪽 문자항은 어떻게 될까요?"
    coefficient, constant = left if left[0] else right
    if constant:
        operation = "빼" if constant > 0 else "더해"
        return f"{variable}가 있는 쪽의 상수항은 {constant}예요. 양변에 같은 계산을 해서 {abs(constant)}만큼 {operation} 보세요."
    if coefficient and coefficient != 1:
        return f"문자항의 계수는 {coefficient}예요. {variable}만 남도록 양변을 이 수로 나눈 식을 적어 볼까요?"
    return f"한쪽에 {variable}만 남았어요. 반대쪽 수식을 계산해서 마지막 답을 적어 볼까요?"


def additional_scaffold(observed):
    """확인·완료 여부를 공통 정책에서 결정한 뒤, 지원하는 유형에만 구체적인 안내를 돌려준다."""
    if not observed["tool_supported"]:
        return None
    result, source = observed["verification"], observed["source"]
    status = observed["target_analysis"]["status"]
    reason, variable = result["reason_code"], source["variable"]
    word, number = observed["word_problem"], observed["number_problem"]
    setup = result["completion"] == "no_work" or reason.startswith("word_setup_")
    if word and setup:
        if isinstance(word, ConsecutiveSum):
            if reason == "word_setup_total":
                return f"연속하는 수의 간격은 맞아요. 그 수들을 더한 쪽의 반대편에는 문제에서 준 합 {word.total}을 써 볼까요?"
            return f"가장 작은 수를 {variable}로 두는 방법이라면, 바로 다음 {word.kind}는 {variable}+{word.gap}예요. 이런 간격의 수 {len(word.numbers)}개를 더해 {word.total}이 되는 식을 써 볼까요?"
        left, baseline = (value.replace("x", variable) for value in (word.left, word.baseline))
        amount = abs(word.difference)
        comparison = f"{baseline}에 {amount}만큼 더한" if word.difference > 0 else f"{baseline}에서 {amount}만큼 뺀"
        return f"어떤 수를 {variable}로 두면 첫 번째 값은 {left}예요. 이 값은 {comparison} 값과 같아요. 두 쪽을 등호로 이어 볼까요?"
    if reason in {"word_answer_required", "word_answer_mismatch"}:
        if isinstance(word, ConsecutiveSum):
            positions = {0: "가장 작은 수를", len(word.numbers) - 1: "가장 큰 수를", None: "수들을 모두"}
            asked = positions.get(word.asked, "가운데 수를")
            return f"미지수로 정한 수 옆에 이웃한 수들을 {word.gap} 간격으로 차례대로 써 보세요. 그중 {asked} 마지막 줄에 적어 볼까요?"
        if number and number.type_code == CORRECTION_TYPE:
            operation = "더해" if number.adjustment > 0 else "빼"
            return f"처음 수는 맞아요. 그 수에 {abs(number.adjustment)}만큼 {operation}서 바르게 계산해 볼까요?"
    if number and number.type_code == CORRECTION_TYPE and setup:
        return f"처음 수를 {variable}로 놓으면 잘못 계산한 관계는 {source['equation']}이에요. 양변에 어떤 같은 수를 더하면 처음 수만 남을까요?"

    # 틀린 줄과 그 뒤의 줄을 출발점으로 삼지 않는다.
    prefix = result["valid_prefix_until_step_id"]
    current = next((row["text"] for row in result["steps"] if row["step_id"] == prefix), source["equation"])
    if status in ARITHMETIC_STATUSES:
        return _arithmetic_step(current.replace("＝", "=").split("=")[-1].strip())
    if status == "linear_expression":
        part = expression_notation(current).replace("＝", "=").split("=")[-1].strip()
        evidence = observed["evidence"]
        if distribution := evidence.get("distribution"):
            return f"‘{part}’에서 괄호 앞 {distribution['factor']}와 안쪽 상수 {distribution['constant']}의 곱만 따로 적어 보세요. 두 수의 부호를 보면 결과는 양수일까요, 음수일까요?"
        inner = re.search(r"\([^()]+\)", part)
        if inner:
            return f"‘{part}’에서 {inner[0]} 앞에 붙은 부호나 수를 확인해 보세요. 그 부분부터 괄호 없이 다시 적어 볼까요?"
        if evidence.get("constant_changed") and not evidence.get("coefficient_changed"):
            return f"문자항의 계수는 맞아요. ‘{part}’에서 상수항을 각각 부호째 적고 그 수들만 더해 볼까요?"
        return f"‘{part}’에서 {variable}가 있는 항만 부호째 모아 보세요. 그 항들의 계수를 어떤 식으로 더할까요?"
    if word or number:
        return equation_step(current.replace("□", variable), variable)
    return None

"""확인된 문제와 학생 풀이를 입력 프로필별로 비교하는 공통 검증기.

수와 식은 Fraction으로 계산하고, 일차방정식은 한 변수의 유일해를 비교한다.
부등식·그래프·도수분포표·구조화된 추론 등은 유형별 검증 규칙을 사용한다.
기호 정규화는 공통으로 적용하고 지원하지 않는 표기나 미확인 줄은 구분한다.
"""
# 미확인·읽지 못한 줄은 오답으로 단정하지 않고 확인을 요청
# 생략한 연산·설명·학생의 의도는 증명하지 않음
# 서비스는 매번 새로 검증하는 solution_service.evaluate_reviewed_solution을 사용
# 입력 필드는 아래 상수, 전체 연결 계약은 해당 공개 진입점에서 확인
# confirmed와 revision의 승인·갱신은 상위 서버의 책임

from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
import re
from string import ascii_letters, digits

from .formula_text import top_level_separators, unwrap_parentheses


VERIFIER_VERSION = "linear-equation-v1.0.8"
EXPRESSION_PROFILE = "linear-expression-v1"
INTEGER_PROFILE = "integer-arithmetic-v1"
RATIONAL_PROFILE = "rational-arithmetic-v1"
SUBSTITUTION_PROFILE = "substitution-v1"
ORDER_PROFILE = "rational-order-v1"
RECOVERY_PROFILE = "linear-expression-recovery-v1"
TRANSFORM_PROFILE = "linear-equation-transform-v1"
INEQUALITY_PROFILE = "linear-inequality-v1"
GRAPH_PROFILE = "linear-graph-v1"
FREQUENCY_PERCENTAGE_PROFILE = "frequency-percentage-v1"
NUMBER_THEORY_PROFILE = "number-theory-v1"
STRUCTURED_REASONING_PROFILE = "structured-reasoning-v1"
ASSESSMENT_REASONING_REQUIRED = "assessment_reasoning_required"
_INTEGER_ANSWER = r"[+-]?[0-9]+"
_RATIONAL_ANSWER = r"[+-]?(?:[0-9]+/[0-9]+|[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
_WORK_ARROW = re.compile(r"→|⇒|->|\\(?:Rightarrow|rightarrow|implies)\b")
MAX_TEXT = 512
MAX_TOKENS = 256
MAX_DEPTH = 32
MAX_NUMBER_DIGITS = 32
MAX_FRACTION_BITS = 4096
MAX_STEPS = 100
PROBLEM_FIELDS = {"schema_version", "id", "revision", "equation", "variable", "domain", "confirmed", "profile"}
WORK_FIELDS = {"schema_version", "problem_id", "problem_revision", "steps"}
STEP_FIELDS = {"id", "text", "state", "confirmed"}
_FRACTION = re.compile(r'\\(?:dfrac|tfrac|frac)\s*(?:\{([^{}]+)\}|([0-9]))\s*(?:\{([^{}]+)\}|([0-9]))')
_MATH_GLYPHS = {ord(symbol) + 0xFEE0: symbol for symbol in ascii_letters + digits + "+-*/.()=<>[]"}
_MATH_GLYPHS.update(str.maketrans("−‒﹣×⋅∙∗⁄∕", "---****//"))
_LATEX_OPERATOR = re.compile(r'\\(cdot|times|ast|div)(?![A-Za-z])')


def normalize_math_operators(text, *, preserve_division=False):
    """같은 뜻의 연산 기호만 통일하고 수와 수 사이의 공백은 유지한다."""
    if text.isascii() and '\\' not in text:
        return text
    text = text.translate(_MATH_GLYPHS)
    # 기하에서 A·B·C는 점의 순서를 나타내기도 한다. 나열 부호는 그대로 둔다.
    if '·' in text:
        text = re.sub(r'(?<=[\da-z)\]}])·|·(?=\s*[\da-z(\\\[{])', '*', text)
    if '\\' in text:
        text = _LATEX_OPERATOR.sub(lambda match: '÷' if match[1] == 'div' else '*', text)
    return text if preserve_division else text.replace('÷', '/')


def ambiguous_divisor(text):
    """나눗셈 기호 뒤의 a/b가 한 분수인지 연속 나눗셈인지 구별할 수 없다."""
    value = normalize_math_operators(text, preserve_division=True)
    return bool(re.search(r'÷\s*[+-]?[\d.]+\s*/|/\s*[+-]?[\d.]+\s*/\s*[+-]?[\d.]+\s*/', value))


class _ExpressionIssue(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class _Token:
    value: str
    implicit: bool = False


@dataclass(frozen=True)
class _Linear:
    """계수가 소거돼도 변수 등장 흔적을 남겨 지원 범위를 보수적으로 검사한다."""

    coefficient: Fraction
    constant: Fraction
    contains_variable: bool = False
    bare_variable: bool = False
    second_coefficient: Fraction | int = 0


def _bounded(value):
    for item in (value.coefficient, value.constant, value.second_coefficient):
        if item and max(item.numerator.bit_length(), item.denominator.bit_length()) > MAX_FRACTION_BITS:
            raise _ExpressionIssue("expression_limit", "수식 계산 범위를 넘었습니다. 더 짧은 식을 확인해 주세요.")
    return value


def _tokens(text, variable):
    """허용 기호와 명확한 생략 곱셈만 읽고 모호한 표기는 보류한다."""
    # 뜻이 명확한 문자만 치환한다. 원문은 결과에 남기고 틀린 계산은 고치지 않는다.
    translated = normalize_math_operators(text).replace('·', '*')
    result, pos = [], 0
    pattern = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)|[A-Za-z]|[+*/()=\-]")
    while pos < len(translated):
        if translated[pos].isspace():
            pos += 1
            continue
        match = pattern.match(translated, pos)
        if match is None:
            raise _ExpressionIssue("unsupported_notation", "현재 문법으로 읽을 수 없는 기호나 설명이 있습니다.")
        value = match.group()
        if value.isalpha() and value not in variable:
            raise _ExpressionIssue("unsupported_variable", "확인된 변수 외의 문자가 있습니다.")
        if value[0].isdigit() or value[0] == ".":
            if sum(c.isdigit() for c in value) > MAX_NUMBER_DIGITS:
                raise _ExpressionIssue("expression_limit", "숫자가 너무 깁니다. 원문을 확인해 주세요.")
        result.append(_Token(value))
        if len(result) > MAX_TOKENS:
            raise _ExpressionIssue("expression_limit", "수식의 기호가 너무 많습니다.")
        pos = match.end()

    expanded = []
    for token in result:
        if expanded:
            previous = expanded[-1].value
            is_number = lambda s: bool(s) and (s[0].isdigit() or s[0] == ".")
            # x1은 첨자 변수일 수도 있으므로 확인 없이 x*1로 읽지 않는다.
            if previous in variable and is_number(token.value):
                raise _ExpressionIssue("ambiguous_notation", "변수 뒤의 숫자 표기는 곱셈인지 확인이 필요합니다.")
            left_factor = is_number(previous) or previous in variable or previous == ")"
            right_factor = token.value in variable or token.value == "("
            if left_factor and right_factor:
                expanded.append(_Token("*", implicit=True))
        expanded.append(token)
        if len(expanded) > MAX_TOKENS:
            raise _ExpressionIssue("expression_limit", "수식의 기호가 너무 많습니다.")
    return expanded


class _Parser:
    """입력을 코드로 실행하지 않고 허용 문법만 직접 해석한다."""

    def __init__(self, tokens, variable):
        self.tokens, self.variable, self.index = tokens, variable, 0

    def current(self):
        return self.tokens[self.index].value if self.index < len(self.tokens) else None

    def expression(self, depth=0):
        value = self.product(depth)
        while self.current() in ("+", "-"):
            op = self.current()
            self.index += 1
            other = self.product(depth)
            sign = 1 if op == "+" else -1
            value = _bounded(_Linear(value.coefficient + sign * other.coefficient,
                                     value.constant + sign * other.constant,
                                     value.contains_variable or other.contains_variable,
                                     second_coefficient=value.second_coefficient + sign * other.second_coefficient))
        return value

    def product(self, depth):
        """곱셈·나눗셈을 계산하되 비선형식·변수 분모·모호한 나눗셈은 보류한다."""
        value = self.factor(depth)
        previous_op = None
        while self.current() in ("*", "/"):
            token = self.tokens[self.index]
            if token.implicit and previous_op == "/":
                raise _ExpressionIssue("ambiguous_division", "나눗셈 뒤의 암묵적 곱셈은 괄호로 확인해 주세요.")
            self.index += 1
            other = self.factor(depth)
            if token.value == "*":
                if value.contains_variable and other.contains_variable:
                    raise _ExpressionIssue("nonlinear_expression", "변수끼리의 곱은 현재 검증 범위 밖입니다.")
                value = _bounded(_Linear(value.coefficient * other.constant + other.coefficient * value.constant,
                                         value.constant * other.constant,
                                         value.contains_variable or other.contains_variable,
                                         second_coefficient=(value.second_coefficient * other.constant
                                         + other.second_coefficient * value.constant)
                                         if value.second_coefficient or other.second_coefficient else 0))
            else:
                if other.contains_variable:
                    raise _ExpressionIssue("variable_denominator", "변수가 분모에 있는 식은 현재 검증 범위 밖입니다.")
                if other.constant == 0:
                    raise _ExpressionIssue("division_by_zero", "확인된 식에 0으로 나누는 연산이 있습니다.")
                value = _bounded(_Linear(value.coefficient / other.constant, value.constant / other.constant,
                                         value.contains_variable,
                                         second_coefficient=value.second_coefficient and value.second_coefficient / other.constant))
            previous_op = token.value
        return value

    def factor(self, depth):
        if depth > MAX_DEPTH:
            raise _ExpressionIssue("expression_limit", "괄호나 부호의 중첩이 너무 깊습니다.")
        current = self.current()
        if current in ("+", "-"):
            self.index += 1
            inner = self.factor(depth + 1)
            sign = 1 if current == "+" else -1
            return _bounded(_Linear(sign * inner.coefficient, sign * inner.constant,
                                    inner.contains_variable, inner.bare_variable and sign == 1,
                                    sign * inner.second_coefficient))
        if current == "(":
            self.index += 1
            value = self.expression(depth + 1)
            if self.current() != ")":
                raise _ExpressionIssue("invalid_syntax", "괄호의 짝을 확인해 주세요.")
            self.index += 1
            return value
        if current and current == self.variable[:1]:
            self.index += 1
            return _Linear(Fraction(1), Fraction(0), True, True)
        if current and current == self.variable[1:]:
            self.index += 1
            return _Linear(Fraction(0), Fraction(0), True, second_coefficient=Fraction(1))
        if current is not None and (current[0].isdigit() or current[0] == "."):
            self.index += 1
            try:
                number = Fraction(current)
            except (ValueError, ZeroDivisionError):
                raise _ExpressionIssue("invalid_syntax", "숫자 표기를 확인해 주세요.") from None
            return _Linear(Fraction(0), number)
        raise _ExpressionIssue("invalid_syntax", "등식의 항이나 연산 기호를 확인해 주세요.")


def _equation_sides(text, variable):
    """해 검증과 풀이 근거에서 사용할 양변을 한 번 파싱한다."""
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue("expression_limit", "한 줄의 수식이 너무 깁니다.")
    tokens = _tokens(text, variable)
    if sum(t.value == "=" for t in tokens) != 1:
        raise _ExpressionIssue("invalid_syntax", "한 줄에는 등호가 하나인 식이 필요합니다.")
    parser = _Parser(tokens, variable)
    left = parser.expression()
    if parser.current() != "=":
        raise _ExpressionIssue("invalid_syntax", "등호 앞의 표기를 확인해 주세요.")
    parser.index += 1
    right = parser.expression()
    if parser.current() is not None:
        raise _ExpressionIssue("invalid_syntax", "한 줄의 식을 끝까지 해석할 수 없습니다.")
    return left, right


def _equation(text, variable):
    """등식의 정확한 해와 답 형태를 구한다. root=None이면 유일해가 없다."""
    return _equation_result(*_equation_sides(text, variable))


def _equation_result(left, right):
    coefficient, constant = left.coefficient - right.coefficient, left.constant - right.constant
    root = -constant / coefficient if coefficient else None
    complete = ((left.bare_variable and not right.contains_variable)
                or (right.bare_variable and not left.contains_variable))
    return {"coefficient": coefficient, "constant": constant, "root": root, "complete": complete}


def normalize_math_text(text, *, formula_only=False):
    """문제와 풀이에서 공유하는 연산 기호와 LaTeX 수식 표기를 평문으로 옮긴다."""
    text = normalize_math_operators(text)
    text = re.sub(r'\\(?:left|right)\b|\\(?:displaystyle|textstyle|qquad|quad)(?![A-Za-z])|\\[,;!: ]', ' ', text)
    text = re.sub(r'(?<=[\d.])(?:\\[()[\]]|\$)+(?=[\d.])', ' ', text)
    text = re.sub(r'\\[()[\]]|\$', '', text)
    for _ in range(12):
        before = text

        def fraction(match):
            numerator = (match[1] or match[2]).strip()
            denominator = (match[3] or match[4]).strip()
            # 분모에 부호가 붙거나 분자가 식이어도 앞 숫자와의 연산을 추측하지 않는다.
            prefix = text[:match.start()].rstrip()
            # 일반 문장에는 '1. 분수' 같은 목록 번호가 있을 수 있다.
            decimal_point = formula_only and prefix.endswith('.') and prefix[-2:-1].isdigit()
            if decimal_point or (prefix and prefix[-1].isdigit()):
                raise _ExpressionIssue('ambiguous_notation', '대분수인지 곱셈인지 확인해 주세요.')
            if re.fullmatch(r'[+-]?\d+', numerator) and re.fullmatch(r'\d+', denominator):
                return f'({numerator}/{denominator})'
            return f'(({numerator})/({denominator}))'

        text = _FRACTION.sub(fraction, text)
        if text == before:
            break
    return text.strip()


_STEP_LABEL = re.compile(r"^(?:풀이|[1-9][0-9]{0,2}\s*단계)\s*[:：]\s*")
_ANSWER_PREFIX = re.compile(r"^(?P<label>(?:정답|답)\s*(?:은|는|[:：])\s*)")
_ANSWER_SUFFIX = re.compile(r"\s*(?:입니다|이에요|예요|이다)\s*\.?$")
_SINGLE_NUMBER = re.compile(rf"{_RATIONAL_ANSWER}|[+-]?\({_RATIONAL_ANSWER}\)")
_TRANSITION = re.compile(r'^(?:(?P<conclusion>∴|따라서|그러므로|결국)|정리하면|계산하면)\s*[,，:：]?\s*')
_STATEMENT = re.compile(
    r'^(?P<label>[a-z](?:\s*의\s*값)?|[A-Z]{2}(?:\s*의\s*길이)?|'
    r'겉넓이|밑넓이|옆넓이|넓이|부피|높이|반지름|지름)\s*(?:은|는)\s*(?=[+\-−(\dπ√$\\])'
)


def normalize_work_statement(text, *, preserve_answer_prefix=False):
    """Strip neutral framing only. Keep claims, uncertainty and operation descriptions."""
    body = _STEP_LABEL.sub('', text.strip())
    transition = _TRANSITION.match(body)
    if transition:
        body = body[transition.end():]
    body, declared = _ANSWER_PREFIX.subn('', body)
    body = body.strip()
    # For a set of roots, one intermediate value and one declared final
    # answer have different meanings. Keep this evidence through cleanup.
    prefix = ''
    if preserve_answer_prefix:
        if declared:
            prefix = '답:'
        elif transition and transition['conclusion']:
            prefix = '∴'
    formula = _ANSWER_SUFFIX.sub('', body).strip()
    if statement := _STATEMENT.match(formula):
        label = statement['label'].split('의')[0].strip()
        return prefix + label + '=' + formula[statement.end():]
    # A predicate such as “해이다” or “자연수이다” is itself evidence.
    return prefix + (body if re.search('[가-힣]', formula) else formula)


def _math_line(text, *, answer=False):
    """하나의 수식 전체를 감싼 표식만 허용한다. 여러 구간을 한 식으로 붙이지 않는다."""
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue("expression_limit", "한 줄의 수식이 너무 깁니다.")
    math = text.strip()
    if answer:
        math = normalize_work_statement(math)
    for opening, closing in (("$$", "$$"), ("$", "$"), (r"\(", r"\)"), (r"\[", r"\]")):
        if math.startswith(opening) and math.endswith(closing):
            math = math[len(opening):-len(closing)].strip()
            break
    # 중간 구분자를 지우면 독립된 숫자나 수식이 붙을 수 있다.
    if re.search(r"\\[()\[\]]|\$", math):
        raise _ExpressionIssue("unsupported_notation", "수식의 범위를 한 줄로 확인해 주세요.")
    if ambiguous_divisor(math):
        raise _ExpressionIssue("ambiguous_divisor", "나누는 수가 분수라면 분수 전체를 괄호로 묶어 주세요.")
    return normalize_math_text(math, formula_only=True)


def normalize_linear_work(text):
    """단계에 포함된 양변 연산 설명은 별도 해석이 필요하다."""
    return _math_line(text, answer=True)


_BOTH_SIDES = r"(?:양변|양쪽)\s*(?:에서|에|을|를)\s*"
_WORK_AMOUNT = rf"{_RATIONAL_ANSWER}\s*(?:으로|로|을|를)\s*"
_WORK_VERBS = {"더하": "+", "더해": "+", "더함": "+", "빼": "-", "뺌": "-",
               "곱하": "*", "곱해": "*", "곱함": "*", "나누": "/", "나눠": "/", "나눔": "/"}
_WORK_VERB = r"(?:더하|더해|빼|곱하|곱해|나누|나눠)"
_BOTH_SIDES_WORK = re.compile(
    rf"^{_BOTH_SIDES}(?P<operations>(?:{_WORK_AMOUNT}{_WORK_VERB}고\s*){{0,2}}"
    rf"{_WORK_AMOUNT}{_WORK_VERB})(?:면|니까|서)\s*[,，]?\s*"
    rf"(?:분모를\s*없애(?:면|서)\s*[,，]?\s*)?(?P<equation>.+)$"
)
_PARENTHETICAL_WORK = re.compile(
    rf"^(?P<equation>.+?)\s*[（(]{_BOTH_SIDES}"
    rf"(?P<operations>{_WORK_AMOUNT}(?:더함|뺌|곱함|나눔))[)）]\s*\.?$"
)
_WORK_OPERATION = re.compile(
    rf"(?P<amount>{_RATIONAL_ANSWER})\s*(?:으로|로|을|를)\s*(?P<verb>{'|'.join(_WORK_VERBS)})"
)


def _linear_step(text, variable):
    """명시한 양변 연산과 단독 정답을 구분해 풀이 근거를 보존한다."""
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue("expression_limit", "한 줄의 수식이 너무 깁니다.")
    normalized = _TRANSITION.sub('', _STEP_LABEL.sub("", text.strip())).translate(_MATH_GLYPHS)
    if match := (_BOTH_SIDES_WORK.fullmatch(normalized) or _PARENTHETICAL_WORK.fullmatch(normalized)):
        operations = tuple((_WORK_VERBS[item["verb"]], item["amount"])
                           for item in _WORK_OPERATION.finditer(match["operations"]))
        return normalize_linear_work(match["equation"]), operations, False
    line = normalize_linear_work(text)
    prefix = _ANSWER_PREFIX.match(normalized)
    if (variable and prefix and prefix["label"]
            and _SINGLE_NUMBER.fullmatch(re.sub(r"\s*/\s*", "/", line))):
        # 정답으로 적은 분수는 원래 계수로 나눈 풀이를 보여 준 것이 아니다.
        return f"{variable}={line}", None, True
    return line, None, False


def split_linear_work(text, variable=None):
    """확인된 미지수가 주어진 경우에만 명시적인 단독 수치 답을 등식으로 읽는다."""
    equation, operations, _ = _linear_step(text, variable)
    return equation, operations


def _matches_stated_operation(before, after, operations):
    if before is None:
        raise _ExpressionIssue("previous_equation_unconfirmed", "먼저 바로 앞 등식을 확인해 주세요.")
    expected = [(side.coefficient, side.constant) for side in before]
    for operator, amount_text in operations:
        amount = expression_value(amount_text, "")[1]
        if operator in "*/":
            if amount == 0:
                raise _ExpressionIssue("noninvertible_operation", "0을 곱하거나 0으로 나누면 같은 해를 확인할 수 없어요.")
            factor = amount if operator == "*" else 1 / amount
            expected = [(coefficient * factor, constant * factor) for coefficient, constant in expected]
        else:
            shift = amount if operator == "+" else -amount
            expected = [(coefficient, constant + shift) for coefficient, constant in expected]
    return sorted(expected) == _relation_shape(after)


def expression_notation(text):
    """종류가 맞는 괄호를 확인한 뒤 같은 계산 기호로 읽는다."""
    text = text.translate(str.maketrans({"（": "(", "）": ")"}))
    closing = {"(": ")", "[": "]", "{": "}"}
    stack = []
    for character in text:
        if character in closing:
            stack.append(closing[character])
        elif character in ")]}":
            if not stack or stack.pop() != character:
                raise _ExpressionIssue("invalid_syntax", "괄호의 짝을 확인해 주세요.")
    if stack:
        raise _ExpressionIssue("invalid_syntax", "괄호의 짝을 확인해 주세요.")
    return text.translate(str.maketrans({"[": "(", "]": ")", "{": "(", "}": ")"}))


def expression_value(text, variable):
    """문자 한 개의 식을 정확한 계수와 상수 쌍으로 계산한다."""
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue("expression_limit", "한 줄의 수식이 너무 깁니다.")
    return _expression_value_from_tokens(_tokens(expression_notation(text), variable), variable)


def _expression_value_from_tokens(tokens, variable):
    if len(tokens) > MAX_TOKENS:
        raise _ExpressionIssue("expression_limit", "수식의 기호가 너무 많습니다.")
    parser = _Parser(tokens, variable)
    value = parser.expression()
    if parser.current() is not None:
        raise _ExpressionIssue("invalid_syntax", "한 줄의 식을 끝까지 해석할 수 없습니다.")
    return value.coefficient, value.constant


def is_simplified_expression(text, variable):
    """전개한 뒤 문자항과 상수항을 각각 한 항으로 정리했는지 확인한다."""
    number = r"(?:\d+(?:\.\d*)?|\.\d+)(?:/(?:\d+(?:\.\d*)?|\.\d+))?"
    scalar = rf"(?:{number}|\([+-]?{number}\))"
    term = rf"(?:{scalar}\*?)?{re.escape(variable)}(?:/\d+)?"
    pattern = rf"[+-]?(?:{term}(?:[+-]{scalar})?|{scalar}(?:[+-]{term})?)"
    compact = "".join(normalize_math_operators(text).split())
    return re.fullmatch(pattern, compact) is not None


def expression_parts(text, variable):
    """풀이 한 줄의 등호가 연결한 식을 각각 검증한다."""
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue("expression_limit", "한 줄의 수식이 너무 깁니다.")
    parts = expression_notation(text).replace("＝", "=").split("=")
    return [(part, expression_value(part, variable)) for part in parts]


def _numeric_parts(text, variable):
    # 수의 계산에서는 문자가 들어간 줄을 중간 단계로 해석하지 않는다.
    if re.search(r"[A-Za-z]", text):
        raise _ExpressionIssue("unsupported_variable", "수의 계산에는 숫자로 풀이를 적어 주세요.")
    return expression_parts(text, variable)


def _relation_shape(sides):
    return sorted((side.coefficient, side.constant) for side in sides)


def _relation_terms(text, variable):
    sides = re.split(r'<=|>=|[=<>]', text, maxsplit=1)
    return frozenset(tuple(token.value for token in _tokens(side, variable) if token.value not in '()')
                     for side in sides)


def _work_relations(text):
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue('expression_limit', '한 줄의 수식이 너무 깁니다.')
    return _WORK_ARROW.split(text)


def _isolated_side(sides):
    for index, side in enumerate(sides):
        if side.coefficient == 1 and side.constant == 0 and sides[1 - index].coefficient == 0:
            return index
    return None


def _scalar_splits(text, operators):
    for index in top_level_separators(text, operators):
        if index and text[index - 1] not in '+-*/':
            yield text[:index], text[index], text[index + 1:]


def _difference_matches(operation, first, second, minuend, subtrahend):
    if operation == '-':
        return second != 0 and (first, second) == (minuend, subtrahend)
    return operation == '+' and first != 0 and second != 0 and {first, second} == {minuend, -subtrahend}


def _shows_unit_divisor(text, left, right):
    # Dividing by the written coefficient difference is work even when it evaluates to 1.
    minuend, subtrahend = sorted((left.coefficient, right.coefficient), reverse=True)
    for before, operation, after in _scalar_splits(unwrap_parentheses(text), '+-'):
        first, second = (expression_value(term, '')[1] for term in (before, after))
        if _difference_matches(operation, first, second, minuend, subtrahend):
            return True
    return False


def _worked_relation(source, text, original_sides, sides, variable, isolated, proof_open):
    if isolated is None:
        if _relation_shape(sides) != _relation_shape(original_sides):
            # An arbitrary equivalent relation written after the answer can be built from that answer.
            return proof_open
        # Expansion can change written terms without changing either side's coefficients.
        before, after = (_relation_terms(value, variable) for value in (source, text))
        return before != after and sum(map(len, after)) <= sum(map(len, before))
    scalar_side = 1 - isolated
    if sides[scalar_side].contains_variable:
        return False
    scalar = text.split('=')[scalar_side].strip()
    scalar = unwrap_parentheses(''.join(scalar.split()).translate(str.maketrans('−×÷', '-*/')))
    left, right = original_sides
    coefficient = left.coefficient - right.coefficient
    numerator = right.constant - left.constant
    for before, operator, after in _scalar_splits(scalar, '+-*/'):
        first, second = (expression_value(term, '')[1] for term in (before, after))
        if operator == '/' and (first, second) in {(numerator, coefficient), (-numerator, -coefficient)}:
            if (coefficient != 1 and second != 1) or (second == 1 and _shows_unit_divisor(after, left, right)):
                return True
        if coefficient == 1 and left.constant and _difference_matches(operator, first, second, right.constant, left.constant):
            return True
    return False


def _equation_calculation(text, variable, root, source, original_sides, proof_open, *, collect_proof):
    """Check a line of equations or an isolated answer with a scalar calculation chain."""
    grounded = False
    for line in _work_relations(text):
        parts = line.replace('＝', '=').split('=')
        # x=6/2=3 retains the equation and checks each subsequent scalar, including a wrong claim.
        if (len(parts) > 2 and not re.search(r'[A-Za-z]', '='.join(parts[:-1]))
                and re.search(r'[A-Za-z]', parts[-1])):
            parts.reverse()
        relation = '='.join(parts[:2])
        sides = _equation_sides(relation, variable)
        parsed = _equation_result(*sides)
        if parsed['root'] != root or any(
                expression_value(value, '')[1] != sides[1].constant for value in parts[2:]):
            return False, parsed['complete'], False, proof_open, sides
        if len(parts) > 2 and sides[1].contains_variable:
            raise _ExpressionIssue('invalid_syntax', '수만 계산하는 등호는 한 줄에 이어 쓸 수 있어요.')
        isolated = _isolated_side(sides)
        if collect_proof and not grounded:
            grounded = _worked_relation(source, relation, original_sides, sides, variable, isolated, proof_open)
        proof_open = proof_open and isolated is None
    return True, parsed['complete'], grounded, proof_open, sides


def _without_neutral_operations(text, variable):
    """Remove neutral operations to recognize a decorated answer without changing its judgement."""
    atom = re.compile(rf'[+-]?(?:\d+(?:\.\d*)?|\.\d+|{re.escape(variable)})')

    def reduce_spelling(value):
        value = unwrap_parentheses(value)
        for operators in ('+-', '*/'):
            operator_index = max((index for index in top_level_separators(value, operators)
                                  if index and value[index - 1] not in '+-*/'), default=None)
            if operator_index is None:
                continue
            left, operation, right = value[:operator_index], value[operator_index], value[operator_index + 1:]
            neutral = (0, 0 if operation in '+-' else 1)
            if expression_value(right, variable) == neutral:
                return reduce_spelling(left)
            if operation in '+*' and expression_value(left, variable) == neutral:
                return reduce_spelling(right)

            parts = []
            for operand in (left, right):
                reduced = reduce_spelling(operand)
                grouped = unwrap_parentheses(operand) != operand and not atom.fullmatch(reduced)
                parts.append(f'({reduced})' if grouped else reduced)
            return operation.join(parts)
        if value[:1] in ('+', '-') and len(value) > 1:
            operand = reduce_spelling(value[1:])
            if atom.fullmatch(operand):
                negative = (value[0] == '-') != operand.startswith('-')
                return ('-' if negative else '') + operand.lstrip('+-')
        return value

    notation = ''.join(token.value for token in _tokens(expression_notation(text), variable))
    return reduce_spelling(notation)


def _worked_expression(parts, source, simplified, variable, proof_open):
    source_terms = _tokens(source, variable)
    for part, _ in parts:
        if not simplified(part) and _tokens(part, variable) == source_terms:
            # An explicit calculation from the original expression can follow a stated answer.
            proof_open = True
            if len(parts) > 1:
                return True, proof_open
        elif proof_open:
            if not (simplified(part) or simplified(_without_neutral_operations(part, variable))):
                return True, proof_open
            proof_open = False
    return False, proof_open


def _mapping(value, fields, label):
    if type(value) is not dict or set(value) != fields:
        raise ValueError(label + " 필드가 계약과 다릅니다.")


def _text(value, label, maximum=255):
    if type(value) is not str or not value.strip() or len(value) > maximum:
        raise ValueError(label + " 값은 길이 제한 안의 비어 있지 않은 문자열이어야 합니다.")


def _validate(problem, work):
    """필드·자료형·줄 ID를 검사한다. 수학적 지원 여부는 verify에서 판단한다."""
    _mapping(problem, PROBLEM_FIELDS, "problem")
    _mapping(work, WORK_FIELDS, "work")
    if problem["schema_version"] != "verification-problem-v1" or work["schema_version"] != "verification-work-v1":
        raise ValueError("지원하지 않는 계약 버전입니다.")
    for name in ("id", "revision", "domain", "profile"):
        _text(problem[name], "problem." + name)
    _text(problem["equation"], "problem.equation", 10000)
    if type(problem["variable"]) is not str or re.fullmatch(r"[A-Za-z]", problem["variable"]) is None:
        raise ValueError("변수는 영문 한 글자여야 합니다.")
    if type(problem["confirmed"]) is not bool:
        raise ValueError("problem.confirmed는 bool이어야 합니다.")
    _text(work["problem_id"], "work.problem_id")
    _text(work["problem_revision"], "work.problem_revision")
    if type(work["steps"]) is not list or len(work["steps"]) > MAX_STEPS:
        raise ValueError("학생 풀이 steps는 100개 이하의 배열이어야 합니다.")
    ids = set()
    for step in work["steps"]:
        _mapping(step, STEP_FIELDS, "step")
        _text(step["id"], "step.id")
        # 글자를 읽지 못한 OCR 영역도 위치를 보존하고 미확인 줄로 다룬다.
        # 빈 문자열을 계약 오류로 버리지 않으며, 확인됐더라도 파서를 통과하지 못한다.
        if type(step["text"]) is not str or len(step["text"]) > 10000:
            raise ValueError("step.text는 10000자 이하의 문자열이어야 합니다.")
        if step["id"] in ids:
            raise ValueError("step.id는 중복될 수 없습니다.")
        ids.add(step["id"])
        if type(step["state"]) is not str or step["state"] not in ("active", "deleted", "uncertain"):
            raise ValueError("step.state는 active/deleted/uncertain 중 하나여야 합니다.")
        if type(step["confirmed"]) is not bool:
            raise ValueError("step.confirmed는 bool이어야 합니다.")


def input_fingerprint(problem: dict, work: dict) -> str:
    """입력 전체와 검증기 버전의 SHA-256 지문을 반환한다.

    승인·인증을 대신하지 않으며 원문·줄 순서·확인 상태를 그대로 반영한다.
    """
    _validate(problem, work)
    payload = {"verifier_version": VERIFIER_VERSION, "problem": problem, "work": work}
    # ASCII 이스케이프로 읽을 수 없는 유니코드도 보존한다. 운영체제별 UTF-8
    # 오류 처리에 의존하지 않으며 원문을 임의로 고치지 않는다.
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def _base(problem, fingerprint):
    return {"schema_version": "verification-result-v1", "verifier_version": VERIFIER_VERSION,
            "problem_id": problem["id"], "problem_revision": problem["revision"],
            "input_fingerprint": fingerprint,
            "judgement": "undetermined", "action": "ask_confirmation",
            "verification_basis": "confirmed_equation_solution_set_in_supported_profile",
            "valid_prefix_until_step_id": None, "first_error_step_id": None,
            "first_observed_error_step_id": None, "earliest_unresolved_step_id": None,
            "completion": "unknown", "steps": []}


def _blocked(result, work, code, reason, action="ask_confirmation"):
    result.update(action=action, reason_code=code, reason=reason)
    result["steps"] = [{"step_id": step["id"], "text": step["text"], "state": step["state"],
                        "judgement": "undetermined", "reason_code": "not_evaluated", "reason": reason,
                        "skipped": step["state"] == "deleted"} for step in work["steps"]]
    return result


def verify(problem: dict, work: dict, *, prepared_problem=None, prepared_target=None, require_reasoning=False) -> dict:
    """현재 관찰 등식들을 원래 식의 해집합과 비교한다.

    계약 위반은 ValueError이며 미확인·미지원 수학은 결과 상태로 반환한다.
    completion은 마지막 답 형태이므로 앞선 오류와 complete가 공존할 수 있다.
    first_observed_error_step_id는 관찰된 첫 오류다. first_error_step_id는
    그보다 앞에 미확인 줄이 없어 최초 오류로 확정할 수 있을 때만 채운다.
    """
    fingerprint = input_fingerprint(problem, work)
    result = _base(problem, fingerprint)
    if work["problem_id"] != problem["id"] or work["problem_revision"] != problem["revision"]:
        return _blocked(result, work, "problem_revision_mismatch", "현재 문제와 풀이가 연결된 문제 버전을 확인해 주세요.")
    if not problem["confirmed"]:
        return _blocked(result, work, "problem_unconfirmed", "원래 문제의 식과 조건을 먼저 확인해 주세요.")
    profile = problem["profile"]
    expression = profile == EXPRESSION_PROFILE
    numeric = profile in (INTEGER_PROFILE, RATIONAL_PROFILE)
    substitution, order, recovery, transform, inequality, graph, percentage = None, None, None, None, None, None, None
    frequency_total = number_theory = structured = None
    reasoning_required, reasoning_seen, proof_open = False, False, True
    if profile == 'linear-equation-v1' and prepared_problem is not None:
        from .frequency_problem import FrequencyTableTotal

        if isinstance(prepared_problem, FrequencyTableTotal) and prepared_problem.target == problem['equation']:
            frequency_total = prepared_problem
    if problem["domain"] != "real" or profile not in {
        INTEGER_PROFILE, RATIONAL_PROFILE, EXPRESSION_PROFILE, SUBSTITUTION_PROFILE, ORDER_PROFILE, RECOVERY_PROFILE,
        TRANSFORM_PROFILE, INEQUALITY_PROFILE, GRAPH_PROFILE, FREQUENCY_PERCENTAGE_PROFILE, NUMBER_THEORY_PROFILE,
        STRUCTURED_REASONING_PROFILE,
        "linear-equation-v1",
    }:
        return _blocked(result, work, "unsupported_profile", "현재는 실수 범위의 유일해 일차방정식만 검증합니다.", "unsupported")
    variable = problem["variable"]
    try:
        if profile == GRAPH_PROFILE:
            from .coordinate_problem import CoordinateProblem
            from .line_reasoning import LINE_FINAL_NEEDS_WORK, ExtendedLineProblem
            from .linear_system import (
                SYSTEM_ASSESSMENT_TYPES, EqualAxisTriangleIntersection, LinearSystem, system_has_reasoning,
            )
            from .linear_function import GraphProblem, check_graph_step, read_graph_problem
            from .reciprocal_problem import ReciprocalPointProblem

            graph = (prepared_problem if isinstance(prepared_problem, (
                     GraphProblem, CoordinateProblem, LinearSystem, ExtendedLineProblem, ReciprocalPointProblem))
                     and prepared_problem.source_text == problem['equation'] else read_graph_problem(problem['equation']))
            if graph is None:
                return _blocked(result, work, 'unsupported_graph', '함수식 또는 두 점의 좌표를 확인해 주세요.', 'unsupported')
            original = graph.answers
        elif profile == NUMBER_THEORY_PROFILE:
            from .number_theory import read_number_theory

            number_theory = read_number_theory(problem['equation'])
            if number_theory is None:
                return _blocked(result, work, 'unsupported_number_theory', '주어진 자연수와 구하려는 값을 확인해 주세요.', 'unsupported')
            original = number_theory.values
        elif profile == STRUCTURED_REASONING_PROFILE:
            from .problem_target import STRUCTURED_REASONING_STATUS, read_structured_reasoning

            if (prepared_target is not None and prepared_target.verification_target == problem['equation']
                    and prepared_target.analysis['status'] == STRUCTURED_REASONING_STATUS):
                structured = prepared_target.problem
            else:
                structured = read_structured_reasoning(problem['equation'])
            if structured is None:
                return _blocked(result, work, 'unsupported_structured_reasoning', '문제의 식과 요구한 답을 확인해 주세요.', 'unsupported')
            original = structured.key
        elif profile == FREQUENCY_PERCENTAGE_PROFILE:
            from .frequency_percentage import FrequencyTablePercentage, read_frequency_percentage

            percentage = (prepared_problem if isinstance(prepared_problem, FrequencyTablePercentage)
                          and prepared_problem.recommendation_text == problem['equation']
                          else read_frequency_percentage(problem['equation']))
            if percentage is None:
                return _blocked(result, work, 'unsupported_frequency_table', '표의 계급과 도수를 확인해 주세요.', 'unsupported')
            original = percentage.answer
        elif profile == INEQUALITY_PROFILE:
            from .linear_inequality import (
                LinearInequality, _notation, check_inequality_relation, check_inequality_step, read_inequality_step,
                read_linear_inequality,
            )

            inequality = (prepared_problem if isinstance(prepared_problem, LinearInequality)
                          and prepared_problem.source_text == problem['equation'] else read_linear_inequality(problem['equation']))
            if inequality is None or inequality.variable != variable:
                return _blocked(result, work, "unsupported_inequality", "해의 경계가 하나인 일차부등식을 확인해 주세요.", "unsupported")
            original = inequality.original.solution
            reasoning_required = not inequality.original.complete
        elif profile == TRANSFORM_PROFILE:
            from .linear_function import read_linear_function
            from .linear_transform import LinearTransform, check_transform_step, read_linear_transform

            transform = (prepared_problem if isinstance(prepared_problem, LinearTransform)
                         and prepared_problem.source_text == problem['equation']
                         else read_linear_transform(problem['equation']) or read_linear_function(problem['equation']))
            if not isinstance(transform, LinearTransform):
                return _blocked(result, work, "unsupported_transform", "확인한 해 또는 비례식의 조건을 확인해 주세요.", "unsupported")
            original = transform.answer
        elif profile == RECOVERY_PROFILE:
            from .expression_recovery import ExpressionRecovery, check_recovery_step, read_expression_recovery

            recovery = (prepared_problem if isinstance(prepared_problem, ExpressionRecovery) and prepared_problem.source_text == problem['equation']
                        else read_expression_recovery(problem['equation']))
            if recovery is None:
                return _blocked(result, work, "unsupported_recovery", "빈칸과 주어진 연산을 확인해 주세요.", "unsupported")
            original = recovery.answer
        elif profile == SUBSTITUTION_PROFILE:
            from .linear_function import read_linear_function
            from .substitution_problem import Substitution, check_step, read_substitution

            substitution = (prepared_problem if isinstance(prepared_problem, Substitution) and prepared_problem.target_text == problem['equation']
                            else read_substitution(problem['equation']) or read_linear_function(problem['equation']))
            if not isinstance(substitution, Substitution):
                return _blocked(result, work, "unsupported_substitution", "식과 문자에 주어진 값을 확인해 주세요.", "unsupported")
            original = substitution.answer
            reasoning_required = len(substitution.tokens) > 1
        elif profile == ORDER_PROFILE:
            from .rational_order import OrderProblem, check_order_step, read_order_problem

            order = (prepared_problem if isinstance(prepared_problem, OrderProblem) and prepared_problem.target_text == problem['equation']
                     else read_order_problem(problem['equation']))
            if order is None:
                return _blocked(result, work, "unsupported_order", "비교할 수와 문제 조건을 확인해 주세요.", "unsupported")
            original = order.answer
        elif numeric:
            source = _math_line(problem["equation"])
            parts = _numeric_parts(source, variable)
            if len(parts) != 1:
                raise _ExpressionIssue("invalid_syntax", "계산할 원래 식 하나를 확인해 주세요.")
            original = parts[0][1]
            answer = _INTEGER_ANSWER if profile == INTEGER_PROFILE else _RATIONAL_ANSWER

            def simplified(text):
                return re.fullmatch(rf"{answer}|[+-]?\({answer}\)", ''.join(text.split())) is not None

            reasoning_required = not simplified(source)
        elif expression:
            source = _math_line(problem["equation"])
            original = expression_value(source, variable)

            def simplified(text):
                return is_simplified_expression(text, variable)

            reasoning_required = not simplified(source)
        else:
            source = _math_line(problem["equation"])
            original_sides = _equation_sides(source, variable)
            original_relation = _equation_result(*original_sides)
            original = original_relation["root"]
            reasoning_required = frequency_total is None and not original_relation["complete"]
    except _ExpressionIssue as error:
        return _blocked(result, work, error.code, str(error), "unsupported")
    if original is None:
        return _blocked(result, work, "nonunique_problem", "해가 없거나 무수히 많은 원문은 현재 검증 범위 밖입니다.", "unsupported")
    if graph is not None:
        basis = ('confirmed_linear_system' if isinstance(graph, LinearSystem) else
                 'confirmed_coordinate_conditions' if isinstance(graph, CoordinateProblem) else 'confirmed_linear_graph_conditions')
        result.update(verification_basis=basis, verifier_version=GRAPH_PROFILE)
    elif number_theory is not None:
        result.update(verification_basis='confirmed_natural_numbers', verifier_version=profile)
    elif structured is not None:
        result.update(verification_basis='confirmed_structured_algebra', verifier_version=profile)
    elif percentage is not None:
        result.update(verification_basis='confirmed_frequency_table_percentage', verifier_version=profile)
    elif frequency_total is not None:
        result.update(verification_basis='confirmed_frequency_table_ratio')
    elif inequality is not None:
        result.update(verification_basis="confirmed_linear_inequality_range", verifier_version=INEQUALITY_PROFILE)
    elif transform is not None:
        result.update(verification_basis="confirmed_transformed_equation", verifier_version=TRANSFORM_PROFILE)
    elif recovery is not None:
        result.update(verification_basis="confirmed_expression_recovery", verifier_version=RECOVERY_PROFILE)
    elif expression:
        result.update(verification_basis="confirmed_linear_expression_coefficients",
                      verifier_version=EXPRESSION_PROFILE)
    elif numeric:
        basis = "confirmed_integer_expression_value" if profile == INTEGER_PROFILE else "confirmed_rational_expression_value"
        result.update(verification_basis=basis, verifier_version=profile)
    elif substitution is not None or order is not None:
        basis = ("confirmed_values_substituted_into_expression" if substitution is not None
                 else "confirmed_rational_order_or_interval")
        result.update(verification_basis=basis, verifier_version=profile)

    prefix_open, previous, first_error_index, unresolved_index = True, None, None, None
    last_active, final_correct, active_count = None, False, 0
    applying = False
    setup_checked = False
    resolved = set()
    linear = profile == "linear-equation-v1" and frequency_total is None
    previous_linear_sides = original_sides if linear else None
    for index, step in enumerate(work["steps"]):
        row = {"step_id": step["id"], "text": step["text"], "state": step["state"],
               "previous_step_id": previous, "judgement": "undetermined", "skipped": False}
        complete = auxiliary = False
        if step["state"] == "deleted" and step["confirmed"]:
            row.update(skipped=True, reason_code="deleted", reason="삭제한 것으로 확인된 줄은 검증 대상에서 제외합니다.")
            result["steps"].append(row)
            continue
        active_count += 1
        last_active = row
        previous = step["id"]
        if step["state"] == "uncertain" or not step["confirmed"]:
            row.update(reason_code="step_unconfirmed", reason="이 줄의 원문·순서·활성 여부를 먼저 확인해 주세요.")
        else:
            try:
                if graph is not None:
                    matches, complete, code, reason = check_graph_step(graph, step['text'], resolved)
                elif number_theory is not None:
                    try:
                        matches, complete, code, reason = number_theory.check_step(
                            step['text'], resolved, require_reasoning=require_reasoning)
                    except ValueError as error:
                        raise _ExpressionIssue('unreadable_number_theory_step',
                                               '이 줄을 곱의 식이나 공약수 목록으로 적어 주세요.') from error
                elif structured is not None:
                    try:
                        statement = normalize_work_statement(
                            step['text'], preserve_answer_prefix=getattr(structured, 'preserve_answer_prefix', False))
                        matches, complete, code, reason = structured.check_step(
                            statement, resolved, require_reasoning=require_reasoning)
                    except _ExpressionIssue:
                        raise
                    except ValueError as error:
                        raise _ExpressionIssue('unreadable_structured_step', structured.unreadable_step) from error
                elif percentage is not None:
                    matches, complete, code, reason = percentage.check_step(step['text'])
                elif frequency_total is not None:
                    matches, complete, code, reason = frequency_total.check_step(step['text'], resolved)
                elif inequality is not None:
                    if (require_reasoning and reasoning_required) or _WORK_ARROW.search(step["text"]):
                        for relation in _work_relations(step["text"]):
                            parsed_step = read_inequality_step(relation, variable)
                            matches, complete, code, reason = check_inequality_relation(inequality, parsed_step)
                            if not matches:
                                break
                            spelling = re.sub(r'<=|>=|<|>', '=', _notation(relation, work=True), count=1)
                            sides = parsed_step.left, parsed_step.right
                            isolated = _isolated_side(sides)
                            if require_reasoning and reasoning_required and not reasoning_seen:
                                reasoning_seen = _worked_relation(
                                    inequality.expression, spelling, (inequality.original.left, inequality.original.right),
                                    sides, variable, isolated, proof_open,
                                )
                            proof_open = proof_open and isolated is None
                    else:
                        matches, complete, code, reason = check_inequality_step(inequality, step["text"])
                elif transform is not None:
                    matches, complete, code, setup_checked = check_transform_step(transform, step["text"], setup_checked)
                elif recovery is not None:
                    matches, complete, code, applying = check_recovery_step(recovery, step["text"], applying)
                elif substitution is not None:
                    matches, complete, code = check_step(substitution, step["text"], resolved=resolved)
                    reasoning_seen |= 'substituted_values' in resolved
                elif order is not None:
                    matches, complete, code, reason = check_order_step(order, step["text"])
                elif numeric or expression:
                    read_parts = _numeric_parts if numeric else expression_parts
                    parts = read_parts(_math_line(step["text"], answer=True), variable)
                    matches = all(value == original for _, value in parts)
                    complete = simplified(parts[-1][0])
                    if require_reasoning and reasoning_required and matches and not reasoning_seen:
                        reasoning_seen, proof_open = _worked_expression(
                            parts, source, simplified, variable, proof_open)
                else:
                    line_text, operation, answer_only = _linear_step(step["text"], variable)
                    # 숫자만으로 한 계산은 바로 앞 방정식을 바꾸지 않는다.
                    auxiliary = (linear and operation is None and "=" in line_text
                                 and not re.search(r"[A-Za-z]", line_text)
                                 and re.search(r"[\d)]\s*[-+*/]", line_text) is not None
                                 and not _WORK_ARROW.search(line_text))
                    if auxiliary:
                        parts = _numeric_parts(line_text, "")
                        matches = all(part_value == parts[0][1] for _, part_value in parts[1:])
                    elif operation is not None:
                        sides = _equation_sides(line_text, variable)
                        parsed = _equation_result(*sides)
                        matches = _matches_stated_operation(previous_linear_sides, sides, operation)
                        complete = parsed["complete"]
                        if matches and proof_open:
                            reasoning_seen |= _relation_shape(previous_linear_sides) != _relation_shape(sides)
                        proof_open = proof_open and _isolated_side(sides) is None
                    elif (require_reasoning and reasoning_required) or _WORK_ARROW.search(line_text) or line_text.count("=") > 1:
                        matches, complete, grounded, proof_open, sides = _equation_calculation(
                            line_text, variable, original, source, original_sides, proof_open,
                            collect_proof=require_reasoning and reasoning_required and not reasoning_seen and not answer_only)
                        reasoning_seen |= grounded
                    else:
                        sides = _equation_sides(line_text, variable)
                        parsed = _equation_result(*sides)
                        matches, complete = parsed["root"] == original, parsed["complete"]
                    if not auxiliary:
                        previous_linear_sides = sides if matches else None
                if transform is not None:
                    if code == 'transform_show_setup':
                        reason = '해가 맞아요. 원래 조건을 등식으로 옮긴 풀이도 보여 주세요.'
                    elif matches:
                        reason = '확인한 조건과 해를 유지하는 등식이에요.'
                    elif code == 'transform_setup':
                        reason = '첫 등식이 원래 문제의 조건을 옮긴 식과 달라요.'
                    elif code == 'transform_first_equation':
                        reason = '미지수가 하나인 식의 해가 이 줄에서 유지돼요.'
                    elif code == 'transform_first_error':
                        reason = '미지수가 하나인 식의 해가 이 줄에서 달라졌어요.'
                    else:
                        reason = '이 줄에서 확인한 등식의 해가 달라졌어요.'
                elif recovery is not None:
                    reason = ("확인한 식과 값이 같아요." if matches else
                              "바르게 적용해야 할 연산과 이 줄의 식을 비교해 주세요." if code == "recovery_apply" else
                              "이 줄에서 주어진 연산을 되돌린 결과와 값이 달라졌어요.")
                elif substitution is not None:
                    reason = {
                        "equivalent_substitution": "문제에서 주어진 값과 대입한 계산을 확인했어요.",
                        "substitution_value_changed": "이 줄에서 문자에 넣은 값이나 그 부호를 확인해 주세요.",
                        "numeric_value_changed": "이 줄에서 원래 식에 값을 넣어 계산한 결과와 값이 달라졌어요.",
                    }[code]
                elif numeric:
                    code, reason = (("equivalent_numeric_expression", "원래 식과 값이 같아요.") if matches else
                                    ("numeric_value_changed", "이 줄에서 원래 식과 값이 달라졌어요."))
                elif expression:
                    code, reason = (("equivalent_expression", "원래 식과 문자항의 계수와 상수항이 같아요.") if matches else
                                    ("linear_expression_changed", "이 줄에서 원래 식과 값이 다른 식이 나왔어요."))
                elif linear:
                    if auxiliary:
                        code, reason = (
                            ("verified_auxiliary_calculation", "이 줄의 보조 계산이 맞아요.") if matches
                            else ("auxiliary_calculation_mismatch", "이 줄의 등호 양쪽을 각각 계산해 같은 값인지 확인해 보세요.")
                        )
                    elif operation is not None:
                        code, reason = (
                            ("verified_stated_operation", "적은 연산을 양변에 적용한 결과가 이 식과 같아요.") if matches
                            else ("stated_operation_mismatch", "앞 식의 양변에 적은 연산을 각각 적용해서 나온 결과와 비교해 보세요.")
                        )
                    elif matches:
                        code = "equivalent_solution_set"
                        reason = "지원 범위에서 확인된 원래 식과 같은 해집합을 유지합니다. 생략한 연산은 추측하지 않습니다."
                    else:
                        code, reason = "solution_set_changed", "이 줄의 식은 확인된 원래 식과 해집합이 다릅니다."
                row.update(judgement="correct" if matches else "incorrect", reason_code=code, reason=reason)
                if recovery is not None:
                    row["recovery_stage"] = "apply" if applying else "inverse"
            except _ExpressionIssue as error:
                row.update(reason_code=error.code, reason=str(error))
                if error.code in {"division_by_zero", "inequality_variable_cancelled", "noninvertible_operation"}:
                    row["judgement"] = "incorrect"
        if row["judgement"] != "correct" and not auxiliary:
            previous_linear_sides = None
        if row["judgement"] == "incorrect" and first_error_index is None:
            first_error_index = index
            result["first_observed_error_step_id"] = step["id"]
        if row["judgement"] == "undetermined" and unresolved_index is None:
            unresolved_index = index
            result["earliest_unresolved_step_id"] = step["id"]
        if prefix_open and row["judgement"] == "correct":
            result["valid_prefix_until_step_id"] = step["id"]
        else:
            prefix_open = False
        if not auxiliary or row["judgement"] != "correct":
            final_correct = complete and row["judgement"] == "correct"
        result["steps"].append(row)

    if active_count == 0:
        result.update(action="first_hint", completion="no_work", reason_code="no_active_work",
                      reason="확인할 활성 풀이가 없습니다. 첫 힌트 흐름으로 진행합니다.")
        return result
    if first_error_index is not None:
        result["judgement"] = "incorrect"
        if unresolved_index is None or first_error_index < unresolved_index:
            result["first_error_step_id"] = result["first_observed_error_step_id"]
    elif unresolved_index is None:
        result["judgement"] = "correct"
        if structured is not None:
            from .graph_drawing import DrawingProblem

            if isinstance(structured, DrawingProblem):
                final_correct |= structured.drawing_complete(result["steps"], resolved, require_reasoning)
    result["action"] = ("ask_confirmation" if unresolved_index is not None
                        and result["first_error_step_id"] is None else "continue")
    result["completion"] = ("complete" if final_correct else "unknown"
                            if last_active["judgement"] == "undetermined" else "incomplete")
    result["reason_code"] = ("observed_error" if first_error_index is not None else
                             "needs_confirmation" if unresolved_index is not None else "verified_observed_steps")
    result["reason"] = "관찰된 식의 타당성과 최종 답의 완료 여부를 구분한 결과입니다."
    if (require_reasoning and reasoning_required and not reasoning_seen
            and result['judgement'] == 'correct' and result['completion'] == 'complete'):
        result.update(completion='incomplete', reason_code=ASSESSMENT_REASONING_REQUIRED)
    if require_reasoning and number_theory is not None and result['judgement'] == 'correct' and last_active['reason_code'] == 'gcd_reasoning_required':
        result.update(completion='incomplete', reason_code=ASSESSMENT_REASONING_REQUIRED)
    if (require_reasoning and structured is not None and result['judgement'] == 'correct'
            and last_active['reason_code'].endswith(('_reasoning_required', '_reason_needed', '_proof_needed'))):
        result.update(completion='incomplete', reason_code=ASSESSMENT_REASONING_REQUIRED)
    if require_reasoning and graph is not None and result['judgement'] == 'correct':
        needs_work = isinstance(graph, ExtendedLineProblem) and last_active['reason_code'] == LINE_FINAL_NEEDS_WORK
        needs_system_work = (final_correct and isinstance(graph, LinearSystem)
                             and not isinstance(graph, EqualAxisTriangleIntersection)
                             and graph.type_code in SYSTEM_ASSESSMENT_TYPES and not system_has_reasoning(graph, resolved))
        if needs_work or needs_system_work:
            result.update(completion='incomplete', reason_code=ASSESSMENT_REASONING_REQUIRED)
    return result

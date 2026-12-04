"""빈칸과 바른 계산에서 같은 일차식 역산을 사용한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import (
    MAX_TEXT, _ExpressionIssue, _equation, expression_notation, expression_parts, expression_value,
    is_simplified_expression, normalize_math_text,
)


BLANK_EXPRESSION = '7103032'
CORRECTED_EXPRESSION = '7103033'
RECOVERY_TYPES = {BLANK_EXPRESSION, CORRECTED_EXPRESSION}
RECOVERY_STATUS = 'expression_recovery'
_FILL = r'(?:다음\s*)?(?:□|빈칸)\s*(?:안에\s*)?알맞은\s*식을\s*(?:구하여라|구하시오|구하세요|써넣어라|쓰시오)'
_FORMULA = r'[A-Za-z0-9\s.()+*/=□-]+'
_BLANK = re.compile(rf'(?:{_FILL}[.:：]?\s*(?P<after>{_FORMULA})|(?P<before>{_FORMULA})\s*(?:에서|일\s*때)\s*[,，]?\s*{_FILL})[.。]?')
_WRONG_OPERATION = re.compile(
    rf'(?P<left>어떤\s*(?:일차식|다항식|식)|{_FORMULA})(?:에|에서)\s*'
    rf'(?P<right>어떤\s*(?:일차식|다항식|식)|{_FORMULA})(?:을|를)\s*'
    r'(?P<correct>더해야|빼어야|빼야)\s*할\s*것을\s*잘못(?:하여|해서)\s*'
    rf'(?P<wrong>더하였더니|더했더니|빼었더니|뺐더니)\s*(?P<result>{_FORMULA})(?:이|가)\s*되었다[.。]\s*'
    r'(?:이때[,，]?\s*)?(?:바르게|옳게)\s*계산한\s*(?:식|결과)(?:을|를)\s*구(?:하여라|하시오|하세요)[.。]?'
)


def _notation(text):
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue('expression_limit', '한 줄의 수식이 너무 깁니다.')
    normalized = normalize_math_text(text).replace(r'\square', '□')
    return expression_notation(normalized.replace(r'\{', '{').replace(r'\}', '}'))


def _isolate(equation, variable):
    if equation.count('□') != 1:
        raise _ExpressionIssue('recovery_blank_count', '빈칸이 하나인 등식을 확인해 주세요.')
    # 같은 문자로 읽어 곱에 문자가 둘이거나 분모에 빈칸이 있는 식을 걸러낸다.
    combined = _equation(equation.replace('□', f'({variable})'), variable)['coefficient']
    left, right = (expression_value(side, variable) for side in equation.replace('□', '(0)').split('='))
    factor = combined - (left[0] - right[0])
    if not factor:
        return None
    return (right[0] - left[0]) / factor, (right[1] - left[1]) / factor


@dataclass(frozen=True)
class ExpressionRecovery:
    source_text: str
    variable: str
    equation: str
    recovered: tuple[Fraction, Fraction]
    answer: tuple[Fraction, Fraction]
    corrected_template: str | None = None

    @property
    def type_code(self):
        return CORRECTED_EXPRESSION if self.corrected_template else BLANK_EXPRESSION


def read_expression_recovery(text):
    if not re.search(r'알맞은\s*식|잘못(?:하여|해서)', text):
        return None
    try:
        source_text = text
        text = _notation(text)
        corrected = None
        if match := _BLANK.fullmatch(text):
            equation = (match['after'] or match['before']).strip(' .。')
        elif match := _WRONG_OPERATION.fullmatch(text):
            left, right = (part.strip() for part in (match['left'], match['right']))
            left, right = ('□' if part.startswith('어떤') else f'({part})' for part in (left, right))
            correct = '+' if match['correct'] == '더해야' else '-'
            wrong = '+' if match['wrong'].startswith('더') else '-'
            if correct == wrong:
                return None
            equation = f'{left}{wrong}{right}={match["result"].strip()}'
            corrected = f'{left}{correct}{right}'
        else:
            return None
        variables = set(re.findall(r'[A-Za-z]', equation))
        if len(variables) != 1:
            return None
        variable = next(iter(variables))
        recovered = _isolate(equation, variable)
        if recovered is None:
            return None
        answer = recovered
        if corrected:
            coefficient, constant = recovered
            answer = expression_value(corrected.replace('□', f'(({coefficient})*{variable}+({constant}))'), variable)
        return ExpressionRecovery(source_text, variable, equation, recovered, answer, corrected)
    except _ExpressionIssue:
        return None


def _simplified(text, variable):
    # 분수 표기에서 생긴 숫자 괄호와 완성된 식 전체의 괄호는 허용한다.
    text = re.sub(r'\((\d+/\d+)\)(?!\s*\*?\s*[A-Za-z])', r'\1', text.strip())
    if match := re.fullmatch(r'\(([^()]*)\)', text):
        text = match[1]
    return is_simplified_expression(text, variable)


def check_recovery_step(problem, text, applying):
    """등식의 빈칸 또는 식의 계수·상수로 역산과 바른 연산을 확인한다."""
    text = _notation(re.sub(r'^\s*답\s*[:：]\s*', '', text))
    correction = problem.corrected_template is not None
    if '□' in text:
        parts = [part.strip() for part in text.split('=')]
        if len(parts) > 1 and (parts[0] == '□' or parts[-1] == '□'):
            expressions = parts[1:] if parts[0] == '□' else parts[:-1][::-1]
            values = [expression_value(part, problem.variable) for part in expressions]
            matches = all(value == problem.recovered for value in values)
            complete = matches and _simplified(expressions[-1], problem.variable)
        else:
            matches = _isolate(text, problem.variable) == problem.recovered
            complete = False
        recovered = matches and (parts[0] == '□' or parts[-1] == '□')
        return matches, complete and not correction, 'recovery_inverse', recovered or applying

    parts = expression_parts(text, problem.variable)
    final, value = parts[-1]
    simplified = _simplified(final, problem.variable)
    same_value = all(pair == value for _, pair in parts)
    if correction and applying and same_value and value == problem.answer:
        return True, simplified, 'recovery_apply', True
    if same_value and value == problem.recovered:
        return True, simplified and not correction, 'recovery_inverse', True
    if correction and same_value and value == problem.answer:
        return True, False, 'recovery_show_work', False
    return False, False, 'recovery_apply' if applying and correction else 'recovery_inverse', applying

"""일차함수의 입력·출력을 기존 대입과 일차방정식 검증에 연결한다."""

from dataclasses import replace
import re

from .linear_transform import LinearTransform
from .step_verifier import MAX_TEXT, _ExpressionIssue, expression_notation, expression_value, normalize_math_text
from .substitution_problem import _parse


LINEAR_FUNCTION_TYPE = '8105010'
LINEAR_FUNCTION_UNIT = (2, 1, '05')
_EXPRESSION = r'[x0-9.\s()+*/-]+'
_VALUE = r'[0-9.\s()+*/-]+'
_STEM = re.compile(
    rf'(?:다음\s*)?(?:일차\s*)?함수\s*'
    rf'(?:y\s*=\s*(?:f\s*\(\s*x\s*\)\s*(?:에서|에\s*대하여)\s*)?(?=f))?'
    rf'(?P<left>y|f\s*\(\s*x\s*\))\s*=\s*(?P<expression>{_EXPRESSION})'
)
_ASK = r'의\s*값(?:을\s*구(?:하여라|하시오|하세요|해\s*보세요)|은)?\s*[.。?]?'
_ASSIGNMENT = re.compile(rf'(?P<given>[xy])\s*=\s*(?P<value>{_VALUE})\s*일\s*때\s*[,，]?\s*(?P<ask>[xy])\s*{_ASK}')
_OUTPUT = re.compile(rf'f\s*\(\s*(?P<value>{_VALUE})\s*\)\s*{_ASK}')
_INPUT = re.compile(
    rf'f\s*\(\s*(?P<unknown>[A-Za-z])\s*\)\s*=\s*(?P<value>{_VALUE})\s*일\s*때\s*[,，]?\s*'
    rf'(?:상수\s*)?(?P=unknown)\s*{_ASK}'
)


def _prompt(text):
    if len(text) > MAX_TEXT or '함수' not in text:
        return None
    try:
        text = re.sub(r'\s*(?:\\square|□)\s*$', '', normalize_math_text(text)).strip()
        return expression_notation(text.replace(r'\{', '{').replace(r'\}', '}'))
    except _ExpressionIssue:
        return None


def linear_function_choice_stem(text):
    """함수식 하나를 공유하는 소문항의 공통 조건을 꺼낸다."""
    prompt = _prompt(text)
    if prompt and (stem := _STEM.match(prompt)) and re.fullmatch(
        r'\s*(?:일\s*때|에\s*대하여)\s*[,，]?\s*다음(?:을|의\s*값을)\s*구(?:하여라|하시오|하세요)[.。:：]?\s*',
        prompt[stem.end():],
    ):
        return f"일차함수 ${stem['left']}={stem['expression'].strip()}$에 대하여 "
    return None


def read_linear_function(source_text):
    prompt = _prompt(source_text)
    stem = _STEM.match(prompt) if prompt else None
    if stem is None:
        return None
    task = re.sub(r'^\s*(?:에\s*대하여|에서|에\s*관하여|일\s*때)\s*[,，]?\s*', '', prompt[stem.end():]).strip()
    left = ''.join(stem['left'].split())
    expression = stem['expression'].strip()
    assigned = _ASSIGNMENT.fullmatch(task) if left == 'y' else None
    requested_output = _OUTPUT.fullmatch(task) if left == 'f(x)' else None
    requested_input = _INPUT.fullmatch(task) if left == 'f(x)' else None
    try:
        if (assigned and assigned['given'] == 'x' and assigned['ask'] == 'y') or requested_output:
            if not expression_value(expression, 'x')[0]:
                return None
            value_text = (assigned or requested_output)['value'].strip()
            value = expression_value(value_text, '')[1]
            problem = _parse({'x': value}, expression)
            label = 'y' if assigned else f"f({''.join(value_text.split())})"
            return replace(problem, source_text=source_text, result_label=label, learning_type=LINEAR_FUNCTION_TYPE) if problem else None
        if (assigned and assigned['given'] == 'y' and assigned['ask'] == 'x') or requested_input:
            value = expression_value((assigned or requested_input)['value'], '')[1]
            unknown = 'x' if assigned else requested_input['unknown']
            label = 'y' if assigned else f'f({unknown})'
            expression = expression.replace('x', unknown)
            return LinearTransform.from_equation(
                source_text, LINEAR_FUNCTION_TYPE, unknown, f'{label}={expression}',
                f'{value}={expression}', given=(label, value),
            )
    except _ExpressionIssue:
        return None
    return None

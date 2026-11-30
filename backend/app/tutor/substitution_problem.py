"""주어진 유리수를 한 식에 대입하는 문제와 학생의 계산 줄을 읽는다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import (
    MAX_TEXT, _ExpressionIssue, _RATIONAL_ANSWER, _expression_value_from_tokens,
    _tokens, expression_notation, expression_value,
)


SUBSTITUTION_TYPES = ('7103016', '7103017', '7103018')
_NUMBER = rf'(?:{_RATIONAL_ANSWER}|[+-]?\({_RATIONAL_ANSWER}\))'
_ASSIGNMENT = re.compile(r'\s*([A-Za-z])\s*=\s*(.+?)\s*')
_HEAD = r'다음\s*(?:식)?의\s*값을\s*구(?:하여라|하시오|하세요)\s*[.。:：]?'
_TAIL = r'\s*(?:의\s*값(?:을\s*구(?:하여라|하시오|하세요))?)\s*[.。?]?\s*$'
_CONDITION = re.compile(r'^([A-Za-z][^가-힣]*?)\s*일\s*때\s*[,.，]?\s*(.*)$', re.S)
_LABEL = re.compile(r'(?<![A-Za-z0-9])\(\s*([1-9][0-9]?)\s*\)')
_LABELS = str.maketrans({chr(first+i): f'({i+1})' for first in (0x2460, 0x2474) for i in range(20)})
_FRACTION = re.compile(r'\\(?:dfrac|tfrac|frac)\s*(?:\{([^{}]+)\}|([0-9]))\s*(?:\{([^{}]+)\}|([0-9]))')


@dataclass(frozen=True)
class Substitution:
    values: dict[str, Fraction]
    tokens: tuple[str, ...]
    expression: str
    substituted: str
    answer: Fraction

    @property
    def type_code(self):
        index = 2 if any(value.denominator != 1 for value in self.values.values()) else int(len(self.values) > 1)
        return SUBSTITUTION_TYPES[index]

    @property
    def condition(self):
        return ', '.join(f'{name}={value}' for name, value in self.values.items())

    @property
    def target_text(self):
        return '$' + self.condition + '$일 때, $' + self.expression + '$의 값을 구하여라.'


def _math(text):
    text = text.translate(str.maketrans('−‒﹣－×÷（）＝', '----*/()='))
    text = re.sub(r'\\(?:left|right|displaystyle|textstyle|qquad|quad)\b|\\[,;! ]', ' ', text)
    text = re.sub(r'\\(?:cdot|times)\b', '*', text)
    text = re.sub(r'\\div\b', '/', text)
    text = re.sub(r'\\[()[\]]|\$', '', text)
    for _ in range(12):
        before = text

        def fraction(match):
            numerator = (match[1] or match[2]).strip()
            denominator = (match[3] or match[4]).strip()
            if re.fullmatch(r'[+-]?\d+', numerator) and re.fullmatch(r'\d+', denominator):
                # 대분수와 분수 계수의 생략 곱셈을 구분할 수 있게 괄호를 남긴다.
                prefix = text[:match.start()].rstrip()
                if prefix and prefix[-1].isdigit():
                    raise _ExpressionIssue('ambiguous_notation', '대분수인지 곱셈인지 확인해 주세요.')
                return f'({numerator}/{denominator})'
            return f'(({numerator})/({denominator}))'

        text = _FRACTION.sub(fraction, text)
        if text == before:
            break
    return text.strip()


def _values(text):
    values = {}
    for part in re.split(r'[,，]', text):
        match = _ASSIGNMENT.fullmatch(part)
        if match is None or match[1] in values or not re.fullmatch(_NUMBER, ''.join(match[2].split())):
            return None
        values[match[1]] = expression_value(match[2], 'x')[1]
    return dict(sorted(values.items()))


def _parse(values, expression):
    if not expression or len(expression) > MAX_TEXT:
        return None
    original = _tokens(expression_notation(expression), values)
    tokens = tuple(token.value for token in original)
    if not values.keys() & set(tokens) or '=' in tokens:
        return None
    replace = {name: _tokens(f'({value})', '') for name, value in values.items()}
    substituted = [part for token in original for part in (replace[token.value] if token.value in replace else (token,))]
    # 원식의 생략 곱셈 표시를 보존해 a/bc 같은 식이 대입으로 뜻이 바뀌지 않게 한다.
    answer = _expression_value_from_tokens(substituted, '')[1]
    return Substitution(values, tokens, ''.join(tokens), ''.join(token.value for token in substituted), answer)


def read_substitution(text):
    if len(text) > 2000 or not re.search(r'일\s*때', text):
        return None
    try:
        cleaned = _math(text)
        heading = re.match(_HEAD, cleaned)
        if heading:
            cleaned = cleaned[heading.end():].strip()
        match = _CONDITION.fullmatch(cleaned)
        if match is None or (values := _values(match[1])) is None:
            return None
        expression = re.sub(r'^식\s+', '', match[2])
        tail = re.search(_TAIL, expression)
        if heading or tail:
            return _parse(values, (expression[:tail.start()] if tail else expression).strip(' .。'))
    except _ExpressionIssue:
        return None
    return None


def substitution_choices(text):
    """명시된 소문항 번호와 주어진 대입값을 함께 보존한다."""
    if len(text) > 2000 or not re.search(r'일\s*때', text) or not re.search(_HEAD, text):
        return []
    # '(정수)'는 식에도 나오므로 문제 머리말 뒤 연속 번호일 때만 소문항을 고른다.
    text = text.translate(_LABELS)
    numbered = re.sub(r'\(\s*\$\s*(\d+)\s*\$\s*\)', r'(\1)', text)
    matches = list(_LABEL.finditer(numbered))
    if not 2 <= len(matches) <= 10 or [int(m[1]) for m in matches] != list(range(1, len(matches)+1)):
        return []
    prefix = numbered[:matches[0].start()]
    try:
        cleaned = _math(prefix)
        condition = _CONDITION.fullmatch(cleaned)
        shared = condition and re.fullmatch(_HEAD, condition[2].strip())
        if not shared and not re.fullmatch(_HEAD, cleaned):
            return []
        if shared and _values(condition[1]) is None:
            return []
        choices = []
        for index, marker in enumerate(matches):
            end = matches[index+1].start() if index+1 < len(matches) else len(numbered)
            part = numbered[marker.end():end].strip()
            if not _math(part):
                return []
            if shared:
                part = re.sub(r'\s*\\square(?=\s*\$?\s*$)', '', part)
                target = '$' + condition[1].strip() + '$일 때, ' + part + '의 값을 구하여라.'
            else:
                target = prefix.strip() + ' ' + part
            choices.append((int(marker[1]), part, target, read_substitution(target)))
        return choices if any(choice[3] for choice in choices) else []
    except _ExpressionIssue:
        return []


def _mistaken_values(problem, text):
    """나머지 연산이 원식과 같은 대입 줄에서만 어떤 값이 바뀌었는지 판단한다."""
    numeric = ''.join(token.value for token in _tokens(text, ''))
    if re.fullmatch(_NUMBER, numeric):
        return False
    pattern = ''.join(f'({_NUMBER})' if token in problem.values else re.escape(token) for token in problem.tokens)
    match = re.fullmatch(pattern, numeric)
    return match and any(expression_value(item, 'x')[1] != problem.values[name]
                         for name, item in zip((token for token in problem.tokens if token in problem.values), match.groups()))


def check_step(problem, text):
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue('expression_limit', '한 줄의 수식이 너무 깁니다.')
    text = _math(text)
    if values := _values(text):
        if values.keys() <= problem.values.keys():
            correct = all(problem.values[name] == value for name, value in values.items())
            return correct, False, 'equivalent_substitution' if correct else 'substitution_value_changed'
    for index, part in enumerate(text.split('=')):
        if re.search(r'[A-Za-z]', part):
            if index == 0 and tuple(token.value for token in _tokens(expression_notation(part), problem.values)) == problem.tokens:
                continue
            raise _ExpressionIssue('unsupported_notation', '문자에 값을 넣은 식이나 계산한 값을 적어 주세요.')
        if expression_value(part, 'x')[1] != problem.answer:
            reason = 'substitution_value_changed' if _mistaken_values(problem, part) else 'numeric_value_changed'
            return False, False, reason
    final = ''.join(part.split())
    return True, re.fullmatch(_NUMBER, final) is not None, 'equivalent_substitution'

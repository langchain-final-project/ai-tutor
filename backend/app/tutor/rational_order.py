"""유리수의 비교·정렬과 직접 제시된 범위의 부등호를 검증한다."""

from collections import Counter
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, floor
import re

from .step_verifier import MAX_TEXT, _ExpressionIssue, _equation_sides, expression_notation, expression_value, normalize_math_text
from .substitution_problem import _LABEL, _LABELS


PAIR_TYPE = '7102013'
SORT_TYPE = '7102014'
RANGE_TYPE = '7102015'
ABSOLUTE_COUNT_TYPE = '7102012'
RANGE_COUNT_TYPE = '7102016'
RELATIVE_NUMBER_TYPE = '7102025'
INTEGER_COUNT_TYPES = {ABSOLUTE_COUNT_TYPE, RANGE_COUNT_TYPE}
NUMERIC_ORDER_TYPES = INTEGER_COUNT_TYPES | {RELATIVE_NUMBER_TYPE}
ORDER_TYPES = {PAIR_TYPE, SORT_TYPE, RANGE_TYPE} | NUMERIC_ORDER_TYPES
NUMBER_ORDER_HELP = {
    ABSOLUTE_COUNT_TYPE: '절댓값 조건을 0의 양쪽 범위로 바꿔 보세요. 문제에서 요구한 부호와 경계 포함 여부를 확인한 뒤 정수만 세어요.',
    RANGE_COUNT_TYPE: '아래·위 경계와 포함 여부를 확인하고, 들어가는 가장 작은 정수부터 가장 큰 정수까지 세어요.',
    RELATIVE_NUMBER_TYPE: '‘보다’ 앞의 수를 기준으로 잡아요. ‘만큼 큰’이면 주어진 수를 더하고, ‘만큼 작은’이면 주어진 수를 빼요. 주어진 수의 부호도 보세요.',
}
_NUMBER = r'[+\-]?\s*[(]?\s*[+\-]?\s*(?:\d+(?:\.\d+)?|\.\d+)(?:\s*/\s*\d+)?\s*[)]?'
_ASK_NUMBER = r'구(?:하여라|하시오|하세요|하면)'
_COUNT_TAIL = (rf'(?:인\s*|를\s*만족(?:하는|시키는)\s*|는\s*)?(?:(양의|음의)\s*)?정수'
               rf'(?:\s*([a-z])?\s*의)?\s*(?:개수는|(?:개수를|(?:\s*[a-z])?\s*는\s*모두\s*몇\s*개인지를?|모두\s*몇\s*개인지)\s*{_ASK_NUMBER})')
_RELATIVE_NUMBER = rf'({_NUMBER})\s*보다\s*({_NUMBER})\s*만큼\s*(큰|작은)\s*수'
_SIGN = re.compile(r'<=|>=|[<>=]')
_REVERSE = {'<': '>', '>': '<', '<=': '>=', '>=': '<=', '=': '='}
_PAIR_HEAD = re.compile(
    r'다음\s*(?:(?:□|ㅁ|\\square)\s*안에|두\s*(?:유리)?수\s*사이에)\s*'
    r'(?:알맞은\s*부등호\s*(?:[<>,\s]+\s*(?:중\s*)?)?(?:를\s*)?'
    r'|부등호\s*(?:[<>,\s]+\s*)?(?:중\s*|를\s*)?알맞(?:게|은\s*것을)\s*)'
    r'써\s*넣(?:어라|으세요)[.。:：]?'
)
_PAIR_DISPLAY = r'다음 □ 안에 알맞은 부등호를 써넣어라.'
_SORT_HEAD = re.compile(
    r'다음\s*(?:<보기>\s*의\s*)?(?:유리)?수(?:를|들을)\s*(작은|큰)\s*수부터\s*'
    r'(?:차례로\s*)?(?:나열|배열)(?:하여라|하시오|하세요)[.。:：]?\s*(?:<보기>\s*)?'
)
_RANGE_INSTRUCTION = r'부등호(?:를\s*사용하여|를\s*써서|로)\s*나타내(?:어라|시오|세요)[.。?]?'
_RANGE_TAIL = re.compile(r'(?:를\s*)?' + _RANGE_INSTRUCTION + r'\s*$')
_RANGE_RULES = {
    r'보다\s*크(?:고|다|며)|초과(?:이고|이며|이다)': ('lower', '<'),
    r'보다\s*작지\s*않(?:고|다|으며)|이상(?:이고|이며|이다)': ('lower', '<='),
    r'보다\s*작(?:고|다|으며)|미만(?:이고|이며|이다)': ('upper', '<'),
    r'보다\s*(?:작거나\s*같|크지\s*않)(?:고|다|으며)|이하(?:이고|이며|이다)': ('upper', '<='),
    r'보다\s*크거나\s*같(?:고|다|으며)': ('lower', '<='),
}
_RULE = re.compile(rf'\s*([^가-힣,]+?)\s*({"|".join(_RANGE_RULES)})\s*[,，]?')


@dataclass(frozen=True)
class OrderProblem:
    type_code: str
    target_text: str
    values: tuple[Fraction, ...]
    ascending: bool = True
    variable: str = ''
    inclusions: tuple[str, ...] = ()
    integer_sign: str = ''
    expression: str = ''
    offsets: tuple[Fraction, ...] = ()

    @property
    def instruction(self):
        if self.type_code in INTEGER_COUNT_TYPES:
            return '정수가 속하는 범위를 적어도 돼요. 마지막에는 해당하는 정수의 개수를 적어 주세요.'
        return '문제에서 요구한 수를 마지막에 적어 주세요.'

    @property
    def integer_limits(self):
        lo, hi = self.values
        left, right = self.inclusions
        start = ceil(lo) if left == '<=' else floor(lo) + 1
        stop = floor(hi) if right == '<=' else ceil(hi) - 1
        if self.integer_sign == '양의':
            start = max(start, 1)
        elif self.integer_sign == '음의':
            stop = min(stop, -1)
        return start, stop

    def relative_value(self, expression):
        bindings = {name: value + offset for name, value, offset in zip('ab', self.values, self.offsets)}
        if not self.expression or not set(re.findall('[a-z]', expression)) <= bindings.keys():
            return _value(expression)
        return _value(re.sub(r'[ab]', lambda match: f'({bindings[match[0]]})', expression))

    @property
    def answer(self):
        if self.type_code in INTEGER_COUNT_TYPES:
            start, stop = self.integer_limits
            return max(0, stop - start + 1)
        if self.type_code == RELATIVE_NUMBER_TYPE:
            return self.relative_value(self.expression) if self.expression else self.values[0] + self.offsets[0]
        if self.type_code == PAIR_TYPE:
            return _relation(*self.values)
        if self.type_code == SORT_TYPE:
            return ', '.join(map(str, sorted(self.values, reverse=not self.ascending)))
        lo, hi = self.values
        left, right = self.inclusions
        return f'{lo} {left} {self.variable} {right} {hi}'

    @property
    def key(self):
        if self.type_code in INTEGER_COUNT_TYPES:
            return self.type_code, self.values, self.inclusions, self.integer_sign
        if self.type_code == RELATIVE_NUMBER_TYPE:
            return self.type_code, self.values, self.offsets, self.expression
        if self.type_code == RANGE_TYPE:
            return self.type_code, self.values, self.inclusions
        return self.type_code, tuple(sorted(self.values))


def _normalize(text):
    text = normalize_math_text(text).translate(str.maketrans({'≤': '<=', '≥': '>=', '＜': '<', '＞': '>', '，': ','}))
    for command, character in (('leqslant', '<='), ('geqslant', '>='), ('leq', '<='), ('geq', '>='), ('le', '<='), ('ge', '>='), ('lt', '<'), ('gt', '>')):
        text = re.sub(r'\\' + command + r'(?![A-Za-z])', character, text)
    return text


def _value(text):
    if re.search(r'[A-Za-z]', text):
        raise _ExpressionIssue('order_notation', '주어진 수의 표기를 확인해 주세요.')
    return expression_value(text, 'x')[1]


def _relation(left, right):
    return '<' if left < right else '>' if left > right else '='


def _pair(text):
    parts = re.split(r'\\square|□|ㅁ', text)
    if len(parts) != 2:
        return None
    left, right = (part.strip().rstrip('.。') for part in parts)
    return OrderProblem(PAIR_TYPE, _PAIR_DISPLAY + ' $' + left + r' \square ' + right + '$', (_value(left), _value(right)))


def _range(text):
    # 문장에 명시된 양쪽 경계만 읽는다. 일차부등식 풀이와 조건식 해석은 별도 범위다.
    body = re.sub(r"""[.'’"”]+\s*(?:을|를)?\s*$""", '', text.strip())
    body = body.lstrip(""" '‘"“""")
    if re.match(r'다음(?:을)?[.。:：]?\s+', body):
        body = re.sub(r'^다음(?:을)?[.。:：]?\s+', '', body)
    variable = re.match(r'([A-Za-z])\s*(?:는|은)\s*', body)
    if variable is None:
        return None
    conditions = body[variable.end():]
    values, position = {}, 0
    while part := _RULE.match(conditions, position):
        direction, sign = next(value for pattern, value in _RANGE_RULES.items() if re.fullmatch(pattern, part[2]))
        if direction in values:
            return None
        values[direction] = _value(part[1]), sign
        position = part.end()
    if conditions[position:].strip() or values.keys() != {'lower', 'upper'}:
        return None
    low, left = values['lower']
    high, right = values['upper']
    if low > high or (low == high and (left, right) != ('<=', '<=')):
        return None
    # '작지 않다'를 '이상'으로 고쳐 쓰면 학생이 해석해야 할 표현을 미리 알려주게 된다.
    target = body + '. 부등호를 사용하여 나타내어라.'
    return OrderProblem(RANGE_TYPE, target, (low, high), variable=variable[1], inclusions=(left, right))


def _numeric_order(source, notation):
    text = expression_notation(notation).replace(r'\mid', '|').replace(r'\lvert', '|').replace(r'\rvert', '|')
    text = re.sub(r'\s*(?:\\square|□)\s*$', '', text).strip(' .。?？')
    if '정수' in text:
        for pattern in (
            rf'\|\s*(?P<name>[a-z])\s*\|\s*(?P<sign><=?)\s*(?P<value>{_NUMBER})',
            rf'(?P<value>{_NUMBER})\s*(?P<sign>>=?)\s*\|\s*(?P<name>[a-z])\s*\|',
            rf'절댓값이\s*(?P<value>{_NUMBER})\s*(?P<sign>이하|미만)',
        ):
            if match := re.fullmatch(pattern + r'\s*' + _COUNT_TAIL, text):
                sign, asked = match.groups()[-2:]
                name = match.groupdict().get('name') or asked or 'x'
                bound = _value(match['value'])
                if bound < 0 or asked not in {None, name}:
                    return None
                inclusion = '<=' if match['sign'] in {'<=', '>=', '이하'} else '<'
                return OrderProblem(ABSOLUTE_COUNT_TYPE, source, (-bound, bound), variable=name,
                                    inclusions=(inclusion, inclusion), integer_sign=sign or '')
        if match := re.fullmatch(rf'({_NUMBER})\s*(<=?)\s*([a-z])\s*(<=?)\s*({_NUMBER})\s*{_COUNT_TAIL}', text):
            lo, left, name, right, hi, sign, asked = match.groups()
            values = _value(lo), _value(hi)
            if values[0] <= values[1] and asked in {None, name}:
                return OrderProblem(RANGE_COUNT_TYPE, source, values, variable=name,
                                    inclusions=(left, right), integer_sign=sign or '')
        if match := re.fullmatch(
            rf'두\s*(?:유리)?수\s*({_NUMBER})\s*(?:와|과)\s*({_NUMBER})\s*사이(?:의|에\s*있는)\s*정수의\s*개수를\s*{_ASK_NUMBER}', text,
        ):
            return OrderProblem(RANGE_COUNT_TYPE, source, tuple(sorted(map(_value, match.groups()))),
                                variable='x', inclusions=('<', '<'))
    if '만큼' in text:
        if match := re.fullmatch(
            rf'{_RELATIVE_NUMBER}를\s*a\s*,\s*{_RELATIVE_NUMBER}를\s*b\s*(?:라고|라)\s*할\s*때'
            rf'\s*[,]?\s*([ab]\s*(?:[+-]\s*[ab])?)\s*의\s*값을\s*{_ASK_NUMBER}', text,
        ):
            left, left_step, left_op, right, right_step, right_op, expr = match.groups()
            moves = (_value(left_step) * (1 if left_op == '큰' else -1),
                     _value(right_step) * (1 if right_op == '큰' else -1))
            return OrderProblem(RELATIVE_NUMBER_TYPE, source, (_value(left), _value(right)),
                                expression=re.sub(r'\s+', '', expr), offsets=moves)
        if match := re.fullmatch(
            rf'(?:다음(?:을)?\s*{_ASK_NUMBER}[.。]\s*)?{_RELATIVE_NUMBER}(?:를\s*{_ASK_NUMBER})?', text,
        ):
            start, change, direction = match.groups()
            return OrderProblem(RELATIVE_NUMBER_TYPE, source, (_value(start),),
                                offsets=(_value(change) * (1 if direction == '큰' else -1),))
    return None


def read_order_problem(text):
    if len(text) > 2000 or not any(key in text for key in ('부등호', '나열', '배열', '정수', '만큼')):
        return None
    try:
        notation = _normalize(text)
        if heading := _PAIR_HEAD.match(notation):
            return _pair(notation[heading.end():])
        if heading := _SORT_HEAD.match(notation):
            parts = notation[heading.end():].strip().rstrip('.。').split(',')
            if 3 <= len(parts) <= 15:
                values = tuple(map(_value, parts))
                ascending = heading[1] == '작은'
                direction = '작은' if ascending else '큰'
                target = f'다음 수를 {direction} 수부터 차례로 나열하여라. $' + ', '.join(part.strip() for part in parts) + '$'
                return OrderProblem(SORT_TYPE, target, values, ascending)
        if ending := _RANGE_TAIL.search(notation):
            return _range(notation[:ending.start()])
        if heading := re.match(r'다음을\s*' + _RANGE_INSTRUCTION + r'\s*', notation):
            return _range(notation[heading.end():])
        return _numeric_order(text, notation)
    except _ExpressionIssue:
        return None
    return None


def order_choices(text):
    if len(text) > 2000 or '부등호' not in text:
        return []
    text = text.translate(_LABELS)
    matches = list(_LABEL.finditer(text))
    if not 2 <= len(matches) <= 10 or [int(marker[1]) for marker in matches] != list(range(1, len(matches)+1)):
        return []
    try:
        if not _PAIR_HEAD.fullmatch(_normalize(text[:matches[0].start()])):
            return []
        choices = []
        for index, marker in enumerate(matches):
            end = matches[index+1].start() if index+1 < len(matches) else len(text)
            part = text[marker.end():end].strip()
            problem = read_order_problem(_PAIR_DISPLAY + ' ' + part)
            choices.append((marker[1], part, problem))
        return choices if any(problem for _, _, problem in choices) else []
    except _ExpressionIssue:
        return []


def _pair_check(problem, text):
    if text in _REVERSE:
        sign = text
    else:
        parts = _SIGN.split(text)
        if len(parts) != 2:
            raise _ExpressionIssue('order_notation', '부등호나 두 수를 부등호로 이은 식을 적어 주세요.')
        pair = tuple(map(_value, parts))
        sign = _SIGN.search(text).group()
        if pair != problem.values:
            if pair != problem.values[::-1]:
                raise _ExpressionIssue('order_values', '문제에 나온 두 수를 그대로 사용해 주세요.')
            sign = _REVERSE[sign]
    return sign == problem.answer, True, 'order_direction', '두 수의 부호와 부등호 방향을 함께 확인해 보세요.'


def _sort_check(problem, text):
    links = _SIGN.findall(text)
    parts = [part.strip() for part in (_SIGN.split(text) if links else text.split(','))]
    values = tuple(map(_value, parts))
    if Counter(values) - Counter(problem.values):
        raise _ExpressionIssue('order_values', '문제에 나온 수를 각각 빠짐없이 적었는지 확인해 주세요.')
    if links:
        for index, (left, sign, right) in enumerate(zip(values, links, values[1:])):
            if (sign in {'<', '=', '>'} and _relation(left, right) != sign
                    or sign == '<=' and left > right or sign == '>=' and left < right):
                return False, False, 'order_direction', f'부등호로 이은 {parts[index]}와 {parts[index+1]}를 다시 비교해 볼까요?'
        # 순서가 맞는 부등식은 적은 방향을 뒤집어도 같은 관계를 나타낸다.
        directions = {sign[0] for sign in links if sign != '='}
        if directions == ({'>'} if problem.ascending else {'<'}):
            values = values[::-1]
            parts.reverse()
    for index, (left, right) in enumerate(zip(values, values[1:])):
        if (problem.ascending and left > right) or (not problem.ascending and left < right):
            return False, False, 'order_direction', f'이웃한 {parts[index]}와 {parts[index+1]}의 순서를 다시 비교해 볼까요?'
    return True, len(values) == len(problem.values), 'order_direction', ''


def _range_check(problem, text):
    bounds = {}
    for inequality in text.split(','):
        parts = [part.strip() for part in _SIGN.split(inequality)]
        signs = _SIGN.findall(inequality)
        if len(parts) not in (2, 3) or '=' in signs or parts.count(problem.variable) != 1:
            raise _ExpressionIssue('order_notation', '문제의 문자와 부등호로 수의 범위를 나타내 주세요.')
        for left, sign, right in zip(parts, signs, parts[1:]):
            if left == problem.variable:
                left, right, sign = right, left, _REVERSE[sign]
            if right != problem.variable:
                raise _ExpressionIssue('order_notation', '부등호 양쪽이 뜻하는 수나 문자를 확인해 주세요.')
            side = 'lower' if sign.startswith('<') else 'upper'
            normalized = _REVERSE[sign] if side == 'upper' else sign
            if side in bounds:
                raise _ExpressionIssue('order_notation', '아래쪽 경계와 위쪽 경계를 각각 확인해 주세요.')
            bounds[side] = _value(left), normalized
    for index, side in enumerate(('lower', 'upper')):
        if side not in bounds:
            continue
        expected = problem.values[index], problem.inclusions[index]
        if bounds[side][0] != expected[0]:
            return False, False, 'order_bound', '범위의 양끝에 들어간 수와 부등호 방향을 다시 비교해 볼까요?'
        if bounds[side][1] != expected[1]:
            return False, False, 'order_boundary', f'{expected[0]} 자체도 범위에 들어가는지 문장의 표현을 확인해 볼까요?'
    return True, len(bounds) == 2, 'order_boundary', ''


def _numeric_check(problem, text):
    help_text = NUMBER_ORDER_HELP[problem.type_code]
    if problem.type_code in INTEGER_COUNT_TYPES and re.search(r'[<>]', text):
        matches, _, code, reason = _range_check(problem, text)
        if not matches and problem.integer_sign:
            lo, hi = problem.values
            left, right = problem.inclusions
            if problem.integer_sign == '음의' and hi >= 0:
                hi, right = 0, '<'
            elif problem.integer_sign == '양의' and lo <= 0:
                lo, left = 0, '<'
            matches, _, _, _ = _range_check(replace(problem, values=(lo, hi), inclusions=(left, right)), text)
        return matches, False, code, reason
    pieces = text.rstrip(' .。').removesuffix('개').split('=')
    if problem.expression:
        heading = pieces[0].strip()
        if heading in {'a', 'b'} and heading != problem.expression and len(pieces) > 1:
            matches = all(_value(piece) == problem.relative_value(heading) for piece in pieces[1:])
            return matches, False, 'order_relative_direction', help_text
        expected, _ = _equation_sides(f'{problem.expression}=0', 'ab')
        for piece in pieces:
            if re.search('[a-z]', piece):
                actual, _ = _equation_sides(f'{piece}=0', 'ab')
                if (actual.coefficient, actual.second_coefficient, actual.constant) != (
                    expected.coefficient, expected.second_coefficient, expected.constant
                ):
                    return False, False, 'order_numeric_answer', '문제에서 묻는 식과 마지막에 계산한 식을 비교해 보세요.'
    values = [problem.relative_value(piece) for piece in pieces]
    matches = all(value == problem.answer for value in values)
    return matches, matches, 'order_numeric_answer', help_text


def check_order_step(problem, text):
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue('expression_limit', '풀이 줄이 너무 길어요.')
    text = re.sub(r'^\s*답\s*[:：]\s*', '', _normalize(text))
    if problem.type_code in NUMERIC_ORDER_TYPES:
        result = _numeric_check(problem, text)
    elif problem.type_code == PAIR_TYPE:
        result = _pair_check(problem, text)
    elif problem.type_code == SORT_TYPE:
        result = _sort_check(problem, text)
    else:
        result = _range_check(problem, text)
    correct, complete, code, reason = result
    return (correct, complete, 'equivalent_order' if correct else code,
            '지금까지 적은 수의 크기와 순서를 확인했어요.' if correct else reason)

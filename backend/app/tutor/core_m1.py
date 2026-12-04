"""Check signed quantities, rational-number classes, and expressions from words."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .algebra_practice import _parse, _value
from .formula_text import unwrap_parentheses
from .number_theory import _compact
from .step_verifier import MAX_TEXT

SIGNED_QUANTITY = '7102001'
RATIONAL_CLASS = '7102003'
EXPRESSION_MODEL = '7103001'
CORE_M1_TYPES = {
    SIGNED_QUANTITY: ((1, 1, '02'), '수량을 부호로 나타내기',
                      '기준보다 큰지 작은지 먼저 확인하고 부호와 크기를 함께 적어요.'),
    RATIONAL_CLASS: ((1, 1, '02'), '정수와 유리수를 분류하기',
                     '분수를 약분했을 때 분모가 1이면 정수예요. 0은 양수도 음수도 아니에요.'),
    EXPRESSION_MODEL: ((1, 1, '03'), '문장을 문자식으로 나타내기',
                       '무엇을 구하는지 확인하고, 문장 속 수량을 각각 식으로 적어요.'),
}
_SHOW = r'(?:나타내|표현하)(?:어라|여라|라|시오|세요)'
_SIGN_TOOL = r'(?:양수(?:또는|와)음수|(?:(?:\+(?:와|,)-|양의|음의)?부호))'
_SIGN_HEAD = rf'다음(?:을|의수량을){_SIGN_TOOL}(?:로|를사용하여){_SHOW}[.:：]?'
_SIGN_TAIL = rf'(?:[.]|를|을)?{_SIGN_TOOL}(?:로|를사용하여){_SHOW}'
_SIGN_LABEL = {
    **dict.fromkeys(('이익', '증가', '오름', '상승', '영상', '후', '남음', '해발', '높다', '큰수'), 1),
    **dict.fromkeys(('손해', '감소', '내림', '하락', '영하', '전', '부족', '가격인하', '해저', '낮다', '작은수'), -1),
}
_SIGN_WORD = '|'.join(sorted(_SIGN_LABEL, key=len, reverse=True))
_UNIT = r'(?:시간|°C|cm\^?2|cm|km|kg|포인트|일|년|원|점|명|개|m|%)'
_NATURAL = r'[1-9][0-9]{0,6}'
_MAGNITUDE = r'(?:\d+/\d+|\d+(?:\.\d+)?|\.\d+)'
_WRITTEN_MAGNITUDE = rf'(?:{_MAGNITUDE}|\(\d+/\d+\))'
_RATIONAL = rf'[+-]?{_MAGNITUDE}'
_RATIONAL_GOALS = {
    '정수가아닌유리수': lambda n: n.denominator != 1,
    '정수': lambda n: n.denominator == 1,
    '양의정수': lambda n: n.denominator == 1 and n > 0,
    '음의정수': lambda n: n.denominator == 1 and n < 0,
    '양의유리수': lambda n: n > 0,
    '음의유리수': lambda n: n < 0,
}
_CLASS_HEAD = (rf'다음(?:수(?:들)?중(?:에서)?|중(?:에서)?)(?P<goal>{"|".join(_RATIONAL_GOALS)})'
               r'(?P<task>의개수를구(?:하여라|하시오|하세요)|(?:를)?(?:모두)?(?:골라라|고르시오|찾아라|써라|구하여라))[.:：]?')
_MODEL_HEAD = rf'다음(?:을|수량관계를)문자(?:를사용한)?식으로{_SHOW}[.:：]?'
_MODEL_TRAIL = rf'(?:을|를)?문자(?:를사용한)?식으로{_SHOW}'
_VARIABLE = r'[A-Za-z]'
_MODEL_FORMS = (
    (
        rf'한개에(?P<unit>{_NATURAL})원(?:하는|인)[가-힣]+(?P<count>{_VARIABLE})개의(?:값|가격)',
        '({unit})*({count})', (('한개가격', '{unit}'), ('개수', '{count}')),
    ),
    (
        rf'한변의길이가(?P<side>{_VARIABLE})cm인정사각형의넓이',
        '({side})*({side})', (('가로', '{side}'), ('세로', '{side}')),
    ),
    (
        rf'시속(?P<speed>{_NATURAL})km(?:인자동차로|로)(?P<time>{_VARIABLE})시간동안(?:간|이동한)거리',
        '({speed})*({time})', (('속력', '{speed}'), ('시간', '{time}')),
    ),
    (
        rf'1권에(?P<unit>{_VARIABLE})원인공책(?P<count>{_NATURAL})권의(?:값|가격)',
        '({unit})*({count})', (('한권가격', '{unit}'), ('권수', '{count}')),
    ),
    (
        (rf'(?P<first_price>{_NATURAL})원하는공책(?P<first_count>{_VARIABLE})권과'
         rf'(?P<second_price>{_NATURAL})원하는연필(?P<second_count>{_VARIABLE})자루의값'),
        '({first_price})*({first_count})+({second_price})*({second_count})',
        (('공책값', '{first_price}*{first_count}'), ('연필값', '{second_price}*{second_count}')),
    ),
    (
        rf'1권에(?P<unit>{_VARIABLE})원인공책(?P<count>{_NATURAL})권을사고(?P<paid>{_VARIABLE})원을냈을때거스름돈',
        '({paid})-({unit})*({count})', (('낸돈', '{paid}'), ('공책값', '{unit}*{count}')),
    ),
    (
        (rf'(?:어느)?과일가게에서토마토는1kg에(?P<tomato>{_NATURAL})원,사과는1개에(?P<apple>{_NATURAL})원이다[.]'
         rf'토마토(?P<weight>{_VARIABLE})kg과사과(?P<count>{_VARIABLE})개를사고(?P<paid>{_VARIABLE})원을낼때의거스름돈'),
        '({paid})-({tomato})*({weight})-({apple})*({count})',
        (('낸돈', '{paid}'), ('토마토값', '{tomato}*{weight}'), ('사과값', '{apple}*{count}')),
    ),
)
_MODEL_UNIT = {
    '한개가격': '원', '개수': '개', '가로': 'cm', '세로': 'cm', '속력': 'km/h', '시간': '시간',
    '한권가격': '원', '권수': '권', '공책값': '원', '연필값': '원', '낸돈': '원',
    '토마토값': '원', '사과값': '원',
}
_FINAL = re.compile(r'^(?:정답|답|거스름돈|가격|넓이|거리)(?:은|는)?[:：=]')


def _clean(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Work too long')
    text = re.sub(r'\\(?:mathrm|text)\s*\{([^{}]*)\}', r'\1', text)
    text = re.sub(r'\^\s*\{\s*\\circ\s*\}|\\(?:degree|circ)', '°', text).replace('~', '').replace('–', '-')
    text = text.replace(r'\%', '%')
    return _compact(text.rstrip(' \\'))


def _without_unit(text):
    return re.sub(rf'(?:\({_UNIT}\)|{_UNIT})$', '', text)


def _literal(text):
    text = unwrap_parentheses(text)
    if inner := re.fullmatch(r'([+-])\(([+-]?\d+/\d+)\)', text):
        negative = (inner[1] == '-') != (inner[2].startswith('-'))
        text = ('-' if negative else '') + inner[2].lstrip('+-')
    if not re.fullmatch(_RATIONAL, text):
        raise ValueError('Expected a rational literal')
    return text


def _number(text):
    return Fraction(_literal(text))


def _polynomial(text):
    terms, excluded = _value(_parse(text))
    if excluded:
        raise ValueError('Unexpected restriction on a variable')
    return tuple(sorted(terms.items()))


def _matches_model_value(text, expected, unit):
    # An unseparated m or cm can be a legitimate algebraic variable or product.
    choices = (text, text.removesuffix(f'({unit})'), text.removesuffix(unit))
    for variant in dict.fromkeys(choices):
        try:
            if _polynomial(variant) == expected:
                return True
        except (ValueError, ArithmeticError):
            continue
    return False


class CoreM1Problem:
    unreadable_step = '풀이 근거와 답을 줄을 나누어 적어 주세요. 수가 여러 개면 쉼표로 구분해 주세요.'

    @property
    def instruction(self):
        return CORE_M1_TYPES[self.type_code][2]

    def is_work(self, text):
        return bool(re.search(r'[A-Za-z0-9=:+−-]|양수|음수|정수|분모', text)
                    and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def help(self, verification, action):
        if action == 'answer':
            return self.explanation
        steps = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in steps if row['step_id'] == verification['first_error_step_id']), None)
        return (error or steps[-1])['reason'] if steps else self.instruction


@dataclass(frozen=True)
class SignedQuantity(CoreM1Problem):
    source_text: str
    magnitude: Fraction
    direction: str
    unit: str
    type_code = SIGNED_QUANTITY

    @property
    def key(self):
        return self.type_code, self.answer, self.direction

    @property
    def answer(self):
        return _SIGN_LABEL[self.direction] * self.magnitude

    @property
    def explanation(self):
        prefix = '+' if self.answer > 0 else ''
        return f'기준보다 {"큰" if self.answer > 0 else "작은"} 방향이므로 {prefix}{self.answer}{self.unit}이에요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _FINAL.sub('', _clean(text))
        if reason := re.fullmatch(rf'({_SIGN_WORD})(?:[:=]|은|는)(양수|음수|\+|-)', work):
            if reason[1] != self.direction or (reason[2] in ('양수', '+')) != (self.answer > 0):
                return False, False, 'signed_direction_changed', '먼저 문제에서 기준보다 큰 상황인지 작은 상황인지 다시 보세요.'
            resolved.add('signed_direction')
            return True, False, 'signed_direction', '방향을 확인했어요. 이제 크기까지 적어 주세요.'
        no_unit = _without_unit(work)
        unit = work.removeprefix(no_unit)
        if unit and unit not in (self.unit, f'({self.unit})'):
            return False, False, 'signed_unit_changed', '문장에서 사용한 단위를 확인해 보세요.'
        submitted = unwrap_parentheses(no_unit)
        if calculation := re.fullmatch(rf'0([+-])({_WRITTEN_MAGNITUDE})(?:=([+-]?{_WRITTEN_MAGNITUDE}))?', submitted):
            operation, amount, result = calculation.groups()
            if (_number(operation + amount) != self.answer
                    or result is not None and _number(result) != self.answer):
                return False, False, 'signed_direction_changed', '기준 0에서 문제에 맞는 방향과 크기로 움직여 보세요.'
            if result is None:
                resolved.add('signed_direction')
                return True, False, 'signed_direction', '방향과 크기를 확인했어요. 부호를 붙인 수로 적어 주세요.'
            resolved.add('signed_direction')
            submitted = result
        if _number(submitted) != self.answer:
            return False, False, 'signed_quantity_changed', '부호와 수량, 단위가 문제의 상황과 같은지 확인해 보세요.'
        if not submitted.startswith(('+', '-')):
            return True, False, 'signed_symbol_required', '문제에서 부호를 써 달라고 했어요. 양수에는 +를 붙여 보세요.'
        if require_reasoning and 'signed_direction' not in resolved:
            return True, False, 'signed_reasoning_required', (
                f'‘{self.direction}: 양수 또는 음수’처럼 방향을 표시하거나, 기준 0에서의 변화를 식으로 보여 주세요.'
            )
        return True, True, 'signed_quantity', '상황에 맞는 부호와 크기를 확인했어요.'


@dataclass(frozen=True)
class RationalClass(CoreM1Problem):
    source_text: str
    literals: tuple[str, ...]
    goal: str
    counting: bool
    type_code = RATIONAL_CLASS

    @property
    def values(self):
        return tuple(_number(text) for text in self.literals)

    @property
    def key(self):
        return self.type_code, self.goal, self.counting, tuple(sorted(self.values))

    @property
    def selection(self):
        return tuple(n for n in self.values if _RATIONAL_GOALS[self.goal](n))

    @property
    def explanation(self):
        selected = ', '.join(map(str, self.selection)) or '없음'
        return f'{self.goal}에 해당하는 수는 {selected}이고, 모두 {len(self.selection)}개예요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _FINAL.sub('', _clean(text))
        if basis := re.fullmatch(r'(.+?)[:=](?:기약분수의)?분모(?:가|는|[:=])?(\d+)', work):
            number = _number(basis[1])
            if number not in self.values or number.denominator != int(basis[2]):
                return False, False, 'rational_basis_changed', '원래 수를 기약분수로 바꾼 뒤 분모를 확인해 보세요.'
            resolved.add('rational_basis')
            return True, False, 'rational_basis', '기약분수의 분모를 확인했어요. 해당하는 수만 골라 보세요.'
        if '=' in work:
            left, right = work.split('=', 1)
            if _literal(left) not in self.literals or _number(left) != _number(right):
                return False, False, 'rational_rewrite_changed', '왼쪽에 주어진 수를 쓰고, 값을 바꾸지 않고 정리해 보세요.'
            if _literal(left).lstrip('+') != _literal(right).lstrip('+'):
                resolved.add('rational_basis')
            return True, False, 'rational_rewrite', '값이 같은 수로 바꿨어요. 정수인지도 확인해 보세요.'
        if self.counting:
            correct = _number(work.removesuffix('개')) == len(self.selection)
        else:
            work = re.sub(rf'^{self.goal}(?:[:：=]|는|은)', '', work)
            values = () if work in ('없음', '없다') else tuple(map(_number, work.split(',')))
            correct = sorted(values) == sorted(self.selection)
        if not correct:
            return False, False, 'rational_class_changed', '부호를 확인하고, 분수는 약분했을 때 분모가 1인지 확인해 보세요.'
        if require_reasoning and 'rational_basis' not in resolved:
            return True, False, 'rational_reasoning_required', '판단에 사용한 약분이나 기약분수의 분모를 한 줄에 보여 주세요.'
        return True, True, 'rational_class', '조건에 맞는 수를 정확하게 분류했어요.'


@dataclass(frozen=True)
class ExpressionModel(CoreM1Problem):
    source_text: str
    formula: str
    quantities: tuple[tuple[str, str], ...]
    type_code = EXPRESSION_MODEL

    @property
    def key(self):
        return self.type_code, _polynomial(self.formula), tuple(role for role, _ in self.quantities)

    @property
    def unit(self):
        roles = {role for role, _ in self.quantities}
        if '가로' in roles:
            return 'cm^2'
        if '속력' in roles:
            return 'km'
        return '원'

    @property
    def explanation(self):
        quantities = ', '.join(f'{key}={value}' for key, value in self.quantities)
        return f'{quantities}로 나타낼 수 있어요. 문장에서 요구한 양을 식으로 쓰면 {self.formula}예요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _FINAL.sub('', _clean(text))
        roles = dict(self.quantities)
        if part := re.fullmatch(r'([가-힣]+)(?:[:=])(.+)', work):
            if part[1] not in roles:
                raise ValueError('Unexpected quantity in work')
            if not _matches_model_value(part[2], _polynomial(roles[part[1]]), _MODEL_UNIT[part[1]]):
                return False, False, 'expression_role_changed', f'{part[1]}에 해당하는 수나 문자가 무엇인지 다시 확인해 보세요.'
            resolved.add(('expression_role', part[1]))
            return True, False, 'expression_role', '문장에 있는 수량을 확인했어요. 수량을 연결해 구하려는 식을 적어 주세요.'
        if not all(_matches_model_value(part, self.key[1], self.unit) for part in work.split('=')):
            return False, False, 'expression_model_changed', '어떤 수량에 무엇을 곱하고, 어떤 값에서 빼야 하는지 문장을 다시 살펴보세요.'
        if require_reasoning and not all(('expression_role', role) in resolved for role in roles):
            labels = ', '.join(roles)
            return True, False, 'expression_model_reasoning_required', f'문장에서 사용한 수량을 각각 적어 주세요. 예를 들면 {labels}을 식으로 나타낼 수 있어요.'
        return True, True, 'expression_model', '문장의 수량 관계를 올바른 식으로 나타냈어요.'


def read_core_m1(text):
    if not isinstance(text, str) or not any(
        word in text for word in ('부호', '양수', '유리수', '정수', '문자식', '문자를', '거스름돈')
    ):
        return None
    try:
        work = _clean(text)
        signed = re.sub(rf'{_SIGN_TAIL}$', '', re.sub(rf'^{_SIGN_HEAD}', '', work))
        if signed != work:
            for pattern in (rf'(?P<amount>{_WRITTEN_MAGNITUDE})(?P<unit>{_UNIT})?(?P<direction>{_SIGN_WORD})',
                            rf'(?P<direction>{_SIGN_WORD})(?P<amount>{_WRITTEN_MAGNITUDE})(?P<unit>{_UNIT})?',
                            rf'해수면보다(?P<amount>{_WRITTEN_MAGNITUDE})(?P<unit>m)(?P<direction>높다|낮다)',
                            rf'0보다(?P<amount>{_WRITTEN_MAGNITUDE})(?:만큼)?(?P<direction>큰수|작은수)'):
                if (match := re.fullmatch(pattern, signed)) and 0 < (amount := _number(match['amount'])) <= 1_000_000:
                    return SignedQuantity(text, amount, match['direction'],
                                          match.groupdict().get('unit') or '')
        if match := re.fullmatch(rf'{_CLASS_HEAD}(?P<items>.+)', work):
            literals = tuple(map(_literal, match['items'].split(',')))
            if 2 <= len(literals) <= 15:
                numbers = tuple(map(_number, literals))
                if len(set(numbers)) == len(numbers):
                    return RationalClass(text, literals, match['goal'], '개수' in match['task'])
        model = re.sub(rf'{_MODEL_TRAIL}$', '', re.sub(rf'^{_MODEL_HEAD}', '', work))
        for pattern, formula, quantities in _MODEL_FORMS:
            if (model != work or '거스름돈' in model) and (match := re.fullmatch(pattern, model)):
                bindings = match.groupdict()
                roles = tuple((label, expression.format_map(bindings)) for label, expression in quantities)
                return ExpressionModel(text, formula.format_map(bindings), roles)
    except (ArithmeticError, ValueError):
        return None
    return None


def matches_core_m1_answer(problem, answer):
    candidates = [answer.strip()]
    if first := re.match(r'^\s*\$([^$]+)\$\s*(?=[가-힣]|\\\[)', answer):
        candidates.append(first[1])
    for candidate in candidates:
        try:
            if problem.check_step(candidate, set())[:2] == (True, True):
                return True
        except (ArithmeticError, ValueError):
            continue
    return False

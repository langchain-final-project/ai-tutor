"""분수의 소수 분류와 부등식의 의미를 확인한다."""

import re
from dataclasses import dataclass, field
from fractions import Fraction

from .linear_inequality import _LATEX_RELATION, _RELATION, _REVERSED, _notation
from .number_theory import _compact as _factor_notation
from .number_theory import _factors, _is_prime, _prime_product, _value
from .recurring_decimal import _compact as _decimal_notation
from .recurring_decimal import _decimal_value, _fraction_digits, _fraction_source
from .step_verifier import MAX_TEXT, _equation_sides, expression_value

DECIMAL_CLASSIFICATION = '8101001'
INEQUALITY_MODEL = '8103002'
INEQUALITY_PROPERTY = '8103005'
AFFINE_INEQUALITY_ORDER = '8103006'
CORE_M2_TYPES = {
    DECIMAL_CLASSIFICATION: ((2, 1, '01'), '유한소수와 순환소수 판별하기',
                             '분수를 기약분수로 고친 뒤 분모의 소인수나 나눗셈에서 반복되는 부분을 확인해요.'),
    INEQUALITY_MODEL: ((2, 1, '03'), '문장을 부등식으로 나타내기',
                       '비교하는 두 수량을 각각 식으로 적고, 기준값을 포함하는지 확인해요.'),
    INEQUALITY_PROPERTY: ((2, 1, '03'), '부등식의 성질로 부등호 정하기',
                          '양변에 같은 수를 더하거나 빼면 방향이 같아요. 음수를 곱하거나 나누면 방향이 바뀌어요.'),
    AFFINE_INEQUALITY_ORDER: ((2, 1, '03'), '두 식의 부등식에서 대소 관계 구하기',
                              '주어진 부등식의 양변에 같은 연산을 해서 비교하려는 식으로 바꿔 보세요.'),
}

_COMMAND = r'(?:하여라|하시오|하세요|해보세요|해줘)'
_DECIMAL_TASK = rf'유한소수(?:인지|와)(?:순환|무한)소수(?:인지)?(?:를|로)?(?:구분|구별|분류|판별){_COMMAND}'
_DECIMAL_STEM = re.compile(
    rf'(?:다음)?(?:분수)?(?P<fraction>.+?)(?:을|를|은|는|이|가)(?P<expansion>소수로(?:나타내고|바꾼뒤)[,，]?)?'
    rf'{_DECIMAL_TASK}'
)
_DECIMAL_HEAD = re.compile(
    rf'(?:다음)?분수(?:를|의)?(?P<expansion>소수로(?:나타내고|바꾼뒤)[,，]?)?{_DECIMAL_TASK}[.:：]?(?P<fraction>.+)'
)
_DECIMAL_PICK = re.compile(
    r'다음분수중(?:에서)?(?:소수로나타낼때[,，]?)?(유한소수|무한소수|순환소수)(?:인것)?'
    r'(?:를|을)?모두(?:골라라|고르시오|찾아라|찾으시오)[.:：]?(.+)'
)
_DENOMINATOR = re.compile(r'(?:(?!기약분수의)(.+?)의)?(?:기약분수의)?분모(?:는|[:：=])(.+)')
_DECIMAL_LABEL = re.compile(r'(?:\((유한소수|순환소수|무한소수|유|무)\)|(유한소수|순환소수|무한소수))(?:이다|예요|입니다)?$')
_FINITE_LITERAL = re.compile(r'[+-]?(?:\d*\.\d+|\d+)')
_MODEL_TASK = (r'(?:부등식으로|부등호(?:를사용하여|를써서))(?:바르게)?'
               r'(?:나타내(?:어라|라|시오|세요)|표현(?:하여라|하시오|하세요))')
_MODEL_PREFIX = re.compile(
    rf'(?:(?:다음)?문장(?:에서수량사이의관계를|의수량사이의관계를|을)|다음(?:수량의대소관계)?(?:를)?)'
    rf'{_MODEL_TASK}[.:：]?'
)
_MODEL_SUFFIX = re.compile(rf'(?:[을를]|이문장을){_MODEL_TASK}$')
_COMPARISON = re.compile(
    r'(.+)(?:은|는|이|가|면)(.+?)'
    r'(?:보다(작거나같다|크거나같다|작지않다|크지않다|작다|크다|적다|많다)|'
    r'(이상|이하|초과|미만)(?:이다|이된다)?)'
)
_DIRECTIONS = {
    '<': ('작다', '적다', '미만'),
    '>': ('크다', '많다', '초과'),
    '<=': ('작거나같다', '크지않다', '이하'),
    '>=': ('크거나같다', '작지않다', '이상'),
}
_NUMBER = r'[+-]?(?:\d+(?:\.\d+)?|\d+/\d+)'
_SYMBOL = r'[A-Za-z]'
_SIMPLE_QUANTITY = re.compile(rf'({_NUMBER}|{_SYMBOL})(?:원|자루|개|명|점|살|시간|분|kg|cm|km|m|g)?')
_WORD_NUMBERS = {'두': '2', '세': '3', '네': '4'}
_BOX_QUANTITY = re.compile(
    rf'무게가({_NUMBER})(kg|g)인(?:상자|가방)에무게가({_SYMBOL}|\d+)\2인물건({_NUMBER})개를넣으면전체무게'
)
_WEEKLY_QUANTITY = re.compile(rf'하루에({_SYMBOL}|\d+)원을사용하는용돈의일주일동안사용액')
_UNIT_PRICE = re.compile(rf'(?:한|1)개에({_SYMBOL}|\d+)원(?:하는|인).+?({_SYMBOL}|\d+)개의(?:가격|값)')
_MODEL_STEP = re.compile(r'(좌변|우변|왼쪽(?:식)?|오른쪽(?:식)?|수량|비교기준|기준|전체무게|사용액|가격)(?:은|는|[:：=])(.+)')
_PROPERTY_STEM = re.compile(
    r'([A-Za-z])(<|>|<=|>=)([A-Za-z])일때[,]?'
    r'(?:다음(?:두수의대소관계를비교하여)?(?:식의)?(?:빈칸|□|ㅁ)?(?:안)?에)?'
    r'(?:알맞은)?부등호를(?:써넣어라|쓰시오|써라|넣어라)[.:：]?(.+)'
)
_PROPERTY_TAIL = re.compile(
    r'([A-Za-z])(<|>|<=|>=)([A-Za-z])일때[,]?(.+?)(?:의|에서)?(?:빈칸에)?'
    r'(?:알맞은)?부등호를(?:써넣어라|쓰시오|써라|넣어라)'
)
_PROPERTY_EXAMPLE = re.compile(
    r'([A-Za-z])(<|>|<=|>=)([A-Za-z])일때[,]?(.+?)(<=|>=|<|>)(.+?)'
    r'(?:가되는|가성립하는|인)(?:이유를|까닭을)(?:수의예로|수를예로들어|수의예를들어)설명(?:하여라|하시오|하세요)'
)
_AFFINE_GIVEN = re.compile(r'(?:부등식)?(.+?)(?:[이가]성립할때|일때|이면)[,，]?(.*)')
_AFFINE_TARGET = re.compile(
    r'(?:다음(?:식의)?|식의)?(?:빈칸|□|ㅁ)(?:안)?에(?:알맞은)?부등호를(?:써넣어라|쓰시오|써라|넣어라)[.:：]?(.+)'
)
_AFFINE_ORDER_TASK = re.compile(
    r'([A-Za-z])(?:와|과|,)\s*([A-Za-z])(?:사이의|의)대소관계를(?:부등호를(?:사용해|사용하여|써서))?'
    r'(?:바르게)?(?:나타내(?:어라|시오|세요)|구(?:하여라|하시오|하세요))'
)
_OPERATION = re.compile(
    r'양변(?:에|을)(.+?)(?:을|를|로)?(곱|나누|나눠|더|빼)'
    r'(?:하면|해도|한뒤|했으므로|하여|아서|므로|면|하면부등호|했어요|했다|한다)?(?:[,.])?'
    r'(?:(?:부등호(?:의)?)?방향(?:은|이|이그대로)?(바뀐다|바뀌어요|바뀌지않는다|그대로다|같다|유지된다|반대가된다))?'
)
_NEGATIVE_RULE = re.compile(
    r'(?:양변(?:에|을))?음수(?:를|로)(?:곱하면|나누면)(?:부등호(?:의)?)?방향(?:이|은)'
    r'(?:바뀐다|바뀌어요|반대가된다|반대로된다)'
)
_NUMERIC_EXAMPLE = re.compile(r'(?:예(?:시)?[:=]|예를들어[,]?)?(.+?)(?:->|→|이면[,]?)(.+)')
_FINAL_MARK = re.compile(r'^\s*(?:답|정답)(?:은)?\s*[:：]\s*')


def _clean_rule(text):
    text = re.sub(r'\\(?:square|Box|boxed\{\s*\})', '□', text)
    text = re.sub(r'\\(langle|rangle)\b', lambda match: '<' if match[1] == 'langle' else '>', text)
    text = re.sub(r'\\(leq?|geq?|lt|gt)(?![A-Za-z])', lambda match: _LATEX_RELATION[match[1]], text)
    text = re.sub(r'(?<=[0-9])\s+(?=[0-9])', '?', text)
    return ''.join(_notation(text).split()).strip('.。?!').strip('"“”‘’\'')


def _is_finite(value):
    denominator = value.denominator
    for prime in (2, 5):
        while denominator % prime == 0:
            denominator //= prime
    return denominator == 1


def _decimal_answer(value):
    if _is_finite(value):
        # 읽을 수 있는 기약분수의 분모는 10^6 이하라서 유한소수의 자리는 최대 19개예요.
        return format(value, '.20f').rstrip('0').rstrip('.')
    whole, prefix, period = _fraction_digits(value)
    if len(prefix) > 12 or len(period) > 12:
        raise ValueError('The repeating notation is outside the supported range')
    return f'{whole}.{prefix}({period})'


def _classification(label):
    return label in ('유한소수', '유')


def _fraction_list(text):
    values = tuple(_fraction_source(part) for part in re.split(r'[,，;]', text))
    if not 1 <= len(values) <= 12 or len(set(values)) != len(values):
        raise ValueError('Expected distinct fractions')
    return values


class _Reasoning:
    @property
    def instruction(self):
        return CORE_M2_TYPES[self.type_code][2]

    def help(self, verification, action):
        if action == 'answer':
            return self.answer_help()
        rows = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (error or rows[-1])['reason'] if rows else self.instruction


@dataclass(frozen=True)
class DecimalClassification(_Reasoning):
    source_text: str
    values: tuple[Fraction, ...]
    find_finite: bool | None = None
    show_expansion: bool = False

    type_code = DECIMAL_CLASSIFICATION
    unreadable_step = '분모=2×5처럼 기약분수 분모를 소인수분해하거나, 1/3=0.(3)처럼 반복 부분을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, tuple(sorted(self.values)), self.find_finite

    @property
    def selected(self):
        return {value for value in self.values if _is_finite(value) == self.find_finite}

    def is_work(self, text):
        return bool(re.search(r'[0-9]|(?:유한|순환|무한)\s*소수|없음', text) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def _finished(self, resolved, require_reasoning):
        if self.show_expansion and 'expansion_verified' not in resolved:
            return True, False, 'decimal_expansion_needed', '분수를 소수로 나타낸 값도 적어 주세요.'
        if require_reasoning and not set(self.values) <= resolved:
            return True, False, 'decimal_classification_reason_needed', self.unreadable_step
        return True, True, 'decimal_classification', '기약분수의 분모와 소수의 종류가 맞아요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _decimal_notation(_FINAL_MARK.sub('', text)).rstrip('.。\\')
        if proof := _DENOMINATOR.fullmatch(text):
            value = _fraction_source(proof[1]) if proof[1] else self.values[0] if len(self.values) == 1 else None
            if value not in self.values:
                raise ValueError('Unknown denominator')
            factorizations = [_factors(part) for part in _factor_notation(proof[2]).split('=')]
            if any(_value(factors) != value.denominator for factors in factorizations):
                return False, False, 'decimal_denominator_changed', '먼저 분수를 약분한 뒤, 그 분모의 소인수를 확인해 보세요.'
            if any(all(_is_prime(base) for base, _ in factors) for factors in factorizations) or value.denominator == 1:
                resolved.add(value)
            return True, False, 'decimal_denominator', '분모의 소인수에 2와 5 이외의 수가 있는지 확인해 보세요.'
        label = _DECIMAL_LABEL.search(text)
        if label:
            text = text[:label.start()].strip(',:：')
        if '=' in text or (self.find_finite is None and ('.' in text or _FINITE_LITERAL.fullmatch(text))):
            fraction, equals, decimal = text.partition('=')
            reference = _fraction_source(fraction) if equals else self.values[0]
            written = decimal if equals else fraction
            if '(' in written or '…' in written:
                evaluated = _decimal_value(written)
            elif _FINITE_LITERAL.fullmatch(written):
                evaluated = Fraction(written)
            else:
                raise ValueError('Expected a decimal expansion')
            if reference not in self.values or evaluated != reference:
                return False, False, 'decimal_value_changed', '나눗셈에서 몫의 자리와 반복되는 숫자를 확인해 보세요.'
            if label and _classification(label[1] or label[2]) != _is_finite(reference):
                return False, False, 'decimal_kind_changed', '소수가 끝나는지, 같은 숫자 묶음이 끝없이 반복되는지 확인해 보세요.'
            if equals:
                resolved.add(reference)
            resolved.add('expansion_verified')
            if self.find_finite is None and label:
                return self._finished(resolved, require_reasoning)
            return True, False, 'decimal_expansion', '소수로 나타낸 계산을 확인했어요. 소수의 종류도 적어 주세요.'
        if self.find_finite is None:
            if text or not label:
                raise ValueError('Expected the kind of decimal')
            if _classification(label[1] or label[2]) != _is_finite(self.values[0]):
                return False, False, 'decimal_kind_changed', '기약분수 분모에 2와 5 이외의 소인수가 있는지 확인해 보세요.'
        else:
            answers = set() if text in {'없음', '없다'} else set(_fraction_list(text))
            if answers != self.selected:
                return False, False, 'decimal_selection_changed', '각 기약분수의 분모에서 2와 5 이외의 소인수를 확인해 보세요.'
        return self._finished(resolved, require_reasoning)

    def answer_help(self):
        if self.find_finite is not None:
            return f'조건을 만족하는 분수는 {", ".join(map(str, sorted(self.selected))) or "없음"}이에요.'
        value, = self.values
        kind = '유한소수' if _is_finite(value) else '순환소수'
        explanation = f'기약분수의 분모는 {_prime_product(value.denominator) or "1"}이므로 {kind}예요.'
        if self.show_expansion:
            return f'소수로 나타내면 {_decimal_answer(value)}예요. {explanation}'
        return explanation


def _quantity(text):
    text = re.sub(r'^(?:어떤수|그수)([A-Za-z])', r'\1', text).removesuffix('것').removesuffix('값')
    if simple := _SIMPLE_QUANTITY.fullmatch(text):
        return simple[1]
    if box := _BOX_QUANTITY.fullmatch(text):
        return f'{box[1]}+{box[4]}*{box[3]}'
    if weekly := _WEEKLY_QUANTITY.fullmatch(text):
        return f'7*{weekly[1]}'
    if unit_price := _UNIT_PRICE.fullmatch(text):
        return f'{unit_price[1]}*{unit_price[2]}'
    if multiple := re.fullmatch(rf'({_SYMBOL})의({_NUMBER}|[두세네])배', text):
        return f'{_WORD_NUMBERS.get(multiple[2], multiple[2])}*{multiple[1]}'
    if shifted := re.fullmatch(rf'({_SYMBOL})(?:에|에서)({_NUMBER})(?:을|를)(더한|뺀)(?:것의({_NUMBER}|[두세네])배)?', text):
        sign = '+' if shifted[3] == '더한' else '-'
        term = f'({shifted[1]}{sign}({shifted[2]}))'
        return term if shifted[4] is None else f'{_WORD_NUMBERS.get(shifted[4], shifted[4])}*{term}'
    if affine := re.fullmatch(rf'({_SYMBOL})(?:의|를)({_NUMBER})배(?:하?여|에서|에)({_NUMBER})(?:을|를)(더|빼|뺀)(?:하|한)?', text):
        sign = '+' if affine[4] == '더' else '-'
        return f'{affine[2]}*{affine[1]}{sign}({affine[3]})'
    raise ValueError('Unsupported statement fragment')


def _inequality_parts(text):
    parts = _RELATION.split(text)
    if len(parts) != 3:
        raise ValueError('Expected one inequality')
    return parts


@dataclass(frozen=True)
class InequalityModel(_Reasoning):
    source_text: str
    variable: str
    left: str
    relation: str
    right: str

    type_code = INEQUALITY_MODEL
    unreadable_step = '비교하는 두 식을 부등호로 연결해 주세요. 중간 식은 좌변=…, 우변=…으로 적을 수 있어요.'

    @property
    def sides(self):
        return tuple(expression_value(side, self.variable) for side in (self.left, self.right))

    @property
    def key(self):
        left, right = self.sides
        return (self.type_code, left, self.relation, right) if self.relation.startswith('<') else (
            self.type_code, right, _REVERSED[self.relation], left,
        )

    def is_work(self, text):
        return bool(re.search(r'[<>=≤≥]|\\(?:leq?|geq?|lt|gt)\b|좌변|우변|기준', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _clean_rule(_FINAL_MARK.sub('', text))
        left, right = self.sides
        if proof := _MODEL_STEP.fullmatch(raw):
            if proof[1] in {'전체무게', '사용액', '가격'} and proof[1] not in ''.join(self.source_text.split()):
                raise ValueError('Quantity label is unrelated to the statement')
            right_side = proof[1].startswith(('우변', '오른쪽', '기준', '비교기준'))
            value = expression_value(proof[2], self.variable)
            if value != (right if right_side else left):
                return False, False, 'inequality_model_quantity', '문장에서 그 수량에 해당하는 식을 다시 확인해 보세요.'
            resolved.add('right' if right_side else 'left')
            return True, False, 'inequality_model_setup', '비교하는 수량을 식으로 나타냈어요. 두 식을 부등호로 이어 주세요.'
        given_left, relation, given_right = _inequality_parts(raw)
        written = tuple(expression_value(side, self.variable) for side in (given_left, given_right))
        if written != (left, right):
            if written != (right, left):
                return False, False, 'inequality_model_quantity', '문장의 두 수량을 각각 식으로 옮겼는지 확인해 보세요.'
            relation = _REVERSED[relation]
        if relation != self.relation:
            code = 'inequality_model_inclusion' if relation[0] == self.relation[0] else 'inequality_model_direction'
            return False, False, code, '어느 쪽이 더 큰지와 기준값을 포함하는지 다시 확인해 보세요.'
        needed = {side for side, value in zip(('left', 'right'), (left, right)) if value[0]}
        if require_reasoning and not needed <= resolved:
            return True, False, 'inequality_model_reason_needed', '문자에 해당하는 수량을 좌변=… 또는 우변=… 형태로 먼저 적어 주세요.'
        return True, True, 'inequality_model', '문장의 두 수량과 비교 조건을 부등식으로 옮겼어요.'

    def answer_help(self):
        return f'부등식은 {self.left} {self.relation} {self.right}예요.'


@dataclass(frozen=True)
class InequalityProperty(_Reasoning):
    source_text: str
    variables: str
    given_relation: str
    left: str
    right: str
    multiplier: Fraction
    offset: Fraction
    needs_example: bool = field(default=False, kw_only=True)

    type_code = INEQUALITY_PROPERTY
    unreadable_step = '부등호를 넣은 식을 적고, 양변에 곱하거나 나누거나 더한 수를 별도 줄에 적어 주세요.'

    @property
    def relation(self):
        return _REVERSED[self.given_relation] if self.multiplier < 0 else self.given_relation

    @property
    def key(self):
        given = self.given_relation if self.given_relation.startswith('<') else _REVERSED[self.given_relation]
        return self.type_code, given, self.multiplier, self.offset

    def is_work(self, text):
        return bool(re.search(r'[<>=≤≥]|\\(?:leq?|geq?|lt|gt)\b|양변', text))

    @property
    def target_pair(self):
        return self.multiplier, self.offset

    def check_intermediate(self, left, relation, right, resolved):
        return False, False, 'inequality_property_expression', '문제에서 비교하는 두 식이 같은지 확인해 보세요.'

    def _check_numeric_example(self, example, resolved):
        left, given, right = _inequality_parts(example[1])
        new_left, conclusion, new_right = _inequality_parts(example[2])
        a, b, changed_a, changed_b = (expression_value(side, '')[1] for side in (left, right, new_left, new_right))
        if (self.type_code != INEQUALITY_PROPERTY or self.multiplier >= 0 or a == b
                or given[0] != self.given_relation[0] or (a < b) != given.startswith('<')
                or conclusion[0] != self.relation[0]
                or (changed_a, changed_b) != (self.multiplier * a + self.offset, self.multiplier * b + self.offset)):
            return False, False, 'inequality_property_example', (
                '처음 조건을 만족하는 서로 다른 두 수를 골라 같은 연산을 하고, 바뀐 두 수의 순서를 비교해 보세요.')
        resolved.update(('operation', 'numeric_example'))
        return True, self.needs_example, 'inequality_property_operation_checked', '두 수에 같은 연산을 했을 때 순서가 바뀌는 예를 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _clean_rule(_FINAL_MARK.sub('', text))
        if example := _NUMERIC_EXAMPLE.fullmatch(raw):
            return self._check_numeric_example(example, resolved)
        if _NEGATIVE_RULE.fullmatch(raw):
            if self.multiplier >= 0:
                return False, False, 'inequality_property_operation', '이 문제에서 실제로 양변에 어떤 수를 적용했는지 확인해 보세요.'
            resolved.add('operation')
            return True, False, 'inequality_property_operation_checked', '음수배에서 방향이 바뀌는 이유를 확인했어요.'
        if operation := _OPERATION.fullmatch(raw):
            amount = expression_value(operation[1], '')[1]
            kind = operation[2]
            if kind == '곱':
                valid = amount == self.multiplier and amount != 1
                reverses = amount < 0
            elif kind in {'나누', '나눠'}:
                valid = amount != 0 and 1 / amount == self.multiplier and amount != 1
                reverses = amount < 0
            else:
                offset = amount if kind == '더' else -amount
                valid = self.multiplier == 1 and offset == self.offset and amount != 0
                reverses = False
            if operation[3]:
                valid = valid and (operation[3] in {'바뀐다', '바뀌어요', '반대가된다'}) == reverses
            if not valid:
                return False, False, 'inequality_property_operation', '양변에 어떤 수를 적용했고 그 수가 양수인지 음수인지 확인해 보세요.'
            resolved.add('operation')
            return True, False, 'inequality_property_operation_checked', '양변에 한 연산을 확인했어요. 알맞은 부등호를 넣어 보세요.'
        relation = raw
        if not _RELATION.fullmatch(raw):
            left, relation, right = _inequality_parts(raw)
            written = _affine_pair(left, right, self.variables)
            if written != self.target_pair:
                if _affine_pair(right, left, self.variables) == self.target_pair:
                    relation = _REVERSED[relation]
                else:
                    return self.check_intermediate(left, relation, right, resolved)
        if relation != self.relation:
            return False, False, 'inequality_property_direction', self.instruction
        if self.needs_example and 'numeric_example' not in resolved:
            return True, False, 'inequality_property_example_needed', '서로 다른 두 수를 고르고 연산 전후의 부등식을 적어 주세요.'
        if require_reasoning and 'operation' not in resolved:
            return True, False, 'inequality_property_reason_needed', '양변에 같은 수로 한 연산과 그 수의 부호를 적어 주세요.'
        return True, True, 'inequality_property', '양변에 한 연산과 부등호 방향이 맞아요.'

    def answer_help(self):
        if self.needs_example:
            a, b = (1, 3) if self.given_relation.startswith('<') else (3, 1)
            left, right = (self.multiplier * value + self.offset for value in (a, b))
            return f'예를 들어 {a}{self.given_relation[0]}{b}에서 같은 연산을 하면 {left}{self.relation[0]}{right}가 돼요.'
        return f'{self.left} {self.relation} {self.right}예요. {self.instruction}'


@dataclass(frozen=True)
class AffineInequalityProperty(InequalityProperty):
    given_pair: tuple[Fraction, Fraction]

    type_code = AFFINE_INEQUALITY_ORDER

    @property
    def target_pair(self):
        scale, constant = self.given_pair
        return self.multiplier * scale, self.multiplier * constant + self.offset

    @property
    def key(self):
        return (*super().key, self.given_pair)

    def check_intermediate(self, left, relation, right, resolved):
        pair = _affine_pair(left, right, self.variables)
        if pair is None:
            pair = _affine_pair(right, left, self.variables)
            relation = _REVERSED[relation]
        if pair is None:
            return super().check_intermediate(left, relation, right, resolved)
        given = self.given_relation if pair[0] / self.given_pair[0] > 0 else _REVERSED[self.given_relation]
        if relation != given:
            return False, False, 'inequality_property_direction', self.instruction
        if pair != self.given_pair:
            resolved.add('operation')
        return True, False, 'inequality_property_operation_checked', '같은 대소 관계를 나타낸 식이에요. 문제에서 요구한 식까지 정리해 보세요.'


def _affine_pair(left, right, variables):
    left, right = _equation_sides(f'{left}={right}', variables)
    if (left.coefficient and not left.second_coefficient and not right.coefficient
            and left.coefficient == right.second_coefficient and left.constant == right.constant):
        return left.coefficient, left.constant
    return None


def _read_affine_inequality(source, raw):
    if not (match := _AFFINE_GIVEN.fullmatch(raw)):
        return None
    given, task = match.groups()
    if target := _AFFINE_TARGET.fullmatch(task):
        if target[1].count('□') != 1:
            return None
        left, right = target[1].split('□')
    elif target := _AFFINE_ORDER_TASK.fullmatch(task):
        left, right = target.groups()
    else:
        return None
    first, relation, second = _inequality_parts(given)
    variables = ''.join(dict.fromkeys(re.findall(r'[A-Za-z]', first + second)))
    if len(variables) != 2:
        return None
    source_pair = _affine_pair(first, second, variables)
    if source_pair is None or source_pair == (1, 0):
        return None
    target_pair = _affine_pair(left, right, variables)
    if target_pair is None:
        target_pair = _affine_pair(left, right, variables[::-1])
        if target_pair is None:
            return None
        variables, relation = variables[::-1], _REVERSED[relation]
    if target_pair == source_pair:
        return None
    multiplier = target_pair[0] / source_pair[0]
    offset = target_pair[1] - multiplier * source_pair[1]
    return AffineInequalityProperty(source, variables, relation, left, right, multiplier, offset, source_pair)


def _read_inequality(source, raw):
    prompt = _MODEL_PREFIX.match(raw)
    suffix = _MODEL_SUFFIX.search(raw)
    if prompt or suffix:
        statement = raw[prompt.end() if prompt else 0:suffix.start() if suffix else len(raw)].strip(' "\'“”‘’')
        if relation := _COMPARISON.fullmatch(statement.rstrip('.')):
            left, right = (_quantity(term) for term in relation.group(1, 2))
            variables = set(re.findall(r'[A-Za-z]', left + right))
            if len(variables) == 1:
                variable, = variables
                operator = next(symbol for symbol, names in _DIRECTIONS.items() if (relation[3] or relation[4]) in names)
                return InequalityModel(source, variable, left, operator, right)
    if example := _PROPERTY_EXAMPLE.fullmatch(raw):
        first, relation, second, left, claimed, right = example.groups()
        if first != second and claimed == _REVERSED[relation]:
            variables = first + second
            if (pair := _affine_pair(left, right, variables)) and pair[0] < 0:
                return InequalityProperty(source, variables, relation, left, right, *pair, needs_example=True)
    if match := _PROPERTY_STEM.fullmatch(raw) or _PROPERTY_TAIL.fullmatch(raw):
        first, relation, second, comparison = match.groups()
        if first != second and comparison.count('□') == 1:
            left, right = comparison.split('□')
            variables = first + second
            if pair := _affine_pair(left, right, variables):
                multiplier, offset = pair
                if (multiplier, offset) != (1, 0):
                    return InequalityProperty(source, variables, relation, left, right, multiplier, offset)
    return _read_affine_inequality(source, raw)


CoreM2Problem = DecimalClassification | InequalityModel | InequalityProperty


def read_core_m2(text):
    if len(text) > MAX_TEXT:
        return None
    try:
        if re.search(r'(?:유한|순환|무한)\s*소수', text):
            raw = _decimal_notation(text).rstrip('.。?!')
            if match := _DECIMAL_STEM.fullmatch(raw) or _DECIMAL_HEAD.fullmatch(raw):
                value = _fraction_source(match['fraction'])
                show_expansion = bool(match['expansion'])
                if show_expansion:
                    _decimal_answer(value)
                return DecimalClassification(text, (value,), show_expansion=show_expansion)
            if match := _DECIMAL_PICK.fullmatch(raw):
                return DecimalClassification(text, _fraction_list(match[2]), _classification(match[1]))
        if re.search(r'부등식|부등호|대소\s*관계|(?:이유|까닭).+예', text):
            return _read_inequality(text, _clean_rule(text))
    except (ArithmeticError, ValueError):
        pass
    return None


def matches_core_m2_answer(problem, answer):
    try:
        return problem.check_step(answer.strip().rstrip('\\').strip(), set())[:2] == (True, True)
    except (ArithmeticError, ValueError):
        return False

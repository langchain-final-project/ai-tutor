"""Verify coprime candidates and the product relation for GCD and LCM."""

import re
from dataclasses import dataclass
from math import gcd

from .formula_text import split_top_level
from .geometry_exact import formula_key, rational
from .number_properties import _number
from .number_theory import MAX_VALUE, _compact
from .step_verifier import MAX_TEXT


COPRIME_COUNT = '7101017'
GCD_LCM_PRODUCT = '7101038'
NUMBER_RELATION_TYPES = {
    COPRIME_COUNT: ((1, 1, '01'), '서로소인 수 세기',
                    '최대공약수가 1인 수나 쌍을 빠짐없이 골라 보세요.'),
    GCD_LCM_PRODUCT: ((1, 1, '01'), '최대공약수와 최소공배수의 관계',
                      '두 수의 곱을 최대공약수와 최소공배수의 곱으로 나타내 보세요.'),
}
_POSITIVE = r'[1-9][0-9]{0,6}'
_ASK = r'(?:구하여라|구하시오|구하세요|말하여라|구해보세요)'
_COUNT = rf'(?:의개수를|는모두몇개인지|은모두몇쌍인지){_ASK}'
_PAIR = re.compile(rf'\(({_POSITIVE}),({_POSITIVE})\)')
_RANGE_COUNT = re.compile(
    rf'(?:(?P<start>{_POSITIVE})이상)?(?P<end>{_POSITIVE})(?P<limit>이하|미만)의자연수'
    rf'중(?:에서)?(?P<base>{_POSITIVE})(?:와|과)서로소인(?:수|자연수){_COUNT}'
)
_PAIR_COUNT = re.compile(rf'다음(?:의)?(?:수의쌍|쌍)중(?:에서)?서로소인(?:쌍|두수){_COUNT}[.:：]?(.*)')
_PAIR_CHOICES = re.compile(rf'다음(?:<보기>|보기)(?:중|에서)?(?:두수가서로소인것|서로소인쌍){_COUNT}\.?<보기>(.+)')
_CHOICE_MARK = re.compile(r'[㉠-㉭㈀-㈍]')
_FACT = r'곱|최대공약수|최소공배수'
_PRODUCT_QUESTION = re.compile(
    rf'(?:어느)?두(?:자연)?수의({_FACT})(?:이|가)(.+?)(?:이고[,，]?|[,，])(?:그두수의)?({_FACT})(?:이|가)(.+?)일때[,，]?'
    rf'(?:(?:이|그)?두(?:자연)?수의)?({_FACT})(?:을|를){_ASK}'
)
_NUMBER_ANSWER = re.compile(rf'(?:(?:정답|답)(?:은|[:=：])|(?:{_FACT})[:=：])?(.+?)(?:개|쌍)?$')


def _pairs(text):
    fields = split_top_level(text, ',;')
    values = []
    for field in fields:
        if (match := _PAIR.fullmatch(field)) is None:
            raise ValueError('Expected a list of integer pairs')
        values.append(tuple(sorted(map(int, match.groups()))))
    if not 1 <= len(values) <= 24 or len(set(values)) != len(values) or any(max(pair) > MAX_VALUE for pair in values):
        raise ValueError('Duplicated or unsupported pairs')
    return tuple(values)


@dataclass(frozen=True)
class CoprimePractice:
    pairs: tuple
    base: int | None = None

    type_code = COPRIME_COUNT
    instruction = NUMBER_RELATION_TYPES[type_code][2]
    unreadable_step = '서로소인 수나 쌍을 적고, 다음 줄에 개수를 써 주세요.'

    @property
    def key(self):
        return self.type_code, tuple(sorted(self.pairs))

    @property
    def selected(self):
        return tuple(pair if self.base is None else pair[1] for pair in self.pairs if gcd(*pair) == 1)

    @property
    def answer(self):
        return len(self.selected)

    def is_work(self, text):
        return bool(re.search(r'\d|서로소|없음', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _compact(text)
        if match := re.fullmatch(r'(?:서로소인수|서로소인쌍)[:=：](.+)', text):
            listed = match[1].strip('{}')
            if listed in ('없음', '없다'):
                entries = ()
            elif self.base is None:
                entries = _pairs(listed)
            elif re.fullmatch(rf'{_POSITIVE}(?:,{_POSITIVE}){{0,99}}', listed):
                entries = tuple(map(int, listed.split(',')))
            else:
                raise ValueError('Expected a list of positive integers')
            if len(entries) != self.answer or set(entries) != set(self.selected):
                return False, False, 'coprime_candidates_incorrect', self.instruction
            resolved.add('coprime_candidates')
            return True, False, 'coprime_candidates_checked', '서로소인 대상을 확인했어요. 개수를 적어 주세요.'
        if (answer := _NUMBER_ANSWER.fullmatch(text)) is None:
            raise ValueError('Expected a count')
        if rational(answer[1]) != self.answer:
            return False, False, 'coprime_count_incorrect', self.instruction
        if require_reasoning and 'coprime_candidates' not in resolved:
            return True, False, 'coprime_reasoning_required', self.unreadable_step
        return True, True, 'coprime_count_checked', '최대공약수가 1인 대상의 개수를 확인했어요.'

    def help(self, verification, action):
        return f'최대공약수가 1인 대상은 {self.answer}개예요.' if action == 'answer' else self.instruction


@dataclass(frozen=True)
class GcdLcmProduct:
    product: int
    gcd_value: int
    lcm_value: int
    goal: str

    type_code = GCD_LCM_PRODUCT
    instruction = NUMBER_RELATION_TYPES[type_code][2]
    unreadable_step = '주어진 두 수를 곱하거나 나누는 식과 구한 값을 한 줄에 써 주세요.'

    @property
    def key(self):
        return self.type_code, self.product, self.gcd_value, self.lcm_value

    @property
    def answer(self):
        return {'곱': self.product, '최대공약수': self.gcd_value, '최소공배수': self.lcm_value}[self.goal]

    @property
    def operation(self):
        if self.goal == '곱':
            return f'{self.gcd_value}*{self.lcm_value}'
        divisor = self.lcm_value if self.goal == '최대공약수' else self.gcd_value
        return f'{self.product}/{divisor}'

    def is_work(self, text):
        return bool(re.search(r'\d|약수|배수', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _compact(text).replace('÷', '/')
        if match := re.fullmatch(rf'({_FACT})(?:[:=：])(.+)', text):
            if match[1] != self.goal:
                return False, False, 'gcd_lcm_goal_incorrect', '문제에서 어떤 값을 묻는지 다시 확인해 주세요.'
            text = match[2]
        else:
            text = re.sub(r'^(?:답|정답)[:=：]', '', text)
        sides = split_top_level(text, '=')
        if not 1 <= len(sides) <= 4 or any(rational(side) != self.answer for side in sides):
            return False, False, 'gcd_lcm_result_incorrect', self.instruction
        key = formula_key(self.operation, reduce_fractions=False)
        if require_reasoning and not any(formula_key(side, reduce_fractions=False) == key for side in sides):
            return True, False, 'gcd_lcm_reasoning_required', self.unreadable_step
        return True, True, 'gcd_lcm_result_checked', '두 수의 곱과 최대공약수·최소공배수의 관계를 확인했어요.'

    def help(self, verification, action):
        return f'{self.instruction} {self.operation}={self.answer}이에요.' if action == 'answer' else self.instruction


def read_number_relation(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or not (
        re.search(r'서로\s*소', text) or re.search(r'(?:최대공약수|최소공배수).*(?:곱|최소공배수|최대공약수)', text, re.S)
    ):
        return None
    try:
        body = _compact(text)
        if match := _RANGE_COUNT.fullmatch(body.removesuffix('□')):
            start, end, base = int(match['start'] or 1), int(match['end']), int(match['base'])
            stop = end + (match['limit'] == '이하')
            if 0 < stop - start <= 100 and max(base, end) <= MAX_VALUE:
                return CoprimePractice(tuple((base, number) for number in range(start, stop)), base)
        if match := _PAIR_COUNT.fullmatch(body):
            return CoprimePractice(_pairs(match[1]))
        if match := _PAIR_CHOICES.fullmatch(body):
            pairs = _CHOICE_MARK.split(match[1])
            if pairs[0] == '' and all(re.fullmatch(rf'{_POSITIVE},{_POSITIVE}', pair) for pair in pairs[1:]):
                return CoprimePractice(_pairs(','.join(f'({pair})' for pair in pairs[1:])))
        if match := _PRODUCT_QUESTION.fullmatch(body):
            first, left, second, right, goal = match.groups()
            if {first, second, goal} != {'곱', '최대공약수', '최소공배수'}:
                return None
            values = {first: _number(left), second: _number(right)}
            if goal == '곱':
                values[goal] = values[first] * values[second]
            else:
                values[goal], remainder = divmod(values['곱'], values[second if first == '곱' else first])
                if remainder:
                    return None
            common, multiple = values['최대공약수'], values['최소공배수']
            if common and multiple >= common and multiple % common == 0 and values['곱'] <= MAX_VALUE:
                return GcdLcmProduct(values['곱'], common, multiple, goal)
    except (ArithmeticError, ValueError):
        return None
    return None


def matches_number_relation_answer(problem, answer):
    if leading := re.match(r'\s*\$([^$]+)\$\s+[가-힣]', answer):
        answer = leading[1]
    try:
        return problem.check_step(_compact(answer).rstrip('\\'), set())[:2] == (True, True)
    except (ArithmeticError, ValueError):
        return False

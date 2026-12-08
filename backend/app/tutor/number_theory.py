"""소인수분해와 최대공약수 풀이를 확인한다."""

from dataclasses import dataclass
from functools import lru_cache
from math import gcd, isqrt, prod
import re

from .step_verifier import expression_notation, normalize_math_text


NUMBER_THEORY_STATUS = 'number_theory'
PRIME_FACTORIZATION = '7101004'
GREATEST_COMMON_DIVISOR = '7101015'
NUMBER_THEORY_TYPES = {PRIME_FACTORIZATION, GREATEST_COMMON_DIVISOR}
MAX_VALUE = 1_000_000
_FACTOR = re.compile(r'([1-9][0-9]{0,6})(?:\^(?:([1-9][0-9]?)|\(([1-9][0-9]?)\)))?')
_FACTOR_TASK = r'소인수분해(?:하(?:여라|시오|세요)|해보세요)'
_GCD_TASK = r'최대공약수를구(?:하여라|하시오|하세요|해보세요)'
_NUMBER_PREFIX = r'(?:다음(?:수(?:들)?(?:의|를|을)?)?|자연수|[두세]수(?:인)?)?'
_FACTOR_STEM = re.compile(rf'(?:다음수(?:들)?(?:을|를)|다음을){_FACTOR_TASK}')
_GCD_STEM = re.compile(rf'(?:소인수분해를이용하여)?다음(?:수(?:들)?의)?{_GCD_TASK}')
_MARKER = re.compile(r'\(([1-9][0-9]?)\)')


def _compact(text):
    text = re.sub(r'\\text\s*\{\s*\}', '', text)
    text = re.sub(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+', lambda match: '^' + match[0].translate(str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789')), text)
    normalized = expression_notation(normalize_math_text(text)).replace('，', ',').replace('·', '*')
    # 붙어 있던 숫자만 정수로 읽는다. OCR이 떼어 쓴 숫자는 확인이 필요하다.
    normalized = re.sub(r'(?<=[0-9])\s+(?=[0-9])', '?', normalized)
    return ''.join(normalized.split()).strip('.。?!')


@lru_cache(maxsize=512)
def _is_prime(number):
    return number >= 2 and all(number % divisor for divisor in range(2, isqrt(number) + 1))


def _factors(text):
    parts = text.split('*')
    if len(parts) > 20:
        raise ValueError('Too many factors')
    factors = []
    for part in parts:
        match = _FACTOR.fullmatch(part)
        if not match or int(match[2] or match[3] or '1') > 20:
            raise ValueError('Unsupported factor')
        number, power = int(match[1]), int(match[2] or match[3] or '1')
        if number ** power > MAX_VALUE:
            raise ValueError('Factor outside the supported range')
        factors.append((number, power))
    return factors


def _value(factors):
    value = prod(number ** power for number, power in factors)
    if value > MAX_VALUE:
        raise ValueError('Number outside the supported range')
    return value


def _prime_powers(number):
    terms = []
    divisor = 2
    while divisor * divisor <= number:
        exponent = 0
        while number % divisor == 0:
            number //= divisor
            exponent += 1
        if exponent:
            terms.append((divisor, exponent))
        divisor += 1
    if number > 1:
        terms.append((number, 1))
    return tuple(terms)


def _prime_product(number):
    return ' × '.join(str(prime) + (f'^{power}' if power > 1 else '') for prime, power in _prime_powers(number))


@dataclass(frozen=True)
class NumberTheoryProblem:
    type_code: str
    values: tuple[int, ...]

    @property
    def key(self):
        return self.type_code, tuple(sorted(self.values))

    @property
    def instruction(self):
        if self.type_code == PRIME_FACTORIZATION:
            return '주어진 수를 소수의 곱으로 나타내 보세요.'
        return '공약수 또는 각 수의 소인수분해를 적고, 최대공약수를 구해 보세요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = re.sub(r'^답[:：]?', '', _compact(text))
        if self.type_code == PRIME_FACTORIZATION:
            sides = [_factors(part) for part in text.split('=')]
            matches = all(_value(side) == self.values[0] for side in sides)
            if not matches:
                return False, False, 'prime_product_changed', '이 줄에 있는 인수들을 곱하면 처음 수가 되는지 확인해 보세요.'
            if any(number == 1 for number, _ in sides[-1]):
                return True, False, 'prime_product', '1은 소수가 아니에요. 소인수의 곱에서는 1을 빼 주세요.'
            complete = all(_is_prime(number) for number, _ in sides[-1])
            return True, complete, 'prime_product', ('소수의 곱으로 나타냈어요.' if complete else
                                                     '곱은 맞아요. 인수 중 더 나눌 수 있는 수를 찾아보세요.')
        if text.startswith('공약수'):
            listing = text[len('공약수'):].lstrip('=:：')
            if not re.fullmatch(r'[1-9][0-9]{0,6}(?:,[1-9][0-9]{0,6})*', listing):
                raise ValueError('Unsupported common divisor list')
            numbers = {int(part) for part in listing.split(',')}
            common = gcd(*self.values)
            matches = all(common % number == 0 for number in numbers)
            divisors = {part for divisor in range(1, isqrt(common) + 1) if common % divisor == 0
                        for part in (divisor, common // divisor)}
            if numbers == divisors:
                resolved.add('common_divisors_listed')
            if matches and numbers != divisors:
                return True, False, 'common_divisors', '적은 수는 공약수예요. 아직 빠진 공약수가 있는지 확인해 보세요.'
            return matches, False, 'common_divisors', ('적은 수는 모두 공약수예요. 그중 가장 큰 값을 확인해 보세요.' if matches else
                                                       '적은 수가 주어진 수를 모두 나누어떨어지게 하는지 확인해 보세요.')
        if text.startswith('최대공약수') or text.isdecimal():
            value = text.removeprefix('최대공약수').lstrip('=:：')
            if not re.fullmatch(r'[0-9]{1,7}', value):
                raise ValueError('Unsupported greatest common divisor')
            common = gcd(*self.values)
            matches = int(value) == common
            has_reasoning = ('common_divisors_listed' in resolved
                             or all(('factorized', number) in resolved for number in self.values))
            if matches and require_reasoning and not has_reasoning:
                return True, False, 'gcd_reasoning_required', '최대공약수를 찾은 과정도 한 줄 적어 주세요.'
            return matches, matches, 'gcd_answer', ('최대공약수를 확인했어요.' if matches else
                                                    '적은 수가 모든 수의 약수인지, 더 큰 공약수가 있는지 확인해 보세요.')
        left, right = text.split('=', 1)
        number = _value(_factors(left))
        factors = _factors(right)
        matches = number in self.values and number == _value(factors)
        if matches and all(_is_prime(value) for value, _ in factors):
            resolved.add(('factorized', number))
        return matches, False, 'gcd_factorization', ('적은 곱이 주어진 수와 같아요.' if matches else
                                                     '적은 소인수들을 곱해서 원래 수와 같은지 확인해 보세요.')

    def help(self, verification, action):
        if action == 'answer':
            if self.type_code == PRIME_FACTORIZATION:
                return f'{self.values[0]} = {_prime_product(self.values[0])}이에요. 곱에 들어 있는 인수는 모두 소수예요.'
            decompositions = ', '.join(f'{number} = {_prime_product(number)}' for number in self.values)
            if gcd(*self.values) == 1:
                return f'{decompositions}예요. 모든 수에 공통인 소인수가 없어서 최대공약수는 1이에요.'
            return f'{decompositions}예요. 공통으로 들어 있는 소인수의 가장 작은 지수끼리 사용하면 최대공약수는 {gcd(*self.values)}예요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        row = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        if row or rows:
            return (row or rows[-1])['reason']
        if self.type_code == PRIME_FACTORIZATION:
            return '처음 수를 나누어떨어지게 하는 작은 소수부터 찾아 보세요. 나눈 뒤 몫도 더 나눌 수 있나요?'
        return '주어진 수를 각각 나누어떨어지게 하는 수를 찾아 보세요. 어떤 약수가 모든 수에 공통으로 들어 있나요?'


def read_number_theory(text):
    if '소인수' not in text and '최대공약수' not in text:
        return None
    try:
        compact = _compact(text)
    except ValueError:
        return None
    prime = (re.fullmatch(rf'{_NUMBER_PREFIX}([1-9][0-9]{{0,6}})(?:을|를){_FACTOR_TASK}', compact)
             or re.fullmatch(rf'{_FACTOR_STEM.pattern}[.:：]?([1-9][0-9]{{0,6}})', compact))
    if prime:
        number = int(prime[1])
        if 2 <= number <= MAX_VALUE:
            return NumberTheoryProblem(PRIME_FACTORIZATION, (number,))
    compact = compact.removeprefix('소인수분해를이용하여')
    match = re.fullmatch(rf'{_NUMBER_PREFIX}(.+?)(?:의){_GCD_TASK}', compact)
    values = match[1] if match else ''
    if match := re.fullmatch(rf'{_GCD_STEM.pattern}[.:：]?(.+)', compact):
        values = match[1]
    if values:
        try:
            numbers = tuple(_value(_factors(part)) for part in re.split(r'[,;]|와|과|및', values))
        except ValueError:
            return None
        if 2 <= len(numbers) <= 3:
            return NumberTheoryProblem(GREATEST_COMMON_DIVISOR, numbers)
    return None


def number_theory_choices(text):
    markers = list(_MARKER.finditer(text))
    if not 2 <= len(markers) <= 10 or [int(mark[1]) for mark in markers] != list(range(1, len(markers) + 1)):
        return ()
    header = text[:markers[0].start()]
    if '소인수' not in header and '최대공약수' not in header:
        return ()
    try:
        heading = _compact(header)
    except ValueError:
        return ()
    prime = _FACTOR_STEM.fullmatch(heading.rstrip(':：'))
    if not prime and not _GCD_STEM.fullmatch(heading.rstrip(':：')):
        return ()
    choices = []
    ends = [mark.start() for mark in markers[1:]] + [len(text)]
    for mark, end in zip(markers, ends):
        part = text[mark.end():end].strip()
        target = f'다음 수를 소인수분해하여라. {part}' if prime else f'다음 수들의 최대공약수를 구하여라. {part}'
        if not read_number_theory(target):
            return ()
        choices.append({'id': f'subquestion-{mark[1]}', 'label': f'({mark[1]})',
                        'display_text': part, 'target_text': target})
    return choices

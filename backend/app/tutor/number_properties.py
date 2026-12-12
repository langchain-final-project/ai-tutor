"""소수, 거듭제곱, 약수와 배수의 개념을 확인한다."""

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, isqrt, lcm, prod

from .formula_text import split_top_level, unwrap_parentheses
from .number_theory import (
    MAX_VALUE,
    _compact,
    _factors,
    _is_prime,
    _prime_powers,
    _prime_product,
    _value,
)
from .step_verifier import MAX_TEXT

PRIME_SELECTION = '7101001'
POWER_NOTATION = '7101002'
PRIME_FACTORS = '7101005'
SQUARE_COMPLETION = '7101008'
DIVISORS = '7101009'
DIVISOR_COUNT = '7101010'
COMMON_DIVISORS = '7101016'
LEAST_COMMON_MULTIPLE = '7101020'
COMMON_MULTIPLES = '7101022'
NUMBER_PROPERTY_TYPES = {
    PRIME_SELECTION: ((1, 1, '01'), '소수와 합성수', '1과 자기 자신 외에 나누어떨어지는 수가 있는지 확인해요.'),
    POWER_NOTATION: ((1, 1, '01'), '거듭제곱으로 나타내기', '같은 밑끼리 모아서 몇 번 곱했는지 세어 보세요.'),
    PRIME_FACTORS: ((1, 1, '01'), '소인수 구하기', '소인수분해한 뒤 곱에 나오는 서로 다른 소수만 골라 보세요.'),
    SQUARE_COMPLETION: ((1, 1, '01'), '완전제곱수가 되게 하는 가장 작은 자연수',
                        '주어진 수를 소인수분해하고, 지수가 홀수인 소인수를 하나씩 찾아 보세요.'),
    DIVISORS: ((1, 1, '01'), '소인수분해를 이용하여 약수 구하기', '소인수분해를 이용하여 빠진 약수가 없는지 확인해 보세요.'),
    DIVISOR_COUNT: ((1, 1, '01'), '약수의 개수 구하기', '각 소인수에 지수 0부터 몇 가지를 쓸 수 있는지 확인해요.'),
    COMMON_DIVISORS: ((1, 1, '01'), '최대공약수로 공약수 구하기', '모든 공약수는 최대공약수의 약수라는 관계를 이용해요.'),
    LEAST_COMMON_MULTIPLE: ((1, 1, '01'), '최소공배수 구하기', '각 수의 배수를 작은 수부터 쓰거나 소인수분해해 보세요.'),
    COMMON_MULTIPLES: ((1, 1, '01'), '최소공배수를 이용해 공배수 구하기',
                       '공배수는 최소공배수의 배수예요. 범위에 들어가거나 기준 수와 가까운 배수를 확인해 보세요.'),
}
_INT = r'[1-9][0-9]{0,6}'
_NUMBERS = re.compile(rf'{_INT}(?:[,、]{_INT}){{0,47}}')
_ASK = r'(?:구하(?:여라|시오|세요)|구해(?:줘|보세요)?|골라라|찾아라|고르시오|찾으시오)'
_POWER_TASK = r'거듭제곱(?:을사용하여간단히|의곱으로|으로)(?:나타내|표현하|써)(?:어라|여라|라|시오|세요)'
_PRIME_TASK = r'(?P<kind>소수가아닌수|합성수|소수)(?:인것)?(?P<count>(?:는모두몇개인지|의개수를)|(?:을|를)?(?:모두)?)' + _ASK
_LCM_TASK = rf'최소공배수(?:를)?{_ASK}'
_LCM_INPUTS = r'(?:다음)?(?:([두세])?(?:자연)?수(?:들)?)?'
_COUNT_PRODUCT = re.compile(r'\(([0-9]{1,2})\+1\)(?:\*?\(([0-9]{1,2})\+1\))*')
_COMMON_COUNT = r'(?:의)?(?:개수를구(?:하여라|하시오|하세요)|(?:는)?모두몇개인지구(?:하여라|하시오|하세요))'
_COMMON_LIST = r'(?:를|을)?모두구(?:하여라|하시오|하세요)'
_COMMON_HEAD = re.compile(
    rf'(?:(?:[두세])(?:자연)?수(?:[A-Za-z](?:(?:[,와과]|및)[A-Za-z]){{1,2}})?의)?최소공배수가({_INT})일때[,.:：]?'
    r'(?:(?:[두세])(?:자연)?수의|[A-Za-z](?:(?:[,와과]|및)[A-Za-z]){1,2}의|이수들의?)?공배수(?:중(?:에서)?)?'
)
_COMMON_BELOW_FIRST = re.compile(
    rf'({_INT})보다작은자연수중에서최소공배수가({_INT})인(?:[두세])(?:자연)?수의공배수{_COMMON_COUNT}'
)
_COMMON_BOUND = re.compile(
    rf'({_INT})(이하|미만|보다작은)(?:인것|의수|의자연수|자연수|수|인자연수)?({_COMMON_COUNT}|{_COMMON_LIST})'
)
_COMMON_TWO_DIGITS = re.compile(rf'두자리(?:의)?자연수({_COMMON_COUNT}|{_COMMON_LIST})')
_COMMON_NEAREST = re.compile(rf'({_INT})에가장가까운수(?:를)?구(?:하여라|하시오|하세요)')
_LEAST_NATURAL = r'(?:(?:가능한(?:한)?|될수있는대로)(?:가장)?|가장)작은자연수'
_BECOME_SQUARE = r'(?:(?:어떤)?(?:자연수|수)의제곱이|완전제곱수가)되(?:게|도록)'
_SQUARE_TASK = r'(?:하려고한다[.。](?:이때[,，]?)?|할때[,，]?)'
_SQUARE_PROMPTS = (
    ('multiply', re.compile(rf'({_INT})에{_LEAST_NATURAL}를곱하여{_BECOME_SQUARE}{_SQUARE_TASK}곱해야할수(?:를)?{_ASK}')),
    ('multiply', re.compile(rf'({_INT})에자연수(?P<variable>[A-Za-z])를곱하여{_BECOME_SQUARE}{_SQUARE_TASK}'
                            rf'(?P=variable)의값중가장작은수(?:를)?{_ASK}')),
    ('multiply', re.compile(rf'({_INT})\*(?P<variable>[A-Za-z])는(?:어떤)?(?:자연수|수)의제곱이다[.。]'
                            rf'(?P=variable)가될수있는자연수중(?:에서)?가장작은수(?:를)?{_ASK}')),
    ('divide', re.compile(rf'({_INT})(?:을|를){_LEAST_NATURAL}(?:으)?로나누어{_BECOME_SQUARE}{_SQUARE_TASK}(?:이때[,，]?)?(?:나눠야|나누어야|나눌)할?수(?:를)?{_ASK}')),
    ('divide', re.compile(rf'({_INT})(?:을|를)자연수로나누어{_BECOME_SQUARE}{_SQUARE_TASK}나눌수있는{_LEAST_NATURAL}(?:를)?{_ASK}')),
)
_SQUARE_ODD_FACTORS = re.compile(r'(?:지수가홀수인소인수|홀수지수의소인수)(?:는|[:=：])(.+)')
_SQUARE_STEP = re.compile(rf'({_INT})([*/÷])({_INT})=(.+)')
_SQUARE_VALUE = re.compile(r'([1-9][0-9]{0,12})(\^2)?')
_SQUARE_ANSWER_OPERATIONS = {'곱해야할수': 'multiply', '나누어야할수': 'divide', '나눠야할수': 'divide'}
_SQUARE_ANSWER_LABEL = re.compile(rf'^({"|".join(_SQUARE_ANSWER_OPERATIONS)}|가장작은수|[A-Za-z])(?:는|[:=：])')


def _divisors(number):
    return {part for d in range(1, isqrt(number) + 1) if number % d == 0 for part in (d, number // d)}


def _number(text):
    return _value(_factors(unwrap_parentheses(text)))


def _integers(text):
    if not _NUMBERS.fullmatch(text):
        raise ValueError('Expected positive integer list')
    numbers = tuple(int(part) for part in re.split('[,、]', text))
    if any(number > MAX_VALUE for number in numbers):
        raise ValueError('Number outside the supported range')
    return numbers


def _powers(text):
    factors = split_top_level(text, '*')
    if len(factors) > 40:
        raise ValueError('Too many factors')
    counts = Counter()
    for item in factors:
        parts = split_top_level(item, '^')
        if (len(parts) > 2 or not re.fullmatch(r'[1-9][0-9]{0,6}(?:/[1-9][0-9]{0,6})?',
                                               base := unwrap_parentheses(parts[0]))):
            raise ValueError('Expected a positive integer or fraction base')
        power = unwrap_parentheses(parts[1]) if len(parts) == 2 else '1'
        if not re.fullmatch(r'[1-9][0-9]?', power) or int(power) > 40:
            raise ValueError('Unsupported exponent')
        counts[Fraction(base)] += int(power)
    return counts, len(factors) == len(counts)


def _power_text(base, exponent):
    if exponent == 1:
        return str(base)
    label = str(base) if base.denominator == 1 else f'({base})'
    return f'{label}^{exponent}'


def _number_hint(verification, instruction):
    rows = [row for row in verification['steps'] if not row['skipped']]
    error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
    return (error or rows[-1])['reason'] if rows else instruction


@dataclass(frozen=True)
class NumberPropertyProblem:
    source_text: str
    type_code: str
    values: tuple
    goal: str = 'count'
    answer_variable: str = ''

    unreadable_step = '숫자와 연산을 한 줄에 적고, 여러 수는 쉼표로 구분해 주세요.'

    @property
    def key(self):
        return self.type_code, self.goal, tuple(sorted(self.values))

    @property
    def instruction(self):
        return NUMBER_PROPERTY_TYPES[self.type_code][2]

    @property
    def basis(self):
        return gcd(*self.values) if self.type_code == COMMON_DIVISORS else self.values[0]

    @property
    def answer(self):
        if self.type_code == LEAST_COMMON_MULTIPLE:
            return lcm(*self.values)
        if self.type_code == SQUARE_COMPLETION:
            return prod(self.odd_prime_factors)
        if self.type_code == POWER_NOTATION:
            return tuple(sorted(Counter(self.values).items()))
        if self.type_code == PRIME_SELECTION:
            selection = self.goal.removesuffix('_count')
            if selection == 'prime':
                numbers = {n for n in self.values if _is_prime(n)}
            else:
                numbers = {n for n in self.values if not _is_prime(n) and (selection != 'composite' or n > 1)}
        else:
            numbers = _divisors(self.basis)
            if self.type_code == PRIME_FACTORS:
                numbers = {n for n in numbers if _is_prime(n)}
        return len(numbers) if self.goal.endswith('count') else tuple(sorted(numbers))

    def is_work(self, text):
        has_evidence = self.type_code == SQUARE_COMPLETION and _SQUARE_ODD_FACTORS.fullmatch(_compact(text))
        return bool((re.search(r'[0-9]', text) or has_evidence) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def _check_power(self, text, resolved, require_reasoning):
        parts = split_top_level(text, '=')
        parsed = [_powers(part) for part in parts]
        expected = Counter(self.values)
        if any(counts != expected for counts, _ in parsed):
            return False, False, 'power_factor_count_changed', '밑을 바꾸거나 같은 밑을 빠뜨리지 않았는지 확인해 보세요.'
        if len(parsed) > 1 and any(not packed for _, packed in parsed[:-1]) and parsed[-1][1]:
            resolved.add('power_grouped')
        if not parsed[-1][1]:
            return True, False, 'power_grouping_needed', '같은 밑의 곱셈을 하나의 거듭제곱으로 나타내세요.'
        if require_reasoning and 'power_grouped' not in resolved:
            return True, False, 'power_reasoning_needed', '같은 밑이 몇 번 곱해졌는지 원래 곱과 등호로 연결해 보세요.'
        return True, True, 'power_notation', '같은 밑의 개수를 지수에 정확히 썼어요.'

    def _check_factorization(self, text, resolved):
        if not (match := re.fullmatch(rf'({_INT})=(.+)', text)):
            return None
        number = int(match[1])
        is_lcm = self.type_code == LEAST_COMMON_MULTIPLE
        inputs = self.values if is_lcm or self.type_code == PRIME_SELECTION else (self.basis,)
        if number not in inputs:
            raise ValueError('Factorization does not refer to the given problem')
        sides = [_factors(part) for part in split_top_level(match[2], '=')]
        factors = sides[-1]
        correct = all(_value(side) == number for side in sides)
        prime_product = all(_is_prime(base) for base, _ in factors)
        if correct:
            if is_lcm and (prime_product or factors == [(1, 1)]):
                resolved.add(('lcm_factorized', number))
            elif (prime_product and (sum(power for _, power in factors) >= 2 or self.type_code in (SQUARE_COMPLETION, DIVISORS, DIVISOR_COUNT, COMMON_DIVISORS))
                  or self.type_code == SQUARE_COMPLETION and number == 1):
                resolved.add('number_basis')
        return correct, False, 'number_decomposition', (
            '곱이 맞아요. 각 수의 소인수분해를 확인한 뒤 최소공배수를 구해 보세요.' if correct and is_lcm else
            '곱을 확인했어요. 문제에서 구하는 값을 적어 주세요.' if correct else
            '곱을 계산해 왼쪽 수와 같은지 확인해 보세요.')

    def _check_lcm(self, text, resolved, require_reasoning):
        answer = self.answer
        if match := re.fullmatch(rf'({_INT})의배수(?:는|[:=：])(.+)', text):
            number, listed = int(match[1]), _integers(match[2])
            if number not in self.values:
                raise ValueError('Multiples do not refer to the given problem')
            if any(value % number for value in listed):
                return False, False, 'lcm_multiples_changed', '적은 수를 주어진 수로 나누어 보세요.'
            through_answer = answer // number
            if (len(listed) >= through_answer
                    and all(value == i * number for i, value in enumerate(listed, 1))):
                resolved.add(('lcm_multiples_listed', number))
            return True, False, 'lcm_multiples', '배수를 확인했어요. 작은 수부터 빠짐없이 적고 각 목록을 비교해 보세요.'
        result = re.sub(r'^최소공배수(?:는)?[:=：]?', '', text)
        if result == text and (proof := self._check_factorization(text, resolved)):
            return proof
        values = [_number(side) for side in split_top_level(result, '=')]
        if any(value % number for number in self.values for value in values):
            return False, False, 'lcm_not_common', '적은 값이 주어진 모든 수의 배수인지 확인해 보세요.'
        if any(value != answer for value in values):
            return False, False, 'lcm_not_least', '더 작은 공배수가 있는지 확인해 보세요.'
        if require_reasoning and not any(
            all((marker, number) in resolved for number in self.values)
            for marker in ('lcm_factorized', 'lcm_multiples_listed')
        ):
            return True, False, 'lcm_reasoning_needed', '각 수의 소인수분해나 가장 작은 공배수까지 적은 배수 목록을 보여 주세요.'
        return True, True, 'lcm_answer', '주어진 수의 배수 중 가장 작은 공배수를 구했어요.'

    @property
    def odd_prime_factors(self):
        return tuple(prime for prime, exponent in _prime_powers(self.basis) if exponent % 2)

    def _check_square_completion(self, text, resolved, require_reasoning):
        if match := _SQUARE_ODD_FACTORS.fullmatch(text):
            listed = () if match[1] in {'없음', '없다'} else _integers(match[1])
            correct = tuple(sorted(listed)) == self.odd_prime_factors
            if correct:
                resolved.add('square_odd_powers')
            return correct, False, 'square_odd_powers', (
                '홀수 지수의 소인수를 모두 찾았어요.' if correct else '홀수 지수의 소인수를 빠짐없이 한 번씩 적어 보세요.')

        if (match := _SQUARE_STEP.fullmatch(text)) and (match[2] != '*' or str(self.basis) in (match[1], match[3])):
            left, operator, right, result = match.groups()
            left, right = int(left), int(right)
            dividing = operator != '*'
            same_operation = dividing == (self.goal == 'divide')
            uses_basis = left == self.basis or not dividing and right == self.basis
            total = Fraction(left, right) if dividing else left * right
            values = [_SQUARE_VALUE.fullmatch(side) for side in split_top_level(result, '=')]
            correct = same_operation and uses_basis and all(
                value and int(value[1]) ** (2 if value[2] else 1) == total for value in values)
            return correct, False, 'square_operation', (
                '계산을 확인했어요. 가장 작은 수라는 근거도 적어 보세요.' if correct else
                '주어진 수와 곱하기 또는 나누기 조건을 확인하고 다시 계산해 보세요.')

        if label := _SQUARE_ANSWER_LABEL.match(text):
            if self.answer_variable and len(label[1]) == 1 and label[1] != self.answer_variable:
                return False, False, 'square_wrong_variable', f'문제에서 구하려는 값은 {self.answer_variable}예요.'
            if (operation := _SQUARE_ANSWER_OPERATIONS.get(label[1])) and operation != self.goal:
                wanted = '곱해야 할 수' if self.goal == 'multiply' else '나누어야 할 수'
                return False, False, 'square_operation', f'문제에서 묻는 것은 {wanted}예요.'
            text = text[label.end():]
        if re.fullmatch(r'-?[0-9]{1,7}', text) and int(text) <= 0:
            return False, False, 'square_not_natural', '곱하거나 나눌 수는 양의 자연수여야 해요.'
        if text.startswith(f'{self.basis}=') and (proof := self._check_factorization(text, resolved)):
            return proof
        factors = [_factors(side) for side in split_top_level(text, '=')]
        answers = [_value(side) for side in factors]
        if any(value != answers[0] for value in answers):
            return False, False, 'square_operation', '등호 양쪽 수가 같은지 확인해 보세요.'
        if answers[0] != self.answer:
            result = (Fraction(self.basis, answers[0]) if self.goal == 'divide' else self.basis * answers[0])
            whole = result.denominator == 1
            if whole and isqrt(int(result)) ** 2 == result:
                return False, False, 'square_not_least', '제곱수는 되지만 더 작은 자연수가 있는지 확인해 보세요.'
            return False, False, 'square_not_perfect', '결과의 소인수 지수가 모두 짝수인지 확인해 보세요.'
        stated_odd_product = bool(self.odd_prime_factors) and any(
            len(side) > 1 and all(power == 1 for _, power in side)
            and tuple(sorted(prime for prime, _ in side)) == self.odd_prime_factors for side in factors
        )
        if require_reasoning and not (
                'number_basis' in resolved and ('square_odd_powers' in resolved or stated_odd_product)):
            return True, False, 'square_reasoning_needed', '원래 수를 소인수분해하고 지수가 홀수인 소인수를 적어 보세요.'
        return True, True, 'square_answer', '홀수인 지수를 짝수로 바꾸는 가장 작은 자연수를 구했어요.'

    def _evidence(self, text, resolved):
        if self.type_code == COMMON_DIVISORS and (m := re.fullmatch(rf'최대공약수[:=]?({_INT})', text)):
            matches = int(m[1]) == self.basis
            if matches and len(self.values) > 1:
                resolved.add('number_basis')
            return matches, False, 'number_gcd_basis', (
                '이 수의 약수들을 확인해 보세요.' if matches else '두 수를 모두 나누는 가장 큰 수인지 확인해 보세요.')
        if match := re.fullmatch(rf'({_INT})의약수(?:는|[:=])(.+)', text):
            number, listed = int(match[1]), _integers(match[2])
            if number not in (self.values if self.type_code == PRIME_SELECTION else (self.basis,)):
                raise ValueError('Divisors do not refer to the given problem')
            complete = set(listed) == _divisors(number) and len(set(listed)) == len(listed)
            if complete:
                resolved.add('number_basis')
            return complete, False, 'number_divisor_list', (
                '약수를 모두 확인했어요. 문제에서 묻는 값을 정리해 보세요.' if complete else
                '각 수가 나누어떨어지는지와 빠진 약수가 없는지 확인해 보세요.')
        return self._check_factorization(text, resolved)

    def _check_count_product(self, text, resolved):
        if self.type_code not in (DIVISOR_COUNT, COMMON_DIVISORS) or self.goal != 'count' or '=' not in text:
            return text
        left, _, right = text.partition('=')
        if not _COUNT_PRODUCT.fullmatch(left):
            return text
        exponents = sorted(int(value) for value in re.findall(r'\(([0-9]{1,2})\+1\)', left))
        expected = sorted(power for _, power in _factors(_compact(_prime_product(self.basis)))) if self.basis > 1 else []
        if exponents != expected:
            return None
        if right.removesuffix('개') == str(self.answer):
            resolved.add('number_basis')
        return right

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('Number property line too long')
        text = re.sub(r'^(?:정답|답)(?:은)?[:=：]?', '', _compact(text)).rstrip('\\')
        if self.type_code == POWER_NOTATION:
            return self._check_power(text, resolved, require_reasoning)
        if self.type_code == LEAST_COMMON_MULTIPLE:
            return self._check_lcm(text, resolved, require_reasoning)
        if self.type_code == SQUARE_COMPLETION:
            return self._check_square_completion(text, resolved, require_reasoning)
        if evidence := self._evidence(text, resolved):
            return evidence
        text = self._check_count_product(text, resolved)
        if text is None:
            return False, False, 'divisor_exponent_changed', '각 소인수의 지수에 1을 더한 값이 맞는지 확인해 보세요.'
        text = re.sub(r'^(?:소인수|공약수|합성수|소수|약수)(?:의개수|개수)?[:=：]', '', text)
        text = text.removesuffix('개')
        if self.type_code == PRIME_FACTORS and ',소인수' in text:
            product, text = text.split(',소인수', 1)
            checked = self._evidence(f'{self.basis}={product}', resolved)
            if not checked[0]:
                return checked
            text = text.lstrip('=:')
        expected = self.answer
        if text in ('없음', '없다') and isinstance(expected, tuple):
            submitted = ()
        elif text == '0' and isinstance(expected, int):
            submitted = 0
        else:
            parsed = _integers(text)
            submitted = parsed[0] if isinstance(expected, int) and len(parsed) == 1 else tuple(sorted(parsed))
        if submitted != expected:
            return False, False, 'number_property_answer_changed', self.instruction
        if require_reasoning and 'number_basis' not in resolved:
            return True, False, 'number_property_reasoning_needed', (
                '판단에 사용한 수의 약수나 소인수분해를 한 줄 적어 주세요.')
        return True, True, 'number_property_answer', '주어진 수에서 구하는 값을 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            answer = self.answer
            if self.type_code == SQUARE_COMPLETION:
                factorization = _prime_product(self.basis) or '1'
                operation = '원래 수를 이 값으로 나누' if self.goal == 'divide' else '원래 수에 이 값을 곱하'
                return (f'{self.basis} = {factorization}이에요. 지수가 홀수인 소인수의 곱을 구하면 {answer}예요. '
                        f'{operation}면 지수가 모두 짝수가 돼요.')
            if self.type_code == LEAST_COMMON_MULTIPLE:
                return ('각 수의 소인수분해에서 소인수별로 가장 큰 지수를 골라 곱해 보세요. '
                        f'최소공배수는 {answer}예요.')
            if self.type_code == POWER_NOTATION:
                answer = ' × '.join(_power_text(base, count) for base, count in answer)
            elif isinstance(answer, tuple):
                answer = ', '.join(str(number) for number in answer) or '없음'
            elif self.type_code in (DIVISOR_COUNT, COMMON_DIVISORS) or self.goal.endswith('count'):
                answer = f'{answer}개'
            return f'{self.instruction} 답은 {answer}예요.'
        return _number_hint(verification, self.instruction)


def _read_lcm(source, text):
    text = text.removeprefix('소인수분해를이용하여')
    match = (re.fullmatch(rf'{_LCM_INPUTS}(.+?)의{_LCM_TASK}', text)
             or re.fullmatch(rf'{_LCM_INPUTS}의?{_LCM_TASK}[.:：]?(.+)', text))
    if not match:
        return None
    count, values = match.groups()
    numbers = _integers(re.sub(r'[;와과]|및', ',', values))
    if len(numbers) in {'두': (2,), '세': (3,), None: (2, 3)}[count] and lcm(*numbers) <= MAX_VALUE:
        return NumberPropertyProblem(source, LEAST_COMMON_MULTIPLE, numbers, 'lcm')
    return None


@dataclass(frozen=True)
class CommonMultiplesProblem:
    source_text: str
    basis: int
    lower: int
    upper: int
    goal: str

    type_code = COMMON_MULTIPLES
    unreadable_step = '최소공배수의 배수를 쉼표로 적거나 공배수=최소공배수×n 형태의 식을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.basis, self.lower, self.upper, self.goal

    @property
    def instruction(self):
        return NUMBER_PROPERTY_TYPES[self.type_code][2]

    @property
    def candidate_multiples(self):
        if self.goal == 'nearest':
            lower = self.lower // self.basis * self.basis
            return range(max(lower, self.basis), lower + self.basis + 1, self.basis)
        first = (self.lower + self.basis - 1) // self.basis * self.basis
        return range(first, self.upper + 1, self.basis)

    @property
    def answer(self):
        multiples = self.candidate_multiples
        if self.goal == 'count':
            return len(multiples)
        if self.goal == 'nearest':
            return min(multiples, key=lambda number: abs(number - self.lower))
        return tuple(multiples)

    def is_work(self, text):
        return bool(re.search(r'[0-9]|없음|없다', text) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def _check_basis(self, text, resolved):
        if form := re.fullmatch(rf'공배수(?:는|[:=：])(?:({_INT})\*?([a-z])|([a-z])\*?({_INT}))', text):
            correct = int(form[1] or form[4]) == self.basis
        elif listed := re.fullmatch(rf'(?:({_INT})의배수|공배수후보)(?:는|[:=：])(.+)', text):
            if listed[1] and int(listed[1]) != self.basis:
                return False, False, 'common_multiples_wrong_basis', '주어진 최소공배수의 배수를 적어 주세요.'
            values = tuple(sorted(_integers(listed[2])))
            if any(value % self.basis for value in values) or len(set(values)) != len(values):
                return False, False, 'common_multiples_wrong_multiple', '각 수가 최소공배수로 나누어떨어지는지 확인해 보세요.'
            candidates = self.candidate_multiples
            if len(values) == len(candidates) and values == tuple(candidates):
                resolved.add('common_multiples_basis')
            return True, False, 'common_multiples_candidates', '배수들을 확인했어요. 범위 안의 배수를 모두 확인해 보세요.'
        else:
            return None
        if correct and self.goal != 'nearest':
            resolved.add('common_multiples_basis')
        return correct, False, 'common_multiples_basis', '공배수의 기준은 문제에 주어진 최소공배수예요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('Common multiples line too long')
        text = re.sub(r'^(?:정답|답)(?:은)?[:=：]?', '', _compact(text)).rstrip('\\')
        if proof := self._check_basis(text, resolved):
            return proof
        summary = re.sub(r'^(?:공배수(?:의개수)?|가장가까운수|개수)(?:는|[:=：])', '', text)
        expected = self.answer
        if isinstance(expected, tuple):
            given = () if summary in {'없음', '없다'} else tuple(sorted(_integers(summary)))
        else:
            given = int(summary.removesuffix('개'))
        if given != expected:
            return False, False, 'common_multiples_answer_changed', '범위의 끝값이 포함되는지와 빠진 배수가 없는지 확인해 보세요.'
        if require_reasoning and 'common_multiples_basis' not in resolved:
            hint = self.unreadable_step
            if self.goal == 'nearest':
                hint = f'{self.lower}와 가까운 {self.basis}의 배수를 적어 어느 수가 더 가까운지 확인해 보세요.'
            return True, False, 'common_multiples_reasoning_needed', hint
        return True, True, 'common_multiples_answer', '최소공배수의 배수에서 조건을 만족하는 값을 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            answer = self.answer
            result = (', '.join(map(str, answer)) or '없음') if isinstance(answer, tuple) else str(answer)
            if self.goal == 'count':
                result += '개'
            return f'{self.basis}의 배수 중에서 조건을 확인하면 답은 {result}예요.'
        return _number_hint(verification, self.instruction)


def _read_common_multiples(source, text):
    if before := _COMMON_BELOW_FIRST.fullmatch(text):
        problem = CommonMultiplesProblem(source, int(before[2]), 1, int(before[1]) - 1, 'count')
    elif head := _COMMON_HEAD.match(text):
        basis, tail = int(head[1]), text[head.end():]
        if bound := _COMMON_BOUND.fullmatch(tail):
            exclusive = bound[2] != '이하'
            problem = CommonMultiplesProblem(source, basis, 1, int(bound[1]) - exclusive,
                                             'list' if '모두구' in bound[3] else 'count')
        elif digits := _COMMON_TWO_DIGITS.fullmatch(tail):
            problem = CommonMultiplesProblem(source, basis, 10, 99, 'list' if '모두구' in digits[1] else 'count')
        elif nearest := _COMMON_NEAREST.fullmatch(tail):
            problem = CommonMultiplesProblem(source, basis, int(nearest[1]), 0, 'nearest')
            if len(problem.candidate_multiples) == 2 and sum(problem.candidate_multiples) == 2 * problem.lower:
                return None
        else:
            return None
    else:
        return None
    if (problem.goal == 'list' and len(problem.candidate_multiples) > 48
            or max(problem.basis, problem.lower, problem.upper) > MAX_VALUE):
        return None
    return problem


def _read_property(source, text):
    if '제곱' in text:
        task = text.removeprefix('소인수분해를이용하여').removesuffix('□').removesuffix(r'\square').rstrip(' .')
        for goal, pattern in _SQUARE_PROMPTS:
            if (match := pattern.fullmatch(task)) and int(match[1]) <= MAX_VALUE:
                return NumberPropertyProblem(source, SQUARE_COMPLETION, (int(match[1]),), goal,
                                             match.groupdict().get('variable', ''))
    if '최소공배수' in text:
        return _read_common_multiples(source, text) or _read_lcm(source, text)
    if match := re.fullmatch(rf'(?:다음(?:<보기>의)?수?중(?:에서)?)?{_PRIME_TASK}[.:：]?(.+)', text):
        values = _integers(match[3])
        goal = {'합성수': 'composite', '소수': 'prime', '소수가아닌수': 'not_prime'}[match['kind']]
        if match['count'] in ('는모두몇개인지', '의개수를'):
            goal += '_count'
        return NumberPropertyProblem(source, PRIME_SELECTION, values, goal)
    if match := (re.fullmatch(rf'다음(?:곱|수)?(?:을|를)?{_POWER_TASK}[.:：]?(.+)', text)
                 or re.fullmatch(rf'(.+?)(?:을|를){_POWER_TASK}', text)):
        values = tuple(_powers(match[1])[0].elements())
        if len(values) <= 40 and len(values) > len(set(values)):
            return NumberPropertyProblem(source, POWER_NOTATION, values)
        return None
    if match := re.fullmatch(rf'(?:다음)?(?:자연수)?(.+?)의소인수(?:를(?:모두)?|의개수를){_ASK}', text):
        goal = 'count' if '의개수' in text else 'list'
        number = _number(match[1])
        if number >= 2:
            return NumberPropertyProblem(source, PRIME_FACTORS, (number,), goal)
    if match := re.fullmatch(rf'(?:소인수분해를이용하여)?(?:다음)?(?:자연수)?(.+?)의약수(?:를|을)(?:모두)?{_ASK}', text):
        return NumberPropertyProblem(source, DIVISORS, (_number(match[1]),), 'list')
    if match := re.fullmatch(rf'(?:소인수분해를이용하여)?(?:다음)?(?:자연수)?(.+?)의약수의개수를{_ASK}', text):
        return NumberPropertyProblem(source, DIVISOR_COUNT, (_number(match[1]),))
    if match := (re.fullmatch(rf'최대공약수가(.+?)인(?:[두세])?자연수의공약수(의개수를|를모두){_ASK}', text)
                 or re.fullmatch(rf'(?:어떤)?[두세]자연수의최대공약수가(.+?)일때[,，]?(?:이)?[두세]자연수의공약수(의개수를|를모두){_ASK}', text)):
        goal = 'count' if '개수' in match[2] else 'list'
        return NumberPropertyProblem(source, COMMON_DIVISORS, (_number(match[1]),), goal)
    if match := re.fullmatch(rf'[두세](?:자연)?수(.+?)의공약수(의개수를|를모두){_ASK}', text):
        numbers = tuple(_number(part) for part in re.split(r'[,;]|와|과|및', match[1]))
        if 2 <= len(numbers) <= 3:
            goal = 'count' if '개수' in match[2] else 'list'
            return NumberPropertyProblem(source, COMMON_DIVISORS, numbers, goal)
    return None


def read_number_property(text):
    if len(text) > MAX_TEXT or not any(word in text for word in ('소수', '합성수', '약수', '소인수', '제곱', '최소공배수')):
        return None
    try:
        return _read_property(text, _compact(text))
    except (ValueError, ArithmeticError):
        return None


def square_completion_clarification(text):
    if (isinstance(text, str) and len(text) <= MAX_TEXT and '제곱' in text and '자연수' in text
            and re.search(r'가장\s*작|가능한\s*(?:한\s*)?작|될\s*수\s*있는\s*대로', text)
            and re.search(r'(?:자연)?수의\s*제곱이\s*되|완전제곱수가\s*되', text)
            and re.search(r'곱하|나누|나눌', text)):
        return '원래 수, 곱할지 나눌지, 가장 작은 양의 자연수를 묻는지 확인해 주세요.'
    return None


def matches_number_property_answer(problem, answer):
    try:
        answer = re.sub(r'^(?:\(해답\)|\[해답\])\s*', '', answer).rstrip().rstrip('\\').rstrip()
        if problem.type_code == DIVISORS:
            # Some bank answers contain a completed table plus a separate divisor list.
            # Remove only table markup/content; never derive a missing list from the table.
            answer = re.sub(r'<table\b[^>]*>.*?</table>', '', answer, flags=re.I|re.S).strip()
            leading_list = re.match(r'^\$\s*([0-9][0-9,\s]*)\s*\$(?=\s+)', answer)
            if leading_list and ',' in leading_list[1]:
                answer = leading_list[1]
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ValueError, ArithmeticError):
        return False

"""순환마디가 확인된 소수의 분수 변환을 정확한 유리수로 검증한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import MAX_TEXT, expression_value, normalize_math_text


RECURRING_DECIMAL_TYPE = '8101014'
RECURRING_DECIMAL_GUIDE = '소수에 10의 거듭제곱을 곱해 반복되는 소수 부분이 같은 두 식을 만든 뒤, 두 식을 빼 보세요.'
RECURRING_DECIMAL_CLARIFICATION = '어느 숫자부터 어느 숫자까지 반복되나요? 점이나 윗줄을 확인하고, 예를 들어 0.1(6)처럼 반복되는 숫자를 괄호에 넣어 주세요.'
_DOT = r'\\dot\s*(?:\{\s*([0-9])\s*\}|([0-9]))'
_OVERLINE = r'\\(?:overline|bar)\s*\{\s*([0-9]{1,12})\s*\}'
_CONVERSION = r'(?:기약|가|대)?분수로(?:나타내(?:라|어라|시오|세요)|바꾸(?:어라|시오|세요)|바꿔(?:라|보세요)|고치(?:어라|시오|세요)|고쳐라)'
_PROMPT = re.compile(rf'(?:다음)?(?:순환소수)?(?P<number>.+?)(?:을|를)(?P<task>{_CONVERSION})[.。?!]?')
_PREFIX = re.compile(rf'(?:다음)?순환소수(?:를)?(?P<task>{_CONVERSION})[.。:：]?(?P<number>.+?)[。?!]?')
_LITERAL = re.compile(r'[0-9]{0,12}\.(?:[0-9]{0,12}\([0-9]{1,12}\)|[0-9]{2,24}…)')
_BRACKETED = re.compile(r'([0-9]{0,12})\.([0-9]{0,12})\(([0-9]{1,12})\)')
_ELLIPSIS = re.compile(r'([0-9]{0,12})\.([0-9]{2,24})…')
_INTEGER_PART = r'(?:[+-]?[0-9]{1,24}|\([+-]?[0-9]{1,24}\))'
_SIMPLE_FRACTION = re.compile(rf'[+-]?{_INTEGER_PART}/(?P<denominator>{_INTEGER_PART})')
_SHIFT = re.compile(r'10{0,24}')
_WHOLE_SUBTRACTION = re.compile(r'\(([+-]?[0-9]{1,24})-\(?([+-]?[0-9]{1,24})\)?\)/(.+)')


def _compact(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Recurring decimal line too long')
    text = re.sub(r'\\[()[\]]|\\(?:therefore|left|right|displaystyle|textstyle|quad|qquad)\b|\\[,;! ]|[∴$]', '', text)
    text = re.sub(r'\\(?:ldots|cdots)\b|\.{3,}', '…', text)
    text = text.translate(str.maketrans({'－': '-', '−': '-', '‒': '-', '（': '(', '）': ')', '＝': '='}))
    # 붙어 있지 않은 숫자를 OCR 원문의 한 자리 수열로 합치지 않는다.
    text = re.sub(r'(?<=[0-9])\s+(?=[0-9])', '?', text)
    text = re.sub(_DOT, lambda mark: (mark[1] or mark[2]) + '\u0307', text)
    text = re.sub(_OVERLINE, r'(\1)', text)
    text = ''.join(text.split())

    def dots(match):
        whole, decimal = match.groups()
        digits = re.findall(r'([0-9])(\u0307?)', decimal)
        marks = [index for index, (_, dot) in enumerate(digits) if dot]
        if not 1 <= len(marks) <= 2 or marks[-1] != len(digits) - 1:
            return match[0]
        prefix = ''.join(digit for digit, _ in digits[:marks[0]])
        repeat = ''.join(digit for digit, _ in digits[marks[0]:])
        return f'{whole}.{prefix}({repeat})'

    return re.sub(r'([0-9]{0,12})\.((?:[0-9]\u0307?){1,24})(?![0-9])', dots, text)


def _decimal_parts(text):
    if match := _BRACKETED.fullmatch(text):
        return match.groups()
    if match := _ELLIPSIS.fullmatch(text):
        whole, digits = match.groups()
        # 말줄임표는 뒤에서 같은 마디가 두 번 이상 드러날 때 해석한다.
        candidates = {}
        for length in range(1, len(digits) // 2 + 1):
            if digits[-length:] == digits[-2 * length:-length]:
                start = len(digits) - 2 * length
                while start and digits[start - 1] == digits[start + length - 1]:
                    start -= 1
                prefix, repeat = digits[:start], digits[start:start + length]
                candidates.setdefault(_parts_value(whole, prefix, repeat), (whole, prefix, repeat))
        if len(candidates) == 1:
            return next(iter(candidates.values()))
    raise ValueError('Missing or ambiguous repeating digits')


def _parts_value(whole, prefix, repeat):
    places = 10 ** len(prefix)
    return Fraction(int(whole + prefix or '0'), places) + Fraction(int(repeat), places * (10 ** len(repeat) - 1))


def _decimal_value(text):
    unsigned = text.removeprefix('-').removeprefix('+')
    value = _parts_value(*_decimal_parts(unsigned))
    return -value if text.startswith('-') else value


def _expression(text, variable):
    text = _LITERAL.sub(lambda match: f'({_decimal_value(match[0])})', text)
    return expression_value(text, variable)


def _prompt(text):
    if '분수' not in text or not re.search(r'순환|\\(?:dot|bar|overline)|[\d.]\s*\(\d|\u0307|…|\.{3,}', text):
        return None
    try:
        compact = _compact(text)
    except ValueError:
        return None
    return _PROMPT.fullmatch(compact) or _PREFIX.fullmatch(compact)


@dataclass(frozen=True)
class RecurringDecimalProblem:
    source_text: str
    answer: Fraction
    prefix_length: int
    repeat_length: int
    reduced: bool

    type_code = RECURRING_DECIMAL_TYPE
    instruction = '분수로 나타낸 답과 풀이 과정을 적어 주세요.'
    unreadable_step = '한 줄에 한 등식씩 적어 주세요. 반복되는 숫자는 0.1(6)처럼 괄호로 나타낼 수 있어요.'

    @property
    def key(self):
        # 점, 윗줄, 괄호 등 표기만 바꾼 경우에도 이미 본 값으로 센다.
        return self.type_code, self.answer

    def is_work(self, text):
        return (re.search(r'[0-9]', text) is not None
                and re.fullmatch(r'(?:답\s*[:：]?\s*)?[\dA-Za-z\s+*/()=\.\-−‒－×·÷（）＝\[\]{}$\\\u0307…∴]+', text) is not None)

    def _shifted_pair(self, parsed, sides, resolved):
        if len(sides) != 2:
            return
        for (coefficient, constant), other in zip(parsed, reversed(sides)):
            if not constant and _SHIFT.fullmatch(str(coefficient)) and _LITERAL.fullmatch(other.lstrip('+-')):
                whole, _, _ = _decimal_parts(other.lstrip('+-'))
                whole = int(whole or '0') * (-1 if other.startswith('-') else 1)
                resolved.add(('shift', coefficient, _decimal_value(other) - whole))

    def _formula(self, text):
        match = _WHOLE_SUBTRACTION.fullmatch(text)
        if not match and text.startswith('(') and text.endswith(')'):
            match = _WHOLE_SUBTRACTION.fullmatch(text[1:-1])
        if not match:
            return False
        high_whole, low_whole = int(match[1]), int(match[2])
        _, denominator = _expression(match[3], '')
        if denominator <= 0 or denominator.denominator != 1 or len(str(denominator)) > 24:
            return False
        high = 10 ** len(str(denominator))
        low = high - denominator
        high_tail = high * self.answer - high_whole
        low_tail = low * self.answer - low_whole
        unsigned_tail = high_tail if self.answer >= 0 else -high_tail
        return bool(_SHIFT.fullmatch(str(low)) and high_tail == low_tail and 0 <= unsigned_tail <= 1)

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = normalize_math_text(_compact(text))
        text = re.sub(r'^답[:：]?', '', text)
        sides = text.split('=')
        letters = set(re.findall(r'[A-Za-z]', text))
        if len(letters) > 1 or len(sides) > 6:
            raise ValueError('Unsupported recurring decimal equation')
        variable = next(iter(letters), '')
        previous_variable = next((part[1] for part in resolved if isinstance(part, tuple) and part[0] == 'variable'), '')
        if variable and previous_variable and variable != previous_variable:
            raise ValueError('Changed variable')
        parsed = [_expression(side, variable) for side in sides]
        if any(coefficient * self.answer + constant != parsed[0][0] * self.answer + parsed[0][1]
               for coefficient, constant in parsed[1:]):
            code = 'recurring_shift_changed' if any(_LITERAL.search(side) for side in sides) else 'recurring_value_changed'
            message = ('소수점을 옮긴 뒤 반복되는 숫자의 순서가 그대로인지 확인해 보세요.' if code == 'recurring_shift_changed' else
                       '두 식에서 같은 반복 부분을 뺄 때, 문자항과 정수 부분을 각각 확인해 보세요.')
            return False, False, code, message
        if variable and len({coefficient for coefficient, _ in parsed}) != 2:
            raise ValueError('Equation does not determine the decimal')
        if not variable and parsed[0][1] != self.answer:
            return False, False, 'recurring_value_changed', '이 분수가 처음 순환소수와 같은 값인지 확인해 보세요.'
        if variable:
            resolved.add(('variable', variable))
            self._shifted_pair(parsed, sides, resolved)
        if any(self._formula(side) for side in sides):
            resolved.add('recurring_formula')
        shifts = [(part[1], part[2]) for part in resolved if isinstance(part, tuple) and part[0] == 'shift']
        if variable and len(parsed) == 2 and not _LITERAL.search(text):
            (left_coefficient, left_constant), (right_coefficient, right_constant) = parsed
            difference = abs(left_coefficient - right_coefficient)
            if (left_constant.denominator == right_constant.denominator == 1
                    and any(high - low == difference and high_tail == low_tail
                            for high, high_tail in shifts for low, low_tail in shifts)):
                resolved.add('recurring_subtraction')
        final = sides[-1]
        fraction = _SIMPLE_FRACTION.fullmatch(final)
        if not fraction and final.startswith('(') and final.endswith(')'):
            fraction = _SIMPLE_FRACTION.fullmatch(final[1:-1])
        if not fraction and final.startswith(('-(', '+(')) and final.endswith(')'):
            fraction = _SIMPLE_FRACTION.fullmatch(final[0] + final[2:-1])
        explicit_fraction = fraction and self.answer == parsed[-1][1] and not parsed[-1][0]
        if not explicit_fraction:
            return True, False, 'recurring_equivalent_step', '이 식을 확인했어요. 반복 부분을 없애거나, 마지막 답을 분수로 적어 주세요.'
        if self.reduced and abs(int(fraction['denominator'].strip('()'))) != self.answer.denominator:
            return True, False, 'recurring_reduce_fraction', '분자와 분모를 같은 수로 더 나눌 수 있는지 확인해 보세요.'
        if require_reasoning and not ({'recurring_formula', 'recurring_subtraction'} & resolved):
            return True, False, 'recurring_reasoning_required', '같은 순환마디가 나타난 두 식과 그 차를 적어 주세요.'
        return True, True, 'recurring_fraction', '주어진 순환소수와 값이 같은 분수를 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            low = 10 ** self.prefix_length
            high = low * 10 ** self.repeat_length
            difference = (high - low) * self.answer
            return (f'순환소수를 x로 놓고 {high}x와 {low}x를 만들면 반복되는 소수 부분이 같아요. '
                    f'두 식을 빼면 {high - low}x = {difference}이므로 분수는 {self.answer.numerator}/{self.answer.denominator}예요.')
        rows = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        if error or rows:
            return (error or rows[-1])['reason']
        return RECURRING_DECIMAL_GUIDE


def read_recurring_decimal(text):
    match = _prompt(text)
    if not match or match['task'].startswith('대분수'):
        return None
    numeral = match['number'].rstrip('.')
    try:
        _, prefix, repeat = _decimal_parts(numeral.lstrip('+-'))
        return RecurringDecimalProblem(text.strip(), _decimal_value(numeral), len(prefix), len(repeat),
                                       match['task'].startswith('기약분수'))
    except ValueError:
        return None


def recurring_decimal_clarification(text):
    if (match := _prompt(text)) and not match['task'].startswith('대분수'):
        return RECURRING_DECIMAL_CLARIFICATION
    return None

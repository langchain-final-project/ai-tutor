"""순환마디가 확인된 소수의 분수 변환을 정확한 유리수로 검증한다."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .formula_text import unwrap_parentheses
from .step_verifier import MAX_TEXT, expression_value, normalize_math_text

RECURRING_DECIMAL_TYPE = '8101014'
RECURRING_NOTATION_TYPE = '8101011'
RECURRING_DIGIT_TYPE = '8101012'
RECURRING_NOTATION_GUIDE = '반복되는 가장 짧은 순환마디를 찾아 처음과 끝을 표시해 보세요.'
RECURRING_NOTATION_TYPES = {
    RECURRING_NOTATION_TYPE: ((2, 1, '01'), '순환소수의 표현', RECURRING_NOTATION_GUIDE),
}
RECURRING_DIGIT_GUIDE = '먼저 분수를 소수로 나타내어 순환마디와 반복이 시작되는 자리를 확인해 보세요.'
RECURRING_DIGIT_TYPES = {
    RECURRING_DIGIT_TYPE: ((2, 1, '01'), '순환소수의 소수점 아래 n번째 자리', RECURRING_DIGIT_GUIDE),
}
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


_NOTATION_TASK = (r'(?:순환소수로|순환마디(?:에점을찍어|를이용하여)(?:간단히)?)'
                  r'(?:나타내(?:어라|라|시오|세요)|표현(?:하여라|하시오|하세요))')
_NOTATION_HEAD = re.compile(rf'다음(?:분수|수|순환소수)?(?:을|를)?(?:소수로고쳐)?{_NOTATION_TASK}[.:：]?(.+)')
_NOTATION_TAIL = re.compile(rf'(?:분수|순환소수)?(.+?)(?:을|를)(?:소수로고쳐)?{_NOTATION_TASK}')
_PERIOD_LABEL = re.compile(r'순환마디(?:는|[:：=])([0-9]{1,12})(?:[,，;](.+))?')


def _fraction_source(text):
    body = unwrap_parentheses(normalize_math_text(text).replace(' ', ''))
    if '/' not in body or not re.fullmatch(r'[-+0-9/()]+', body):
        raise ValueError('Expected an exact fraction')
    coefficient, value = expression_value(body, '')
    if coefficient or max(abs(value.numerator), value.denominator) > 1_000_000:
        raise ValueError('Recurring fraction exceeds the supported range')
    return value


def _fraction_digits(value):
    whole, remainder = divmod(abs(value.numerator), value.denominator)
    digits = []
    place = {}
    while remainder not in place:
        if not remainder or len(digits) >= 24:
            raise ValueError('Expected a bounded repeating decimal')
        place[remainder] = len(digits)
        digit, remainder = divmod(10 * remainder, value.denominator)
        digits.append(str(digit))
    split = place[remainder]
    return f'{"-" if value < 0 else ""}{whole}', ''.join(digits[:split]), ''.join(digits[split:])


@dataclass(frozen=True)
class RecurringNotationProblem:
    source_text: str
    answer: Fraction
    from_fraction: bool
    parts: tuple[str, str, str]

    type_code = RECURRING_NOTATION_TYPE
    instruction = RECURRING_NOTATION_GUIDE
    unreadable_step = '순환마디를 적거나, 0.1(6)처럼 반복되는 부분을 괄호로 표시해 주세요.'

    @property
    def key(self):
        return self.type_code, self.answer

    def is_work(self, text):
        return bool(re.search(r'[0-9]', text) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = re.sub(r'^답(?:은)?[:：=]?', '', _compact(text)).rstrip('\\')
        whole, prefix, period = self.parts
        if named := _PERIOD_LABEL.fullmatch(text):
            if named[1] != period:
                return False, False, 'recurring_period_changed', '반복되는 가장 짧은 숫자 묶음의 순서를 다시 확인해 보세요.'
            if not self.from_fraction:
                resolved.add('recurring_notation_evidence')
            if not named[2]:
                return True, False, 'recurring_mark_needed', '찾은 순환마디를 소수에 표시해 주세요.'
            text = named[2]
        sides = text.split('=')
        expanded = False
        notation = None
        for side in sides:
            if '/' in side:
                value = _fraction_source(side)
                notation = None
            else:
                value = _decimal_value(side)
                notation = _BRACKETED.fullmatch(side.lstrip('+-'))
                expanded |= '…' in side
            if value != self.answer:
                return False, False, 'recurring_mark_changed', '반복이 시작되는 자리와 반복 순서를 확인해 보세요.'
        if expanded:
            resolved.add('recurring_notation_evidence')
        if not notation:
            return True, False, 'recurring_mark_needed', '같은 숫자가 반복되는 부분을 표시해 주세요.'
        if notation.groups() != (whole.lstrip('-'), prefix, period):
            return True, False, 'recurring_shortest_period', '반복이 처음 시작되는 자리에 가장 짧은 순환마디를 표시해 보세요.'
        if require_reasoning and 'recurring_notation_evidence' not in resolved:
            message = ('나눗셈에서 같은 숫자가 반복되는 모습도 소수로 써 보세요.' if self.from_fraction else
                       '어떤 숫자 묶음이 반복되는지도 먼저 적어 보세요.')
            return True, False, 'recurring_notation_reasoning_needed', message
        return True, True, 'recurring_notation', '반복되는 숫자의 시작과 끝을 정확히 표시했어요.'

    def help(self, verification, action):
        if action == 'answer':
            whole, prefix, period = self.parts
            return f'순환마디는 {period}예요. 소수로 나타내면 {whole}.{prefix}({period})예요.'
        rows = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (error or rows[-1])['reason'] if rows else self.instruction


def read_recurring_notation(text):
    if '순환소수로' not in text and '순환마디' not in text:
        return None
    try:
        compact = _compact(text).rstrip('.。?!\\')
        match = _NOTATION_HEAD.fullmatch(compact) or _NOTATION_TAIL.fullmatch(compact)
        if not match:
            return None
        source = match[1]
        from_fraction = '/' in source or bool(re.search(r'\\(?:frac|dfrac|tfrac)', source))
        answer = _fraction_source(source) if from_fraction else _decimal_value(source)
        return RecurringNotationProblem(text, answer, from_fraction, _fraction_digits(answer))
    except (ArithmeticError, ValueError):
        return None


_DIGIT_PROMPT = re.compile(
    r'(?:다음)?(?:분수)?(?P<source>.+?)(?:을|를)(?:순환)?소수로'
    r'(?:나타낼|나타내었을|나타냈을|고쳤을|나타내어|고쳐)(?:때[,，]?)?'
    r'소수점(?:아래|밑)(?:제)?(?P<position>[0-9]{1,9})번째'
    r'(?:자리의숫자|자리숫자|자리에오는숫자)(?:를(?:구하여라|구하시오|구하세요|구해보세요|구해요)|는)?[.。?!]?'
)
_DIGIT_SOURCE = re.compile(r'(?P<numerator>[+-]?[0-9]{1,7})/(?P<denominator>[0-9]{1,7})')
_DIGIT_ANSWER = re.compile(r'(?:(?:답|정답|숫자)(?:은|는|이)?[:：=]?)?([0-9])(?:이다|예요)?')
_CYCLE_DIVISION = re.compile(r'(?P<dividend>[^=]+?)/(?P<period>[0-9]{1,2})=(?P<quotient>[0-9]{1,9})'
                             r'[,，]?(?:나머지|r)[:：=]?(?P<remainder>[0-9]{1,2})')
_CYCLE_IDENTITY = re.compile(r'(?P<dividend>[^=]+)=(?P<first>[0-9]{1,9})\*(?P<second>[0-9]{1,9})\+(?P<remainder>[0-9]{1,2})')
_EXPONENT = r'10\^(?P<exponent>\{[0-9]{1,9}\}|\([0-9]{1,9}\)|[0-9]{1,9})'
_POSITION_REMAINDER = re.compile(rf'{_EXPONENT}\*(?P<numerator>[0-9]{{1,7}})'
                                 r'(?:을|를)(?P<denominator>[0-9]{1,7})로(?:나눈)?나머지[:：=](?P<remainder>[0-9]{1,7})')
_POSITION_CONGRUENCE = re.compile(rf'{_EXPONENT}\*(?P<numerator>[0-9]{{1,7}})(?:≡|\\equiv)'
                                  r'(?P<remainder>[0-9]{1,7})\(mod(?P<denominator>[0-9]{1,7})\)')


def _digit_prompt(text):
    if '소수점' in text and '번째' in text:
        return _DIGIT_PROMPT.fullmatch(_compact(text).rstrip('\\'))
    return None


def _digit_fraction(source):
    text = unwrap_parentheses(normalize_math_text(source).replace(' ', ''))
    if text.startswith(('-(', '+(')) and text.endswith(')'):
        text = text[0] + text[2:-1]
    match = _DIGIT_SOURCE.fullmatch(text)
    if not match:
        raise ValueError('Expected one fraction with a known denominator')
    numerator, denominator = int(match['numerator']), int(match['denominator'])
    if max(abs(numerator), denominator) > 1_000_000 or denominator < 1:
        raise ValueError('Fraction size exceeds the supported range')
    return numerator, denominator


def _repeating_denominator(denominator):
    for base in (2, 5):
        while denominator % base == 0:
            denominator //= base
    return denominator > 1


@dataclass(frozen=True)
class RecurringDigitProblem:
    source_text: str
    numerator: int
    denominator: int
    position: int

    type_code = RECURRING_DIGIT_TYPE
    instruction = RECURRING_DIGIT_GUIDE
    unreadable_step = '분수를 순환소수로 적고, 몫과 나머지를 적어 주세요. 예를 들어 25÷3=8 나머지 1처럼 쓸 수 있어요.'

    @property
    def value(self):
        return Fraction(self.numerator, self.denominator)

    @property
    def key(self):
        return self.type_code, abs(self.value), self.position

    @property
    def preceding_remainder(self):
        return (abs(self.numerator) * pow(10, self.position - 1, self.denominator)) % self.denominator

    @property
    def answer(self):
        return 10 * self.preceding_remainder // self.denominator

    def is_work(self, text):
        return bool(re.search(r'[0-9]', text) and not re.search(r'[?？]|어떻게|왜|모르|알려', text))

    def _check_decimal(self, text, resolved):
        parts = text.split('=')
        if len(parts) == 2 and _fraction_source(parts[0]) != self.value:
            return False, False, 'recurring_digit_fraction_changed', '문제에서 주어진 분자와 분모를 다시 확인해 보세요.'
        if len(parts) > 2 or _decimal_value(parts[-1]) != self.value:
            return False, False, 'recurring_digit_period_changed', '나눗셈에서 어떤 숫자 묶음이 반복되고 어디에서 시작하는지 확인해 보세요.'
        _, prefix, period = _decimal_parts(parts[-1].lstrip('+-'))
        # The expansion is checked as an exact fraction. Any equivalent repeat length is valid for indexing.
        resolved.add(('recurring_digit_period', len(prefix), len(period)))
        return True, False, 'recurring_digit_period', '순환소수를 확인했어요. 반복하지 않는 자리를 빼고 남은 자리 수를 순환마디 길이로 나눠 보세요.'

    def _check_cycle(self, division, identity, resolved):
        match = division or identity
        dividend = expression_value(match['dividend'], '')[1]
        pairs = ((int(division['period']), int(division['quotient'])),) if division else (
            (int(identity['first']), int(identity['second'])), (int(identity['second']), int(identity['first'])))
        remainder = int(match['remainder'])
        periods = {period for period, quotient in pairs if period > remainder and dividend == quotient * period + remainder}
        if not periods:
            return False, False, 'recurring_digit_division', '나누는 수에 몫을 곱하고 나머지를 더하면 처음 수가 되는지 확인해 보세요.'
        verified_periods = {(part[1], part[2]) for part in resolved
                            if isinstance(part, tuple) and part[0] == 'recurring_digit_period'}
        if not verified_periods:
            return True, False, 'recurring_digit_period_needed', self.instruction
        if any(expected_period in periods and dividend == self.position - prefix > 0 for prefix, expected_period in verified_periods):
            resolved.add('recurring_digit_index')
            message = '나머지가 0이면 순환마디의 마지막 자리예요.' if not remainder else '나머지가 순환마디 속 자리 번호예요.'
            return True, False, 'recurring_digit_index', f'{message} 해당 숫자를 적어 보세요.'
        return False, False, 'recurring_digit_index_changed', '반복이 시작되기 전의 자리 수를 먼저 빼고, 나누는 수와 나머지를 확인해 보세요.'

    def _check_remainder(self, match, resolved):
        exponent = int(match['exponent'].strip('{}()'))
        numerator, denominator = int(match['numerator']), int(match['denominator'])
        if exponent != self.position - 1 or (numerator, denominator) != (abs(self.numerator), self.denominator):
            return False, False, 'recurring_digit_index_changed', '찾는 자리 직전까지의 자리 수와 문제의 분자, 분모를 확인해 보세요.'
        if int(match['remainder']) != self.preceding_remainder:
            return False, False, 'recurring_digit_index_changed', '이 자리 직전까지 나눗셈을 했을 때의 나머지를 다시 확인해 보세요.'
        resolved.add('recurring_digit_index')
        return True, False, 'recurring_digit_index', '이 나머지의 10배를 분모로 나눈 몫이 다음 자리의 숫자예요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = normalize_math_text(_compact(text)).rstrip('.。\\')
        if match := _DIGIT_ANSWER.fullmatch(text):
            if int(match[1]) != self.answer:
                return False, False, 'recurring_digit_changed', '순환마디 안에서 해당 자리가 어디인지 다시 확인해 보세요.'
            in_prefix = any(isinstance(part, tuple) and part[0] == 'recurring_digit_period' and self.position <= part[1]
                            for part in resolved)
            if require_reasoning and 'recurring_digit_index' not in resolved and not in_prefix:
                return True, False, 'recurring_digit_reasoning_needed', '순환마디와 찾는 자리의 몫과 나머지를 함께 적어 주세요.'
            return True, True, 'recurring_digit', '소수점 아래에서 해당 자리의 숫자를 확인했어요.'
        if match := _POSITION_REMAINDER.fullmatch(text) or _POSITION_CONGRUENCE.fullmatch(text):
            return self._check_remainder(match, resolved)
        division, identity = _CYCLE_DIVISION.fullmatch(text), _CYCLE_IDENTITY.fullmatch(text)
        if division or identity:
            return self._check_cycle(division, identity, resolved)
        if re.search(r'\.[0-9(]', text):
            return self._check_decimal(text, resolved)
        raise ValueError('Unsupported recurring digit step')

    def help(self, verification, action):
        if action == 'answer':
            return (f'소수점을 {self.position - 1}자리까지 옮기며 나눴을 때의 나머지는 {self.preceding_remainder}예요. '
                    f'그 수의 10배를 {self.denominator}(으)로 나눈 몫이 {self.answer}이므로 답은 {self.answer}예요.')
        rows = [row for row in verification['steps'] if not row['skipped']]
        error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
        return (error or rows[-1])['reason'] if rows else self.instruction


def read_recurring_digit(text):
    try:
        if prompt := _digit_prompt(text):
            numerator, denominator = _digit_fraction(prompt['source'])
            position = int(prompt['position'])
            if position >= 1 and _repeating_denominator(Fraction(numerator, denominator).denominator):
                return RecurringDigitProblem(text, numerator, denominator, position)
    except (ArithmeticError, ValueError):
        return None


def recurring_digit_clarification(text):
    if not all(cue in text for cue in ('소수점', '번째')):
        return None
    try:
        if prompt := _digit_prompt(text):
            _digit_fraction(prompt['source'])
            if int(prompt['position']) >= 1:
                return None
    except (ArithmeticError, ValueError):
        pass
    else:
        if not prompt and not re.search(r'분수.*소수.*소수점\s*(?:아래|밑)\s*(?:몇|□)\s*번째\s*자리', text):
            return None
    return '분자의 수와 분모의 수, 그리고 소수점 아래 몇 번째 자리를 찾는지 확인해 주세요.'

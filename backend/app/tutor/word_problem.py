"""중1 문장제의 조건과 학생이 세운 첫 식을 대조한다."""

from dataclasses import dataclass
import re

from .guided_feedback import _sides
from .step_verifier import MAX_NUMBER_DIGITS, _equation, expression_value
from .unit_type_matcher import canonical


WORD_PROBLEM_TYPE = '7103063'
CONSECUTIVE_TYPE = '7103064'
WORD_PROBLEM_TYPES = {WORD_PROBLEM_TYPE, CONSECUTIVE_TYPE}
_NUMBER = r'[1-9][0-9]{0,3}'
_UNKNOWN = r'(?:어떤|그)수'
_AMOUNT = rf'(?P<amount>{_NUMBER})(?:을|를)'
_CONDITION = re.compile(
    rf'(?P<left>.+?)[은는](?P<right>.+?)보다(?P<amount>{_NUMBER})만큼'
    r'(?P<direction>크|작)다(?:고한다)?[.。](?:이때[,，]?)?어떤수를구(?:하여라|하시오|하세요)[.。]?'
)
_SUBTRACT_COMPARISON = re.compile(
    rf'(?P<base>{_UNKNOWN}(?:의|를|을){_NUMBER}배)에서(?P<subtract>{_NUMBER})(?:을|를)빼면[,，]?'
    rf'(?P<right>.+?)보다(?P<amount>{_NUMBER})만큼(?P<direction>클|작을)때[,，]?어떤수는[?？]'
)
_SHIFT_THEN_SCALE = re.compile(
    rf'{_UNKNOWN}(?:에|에서){_AMOUNT}(?:(?P<add>더하고|더하여|더해서)|빼고|빼서)(?P<factor>{_NUMBER})배한(?:수|값)'
)
_SCALE_THEN_SHIFT = re.compile(
    rf'{_UNKNOWN}(?:(?:를|을|의)(?P<factor>{_NUMBER})배(?:하(?:여|고)|한값에|한수에)?|(?:에|에서))'
    rf'{_AMOUNT}(?:(?P<add>더한|더하여얻은)|뺀|빼서얻은)(?:수|값)'
)
_SCALE = re.compile(rf'{_UNKNOWN}(?:의|를|을)(?P<factor>{_NUMBER})배(?:한(?:수|값))?')
_INTEGER = rf'[+-]?[0-9]{{1,{MAX_NUMBER_DIGITS}}}'
_CONSECUTIVE = re.compile(
    rf'연속(?:한|하는)(?P<count>두|세)(?P<kind>자연수|홀수|짝수)의합(?:이|은)(?P<total>{_INTEGER})'
    r'(?:일때[,，]?(?:이때[,，]?)?|이다[.。](?:이때[,，]?)?)'
    r'(?P<asked>.+?)를(?:모두)?구(?:하여라|하시오|하세요)[.。,，]*(?:\\square(?:[,，]\\square)*)?'
)
_ANSWER = re.compile(rf'(?:답(?:은|[:：])?\s*)?({_INTEGER}(?:\s*[,，]\s*{_INTEGER}){{0,2}})')


@dataclass(frozen=True)
class NumberComparison:
    type_code = WORD_PROBLEM_TYPE
    left: str
    baseline: str
    difference: int

    @property
    def equation(self):
        return f'{self.left}={self.baseline}{self.difference:+d}'


@dataclass(frozen=True)
class ConsecutiveSum:
    type_code = CONSECUTIVE_TYPE
    kind: str
    total: int
    numbers: tuple[int, ...]
    asked: int | None

    @property
    def gap(self):
        return 1 if self.kind == '자연수' else 2

    @property
    def answer(self):
        return self.numbers if self.asked is None else (self.numbers[self.asked],)

    def offsets(self, anchor):
        return tuple((position - anchor) * self.gap for position in range(len(self.numbers)))

    def equation(self, anchor, variable):
        terms = [f'({variable}{offset:+d})' if offset else variable for offset in self.offsets(anchor)]
        return '+'.join(terms) + f'={self.total}'


def _quantity(text):
    if re.fullmatch(_UNKNOWN, text):
        return 'x'
    match = _SHIFT_THEN_SCALE.fullmatch(text)
    if match:
        sign = '+' if match['add'] else '-'
        return f"{match['factor']}(x{sign}{match['amount']})"
    match = _SCALE_THEN_SHIFT.fullmatch(text)
    if match:
        term = match['factor'] + 'x' if match['factor'] else 'x'
        sign = '+' if match['add'] else '-'
        return f"{term}{sign}{match['amount']}"
    match = _SCALE.fullmatch(text)
    return match['factor'] + 'x' if match else None


def _number_comparison(text):
    match = _CONDITION.fullmatch(text)
    if match:
        left = _quantity(match['left'])
        larger = match['direction'] == '크'
    elif match := _SUBTRACT_COMPARISON.fullmatch(text):
        left = f"{_quantity(match['base'])}-{match['subtract']}"
        larger = match['direction'] == '클'
    else:
        return None
    right = _quantity(match['right'])
    if left is None or right is None:
        return None
    amount = int(match['amount'])
    comparison = NumberComparison(left, right, amount if larger else -amount)
    return comparison if _equation(comparison.equation, 'x')['root'] is not None else None


def _consecutive_sum(text):
    match = _CONSECUTIVE.fullmatch(text)
    if not match:
        return None
    count = 2 if match['count'] == '두' else 3
    kind, total = match['kind'], int(match['total'])
    gap = 1 if kind == '자연수' else 2
    first, remainder = divmod(total - gap * count * (count - 1) // 2, count)
    if remainder or (kind == '자연수' and first < 1) or (kind != '자연수' and first % 2 != (kind == '홀수')):
        return None
    asked = re.sub(rf'^(?:이|그)?{match["count"]}(?:{kind}|수)중(?:에서)?', '', match['asked'])
    question = re.fullmatch(rf'(?:가장)?(?P<position>작은|가운데|큰)(?:{kind}|수)', asked)
    if question:
        index = {'작은': 0, '가운데': 1, '큰': count - 1}[question['position']]
        if question['position'] == '가운데' and count == 2:
            return None
    elif re.fullmatch(rf'(?:이|그)?{match["count"]}(?:{kind}|수)', asked):
        index = None
    else:
        return None
    return ConsecutiveSum(kind, total, tuple(first + gap * position for position in range(count)), index)


def analyze_word_problem(text):
    """조건과 요구한 답을 모두 읽을 수 있는 단일 문장제만 인식한다."""
    if len(text) > 512 or re.search(r'\d(?:\s|\$|\\[()[\]])+\d', text):
        return None
    normalized = canonical(text)
    return _consecutive_sum(normalized) or _number_comparison(canonical(text.split('①', 1)[0]))


def integer_answer(text):
    match = _ANSWER.fullmatch(text.strip().replace('−', '-'))
    return tuple(int(value) for value in re.split('[,，]', match[1])) if match else None


def _sum_terms(text):
    """괄호 안의 이동량을 보존하며 바깥쪽 덧셈만 항으로 나눈다."""
    terms, depth, start = [], 0, 0
    enclosed = text.startswith('(') and text.endswith(')')
    for index, symbol in enumerate(text):
        if symbol == '(':
            depth += 1
        elif symbol == ')':
            depth -= 1
        elif symbol == '+' and depth == 0 and index > start and text[index - 1] not in '+-*/':
            terms.append(text[start:index])
            start = index + 1
        if depth == 0 and index < len(text) - 1:
            enclosed = False
    return _sum_terms(text[1:-1]) if enclosed else [*terms, text[start:]]


def consecutive_setup(problem, text, variable):
    """첫 등식에서 미지수로 놓은 수의 위치와 인접 간격을 확인한다."""
    if integer_answer(text) is not None:
        return None, 'word_setup_required'
    try:
        parsed = _equation(text, variable)
        sides = _sides(text, variable)
    except ValueError:
        return None, 'word_setup_unreadable'
    if parsed['complete']:
        return None, 'word_setup_required'
    if (sides[0][0] != 0) == (sides[1][0] != 0):
        return None, 'word_setup_mismatch'
    sum_side = 0 if sides[0][0] else 1
    compact = ''.join(text.split()).translate(str.maketrans('（）＝', '()='))
    terms = [expression_value(term, variable) for term in _sum_terms(compact.split('=')[sum_side])]
    if len(terms) != len(problem.numbers) or any(coefficient != 1 for coefficient, _ in terms):
        return None, 'word_setup_mismatch'
    offsets = tuple(sorted(constant for _, constant in terms))
    anchor = next((index for index in range(len(terms)) if offsets == problem.offsets(index)), None)
    if anchor is None:
        return None, 'word_setup_gap'
    if sides[1 - sum_side][1] != problem.total:
        return None, 'word_setup_total'
    return anchor, None


def check_setup(comparison, variable, verification):
    """첫 활성 줄은 문장의 양을 보존해야 한다. 이후 줄은 기존 풀이 검증 결과를 쓴다."""
    first = next((row for row in verification['steps'] if not row['skipped']), None)
    if first is None or first['state'] == 'uncertain':
        return
    try:
        parsed = _equation(first['text'], variable)
        sides = _sides(first['text'], variable)
    except ValueError:
        reason = 'word_setup_unreadable'
    else:
        left, baseline, amount = comparison.left, comparison.baseline, comparison.difference
        # 차이를 어느 쪽에 더하거나 빼도 되고, 두 양의 차를 등식으로 써도 된다.
        forms = (comparison.equation, f'{left}{-amount:+d}={baseline}',
                 f'({left})-({baseline})={amount}', f'({baseline})-({left})={-amount}')
        expected = [_sides(form.replace('x', variable), variable) for form in forms]
        if parsed['complete']:
            reason = 'word_setup_required'
        elif any(sides == pair or sides == pair[::-1] for pair in expected):
            return
        else:
            reason = 'word_setup_mismatch'
    mark_setup_issue(verification, reason, '문장의 비교 관계를 첫 식에서 확인해 주세요.')


def mark_setup_issue(verification, reason, message):
    first = next(row for row in verification['steps'] if not row['skipped'])
    incorrect = reason not in {'word_setup_required', 'word_setup_unreadable'}
    judgement = 'incorrect' if incorrect else 'undetermined'
    first.update(judgement=judgement, reason_code=reason, reason=message)
    for row in verification['steps']:
        if row is not first and not row['skipped']:
            row.update(judgement='undetermined', reason_code='word_setup_pending', reason='첫 식을 확인한 뒤 검증해요.')
    verification.update(judgement=judgement, action='continue', completion='incomplete', reason_code=reason,
                        reason=first['reason'], valid_prefix_until_step_id=None, earliest_unresolved_step_id=None,
                        first_error_step_id=first['step_id'] if incorrect else None,
                        first_observed_error_step_id=first['step_id'] if incorrect else None)


def check_consecutive_answer(problem, anchor, verification):
    """검증된 식과 문제에서 묻는 수의 판정을 모두 충족해야 완료 처리한다."""
    active = [row for row in verification['steps'] if not row['skipped']]
    last = active[-1]
    values = integer_answer(last['text']) if len(active) > 1 and last['state'] == 'active' else None
    if values is not None:
        if not all(row['judgement'] == 'correct' for row in active[:-1]):
            last.update(reason_code='word_answer_pending', reason='앞 풀이를 확인한 뒤 답을 확인해요.')
            if verification['earliest_unresolved_step_id'] == last['step_id']:
                verification.update(action='continue', earliest_unresolved_step_id=None, completion='incomplete',
                                    reason_code='observed_error', reason='답을 확인하기 전에 앞 풀이를 확인해 주세요.')
            return
        correct = tuple(sorted(values)) == problem.answer
        judgement = 'correct' if correct else 'incorrect'
        code = 'word_answer_verified' if correct else 'word_answer_mismatch'
        message = '문제에서 묻는 수를 확인했어요.' if correct else '문제에서 묻는 수를 다시 확인해 주세요.'
        last.update(judgement=judgement, reason_code=code, reason=message)
        verification.update(judgement=judgement, action='continue', completion='complete' if correct else 'incomplete',
                            reason_code=code, reason=message, earliest_unresolved_step_id=None,
                            valid_prefix_until_step_id=last['step_id'] if correct else active[-2]['step_id'],
                            first_error_step_id=None if correct else last['step_id'],
                            first_observed_error_step_id=None if correct else last['step_id'])
    elif verification['judgement'] == 'correct' and verification['completion'] == 'complete':
        if (problem.numbers[anchor],) != problem.answer:
            verification.update(completion='incomplete', reason_code='word_answer_required',
                                reason='구한 미지수로 문제에서 묻는 수를 계산해 마지막 줄에 적어 주세요.')

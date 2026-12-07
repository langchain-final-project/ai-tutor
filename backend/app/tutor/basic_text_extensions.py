"""Exact reasoning for three real-number comparisons and rectangle area problems."""

import re
from dataclasses import dataclass
from itertools import combinations, pairwise

from .geometry_exact import value
from .radical_practice import _compare, _parts, _related
from .radical_practice import _normal as _radical_text
from .rectangle_area import RECTANGLE_AREA, RECTANGLE_HINT, read_rectangle_area
from .step_verifier import MAX_TEXT

REAL_ORDER = '9101034'
_REAL_HINT = '가까운 두 수씩 비교해 보세요. 두 수의 차를 구하고 양수, 0, 음수 중 무엇인지 살펴보세요.'
BASIC_TEXT_TYPES = {
    REAL_ORDER: ((3, 1, '01'), '세 실수의 대소 관계', _REAL_HINT),
    RECTANGLE_AREA: ((3, 1, '03'), '직사각형의 넓이와 두 변의 길이', RECTANGLE_HINT),
}
_ASSIGN = re.compile(r'(?<![A-Za-z])([ABCabc])=([\d√+*/^.()-]+)')
_ORDER = re.compile(r'(?<![A-Za-z0-9])([ABC]\s*[<>=]\s*[ABC]\s*[<>=]\s*[ABC])(?![A-Za-z0-9<>=])', re.I)
_DIFFERENCE = re.compile(r'^\(?([ABC])-([ABC])\)?$')
_LABEL = re.compile(r'^(?:(?:정답|답|따라서|그러므로|∴)(?:은|는|이므로)?[:=：]?)+')
_ASK = re.compile(r'대소(?:관계|를비교|비교)|작은수부터|큰수부터')


@dataclass(frozen=True)
class RealOrder:
    numbers: tuple
    labels: str

    type_code = REAL_ORDER
    instruction = _REAL_HINT
    unreadable_step = 'A-B=…>0처럼 두 수의 차와 부호를 적거나, A<B<C처럼 세 수의 관계를 적어 주세요.'

    @property
    def key(self):
        return self.type_code, tuple(tuple(sorted(value(number).items())) for number in self.numbers)

    def is_work(self, text):
        return bool(re.search(r'[ABCabc0-9√<>]|비교', text))

    def _value(self, text):
        expanded = re.sub(r'[ABC]', lambda match: f'({self.numbers[ord(match[0]) - ord("A")]})', text)
        return value(expanded)

    def _relationships(self, text):
        expressions = _parts(text)
        if not 2 <= len(expressions) <= 8 or any(mark == ',' for _, mark in expressions):
            raise ValueError('Expected an equality or comparison')
        evaluated = [self._value(expression) for expression, _ in expressions]
        return expressions, all(_related(left, mark, right) for (_, mark), (left, right) in zip(expressions, pairwise(evaluated)))

    def matches_answer(self, text):
        match = _ORDER.search(text)
        if match is None:
            return False
        order = ''.join(match[1].upper().split())
        return set(order[::2]) == set('ABC') and len(set(order[1::2]) - {'='}) <= 1 and self._relationships(order)[1]

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _LABEL.sub('', _radical_text(text)).upper().replace('<=', '≤').replace('>=', '≥')
        if relation := re.search(r'이므로|따라서|그러므로|∴', work):
            parts = (work[:relation.start()], work[relation.end():])
        else:
            parts = (work,)
        evidence = set(resolved)
        complete = False
        for part in parts:
            expressions, correct = self._relationships(part)
            if not correct:
                return False, False, 'real_order_sign', '두 식이 같은지, 또는 두 수의 차와 부등호의 방향이 맞는지 확인해 보세요.'
            operands = [expression for expression, _ in expressions]
            signs = {mark for _, mark in expressions[:-1]} - {'='}
            if signs in (set(), {'<'}, {'>'}):
                for first, last in ((operands[0], operands[-1]), (operands[-1], operands[0])):
                    if (difference := _DIFFERENCE.fullmatch(first)) and difference[1] != difference[2] and not self._value(last):
                        evidence.add(('real_order_reason', ''.join(sorted(difference.groups()))))
            if len(operands) == 3 and set(operands) == set('ABC'):
                needed = {('real_order_reason', ''.join(sorted(pair))) for pair in pairwise(operands)}
                if len({mark for _, mark in expressions[:-1]} - {'='}) > 1:
                    return False, False, 'real_order_sequence', '작은 수부터 큰 수까지 한 방향으로 나열해 주세요.'
                if require_reasoning and not needed <= evidence:
                    resolved.update(evidence)
                    return True, False, 'real_order_reasoning_required', '순서는 맞아요. 이웃한 두 쌍을 각각 비교한 근거도 적어 주세요.'
                complete = True
        resolved.update(evidence)
        if complete:
            return True, True, 'real_order_complete', '세 수의 대소 관계를 확인했어요.'
        return True, False, 'real_order_pair', '비교한 관계를 확인했어요. 나머지 쌍을 비교하고 세 수를 나열해 보세요.'

    def help(self, verification, action):
        if action == 'answer':
            values = {label: self._value(label) for label in 'ABC'}
            ordered = sorted(values, key=lambda label: sum(_compare(values[label], other) for other in values.values()))
            relations = ['=' if values[left] == values[right] else '<' for left, right in pairwise(ordered)]
            labels = dict(zip('ABC', self.labels))
            return ''.join(labels[label] + mark for label, mark in zip(ordered, [*relations, ''], strict=True)) + '예요.'
        return next((row['reason'] for row in verification['steps']
                     if row['step_id'] == verification['first_error_step_id']), self.instruction)


def _read_real_order(text):
    body = _radical_text(text)
    if not _ASK.search(body) or '<table' in body:
        return None
    assignments = _ASSIGN.findall(body)
    if len(assignments) != 3 or {label.upper() for label, _ in assignments} != set('ABC'):
        return None
    if len({label.isupper() for label, _ in assignments}) != 1:
        return None
    numbers = tuple(number for _, number in sorted(assignments))
    values = tuple(map(value, numbers))
    for first, second in combinations(values, 2):
        _compare(first, second)
    return RealOrder(numbers, ''.join(label for label, _ in sorted(assignments)))


def read_basic_text(text):
    if len(text) > MAX_TEXT:
        return None
    try:
        return _read_real_order(text) or read_rectangle_area(text)
    except (ArithmeticError, ValueError):
        return None


def matches_basic_text_answer(problem, answer):
    if problem is None or problem.type_code not in BASIC_TEXT_TYPES:
        return False
    try:
        return problem.matches_answer(answer)
    except (ArithmeticError, ValueError):
        return False

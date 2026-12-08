"""세 변과 삼각형의 성립 조건을 확인한다."""

import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from operator import eq, ge, gt, le, lt

from .step_verifier import (
    MAX_TEXT,
    expression_notation,
    expression_value,
    normalize_math_text,
)

TRIANGLE_SIDES = '7205053'
TRIANGLE_GUIDE = '가장 긴 변과 나머지 두 변의 길이의 합을 비교해 보세요.'
_LENGTH = r'[0-9]{1,5}(?:\.[0-9]{1,5}|/[1-9][0-9]{0,4})?'
_UNITS = r'cm|mm|km|m|㎝|㎜|㎞'
_LIST = rf'{_LENGTH}(?:,{_LENGTH}){{2,4}}'
_OPTIONAL_PREFIX = r'(?:(?:다음|삼각형의)?(?:세변|세선분)의길이가(?:각각)?[=:]?|(?:다음)?길이(?:는|가)[=:]?)?'
_VERDICT_PROMPT = re.compile(
    rf'{_OPTIONAL_PREFIX}({_LIST})(?:일때|인)?(?:세선분으로)?(?:한)?삼각형(?:을|이)'
    r'(?:만들수있는지|되는지|성립하는지|작도할수있는지)(?:판단하여라|판단하시오|판단해보세요|말하여라|말하시오|설명하시오|\?)'
)
_COUNT_PROMPT = re.compile(
    rf'(?:길이가각각)?({_LIST})(?:인)?선분중(?:에서)?(?:서로다른)?(?:세|3)개의?선분을(?:골라|선택하여|택하여)'
    r'(?:만들수있는|작도할수있는)삼각형의개수를구(?:하여라|하시오|하세요|해보세요)'
)
_COMPARISON = re.compile(r'(<=|>=|[=<>≤≥])')
_OPERATORS = {'<': lt, '<=': le, '≤': le, '=': eq, '>': gt, '>=': ge, '≥': ge}
_REVERSE = {'<': '>', '<=': '>=', '≤': '≥', '=': '=', '>': '<', '>=': '<=', '≥': '≤'}
_YES = re.compile(r'(?:삼각형(?:을|이)?)?(?:만들수있(?:다|음|어요)|가능(?:하다|합니다|해요)?|성립(?:한다|해요)|된다|만들어진다|O|○|◯)')
_NO = re.compile(r'(?:삼각형(?:을|이)?)?(?:만들수없(?:다|음|어요)|불가능(?:하다|합니다|해요)?|성립하지않는다|안된다|만들어지지않는다|지지않는다|X|×)')


def _compact(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueError('A short line is required')
    text = re.sub(r'\\(?:mathrm|text)\s*\{\s*~?\s*(' + _UNITS + r')\s*\}', r'\1', text)
    text = re.sub(r'\\(leq?|geq?)(?![A-Za-z])', lambda match: '≤' if match[1][0] == 'l' else '≥', text)
    text = normalize_math_text(text.translate(str.maketrans('，。：＜＞', ',.:<>')))
    text = expression_notation(text)
    unit = re.compile(rf'(?<=[\d)])\s*({_UNITS})(?![a-zA-Z])')
    units = {match[1].translate(str.maketrans({'㎝': 'cm', '㎜': 'mm', '㎞': 'km'})) for match in unit.finditer(text)}
    if len(units) > 1:
        raise ValueError('Use the same unit for each length')
    text = unit.sub('', text)
    text = ''.join(re.sub(r'(?<=\d)\s+(?=\d)', '?', text).split())
    return re.sub(rf'\(({_LENGTH})\)', r'\1', text).rstrip('.。\\')


def _sum_parts(text):
    parts = text.split('+')
    if len(parts) == 2 and all(re.fullmatch(_LENGTH, part) for part in parts):
        return tuple(map(Fraction, parts))
    return ()


def _valid(triple):
    a, b, c = triple
    return a + b > c


def _proves_verdict(triple, relation):
    return relation == '>' if _valid(triple) else relation in {'<', '<=', '≤', '='}


@dataclass(frozen=True)
class TriangleSides:
    lengths: tuple[Fraction, ...]
    count_mode: bool

    type_code = TRIANGLE_SIDES
    instruction = TRIANGLE_GUIDE
    unreadable_step = '짧은 두 변의 합과 가장 긴 변을 부등호로 비교해 주세요.'

    @property
    def key(self):
        return self.type_code, self.lengths, self.count_mode

    @property
    def triples(self):
        return set(combinations(self.lengths, 3))

    @property
    def answer(self):
        return sum(map(_valid, self.triples))

    def is_work(self, text):
        return bool(re.search(r'\d|가능|만들|성립|된다|^[OX○◯×]$', text))

    def _check_comparison(self, text, resolved):
        parts = _COMPARISON.split(text)
        if len(parts) < 3:
            return None
        if len(parts) > 7 or any(not part for part in parts):
            raise ValueError('A short comparison is required')
        expressions, operators = parts[::2], parts[1::2]
        values = tuple(expression_value(term, '')[1] for term in expressions)
        if any(not _OPERATORS[op](left, right) for op, left, right in zip(operators, values, values[1:])):
            return False, False, 'triangle_sides_comparison_changed', '두 변을 더한 값과 가장 긴 변의 값을 다시 비교해 보세요.'
        triples = self.triples
        sums = {marker[1:] for marker in resolved if marker[0] == 'sum'}
        compared = set()
        for i, operator in enumerate(operators):
            for first, second, relation in ((i, i+1, operator), (i+1, i, _REVERSE[operator])):
                pair = tuple(sorted(_sum_parts(expressions[first])))
                if pair and re.fullmatch(_LENGTH, expressions[second]):
                    triple = (*pair, values[second])
                    if triple in triples:
                        if _proves_verdict(triple, relation):
                            compared.add(triple)
                    elif relation == '=' and any(candidate[:2] == pair for candidate in triples):
                        sums.add(pair)
                    else:
                        return False, False, 'triangle_sides_longest', self.instruction
                elif all(re.fullmatch(_LENGTH, expressions[index]) for index in (first, second)):
                    for candidate in triples:
                        a, b, c = candidate
                        if (a, b) in sums and a+b == values[first] and c == values[second] and _proves_verdict(candidate, relation):
                            compared.add(candidate)
        resolved.update(('sum', *pair) for pair in sums)
        resolved.update(compared)
        if compared:
            return True, False, 'triangle_sides_compared', '짧은 두 변의 합을 확인했어요. 이 조건으로 판단해 보세요.'
        return True, False, 'triangle_sides_compare_required', self.instruction

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = re.sub(r'^(?:정답|답)(?:은)?[:=]?', '', _compact(text))
        if self.count_mode and (count := re.fullmatch(r'(?:개수(?:는|=))?(\d{1,2})개?', text)):
            value = int(count[1])
        elif not self.count_mode and (_YES.fullmatch(text) or _NO.fullmatch(text)):
            value = bool(_YES.fullmatch(text))
        elif comparison := self._check_comparison(text, resolved):
            return comparison
        else:
            raise ValueError('Expected a comparison or a triangle verdict')
        if value != self.answer:
            return False, False, 'triangle_sides_wrong_result', '짧은 두 변의 합이 가장 긴 변보다 클 때만 삼각형을 만들 수 있어요.'
        if require_reasoning and not self.triples <= resolved:
            return True, False, 'triangle_sides_reasoning_required', self.instruction
        return True, True, 'triangle_sides_verified', '세 변의 길이를 삼각형의 성립 조건으로 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            if self.count_mode:
                return f'짧은 두 변의 합이 가장 긴 변보다 큰 조합은 {self.answer}개예요.'
            a, b, c = self.lengths
            conclusion = '삼각형을 만들 수 있어요.' if self.answer else '삼각형을 만들 수 없어요.'
            return f'{a}+{b}={a+b}이고 가장 긴 변은 {c}예요. {conclusion}'
        first_error = verification.get('first_error_step_id')
        for row in verification.get('steps', []):
            if row['step_id'] == first_error:
                return row['reason']
        return self.instruction


def prepare_triangle_sides(text, _notes=''):
    try:
        compact = _compact(text)
        count = _COUNT_PROMPT.fullmatch(compact)
        if match := count or _VERDICT_PROMPT.fullmatch(compact):
            lengths = tuple(sorted(map(Fraction, match[1].split(','))))
            if all(lengths) and (len(set(lengths)) == len(lengths) > 3 if count else len(lengths) == 3):
                return TriangleSides(lengths, bool(count)), None
    except (ValueError, ArithmeticError):
        pass
    return None, None


def matches_catalog_answer(problem, answer):
    try:
        return problem.check_step(answer.strip().rstrip(','), set())[1]
    except (ValueError, ArithmeticError):
        return False

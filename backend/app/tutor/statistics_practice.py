"""Verify statistics from confirmed numerical data or a complete frequency table."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
import re

from .formula_text import MATH_SPAN, split_top_level, unwrap_parentheses
from .frequency_percentage import _Rows
from .geometry_exact import compact, rational, spelling, value
from .step_verifier import MAX_TEXT
from .visual_context import VISUAL_CONDITIONS_HEADING


MEAN = '9207001'
MEDIAN = '9207008'
MODE = '9207009'
DEVIATION = '9207014'
VARIANCE = '9207015'
STANDARD_DEVIATION = '9207016'
WEIGHTED_MEAN = '9207003'

_UNIT = (3, 2, '07')
STATISTICS_TYPES = {
    MEAN: (_UNIT, '평균 구하기', '변량을 빠짐없이 더하고 변량의 개수로 나누어 보세요.'),
    MEDIAN: (_UNIT, '중앙값 구하기', '자료를 크기순으로 나열한 뒤, 가운데 값이 하나인지 두 개인지 확인해 보세요.'),
    MODE: (_UNIT, '최빈값 구하기', '각 값이 나온 횟수를 세어 보세요. 가장 많이 나온 값이 여러 개일 수 있어요.'),
    DEVIATION: (_UNIT, '편차 구하기', '변량마다 평균을 빼고, 자료가 주어진 순서대로 적어 보세요.'),
    VARIANCE: (_UNIT, '분산 구하기', '각 편차를 제곱하여 더한 뒤 변량의 개수로 나누어 보세요.'),
    STANDARD_DEVIATION: (_UNIT, '표준편차 구하기', '편차의 제곱의 평균을 구한 뒤 음이 아닌 제곱근을 구해 보세요.'),
    WEIGHTED_MEAN: (_UNIT, '도수분포표에서 평균 구하기', '각 계급의 가운데 값에 도수를 곱해 더한 뒤 전체 도수로 나누어 보세요.'),
}

_GOALS = {'평균': MEAN, '중앙값': MEDIAN, '최빈값': MODE, '편차': DEVIATION,
          '분산': VARIANCE, '표준편차': STANDARD_DEVIATION}
_NUMBER = r'[+-]?\d{1,6}(?:\.\d{1,4})?(?:/[1-9]\d{0,5})?'
_LIST_ITEM = rf'(?:{_NUMBER}|[?□x])'
_LIST = re.compile(rf'{_LIST_ITEM}(?:[ \t,;]+{_LIST_ITEM}){{1,59}}')
_UNITS = '시간|km|kg|mm|cm|점|명|초|분|회|개|권|살|편|쪽|세|원|m|g'
_GOAL = re.compile(
    r'(표준\s*편차|중앙\s*값|최빈\s*값|평균(?:값)?|분산|각(?:\s*변량)?(?:의)?\s*편차|편차)'
    r'\s*(?:(?:의)?\s*값)?\s*(?:을|를|은|는)?\s*'
    r'(?:각각\s*)?(?:구(?:하여라|하시오|하라|하세요|해\s*보세요)|얼마(?:인가|입니까))'
)
_TOPIC = re.compile(r'평균|중앙\s*값|최빈\s*값|편차|분산')
_DATA_LABEL = re.compile(r'^(?P<kind>(?:편차\s*)?자료|변량|편차(?:값)?)\s*[:：=]\s*(?P<items>.+)$', re.M)
_TABLE = re.compile(r'<table\b[^>]*>.*?</table\s*>', re.I | re.S)
_INTERVAL = re.compile(rf'({_NUMBER})(?:이상)?[~∼～–-]({_NUMBER})(?:미만)?')
_COUNT = re.compile(r'\d{1,5}(?:명|개|회)?')
_MARK = re.compile(r'(?:^|[\s.,])(?:\([1-9][0-9]?\)|[①-⑳⑴-⒇])\s*(?=\S)')
_HINT = '원본의 자료를 “자료: 2, 4, 6”처럼 숫자 사이에 쉼표를 넣어 확인해 주세요.'
_TABLE_HINT = '원본 표의 각 계급과 해당 도수를 “10~20 | 4” 형식으로 한 줄씩 확인해 주세요.'
_ROW_HEADER = re.compile(rf'[\w가-힣]*(?:\((?:{_UNITS})\))?')
_FREQUENCY_HEADER = re.compile(rf'(?:도수|학생수|사람수|신생아수|횟수|일수)(?:\((?:{_UNITS})\))?')
_STAT_LABEL = re.compile(r'^(?:\(([^()]+)\)|([가-힣xX]+))\s*[:=]\s*(.+)$')
_LABELS = {
    '답': 'answer', '정답': 'answer', '평균': 'mean', '평균값': 'mean', '중앙값': 'median',
    '최빈값': 'mode', '편차': 'deviation', '각편차': 'deviation', '분산': 'variance',
    '표준편차': 'sd', '정렬': 'sorted', '크기순': 'sorted', '작은값부터': 'sorted',
    '가운데값': 'middle', '가운데두값의평균': 'median',
    '도수': 'frequency', '빈도': 'frequency', '계급값': 'midpoints',
    '자료의개수': 'count', '변량의개수': 'count', '개수': 'count', '도수합': 'count', '전체도수': 'count',
    '합계': 'total', '합': 'total', '합계값': 'total', '변량의합': 'total', '자료의합': 'total',
    '가중합': 'total', '계급값과도수의곱의합': 'total', '계급값과도수의곱': 'products',
    '편차의합': 'deviation_sum', '편차합': 'deviation_sum',
    '편차의제곱합': 'squares', '편차제곱합': 'squares', '편차제곱의합': 'squares', '제곱합': 'squares',
    'x': 'missing', 'X': 'missing',
}
_FINAL_LABEL = {MEAN: 'mean', WEIGHTED_MEAN: 'mean', MEDIAN: 'median', MODE: 'mode',
                DEVIATION: 'deviation', VARIANCE: 'variance', STANDARD_DEVIATION: 'sd'}
_ALT_NORMALIZATION = str.maketrans('−‒－，：；～∼', '---,:;~~')
_EXPLICIT_COUNT = re.compile(
    r'학생(?:의?\s*수(?:는|가|이|은))?\s*\$?\s*(\d{1,5})\s*\$?\s*명|'
    r'(?<![\d.])\$?\s*(\d{1,5})\s*\$?\s*명(?:\s*의)?\s*학생|'
    r'(?<![\d.])\$?\s*(\d{1,5})\s*\$?\s*개(?:\s*의)?\s*(?:자료|변량|관측값|측정값)|'
    r'(?:전체\s*도수|도수의\s*합(?:계)?)(?:는|가|이|은|[:=])\s*\$?\s*(\d{1,5})(?![\d.])'
)
_DEVIATIONS_GIVEN = re.compile(r'편차(?:를\s*나타낸|의\s*값은|의\s*자료|가\s*다음과\s*같|는\s*다음과\s*같|이다)')


def _arithmetic_text(text):
    return re.sub(rf'(?<=[0-9)])~?(?:{_UNITS})(?:\^?[23])?(?=$|[=,+*/);])', '', compact(text))


def _math_number(text):
    return re.fullmatch(_NUMBER, text) is not None


def _stated_count(text, actual):
    if any(int(next(value for value in match.groups() if value is not None)) != actual
           for match in _EXPLICIT_COUNT.finditer(text)):
        raise ValueError('Stated number of observations does not match')


def _nonzero_values(values):
    return sorted(number for number in values if number)


def _parse_values(raw, deviations):
    raw = raw.translate(_ALT_NORMALIZATION).strip().strip('.。')
    raw = re.sub(r'^\$+|\$+$|\\[()[\]]', '', raw).strip()
    raw = re.sub(r'^\[\s*|\s*\]$', '', raw).strip()
    if not _LIST.fullmatch(raw):
        raise ValueError('Incomplete data series')
    tokens = re.split(r'[ \t,;]+', raw)
    items = tuple(Fraction(token) if _math_number(token) else None for token in tokens)
    missing = [index for index, item in enumerate(items) if item is None]
    if missing and (not deviations or len(missing) != 1):
        raise ValueError('Incomplete data series')
    if missing:
        index, = missing
        items = items[:index] + (-sum(item for item in items if item is not None),) + items[index + 1:]
    if deviations and sum(items) != 0:
        raise ValueError('Deviations must sum to zero')
    return items, missing[0] if missing else None


def _goal(text):
    matches = list(_GOAL.finditer(text))
    packed = re.sub(r'\s+', '', text)
    statistics = '|'.join(_GOALS)
    multiple = rf'(?:{statistics})(?:,|과|와|및)(?:각변량의)?(?:{statistics})'
    if len(matches) != 1 or re.search(rf'반올림|소수점.{{0,10}}자리까지|다음물음|{multiple}', packed):
        return None
    goal = re.sub(r'\s+', '', matches[0][1])
    return _GOALS.get(goal, DEVIATION if goal.endswith('편차') else MEAN)


def _plain_data(text):
    records = list(_DATA_LABEL.finditer(text))
    if len(records) == 1:
        record = records[0]
        return record['items'], record['kind'].replace(' ', '').startswith('편차')
    if len(records) > 1:
        raise ValueError('Multiple data series')
    ask = _GOAL.search(text)
    if not ask:
        raise ValueError('Expected an explicit statistics question')
    tail = text[ask.end():].strip().lstrip('.?。 \n').strip()
    tail = re.sub(r'^\(\s*단위\s*[:：]?\s*[^()]+\)\s*', '', tail)
    if tail:
        return tail, False
    before = text[:ask.start()]
    spans = (next(value for value in span if value) for span in MATH_SPAN.findall(before))
    candidates = [span for span in spans if _LIST.fullmatch(span.strip())]
    if len(candidates) == 1:
        return candidates[0], False
    # A complete inline list may precede "의 평균을 구하여라".
    seek = re.search(rf'(?:^|[:：(\s])({_LIST_ITEM}(?:\s*[,;]\s*{_LIST_ITEM}){{1,59}})\s*(?:의)?\s*$', before)
    if seek:
        return seek[1], False
    raise ValueError('Question has no separated data series')


def _table_rows(text):
    tables = list(_TABLE.finditer(text))
    if len(tables) == 1:
        table, = tables
        outside = text[:table.start()] + text[table.end():]
        if re.search(r'<(?:table|td|th)\b', outside, re.I):
            raise ValueError('Incomplete table markup')
        return _Rows().read(table[0])
    if len(tables) > 1 or re.search(r'<(?:table|td|th)\b', text, re.I):
        raise ValueError('Exactly one table is supported')
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or _GOAL.search(line) or re.fullmatch(r'[-:\s|]+', line):
            continue
        line = line.removeprefix('|').removesuffix('|')
        if len(cells := re.split(r'[:：|\t]', line)) != 2:
            raise ValueError('Expected two table columns')
        rows.append(cells)
    return rows


def _frequency_text(text):
    text = re.sub(r'\^\{\s*(이상|미만)\s*\}', r'\1', text)
    return compact(text.replace(r'\sim', '~').replace('∾', '~')).translate(_ALT_NORMALIZATION)


def _frequency_data(text, stem=''):
    rows = _table_rows(text)
    if not 2 <= len(rows) <= 22 or any(len(row) != 2 for row in rows):
        raise ValueError('Expected one complete table')
    normalized = [tuple(map(_frequency_text, row)) for row in rows]
    header = normalized[0]
    if _ROW_HEADER.fullmatch(header[0]) and _FREQUENCY_HEADER.fullmatch(header[1]):
        normalized = normalized[1:]
    total = None
    if normalized and normalized[-1][0] in {'합계', '계', '총합'}:
        total = _count(normalized.pop()[1])
    intervals = []
    for interval, frequency in normalized:
        match = _INTERVAL.fullmatch(interval)
        if not match:
            raise ValueError('Expected complete class bounds')
        lower, upper = map(Fraction, match.groups())
        if lower >= upper or intervals and intervals[-1][1] != lower:
            raise ValueError('Unclear class boundaries')
        intervals.append((lower, upper, _count(frequency)))
    actual_total = sum(row[2] for row in intervals)
    if not 2 <= len(intervals) <= 20 or not actual_total or total is not None and total != actual_total:
        raise ValueError('Missing or inconsistent table total')
    _stated_count(f'{stem}\n{text}', actual_total)
    return tuple(intervals)


def _count(text):
    if not _COUNT.fullmatch(text):
        raise ValueError('Expected a whole-number count')
    return int(re.match(r'\d+', text)[0])


def _expect(actual, expected, stage):
    if actual != expected:
        return False, False, f'statistics_{stage}_incorrect', _STEP_GUIDANCE.get(stage, '주어진 자료와 식을 다시 비교해 보세요.')
    return True, False, f'statistics_{stage}_checked', '주어진 자료에서 계산한 값과 일치해요.'


_STEP_GUIDANCE = {
    'count': '자료의 개수 또는 도수의 합을 다시 세어 보세요.',
    'total': '원본의 변량을 빠짐없이 더했는지 확인해 보세요.',
    'sorted': '같은 값이 여러 번 나와도 빠뜨리지 말고, 자료를 순서대로 나열해 보세요.',
    'middle': '정렬한 자료에서 가운데 한 값이나 가운데 두 값을 다시 찾아보세요.',
    'frequency': '값마다 몇 번 나오는지 원본과 비교해 보세요.',
    'midpoints': '각 계급의 양 끝을 더하고 2로 나누어 보세요.',
    'products': '같은 계급의 계급값과 도수를 곱했는지 확인해 보세요.',
    'mean': '변량의 합을 변량의 개수로 나누었는지 확인해 보세요.',
    'deviation': '각 변량에서 평균을 빼고, 원본 자료의 순서대로 적어 보세요.',
    'deviation_sum': '모든 편차의 합을 다시 구해 보세요.',
    'missing': '편차를 모두 더하면 0이에요. 빠진 편차를 다시 확인해 보세요.',
    'squares': '편차를 각각 제곱한 뒤 모두 더해 보세요.',
    'variance': '편차의 제곱의 합을 전체 변량 개수로 나누었는지 확인해 보세요.',
    'sd': '분산에서 음이 아닌 제곱근을 구했는지 확인해 보세요.',
    'formula': '계산에 사용한 수와 나눗셈의 분모를 원본과 비교해 보세요.',
}


@dataclass(frozen=True)
class StatisticsProblem:
    source_text: str
    type_code: str
    data: tuple = ()
    intervals: tuple = ()
    given_deviations: bool = False
    missing_index: int | None = None

    instruction = '자료에서 무엇을 어떻게 계산했는지 식이나 정리한 값으로 적어 주세요.'
    unreadable_step = '값을 계산하는 식이나 “평균 = …”, “정렬 = …”처럼 한 줄씩 적어 주세요.'

    @cached_property
    def key(self):
        missing = self.data[self.missing_index] if self.missing_index is not None else None
        return self.type_code, tuple(sorted(self.data)), self.intervals, self.given_deviations, missing

    @cached_property
    def count(self):
        return sum(row[2] for row in self.intervals) if self.intervals else len(self.data)

    @cached_property
    def midpoints(self):
        return tuple((low + high) / 2 for low, high, _ in self.intervals)

    @cached_property
    def products(self):
        return tuple(midpoint * row[2] for midpoint, row in zip(self.midpoints, self.intervals))

    @cached_property
    def total(self):
        return sum(self.products if self.intervals else self.data)

    @cached_property
    def mean(self):
        return self.total / self.count

    @cached_property
    def middle(self):
        ordered = sorted(self.data)
        center = len(ordered) // 2
        return tuple(ordered[center:center + 1] if len(ordered) % 2 else ordered[center - 1:center + 1])

    @cached_property
    def median(self):
        return sum(self.middle) / len(self.middle)

    @cached_property
    def modes(self):
        counts = Counter(self.data)
        greatest = max(counts.values())
        if len(counts) > 1 and len(set(counts.values())) == 1:
            return ()
        return tuple(sorted(number for number, frequency in counts.items() if frequency == greatest))

    @cached_property
    def deviations(self):
        if self.given_deviations:
            return self.data
        mean = self.mean
        return tuple(item - mean for item in self.data)

    @cached_property
    def square_sum(self):
        return sum(item ** 2 for item in self.deviations)

    @cached_property
    def variance(self):
        return self.square_sum / self.count

    @cached_property
    def answer(self):
        if self.type_code in {MEAN, WEIGHTED_MEAN}:
            return self.mean
        if self.type_code == MEDIAN:
            return self.median
        if self.type_code == MODE:
            return self.modes
        if self.type_code == DEVIATION:
            return self.deviations
        if self.type_code == VARIANCE:
            return self.variance
        return value(f'√({self.variance})')

    def is_work(self, text):
        return bool(re.search(r'\d|없음|없다|정렬|평균|최빈값|편차|분산|도수', text))

    def _weighted_terms(self, terms):
        remaining = Counter(tuple(sorted((midpoint, frequency)))
                            for midpoint, (_, _, frequency) in zip(self.midpoints, self.intervals)
                            if midpoint * frequency)
        evaluated = []
        for term in terms:
            if not (product := rational(term)):
                continue
            factors = split_top_level(unwrap_parentheses(term), '*')
            if len(factors) == 1:
                evaluated.append(product)
                continue
            pair = tuple(sorted(map(rational, factors)))
            if not remaining[pair]:
                return False
            remaining[pair] -= 1
        return sorted(evaluated) == sorted(midpoint * frequency for midpoint, frequency in remaining.elements())

    def _ratio(self, text, label):
        """Track formulas after checking source operands and the actual denominator."""
        if label not in {'mean', 'median', 'variance'}:
            return None
        pieces = split_top_level(unwrap_parentheses(text), '/')
        if len(pieces) != 2:
            return None
        numerator, denominator = map(unwrap_parentheses, pieces)
        actual_n = rational(denominator)
        terms = split_top_level(numerator, '+')
        expected_n = len(self.middle) if label == 'median' else self.count
        if label == 'mean' and self.intervals:
            if (len(terms) > 1 or '*' in numerator) and not self._weighted_terms(terms):
                return False
            expected_total = self.total
        else:
            if label == 'mean':
                addends = self.data
            elif label == 'median':
                addends = self.middle
            else:
                addends = tuple(item ** 2 for item in self.deviations)
            if len(terms) > 1:
                ordered = sorted if label == 'median' else _nonzero_values
                if ordered(map(rational, terms)) != ordered(addends):
                    return False
            expected_total = sum(addends)
        actual_total = rational(numerator)
        if actual_total != expected_total or actual_n != expected_n:
            return False if len(terms) > 1 else None
        reduced = Fraction(expected_total, expected_n)
        if (_math_number(numerator) and _math_number(denominator)
                and (actual_total, actual_n) == (reduced.numerator, reduced.denominator)):
            return None
        return True

    def _second_moment(self, text):
        """Check E[X²] − E[X]², an alternative for variance when raw observations are given."""
        parts = split_top_level(unwrap_parentheses(text), '-')
        if self.given_deviations or len(parts) != 2:
            return None
        moment = split_top_level(unwrap_parentheses(parts[0]), '/')
        squared = re.fullmatch(r'(.+)\^2', unwrap_parentheses(parts[1]))
        if len(moment) != 2 or not squared:
            return None
        terms = split_top_level(unwrap_parentheses(moment[0]), '+')
        squares = tuple(item ** 2 for item in self.data)
        return (rational(moment[1]) == self.count and rational(moment[0]) == sum(squares)
                and (len(terms) == 1 or _nonzero_values(map(rational, terms)) == _nonzero_values(squares))
                and rational(unwrap_parentheses(squared[1])) == self.mean)

    def _matches_formula(self, text, label):
        moment = self._second_moment(text) if label == 'variance' else None
        return self._ratio(text, label) if moment is None else moment

    def _rational_steps(self, expression, label, resolved):
        expected = {
            'mean': (lambda: self.mean) if not self.given_deviations else None,
            'median': lambda: self.median, 'count': lambda: self.count, 'total': lambda: self.total,
            'deviation_sum': lambda: sum(self.deviations), 'squares': lambda: self.square_sum,
            'variance': lambda: self.variance,
            'missing': (lambda: self.data[self.missing_index]) if self.missing_index is not None else None,
        }.get(label)
        if expected is None:
            raise ValueError('Unsupported statistics step')
        stages = split_top_level(expression, '=')
        matches = [self._matches_formula(stage, label) for stage in stages]
        if False in matches:
            return _expect(False, True, 'formula')
        valid = _expect(tuple(rational(stage) for stage in stages), (expected(),) * len(stages), label)
        if valid[0]:
            if True in matches:
                resolved.add(label + '_formula')
            if label != _FINAL_LABEL[self.type_code]:
                resolved.add(label)
        return valid

    def _list_step(self, expression, label, resolved):
        if label == 'mode':
            expression = expression.replace('그리고', ',').replace('과', ',').replace('와', ',')
        parts = split_top_level(expression, ',;')
        if label == 'mode' and expression in {'없다', '없음', '최빈값없음', '없습니다'}:
            result = ()
        else:
            result = tuple(map(rational, parts))
        if label == 'sorted' and result == tuple(sorted(self.data, reverse=True)):
            expected = result
        elif label == 'middle' and result == self.middle[::-1]:
            expected = result
        else:
            expected = {
                'sorted': lambda: tuple(sorted(self.data)), 'middle': lambda: self.middle,
                'deviation': lambda: self.deviations, 'mode': lambda: self.modes,
                'midpoints': lambda: self.midpoints, 'products': lambda: self.products,
            }[label]()
        if label == 'mode':
            result = tuple(sorted(result))
        valid = _expect(result, expected, label)
        if valid[0] and label == 'deviation' and not self.given_deviations:
            number = rf'(?:{_NUMBER}|\({_NUMBER}\))'
            subtractions = [re.fullmatch(rf'({number})-({number})', unwrap_parentheses(part)) for part in parts]
            if len(parts) == len(self.data) and all(
                subtraction is not None and rational(subtraction[1]) == item and rational(subtraction[2]) == self.mean
                for subtraction, item in zip(subtractions, self.data)
            ):
                resolved.add('mean_formula')
        if valid[0] and label != _FINAL_LABEL[self.type_code]:
            resolved.add(label)
        return valid

    def _frequency_step(self, expression, resolved):
        entries = [split_top_level(part, ':') for part in split_top_level(expression, ',;')]
        if any(len(entry) != 2 for entry in entries):
            raise ValueError('Expected a value and count per entry')
        rows = [(rational(number), _count(count)) for number, count in entries]
        known = Counter(self.data)
        valid = len(dict(rows)) == len(rows) and all(number in known and count == known[number] for number, count in rows)
        if valid:
            resolved.update(('frequency', number) for number, _ in rows)
        return _expect(valid, True, 'frequency')

    def _sd_step(self, expression, resolved):
        stages = split_top_level(expression, '=')
        formulas = [self._matches_formula(stage[1:], 'variance') for stage in stages if stage.startswith('√(')]
        if False in formulas:
            return _expect(False, True, 'formula')
        result = _expect(tuple(map(value, stages)), (self.answer,) * len(stages), 'sd')
        if result[0] and True in formulas:
            resolved.add('variance_formula')
        return result

    def _grounded(self, resolved):
        if self.missing_index is not None and 'missing' not in resolved:
            return False
        code = self.type_code
        if code == MEAN:
            return 'mean_formula' in resolved or {'total', 'count'} <= resolved
        if code == WEIGHTED_MEAN:
            return ('mean_formula' in resolved or {'products', 'count'} <= resolved
                    or {'midpoints', 'total', 'count'} <= resolved)
        if code == MEDIAN:
            return 'median_formula' in resolved or bool({'sorted', 'middle'} & resolved)
        if code == MODE:
            return all(('frequency', number) in resolved for number in set(self.data))
        if code == DEVIATION:
            return bool({'mean', 'mean_formula'} & resolved)
        if code == VARIANCE:
            return 'variance_formula' in resolved or {'squares', 'count'} <= resolved
        return 'variance_formula' in resolved or {'squares', 'count', 'variance'} <= resolved

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('Statistics step too long')
        text = _arithmetic_text(text).strip('.。')
        if (match := _STAT_LABEL.fullmatch(text)) and (label := _LABELS.get(match[1] or match[2])):
            expression = match[3]
        else:
            label, expression = 'answer', text
        goal = _FINAL_LABEL[self.type_code]
        if label == 'answer':
            label = goal
        if label == 'frequency' and self.type_code == MODE:
            result = self._frequency_step(expression, resolved)
        elif label in {'sorted', 'middle', 'deviation', 'mode', 'midpoints', 'products'}:
            result = self._list_step(expression, label, resolved)
        elif label == 'sd' and self.type_code == STANDARD_DEVIATION:
            result = self._sd_step(expression, resolved)
        else:
            result = self._rational_steps(expression, label, resolved)
        if not result[0] or label != goal:
            return result
        if require_reasoning and not self._grounded(resolved):
            return True, False, 'statistics_reasoning_required', STATISTICS_TYPES[self.type_code][2]
        return True, True, 'statistics_answer_checked', '자료와 계산 근거가 맞아요.'

    def help(self, verification, action):
        if action == 'answer':
            result = self.answer
            if isinstance(result, dict):
                result = spelling(result)
            elif isinstance(result, tuple):
                result = ', '.join(map(str, result)) if result else '없음'
            return f'{STATISTICS_TYPES[self.type_code][2]} 확인한 답은 {result}예요.'
        reason = (verification or {}).get('first_error_step_id')
        first = next((step for step in (verification or {}).get('steps', []) if step.get('step_id') == reason), {})
        code = first.get('reason_code', '').removeprefix('statistics_').removesuffix('_incorrect')
        if code in {'formula', 'total'} and self.type_code == WEIGHTED_MEAN:
            return STATISTICS_TYPES[self.type_code][2]
        return _STEP_GUIDANCE.get(code, STATISTICS_TYPES[self.type_code][2])


def _read(source, body, notes=''):
    if len(source) > 12000 or not (code := _goal(body)) or len(_MARK.findall(body)) > 1:
        return None
    if code == MEAN and (re.search(r'도수\s*분포표', body) or
                         re.search(r'(?:<table\b|\|).*도수', body, re.I | re.S) or
                         re.search(r'^\s*-?\d+(?:\.\d+)?\s*(?:이상)?\s*[~∼～–]\s*-?\d+.*?[|:：]', notes, re.M)):
        intervals = _frequency_data(notes, body) if notes else _frequency_data(body)
        return StatisticsProblem(source, WEIGHTED_MEAN, intervals=intervals)
    raw, deviations = _plain_data(notes) if notes else _plain_data(body)
    question = _GOAL.search(body)
    deviations = deviations or bool(_DEVIATIONS_GIVEN.search(body[:question.start()]))
    if deviations and code not in {VARIANCE, STANDARD_DEVIATION}:
        return None
    numbers, missing = _parse_values(raw, deviations)
    _stated_count(body, len(numbers))
    problem = StatisticsProblem(source, code, numbers, given_deviations=deviations, missing_index=missing)
    if code == STANDARD_DEVIATION:
        # Bounds of the exact radical engine must also apply when choosing a verifier.
        _ = problem.answer
    return problem


def read_statistics(text):
    if not isinstance(text, str) or len(text) > 12000 or not _TOPIC.search(text):
        return None
    body, heading, notes = text.partition(VISUAL_CONDITIONS_HEADING)
    if heading:
        return prepare_statistics_photo(body.strip(), notes.strip())[0]
    try:
        return _read(text, text)
    except (ArithmeticError, ValueError):
        return None


def prepare_statistics_photo(body, notes=''):
    """Use checked table rows or an explicit data series from the same original photo."""
    if not isinstance(body, str) or not isinstance(notes, str) or not _TOPIC.search(body) or not _goal(body):
        return None, None
    table = bool(re.search(r'도수\s*분포표|<table\b.*도수', body, re.I | re.S))
    if not notes.strip():
        return None, _TABLE_HINT if table else _HINT
    # OCR table cells may be misaligned. The confirmed notes define the data.
    source = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
    header = _TABLE.sub('', body)
    if table and '도수분포표' not in header and re.search(r'도수', notes):
        header += ' 도수분포표'
    try:
        problem = _read(source, header, notes)
    except (ArithmeticError, ValueError):
        problem = None
    if problem is not None:
        return problem, None
    return None, _TABLE_HINT if table else _HINT


def matches_catalog_answer(problem, answer):
    if not isinstance(answer, str):
        return False
    answer = re.sub(r'^\s*\(\s*해답\s*\)\s*', '', answer)
    answer = re.split(r'<table\b|\\quad\s*[가-힣]', answer, maxsplit=1, flags=re.I)[0]
    answer = re.sub(r'\\\\(?=\s*(?:\$|\\[\])])?\s*$)', '', answer)
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError):
        return False

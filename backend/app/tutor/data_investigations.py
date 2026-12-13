"""Verify student-created displays and the conclusions drawn from given data."""

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, pairwise
from math import ceil, floor
from statistics import median

from .graph_drawing import (
    _DRAWN,
    _WORK_FINISH,
    DrawingProblem,
    _compact,
    _coordinate,
    _drawing_payload,
    _submitted_fraction,
)
from .step_verifier import MAX_TEXT, expression_value

SITUATION_GRAPH = '7104090'
BOX_PLOT = '9207090'
SCATTER_PLOT = '9207091'
BOX_COMPARISON = '9207092'
SCATTER_NO_ASSOCIATION = '9207093'
EXPERIMENTAL_PROBABILITY = '8209090'
DATA_INVESTIGATION_TYPES = {
    SITUATION_GRAPH: ((1, 1, '04'), '생활 상황 그래프 그리기와 해석',
                      '가로축의 시간 순서대로 점을 선분으로 이은 뒤, 그래프에서 읽은 값을 풀이 줄에 적어 보세요.'),
    BOX_PLOT: ((3, 2, '07'), '상자그림 그리기와 해석',
               '자료를 정렬해 다섯 수를 표시하고, 풀이 줄에 사분위범위를 적어 보세요.'),
    SCATTER_PLOT: ((3, 2, '07'), '산점도 그리기와 해석',
                   '짝지은 자료를 점으로 표시한 뒤, 그래프에서 읽은 결과를 풀이 줄에 적어 보세요.'),
    BOX_COMPARISON: ((3, 2, '07'), '상자그림으로 두 집단 비교하기',
                     '같은 눈금에서 두 집단의 중앙값과 사분위범위를 각각 비교해 보세요.'),
    SCATTER_NO_ASSOCIATION: ((3, 2, '07'), '산점도에서 뚜렷한 상관관계가 없는 경우',
                             '가로축 값이 커질 때 세로축 값이 어느 한쪽 방향으로 움직이는 경향이 있는지 살펴보세요.'),
    EXPERIMENTAL_PROBABILITY: ((2, 2, '09'), '실험의 상대도수와 이론확률 비교',
                               '사건이 일어난 수를 전체 시행 수로 나눈 값과 이론확률을 비교해 보세요.'),
}
_DRAW_MODES = {SITUATION_GRAPH: 'situation', BOX_PLOT: 'box', BOX_COMPARISON: 'box',
               SCATTER_PLOT: 'scatter', SCATTER_NO_ASSOCIATION: 'scatter'}
_BOX_LABELS = ('최솟값', '제1사분위수', '중앙값', '제3사분위수', '최댓값')
_BOX_GROUPS = ('A', 'B')
_BOX_COMPARISONS = ('중앙값이 큰 집단', '사분위범위가 큰 집단')
_BOX_MEASURE = re.compile(r'([AB])(?:의)?(중앙값|사분위범위)')
_MAX_POINTS = 12
_MAX_MAGNITUDE = 200
_NUMBER = r'[+-]?[0-9]{1,4}(?:\.[0-9]{1,3}|/[1-9][0-9]{0,3})?'
_POINT = rf'\(\s*({_NUMBER})\s*,\s*({_NUMBER})\s*\)'
_LIST = re.compile(rf'{_NUMBER}(?:\s*,\s*{_NUMBER})*')
_PAIRS = re.compile(rf'{_POINT}(?:\s*,\s*{_POINT})*')
_AXIS = re.compile(r'[가-힣A-Za-z0-9./% ]{1,25}(?:\([가-힣A-Za-z0-9./% ]{1,10}\))?')
_DRAW_TASK = re.compile(r'(생활상황그래프|상자그림|산점도)(?:를|을|으로|로)?(?:같은눈금(?:으로|에|에서))?'
                        r'(?:그려|그리|나타내|작성|완성)')
_DRAW_NAMES = {'생활상황그래프': SITUATION_GRAPH, '상자그림': BOX_PLOT, '산점도': SCATTER_PLOT}
_COUNT_TASK = re.compile(rf'[xX]값(?:이|은)({_NUMBER})(이상|초과|이하|미만)(?:이)?고[yY]값(?:이|은)({_NUMBER})(이상|초과|이하|미만)')
_TIME_TASKS = {
    '일정한총시간': ('일정한 시간', '일정한총시간', '변하지않은시간'),
    '가장큰증가량': ('가장 큰 증가량', '최대증가량'),
    '가장큰감소량': ('가장 큰 감소량', '최대감소량'),
    '전체변화량': ('전체 변화량', '변화량'),
}
_PROB_TASK = re.compile(r'실험의?상대도수와이론확률(?:을|과)|실험에서얻은상대도수와이론확률')
_RECORD = re.compile(r'기록\s+([AB])\s*[:：]\s*([0-9]{1,4})\s*회\s*중\s*([0-9]{1,4})\s*회')
_CLOSEST = {'더가까운기록', '가까운기록', '가까운실험'}
_GAP = re.compile(r'(?:기록)?([AB])(?:의)?차이|차이([AB])')
_RELATIVE = re.compile(r'(?:기록)?([AB])(?:의)?상대도수|상대도수([AB])|기록([AB])')
_IQR_DIFFERENCE = re.compile(r'(?:[Qq](?:_3|_\{3\}|3|₃)|제3사분위수)-(?:[Qq](?:_1|_\{1\}|1|₁)|제1사분위수)')
_SPREAD_NUMBER = rf'(?:{_NUMBER}|[+-]?\.[0-9]{{1,3}})'
_SPREAD_OPERAND = rf'(?:({_SPREAD_NUMBER})|\(({_SPREAD_NUMBER})\))'
_NUMERIC_DIFFERENCE = re.compile(rf'{_SPREAD_OPERAND}-{_SPREAD_OPERAND}')


def _wrong(code, reason):
    return False, False, code, reason


def _partial(code, reason):
    return True, False, code, reason


def _field(lines, name, pattern):
    label = r'\s*'.join(map(re.escape, name.split()))
    prefix = re.compile(rf'{label}\s*[:：]\s*(.*)')
    matches = [match[1].strip() for line in lines if (match := prefix.fullmatch(line.strip()))]
    if len(matches) != 1 or not pattern.fullmatch(matches[0]):
        raise ValueError(f'Expected one {name} field')
    return matches[0]


def _axis(lines, name):
    return _field(lines, name, _AXIS)


def _unit(axis):
    return axis.partition('(')[2].removesuffix(')')


def _values(values):
    if any(abs(value) > _MAX_MAGNITUDE or value.denominator not in (1, 2) for value in values):
        raise ValueError('Outside the supported half-unit grid')
    return values


def _axis_bounds(values, increment):
    low, high = min(0, min(values)), max(0, max(values))
    step = next(tick for tick in (1, 2, 5, 10, 20, 50, 100) if (high - low) / tick <= 10)
    return (floor(low / step) * step, max(ceil(high / step) * step, step), step, increment)


def _without_units(text, units):
    compact_units = units.replace(' ', '')
    if compact_units:
        return re.sub(rf'(?<=[0-9)]){re.escape(compact_units)}(?=$|[)=+\-/*])', '', text)
    return text


def _measure(text, units=''):
    text = _without_units(text, units)
    if text.endswith('%'):
        return expression_value(text[:-1], '')[1] / 100
    if text.startswith('|') and text.endswith('|'):
        return abs(expression_value(text[1:-1], '')[1])
    return expression_value(text, '')[1]


def _result_line(text):
    text = _compact(text).rstrip('!')
    if re.match(r'^(?:풀이|답|정답):.+[=:]', text):
        text = _WORK_FINISH.sub('', text)
    parts = re.split(r'[=:]', text)
    if len(parts) < 2 or not all(parts):
        raise ValueError('Name the quantity being calculated')
    return parts[0], parts[1:]


def _bound_passes(value, bound, limit):
    return {'이상': value >= bound, '초과': value > bound, '이하': value <= bound, '미만': value < bound}[limit]


def _association(points):
    # Ties supply no directional pair. Keep weak or irregular patterns out of automatic scoring.
    moves = Counter((right[0] - left[0]) * (right[1] - left[1]) > 0
                    for left, right in combinations(points, 2) if left[0] != right[0] and left[1] != right[1])
    xs = sorted({x for x, _ in points})
    total = sum(moves.values())
    if min(len(xs), len({y for _, y in points})) < 3 or total < 5:
        raise ValueError('Not enough distinct values for a direction task')
    if 5 * max(moves.values()) >= 4 * total:
        return '양' if moves[True] > moves[False] else '음'
    if len(set(points)) >= 8 and len(xs) >= 6 and 5 * abs(moves[True] - moves[False]) <= total:
        # Each of three x bands must show a meaningful spread on both sides of the middle y.
        # This excludes examples with directional changes, such as an evident U-shape.
        ys = [y for _, y in points]
        middle, spread = median(ys), max(ys) - min(ys)
        first, last = xs[len(xs) // 3], xs[2 * len(xs) // 3]
        bands = [[] for _ in range(3)]
        for x, y in points:
            bands[(x >= first) + (x >= last)].append(y)
        if all(min(band) <= middle - spread / 5 and max(band) >= middle + spread / 5 for band in bands):
            return '없음'
    raise ValueError('Unclear direction')


def _direction(text):
    text = re.sub(r'^[xX](?:값)?이커질수록[yY](?:값)?이', '', text)
    if text in {'양', '양의', '양의상관관계', '증가', '대체로증가', '대체로증가한다'}:
        return '양'
    if text in {'음', '음의', '음의상관관계', '감소', '대체로감소', '대체로감소한다'}:
        return '음'
    if text in {'없음', '없다', '상관관계없음', '상관관계가없다'}:
        return '없음'
    raise ValueError('Name the direction')


def _five_number_summary(values):
    half = len(values) // 2
    return values[0], median(values[:half]), median(values), median(values[-half:]), values[-1]


def _spread_evidence(pieces, units, lower, upper):
    """Verify written quartile operands as well as the final difference."""
    has_value = False
    for piece in pieces:
        written = _without_units(piece, units)
        if _IQR_DIFFERENCE.fullmatch(written):
            continue
        candidates = (written, written[1:-1]) if written.startswith('(') and written.endswith(')') else (written,)
        difference = next((match for candidate in candidates if (match := _NUMERIC_DIFFERENCE.fullmatch(candidate))), None)
        if difference:
            stated = tuple(Fraction(value) for value in difference.groups() if value is not None)
            if stated != (upper, lower):
                return False
        elif not any(re.fullmatch(_SPREAD_NUMBER, candidate) and Fraction(candidate) == upper - lower
                     for candidate in candidates):
            return False
        has_value = True
    return True if has_value else None


def _box_data(lines, name):
    raw = _field(lines, name, _LIST)
    values = _values(tuple(sorted(Fraction(value.strip()) for value in raw.split(','))))
    if not 5 <= len(values) <= 40:
        raise ValueError('Expected five to forty values')
    return values


@dataclass(frozen=True)
class DataPlot(DrawingProblem):
    data: tuple
    axes: tuple[str, ...]
    result_labels: tuple[str, ...]
    answer: Fraction | str
    answer_unit: str = ''

    @property
    def key(self):
        return self.type_code, self.data

    @property
    def instruction(self):
        hint = DATA_INVESTIGATION_TYPES[self.type_code][2]
        return f'{hint} 풀이 줄에는 “{self.result_labels[0]} = …” 형식으로 적을 수 있어요.'

    @property
    def box_values(self):
        return _five_number_summary(self.data)

    @property
    def expected_rows(self):
        if self.type_code == BOX_PLOT:
            return tuple(zip(_BOX_LABELS, self.box_values, strict=True))
        return tuple(dict.fromkeys(self.data))

    @property
    def drawing(self):
        mode = _DRAW_MODES[self.type_code]
        meta = {'mode': mode, 'x_label': self.axes[0]}
        if mode == 'box':
            values = tuple(value for _, value in self.expected_rows)
            increment = .25 if any(value.denominator == 2 for dataset in self.box_datasets for value in dataset) else .5
            bounds = {'x': _axis_bounds(values, increment)}
            meta['class_labels'] = [label for label, _ in self.expected_rows]
            if self.type_code == BOX_COMPARISON:
                meta['box_groups'] = list(_BOX_GROUPS)
        else:
            meta['y_label'] = self.axes[1]
            bounds = {axis: _axis_bounds(values, 1 if all(value.denominator == 1 for value in values) else .5)
                      for axis, values in zip('xy', zip(*self.data), strict=True)}
        drawing = {'kind': 'statistics', 'statistics': meta}
        for axis, (low, high, tick, increment) in bounds.items():
            drawing.update({f'{axis}_min': low, f'{axis}_max': high})
            meta.update({f'{axis}_tick_start': low, f'{axis}_tick_step': tick, f'{axis}_step': increment})
        return drawing

    def is_work(self, text):
        return super().is_work(text) or bool(re.search(r'상관\s*관계|방향\s*[:=]', text))

    @property
    def box_datasets(self):
        return (self.data,)

    def check_drawing(self, payload):
        rows = payload.get('rows')
        if (set(payload) != {'rows'} or not isinstance(rows, list) or len(rows) > _MAX_POINTS
                or any(not isinstance(row, list) or len(row) != 2 for row in rows)):
            raise ValueError('Expected bounded rows of coordinate pairs or labels')
        expected = set(self.expected_rows)
        box_labels = {label for label, _ in expected} if _DRAW_MODES[self.type_code] == 'box' else set()
        submitted = set()
        observed = set()
        unfinished_row = False
        for index, row in enumerate(rows, 1):
            if any(isinstance(cell, str) and not cell.strip() for cell in row):
                unfinished_row |= any(bool(str(cell).strip()) for cell in row)
                continue
            if box_labels:
                if not isinstance(row[0], str) or row[0] not in box_labels:
                    raise ValueError('Expected a five-number label')
                item = (row[0], _submitted_fraction(row[1]))
                if row[0] in observed:
                    return _wrong('data_plot_duplicate', f'{row[0]} 위치는 한 번만 표시해 주세요.')
                if item not in expected:
                    return _wrong('data_plot_box_position', f'자료를 정렬한 뒤 {row[0]} 위치를 다시 살펴보세요.')
                observed.add(row[0])
            else:
                item = _coordinate(row)
                if self.type_code == SITUATION_GRAPH and item[0] in observed:
                    return _wrong('data_plot_duplicate', '한 시각의 값은 하나만 표시해 주세요.')
                if item not in expected:
                    return _wrong('data_plot_point', f'{index}번째 점에서 가로축과 세로축에 옮긴 값을 확인해 보세요.')
                observed.add(item[0])
            if item in submitted:
                return _wrong('data_plot_duplicate', f'{index}번째 행의 위치를 이미 표시했어요. 각 위치는 한 번만 표시해 주세요.')
            submitted.add(item)
        if submitted != expected:
            return _partial('data_plot_partial', '그림에서 빠진 위치를 확인하고 모두 표시해 주세요.')
        if unfinished_row:
            return _partial('data_plot_partial', '값을 일부만 적은 행도 마저 채우거나 지워 주세요.')
        return _DRAWN

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('Use a short drawing step')
        if (payload := _drawing_payload(text.strip())) is not None:
            checked = self.check_drawing(payload)
            resolved.discard('data_plot_drawn')
            if checked[1]:
                resolved.add('data_plot_drawn')
                if 'data_plot_interpreted' not in resolved:
                    return _partial('data_plot_interpretation_required',
                                    f'그림이 맞아요. 풀이 줄에 {self.result_labels[0]}도 적어 주세요.')
            return checked
        return self._check_interpretation(text, resolved)

    def _check_interpretation(self, text, resolved):
        answer = self.result_labels[0]
        try:
            label, pieces = _result_line(text)
        except ValueError:
            label, pieces = '답', [_WORK_FINISH.sub('', _compact(text))]
        is_iqr = self.type_code == BOX_PLOT and _IQR_DIFFERENCE.fullmatch(label) is not None
        if not is_iqr and label not in {_compact(name) for name in (*self.result_labels, '답', '정답')}:
            raise ValueError('Name the quantity asked for')
        if self.type_code == BOX_PLOT:
            _, lower, _, upper, _ = self.box_values
            correct = _spread_evidence(pieces, self.answer_unit, lower, upper)
            if correct is None:
                return _partial('data_plot_interpretation_partial', '두 사분위수의 차를 숫자로 계산해 보세요.')
        else:
            correct = all(self._evaluate(piece) == self.answer for piece in pieces)
        if not correct:
            return _wrong('data_plot_interpretation', f'자료와 축의 의미를 보고 {answer}을 다시 확인해 보세요.')
        resolved.add('data_plot_interpreted')
        return self._after_interpretation(resolved)

    def _after_interpretation(self, resolved):
        return _DRAWN if 'data_plot_drawn' in resolved else _partial('data_plot_missing', '해석을 확인했어요. 그림의 위치도 표시해 주세요.')

    def _evaluate(self, value):
        if isinstance(self.answer, str):
            return _direction(value)
        return _measure(value, self.answer_unit)

    def answer_help(self):
        if self.type_code == BOX_PLOT:
            graph = ', '.join(f'{name} {value}' for name, value in self.expected_rows)
        else:
            graph = ', '.join(f'({x}, {y})' for x, y in self.expected_rows)
        result = ('상관관계 없음' if self.answer == '없음' else f'{self.answer}의 상관관계'
                  if isinstance(self.answer, str) else f'{self.answer}{self.answer_unit}')
        return f'{graph}을 표시해요. {self.result_labels[0]}의 판정 결과는 {result}이에요.'


def _larger_group(values):
    a, b = values
    return '같음' if a == b else 'A' if a > b else 'B'


class BoxComparison(DataPlot):
    @property
    def key(self):
        return self.type_code, tuple(sorted(self.data))

    @property
    def box_datasets(self):
        return self.data

    @property
    def box_summaries(self):
        return tuple(_five_number_summary(values) for values in self.data)

    @property
    def expected_rows(self):
        return tuple((f'{group} {label}', value) for group, values in zip(_BOX_GROUPS, self.box_summaries, strict=True)
                     for label, value in zip(_BOX_LABELS, values, strict=True))

    @property
    def measures(self):
        return {f'{group}{label}': value for group, (_, q1, middle, q3, _) in zip(_BOX_GROUPS, self.box_summaries, strict=True)
                for label, value in (('중앙값', middle), ('사분위범위', q3 - q1))}

    @property
    def comparisons(self):
        measures = self.measures
        spread = _larger_group(measures[f'{group}사분위범위'] for group in _BOX_GROUPS)
        return dict(zip(map(_compact, self.result_labels), (self.answer, spread), strict=True))

    @property
    def instruction(self):
        return (DATA_INVESTIGATION_TYPES[self.type_code][2] + ' “A 중앙값 = …”, “B 사분위범위 = …”처럼 값을 적고, '
                '“중앙값이 큰 집단 = …”, “사분위범위가 큰 집단 = …”처럼 답하세요. 같으면 “같음”을 적어 주세요.')

    def is_work(self, text):
        return super().is_work(text) or any(label in text for label in ('중앙값', '사분위범위'))

    def _check_interpretation(self, text, resolved):
        label, pieces = _result_line(text)
        measures, comparisons = self.measures, self.comparisons
        if match := _BOX_MEASURE.fullmatch(label):
            group, statistic = match.groups()
            label = group + statistic
            if statistic == '사분위범위':
                _, lower, _, upper, _ = self.box_summaries[_BOX_GROUPS.index(group)]
                correct = _spread_evidence(pieces, self.answer_unit, lower, upper)
                if correct is None:
                    return _partial('data_plot_comparison_evidence', f'{group}의 두 사분위수의 차를 숫자로 계산해 보세요.')
                if not correct:
                    return _wrong('data_plot_comparison_measure', f'{group}의 제3사분위수에서 제1사분위수를 빼 보세요.')
            elif any(_measure(piece, self.answer_unit) != measures[label] for piece in pieces):
                return _wrong('data_plot_comparison_measure', f'{label}을 그 집단의 상자그림에서 다시 읽어 보세요.')
        elif label in comparisons:
            chosen = pieces[0].upper().removeprefix('집단').removesuffix('집단')
            if chosen == '같다':
                chosen = '같음'
            if len(pieces) != 1 or chosen != comparisons[label]:
                return _wrong('data_plot_comparison', '두 상자의 중앙값 또는 사분위범위를 같은 눈금에서 비교해 보세요.')
        else:
            raise ValueError('Name the two group measures and comparisons')
        resolved.add(label)
        if not resolved.issuperset(measures.keys() | comparisons.keys()):
            return _partial('data_plot_comparison_evidence', '두 집단의 중앙값과 사분위범위를 적고, 각 수를 비교한 결과도 적어 주세요.')
        resolved.add('data_plot_interpreted')
        return self._after_interpretation(resolved)

    def answer_help(self):
        marks = ', '.join(f'{label} {value}' for label, value in self.expected_rows)
        return f'{marks}을 표시해요. ' + ', '.join(f'{label}={result}' for label, result in self.comparisons.items()) + '이에요.'


def _read_plot(text, prompt, lines, code):
    if code == BOX_PLOT:
        if '사분위범위' not in prompt or re.search(r'중앙값(?:을|은|도)?포함|이상치|아웃라이어', prompt):
            return None
        axis = _axis(lines, '가로축')
        if '중앙값' in prompt and '비교' in prompt:
            groups = tuple(_box_data(lines, f'자료 {group}') for group in _BOX_GROUPS)
            center = _larger_group(map(median, groups))
            return BoxComparison(text, BOX_COMPARISON, groups, (axis,), _BOX_COMPARISONS, center, _unit(axis))
        data = _box_data(lines, '자료')
        _, lower, _, upper, _ = _five_number_summary(data)
        spread = upper - lower
        return DataPlot(text, code, data, (axis,), ('사분위범위', '상자길이'), spread, _unit(axis))

    axes = (_axis(lines, '가로축'), _axis(lines, '세로축'))
    raw = _field(lines, '좌표 자료', _PAIRS)
    data = tuple(sorted(_values((Fraction(x), Fraction(y))) for x, y in re.findall(_POINT, raw)))
    if not 3 <= len(data) <= _MAX_POINTS or axes[0] == axes[1]:
        return None
    if code == SITUATION_GRAPH:
        if len({x for x, _ in data}) != len(data) or '선분' not in prompt:
            return None
        asks = [key for key in _TIME_TASKS if key in prompt]
        if len(asks) != 1:
            return None
        asked, = asks
        segments = [(end_x - start_x, end_y - start_y) for (start_x, start_y), (end_x, end_y) in pairwise(data)]
        if asked == '일정한총시간':
            answer = sum((interval for interval, rise in segments if rise == 0), Fraction())
        elif asked == '가장큰증가량':
            answer = max(rise for _, rise in segments)
        elif asked == '가장큰감소량':
            answer = -min(rise for _, rise in segments)
        else:
            answer = data[-1][1] - data[0][1]
        if asked in ('가장큰증가량', '가장큰감소량') and answer <= 0:
            return None
        axis = axes[0] if asked == '일정한총시간' else axes[1]
        return DataPlot(text, code, data, axes, _TIME_TASKS[asked], answer, _unit(axis))
    if (bounds := _COUNT_TASK.search(prompt)) and '개수' in prompt:
        left, x_limit, right, y_limit = bounds.groups()
        observations = data if '자료의개수' in prompt or '관측값의개수' in prompt else set(data)
        min_x, min_y = Fraction(left), Fraction(right)
        count = sum(_bound_passes(x, min_x, x_limit) and _bound_passes(y, min_y, y_limit) for x, y in observations)
        return DataPlot(text, code, data, axes, ('개수', '점의개수', '자료의개수'), Fraction(count), '개')
    if re.search(r'상관관계(?:의방향|를(?:판단|말하|설명))', prompt):
        direction = _association(data)
        if direction == '없음':
            code = SCATTER_NO_ASSOCIATION
        return DataPlot(text, code, data, axes, ('상관관계', '방향'), direction)
    return None


@dataclass(frozen=True)
class ExperimentalProbability:
    records: tuple[tuple[str, int, int], ...]
    favorable: int
    outcomes: int

    type_code = EXPERIMENTAL_PROBABILITY
    unreadable_step = '이론확률, 기록 A의 상대도수, 기록 A의 차이처럼 계산한 항목의 이름과 값을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, (self.favorable, self.outcomes), tuple(sorted(record[1:] for record in self.records))

    @property
    def instruction(self):
        hint = DATA_INVESTIGATION_TYPES[self.type_code][2]
        return f'{hint} “이론확률 = …”, “기록 A의 상대도수 = …”, “기록 A의 차이 = …”처럼 쓰세요.'

    @property
    def fractions(self):
        return {label: Fraction(events, tries) for label, tries, events in self.records}

    @property
    def theory(self):
        return Fraction(self.favorable, self.outcomes)

    @property
    def gaps(self):
        return {label: abs(value - self.theory) for label, value in self.fractions.items()}

    @property
    def closest(self):
        a, b = self.gaps['A'], self.gaps['B']
        return '같다' if a == b else 'A' if a < b else 'B'

    def is_work(self, text):
        return bool(re.search(r'[0-9AB]|확률|차이|상대도수', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        label, pieces = _result_line(text)
        if label in {'이론확률', '이론적인확률'}:
            expected = self.theory
            kind, item = 'theory', ''
            reason = '사건에 해당하는 경우의 수를 전체 경우의 수로 나누어 보세요.'
        elif match := _RELATIVE.fullmatch(label):
            item, = (part for part in match.groups() if part)
            expected = self.fractions.get(item)
            kind = 'relative'
            reason = f'기록 {item}에서 사건이 일어난 수를 전체 시행 수로 나누어 보세요.'
        elif (match := _GAP.fullmatch(label)) or label == '차이' and len(self.records) == 1:
            item = next((part for part in match.groups() if part), 'A') if match else 'A'
            expected = self.gaps.get(item)
            kind = 'gap'
            reason = f'기록 {item}의 상대도수에서 이론확률을 뺀 값의 절댓값을 확인해 보세요.'
        elif label in _CLOSEST and len(self.records) == 2:
            expected = self.closest
            kind, item = 'compare', ''
            reason = '두 기록의 값이 이론확률과 각각 얼마나 차이 나는지 비교해 보세요.'
        else:
            raise ValueError('Expected a probability or comparison label')
        if expected is None:
            raise ValueError('This record is missing from the question')
        if kind == 'compare':
            values = (piece.removeprefix('기록').replace('같음', '같다') for piece in pieces)
        else:
            values = (_measure(piece) for piece in pieces)
        if any(value != expected for value in values):
            return _wrong(f'experiment_{kind}_wrong', reason)
        resolved.add((kind, item))
        needed = {('theory', ''), *(('relative', label) for label in self.fractions)}
        needed.add(('compare', '') if len(self.records) == 2 else ('gap', 'A'))
        if not needed <= resolved:
            return _partial('experiment_values_checked', '이 계산을 확인했어요. 나머지 확률이나 비교 결과도 적어 주세요.')
        if require_reasoning and any(('gap', label) not in resolved for label in self.gaps):
            return _partial('experiment_reasoning_required', '각 기록이 이론확률과 얼마나 차이 나는지도 계산해 주세요.')
        return True, True, 'experiment_complete', '실험에서 구한 비율과 이론확률의 차이를 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            values = [f'기록 {label}의 상대도수 {events}/{tries}={self.fractions[label]}, 차이 {self.gaps[label]}'
                      for label, tries, events in self.records]
            if len(self.records) == 2:
                result = '두 기록의 차이가 같아요' if self.closest == '같다' else f'기록 {self.closest}가 이론확률에 더 가까워요'
                values.append(result)
            return f'이론확률은 {self.favorable}/{self.outcomes}={self.theory}예요. ' + '. '.join(values) + '.'
        error = verification.get('first_error_step_id')
        return next((row['reason'] for row in verification['steps'] if row['step_id'] == error), self.instruction)


def _read_experiment(prompt, lines):
    if (not _PROB_TASK.search(prompt) or '시행' not in prompt
            or any(cue in prompt for cue in ('항상더가까', '반드시더가까', '시행횟수만으로'))):
        return None
    integer = re.compile(r'[0-9]{1,4}')
    outcomes = int(_field(lines, '같은 가능성인 전체 경우의 수', integer))
    favorable = int(_field(lines, '사건에 해당하는 경우의 수', integer))
    record_lines = [line.strip() for line in lines if line.lstrip().startswith('기록')]
    records = []
    for line in record_lines:
        if not (match := _RECORD.fullmatch(line)):
            return None
        label, tries, events = match.groups()
        records.append((label, int(tries), int(events)))
    records.sort()
    if (not 0 < outcomes or not 0 <= favorable <= outcomes or not 1 <= len(records) <= 2
            or [label for label, _, _ in records] != list('AB'[:len(records)])
            or any(not 0 < tries or not 0 <= events <= tries for _, tries, events in records)):
        return None
    if ('더가까운' not in prompt if len(records) == 2 else '얼마나차이' not in prompt):
        return None
    return ExperimentalProbability(tuple(records), favorable, outcomes)


def _heading_type(heading):
    tasks = {_DRAW_NAMES[match[1]] for match in _DRAW_TASK.finditer(heading)}
    experiment = bool(_PROB_TASK.search(heading))
    if len(tasks) == 1 and not experiment:
        return next(iter(tasks))
    if not tasks and experiment:
        return EXPERIMENTAL_PROBABILITY
    return None


def read_data_investigation(text):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        return None
    prompt, *lines = text.strip().splitlines()
    if not lines or not any(cue in prompt for cue in ('그래프', '그림', '산점도', '상대도수')):
        return None
    try:
        heading = _compact(prompt)
        code = _heading_type(heading)
        if code == EXPERIMENTAL_PROBABILITY:
            return _read_experiment(heading, lines)
        if code is not None:
            return _read_plot(text, heading, lines, code)
    except (ValueError, ArithmeticError):
        return None
    return None


def prepare_data_investigation_photo(body, notes):
    """Keep the confirmed request and combine its data rows with checked photo notes."""
    prompt, _, body_rows = body.strip().partition('\n')
    try:
        code = _heading_type(_compact(prompt))
    except ValueError:
        return None, None
    if code is None:
        return None, None

    unique = {}
    for line in (*body_rows.splitlines(), *notes.splitlines()):
        if line.strip():
            key = ''.join(line.replace('：', ':').split())
            unique.setdefault(key, line.strip())
    target = '\n'.join((prompt, *unique.values()))
    # Keep conflicting rows so the exact parser can reject two values for one field.
    if read_data_investigation(target) is not None:
        return target, None
    fields = {
        SITUATION_GRAPH: '“가로축: 시간(분)”, “세로축: 거리(m)”, “좌표 자료: (0,0), (2,5), …”',
        SCATTER_PLOT: '“가로축: 연습 시간(시간)”, “세로축: 기록(점)”, “좌표 자료: (1,3), (2,5), …”',
        BOX_PLOT: '“가로축: 점수(점)”, “자료: 2, 4, 5, …”',
        EXPERIMENTAL_PROBABILITY: '“같은 가능성인 전체 경우의 수: 6”, “사건에 해당하는 경우의 수: 2”, “기록 A: 20회 중 9회”',
    }
    if code == BOX_PLOT and '중앙값' in prompt and '비교' in prompt:
        fields[code] = '“가로축: 점수(점)”, “자료 A: 2, 4, 5, …”, “자료 B: 3, 4, 7, …”'
    return None, f'원본과 확인란의 자료를 대조해 주세요. {fields[code]}처럼 한 항목씩 적어 주세요.'


def matches_data_investigation_answer(problem, answer):
    if not isinstance(problem, (DataPlot, ExperimentalProbability)) or not isinstance(answer, list):
        return False
    if not 1 <= len(answer) <= 12 or any(not isinstance(line, str) for line in answer):
        return False
    try:
        resolved = set()
        checked = [problem.check_step(line, resolved, require_reasoning=True) for line in answer]
        return all(matches for matches, *_ in checked) and checked[-1][1]
    except (ValueError, ArithmeticError):
        return False

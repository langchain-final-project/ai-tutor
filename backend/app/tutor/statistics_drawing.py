"""Exact grading for student-created frequency displays and tables."""

import re
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256

from .frequency_percentage import _TABLE, _cells, _compact, _freq
from .graph_drawing import _DRAWN, DrawingProblem, _drawing_payload, _submitted_fraction
from .statistics_visual import _class_data, _confirm_total, _format_number
from .visual_context import VISUAL_CONDITIONS_HEADING

STEM_CREATE, TABLE_CREATE, HISTOGRAM_CREATE, POLYGON_CREATE = '7208001', '7208007', '7208016', '7208023'
RELATIVE_TABLE_CREATE, RELATIVE_GRAPH_CREATE = '7208090', '7208091'
_UNIT = (1, 2, '08')
STATISTICS_DRAWING_TYPES = {
    STEM_CREATE: (_UNIT, '줄기와 잎 그림 만들기', '십의 자리 이상은 줄기에 놓고, 각 줄기의 잎을 작은 것부터 적어 보세요.'),
    TABLE_CREATE: (_UNIT, '도수분포표 만들기', '각 자료가 어느 계급에 들어가는지 세어 도수와 합계를 적어 보세요.'),
    HISTOGRAM_CREATE: (_UNIT, '히스토그램 그리기', '막대의 양 끝을 계급 경계에 맞추고 높이를 그 계급의 도수에 맞춰 보세요.'),
    POLYGON_CREATE: (_UNIT, '도수분포다각형 그리기', '각 계급의 가운데에 도수를 찍고 양쪽 끝을 가로축에 이어 보세요.'),
    RELATIVE_TABLE_CREATE: (_UNIT, '상대도수 분포표 작성하기', '각 계급의 도수를 전체 도수로 나누고, 딱 떨어지지 않으면 분수로 적어 보세요.'),
    RELATIVE_GRAPH_CREATE: (_UNIT, '상대도수 분포 그래프 그리기', '계급의 가운데에 상대도수를 표시하고, 양쪽 끝을 가로축에 이어 보세요.'),
}
_MODES = dict(zip(STATISTICS_DRAWING_TYPES, ('stem', 'table', 'histogram', 'polygon', 'relative_table', 'relative_polygon'), strict=True))
_TABLE_TYPES = {TABLE_CREATE, RELATIVE_TABLE_CREATE}
_POLYGON_TYPES = {POLYGON_CREATE, RELATIVE_GRAPH_CREATE}
_RELATIVE_TYPES = {RELATIVE_TABLE_CREATE, RELATIVE_GRAPH_CREATE}
_FREQUENCY_TABLE_SOURCE_TYPES = _RELATIVE_TYPES | {HISTOGRAM_CREATE, POLYGON_CREATE}
_COMMAND = (r'(?:완성|작성)\s*(?:하여라|하라|하시오|하세요|해\s*(?:주세요|줘|보세요))|'
            r'그리(?:시오|세요)|그려\s*(?:라|보세요|주세요|줘)|'
            r'만들(?:어라|라|어\s*(?:보세요|주세요|줘))|나타내(?:어라|시오|세요|라)')
_TASK = re.compile(r'(줄기와\s*잎\s*그림|도수\s*분포\s*다각형|히스토그램|도수\s*분포\s*표)\s*'
                   rf'(?:을|를|으로|로)\s*(?:{_COMMAND})')
_TASKS = {'줄기와잎그림': STEM_CREATE, '도수분포표': TABLE_CREATE,
          '히스토그램': HISTOGRAM_CREATE, '도수분포다각형': POLYGON_CREATE}
_RELATIVE_TASK = re.compile(r'상대\s*도수(?:\s*의)?(?:\s*분포)?(?:\s*를)?\s*(표|그래프)\s*'
                            rf'(?:을|를|로)\s*(?:{_COMMAND}|작성하고\s*합계|그리고\s*계급)')
_RAW = re.compile(r'^(?:원자료|자료)\s*[:：]\s*(.+)$', re.M)
_EDGES = re.compile(r'^(?:계급\s*)?경계\s*[:：]\s*(.+)$', re.M)
_NUM = re.compile(r'[+-]?\d{1,5}(?:\.\d{1,4}|/[1-9]\d{0,3})?')
_BIN = re.compile(r'(-?\d{1,5}(?:\.\d{1,4})?)(?:이상)?[~∽∼–-](-?\d{1,5}(?:\.\d{1,4})?)(?:미만)?')
_SUPERSCRIPT = re.compile(r'\^\s*\{\s*(?:\\text\s*\{\s*)?(이상|미만)\s*\}?\s*\}')
_MAX_ROWS = 12
_PARTIAL = True, False, 'statistics_drawing_partial', '아직 입력하지 않은 행이나 그림의 부분을 채워 주세요.'


def _request(text):
    modes = {RELATIVE_TABLE_CREATE if match == '표' else RELATIVE_GRAPH_CREATE for match in _RELATIVE_TASK.findall(text)}
    if modes and re.search(r'반올림|올림하여|버림하여|소수(?:점)?[^.\n]{0,12}자리까지', text):
        return None
    modes.update(_TASKS[''.join(match.split())] for match in _TASK.findall(_RELATIVE_TASK.sub('', text)))
    return next(iter(modes)) if len(modes) == 1 else None


def _number(text):
    if not isinstance(text, str) or not _NUM.fullmatch(text.strip()):
        raise ValueError('Expected a bounded number')
    return Fraction(text)


def _numbers(text):
    chunks = re.split(r'[,，;]', text)
    if any(not chunk.strip() for chunk in chunks):
        raise ValueError('Missing observation')
    return tuple(_number(token) for chunk in chunks for token in chunk.split())


def _count(text):
    result = _number(text)
    if result.denominator != 1 or not 0 <= result <= 9999:
        raise ValueError('Expected a nonnegative whole number')
    return result.numerator


def _relative_frequency(text):
    cleaned = re.sub(r'\s*/\s*', '/', text.translate(str.maketrans('−％', '-%')).strip())
    percent = cleaned.endswith('%')
    return _submitted_fraction(cleaned.removesuffix('%').strip()) / (100 if percent else 1)


def _range(text):
    bounds = _BIN.fullmatch(_SUPERSCRIPT.sub(r'\1', _compact(text)))
    if not bounds:
        raise ValueError('Expected a class interval')
    return tuple(map(Fraction, bounds.groups()))


def _class_rows(text, *, counts_only=False):
    table = _TABLE.search(text)
    pairs = _cells(table[0]) if table else _cells(text)
    bins = []
    total = None
    for cells in pairs:
        if len(cells) != 2:
            raise ValueError('Need one frequency per class')
        bounds, amount = map(_compact, cells)
        bounds = _SUPERSCRIPT.sub(r'\1', bounds)
        if counts_only and '상대도수' in amount:
            raise ValueError('Expected counts rather than relative frequencies')
        if bounds in {'합계', '전체'}:
            if total is not None:
                raise ValueError('Duplicate total')
            total = _freq(amount)
        elif match := _BIN.fullmatch(bounds):
            bins.append((f'{match[1]}~{match[2]}', str(_count(amount.removesuffix('명').removesuffix('개')))))
        elif bins or not (bounds.startswith('계급') or '도수' in amount or amount in {'학생수(명)', '학생수'}):
            raise ValueError('Unrecognized class row')
    if not 2 <= len(bins) <= _MAX_ROWS - 2:
        raise ValueError('Missing class rows')
    checked, _ = _class_data(bins, None, None, HISTOGRAM_CREATE)
    data = tuple((lo, hi, int(count)) for (lo, hi), (count,) in checked)
    if total is not None and total != sum(count for _, _, count in data):
        raise ValueError('Displayed total does not match the class frequencies')
    return data


def _source_rows(code, text):
    if code in _FREQUENCY_TABLE_SOURCE_TYPES:
        data = _class_rows(text, counts_only=code in _RELATIVE_TYPES)
        if code in _RELATIVE_TYPES and not any(count for _, _, count in data):
            raise ValueError('Relative frequency requires observations')
        return data
    raw = _RAW.search(text)
    if not raw or not 3 <= len(data := _numbers(raw[1])) <= 60:
        raise ValueError('Missing raw observations')
    if code == STEM_CREATE:
        stems = {}
        for number in data:
            if number.denominator != 1 or not 0 <= number <= 9999:
                raise ValueError('Need nonnegative whole observations')
            stem, leaf = divmod(number.numerator, 10)
            stems.setdefault(stem, []).append(leaf)
        if max(stems) - min(stems) >= _MAX_ROWS:
            raise ValueError('Too many stem rows to display')
        return tuple((stem, tuple(sorted(leaves))) for stem, leaves in sorted(stems.items()))
    limits = _EDGES.search(text)
    if not limits or not 3 <= len(edges := _numbers(limits[1])) <= _MAX_ROWS:
        raise ValueError('Missing class boundaries')
    width = edges[1] - edges[0]
    if width <= 0 or any(right - left != width for left, right in zip(edges, edges[1:])):
        raise ValueError('Need increasing equal-width boundaries')
    if min(data) < edges[0] or max(data) >= edges[-1]:
        raise ValueError('Some observations are outside the stated classes')
    return tuple((left, right, sum(left <= number < right for number in data))
                 for left, right in zip(edges, edges[1:]))


def _wrong(code, message):
    return False, False, code, message


def _interval_label(lower, upper):
    return f'{_format_number(lower)}~{_format_number(upper)}'


def _leaf_values(text):
    if text in {'없음', '없다'}:
        return ()
    digits = re.split(r'[,，\s]+', text)
    if any(not re.fullmatch(r'[0-9]', digit) for digit in digits):
        raise ValueError('Expected separate leaf digits')
    return tuple(map(int, digits))


@dataclass(frozen=True)
class StatisticsDrawing(DrawingProblem):
    data: tuple

    @property
    def key(self):
        return self.type_code, self.data

    @property
    def instruction(self):
        return STATISTICS_DRAWING_TYPES[self.type_code][2]

    @property
    def drawing(self):
        code = self.type_code
        metadata = {'mode': _MODES[code]}
        drawing = {'kind': 'statistics', 'statistics': metadata, 'x_min': 0, 'x_max': 1}
        if code in _TABLE_TYPES:
            metadata['class_labels'] = [_interval_label(lo, hi) for lo, hi, _ in self.data]
        if code == HISTOGRAM_CREATE or code in _POLYGON_TYPES:
            first, last = self.data[0][0], self.data[-1][1]
            width = self.data[0][1] - first
            margin = width if code in _POLYGON_TYPES else 0
            drawing.update(x_min=float(first - margin), x_max=float(last + margin), y_min=0)
            metadata.update(x_step=float(width / 2), x_tick_start=float(first), x_tick_step=float(width))
            if code == RELATIVE_GRAPH_CREATE:
                drawing['y_max'] = 1
                metadata.update(relative_total=sum(count for _, _, count in self.data), y_label='상대도수', y_tick_step=.2)
            else:
                count_max = max(count for _, _, count in self.data)
                drawing['y_max'] = (count_max // 5 + 1) * 5
        return drawing

    def _answers(self):
        if self.type_code == STEM_CREATE:
            return {stem: (leaves,) for stem, leaves in self.data}
        total = sum(count for _, _, count in self.data)
        relative = self.type_code in _RELATIVE_TYPES
        values = [(lo, hi, Fraction(count, total) if relative else count) for lo, hi, count in self.data]
        if self.type_code in _TABLE_TYPES:
            return {**{_interval_label(lo, hi): (count,) for lo, hi, count in values}, '합계': (1 if relative else total,)}
        if self.type_code == HISTOGRAM_CREATE:
            return {lo: (hi, count) for lo, hi, count in values}
        first, last = self.data[0][0], self.data[-1][1]
        half = (self.data[0][1] - first) / 2
        return {first - half: (0,), **{(lo + hi) / 2: (count,) for lo, hi, count in values}, last + half: (0,)}

    def answer_help(self):
        answers = self._answers()
        if self.type_code == STEM_CREATE:
            return ' / '.join(f'{stem} | {" ".join(map(str, leaves))}' for stem, (leaves,) in answers.items())
        if self.type_code == HISTOGRAM_CREATE:
            return ' / '.join(f'{_interval_label(lo, hi)}: {count}' for lo, (hi, count) in answers.items())
        if self.type_code in _POLYGON_TYPES:
            return ' → '.join(f'({_format_number(x)}, {y})' for x, (y,) in answers.items())
        return ' / '.join(f'{interval}: {count}' for interval, (count,) in answers.items())

    def check_work(self, text, resolved):
        if self.type_code in _POLYGON_TYPES and (point := re.fullmatch(r'\(([^,]+),([^,]+)\)', text)):
            cells = list(point.groups())
        else:
            label, sep, count = text.partition(':')
            if not sep:
                raise ValueError('Submit the student-created table or graph')
            cells = [label, count]
            if self.type_code == HISTOGRAM_CREATE:
                cells = [*map(_format_number, _range(label)), count]
            elif self.type_code in _TABLE_TYPES and label != '합계':
                cells = [_interval_label(*_range(label)), count]
        matches, _, code, message = self.check_drawing({'rows': [cells]})
        if matches:
            return True, False, 'statistics_drawing_row_checked', '이 행을 확인했어요. 답안에도 해당 내용을 표시해 주세요.'
        return False, False, code, message

    def check_drawing(self, payload):
        rows = payload.get('rows')
        code = self.type_code
        columns = 3 if code == HISTOGRAM_CREATE else 2
        if (set(payload) != {'rows'} or not isinstance(rows, list) or len(rows) > _MAX_ROWS
                or any(not isinstance(row, list) or len(row) != columns
                       or any(not isinstance(cell, str) or len(cell) > 120 for cell in row) for row in rows)):
            raise ValueError('Invalid statistics drawing')
        expected = self._answers()
        seen, completed = set(), set()
        has_unlabeled_row = False
        for index, row in enumerate(rows, 1):
            label, *cells = (cell.strip() for cell in row)
            if not label:
                has_unlabeled_row |= any(cells)
                continue
            key = label if code in _TABLE_TYPES else _number(label)
            if key in seen:
                return _wrong('statistics_drawing_duplicate', f'{index}번째 행에서 같은 줄기·계급 또는 위치를 다시 사용했어요.')
            seen.add(key)
            if key not in expected:
                if (code == STEM_CREATE and key.denominator == 1 and min(expected) < key < max(expected)
                        and cells[0] in {'', '없음', '없다'}):
                    continue
                message = {
                    STEM_CREATE: '자료에서 일의 자리를 빼고 남은 부분을 줄기로 써 보세요.',
                    TABLE_CREATE: '표에 주어진 계급 범위를 다시 확인해 보세요.',
                    RELATIVE_TABLE_CREATE: '표에 주어진 계급 범위를 다시 확인해 보세요.',
                    HISTOGRAM_CREATE: '막대의 왼쪽 끝을 계급의 시작 경계에 맞춰 보세요.',
                    POLYGON_CREATE: '각 점은 계급의 가운데에 놓여요. 가로축의 위치를 확인해 보세요.',
                    RELATIVE_GRAPH_CREATE: '각 점은 계급의 가운데에 놓여요. 가로축의 위치를 확인해 보세요.',
                }[code]
                return _wrong('statistics_drawing_location', f'{index}번째 행의 위치를 확인해 보세요. {message}')
            if result := self._check_row(index, key, cells, expected[key]):
                return result
            if all(cells):
                completed.add(key)
        return _DRAWN if completed == expected.keys() and not has_unlabeled_row else _PARTIAL

    def _check_row(self, index, key, cells, expected):
        if self.type_code == STEM_CREATE and cells[0]:
            leaves = _leaf_values(cells[0])
            if tuple(sorted(leaves)) != expected[0]:
                return _wrong('statistics_drawing_leaves', f'{index}번째 줄기의 잎을 자료와 비교해 보세요. 같은 값도 나온 횟수만큼 적어요.')
            if leaves != expected[0]:
                return _wrong('statistics_drawing_leaf_order', f'{index}번째 줄기의 잎을 작은 것부터 적어 보세요.')
            return None
        if self.type_code == HISTOGRAM_CREATE and cells[0] and _number(cells[0]) != expected[0]:
            return _wrong('statistics_drawing_boundary', f'{index}번째 막대의 오른쪽 끝을 해당 계급의 끝 경계로 맞춰 보세요.')
        if not cells[-1]:
            return None
        if self.type_code in _RELATIVE_TYPES:
            if _relative_frequency(cells[-1]) != expected[-1]:
                message = '해당 계급의 도수를 전체 도수로 나눠 보세요.'
                if key == '합계':
                    message = '계급의 상대도수를 모두 더해 보세요.'
                elif self.type_code == RELATIVE_GRAPH_CREATE and not self.data[0][0] < key < self.data[-1][1]:
                    message = '그래프 양 끝점의 높이는 0이에요.'
                return _wrong('statistics_drawing_relative_frequency', f'{index}번째 행을 확인해 보세요. {message}')
        elif _count(cells[-1]) != expected[-1]:
            if key == '합계':
                return _wrong('statistics_drawing_frequency', '합계에는 각 계급의 도수를 모두 더한 값을 적어요.')
            message = {
                TABLE_CREATE: '계급의 시작값은 포함하고 끝값은 빼서 자료의 개수를 다시 세어 보세요.',
                HISTOGRAM_CREATE: '해당 계급의 도수와 막대의 높이를 비교해 보세요.',
                POLYGON_CREATE: '해당 점의 세로 위치를 도수와 비교해 보세요. 가로축에 놓이는 양 끝은 도수가 0이에요.',
            }[self.type_code]
            return _wrong('statistics_drawing_frequency', f'{index}번째 행을 확인해 보세요. {message}')
        return None


def _read(text, code, source_data):
    try:
        data = _source_rows(code, source_data)
        if code != STEM_CREATE:
            body = text.partition(VISUAL_CONDITIONS_HEADING)[0]
            _confirm_total(''.join(body.split('\n', 1)[0].split()).replace('$', ''), sum(count for _, _, count in data))
        return StatisticsDrawing(text.strip(), code, data)
    except (ArithmeticError, ValueError):
        return None


def read_statistics_drawing(text):
    if not isinstance(text, str) or len(text) > 4000:
        return None
    body, _, notes = text.partition(VISUAL_CONDITIONS_HEADING)
    first, _, data = body.partition('\n')
    code = _request(body)
    if code is None:
        return None
    if notes:
        data = notes
    elif code in (STEM_CREATE, TABLE_CREATE):
        data = body
    elif table := _TABLE.search(body):
        data = table[0]
    elif not _request(first):
        return None
    return _read(text, code, data)


def prepare_statistics_drawing_photo(body, notes):
    if not isinstance(body, str) or not isinstance(notes, str) or len(body) + len(notes) > 4000:
        return None, None
    if (code := _request(body)) is None:
        return None, None
    if notes.strip():
        if problem := _read(f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}', code, notes):
            original = read_statistics_drawing(body)
            if original is None or original.key == problem.key:
                return problem, None
            return None, '문제 본문과 확인란에 적힌 자료가 달라요. 사진에서 어떤 값이 맞는지 다시 확인해 주세요.'
    elif _TABLE.search(body) and (problem := read_statistics_drawing(body)):
        return problem, None
    example = {
        STEM_CREATE: '“자료: 12, 15, 18, …”처럼 자료를 적어 주세요.',
        TABLE_CREATE: '“자료: 12, 15, 18, …”와 “계급 경계: 10, 15, 20, …”를 각각 한 줄에 적어 주세요.',
        HISTOGRAM_CREATE: '“계급 | 도수” 아래에 “10~20 | 3”처럼 원본 표의 행을 하나씩 적어 주세요.',
        POLYGON_CREATE: '“계급 | 도수” 아래에 “10~20 | 3”처럼 원본 표의 행을 하나씩 적어 주세요.',
        RELATIVE_TABLE_CREATE: '“계급 | 도수” 아래에 “10~20 | 3”처럼 원본 표의 행을 하나씩 적어 주세요.',
        RELATIVE_GRAPH_CREATE: '“계급 | 도수” 아래에 “10~20 | 3”처럼 원본 표의 행을 하나씩 적어 주세요.',
    }[code]
    return None, '사진에서 문제에 필요한 값을 확인해 주세요. ' + example


def matches_statistics_drawing_answer(problem, answer):
    if not isinstance(problem, StatisticsDrawing) or not isinstance(answer, str):
        return False
    try:
        payload = _drawing_payload(answer)
        return payload is not None and problem.check_drawing(payload)[1]
    except (ArithmeticError, ValueError):
        return False


def checked_statistics_drawing_target(row, entry):
    """Bind an independently transcribed model answer to its exact bank record."""
    digest = sha256(f'{row["answer"] or ""}\n{row["answer_text"] or ""}'.encode()).hexdigest()
    if (row['answer_filename'] != entry['source_model_filename']
            or digest != entry['source_answer_record_sha256']
            or not re.fullmatch(r'[a-f0-9]{64}', entry['source_model_png_sha256'])):
        return None
    target = entry['target_text']
    problem = read_statistics_drawing(target)
    if (problem and problem.type_code == row['source_topic_code']
            and matches_statistics_drawing_answer(problem, entry['model_answer'])):
        return target
    return None

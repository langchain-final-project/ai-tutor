"""Interpret only the stem rows, intervals and series checked against the original figure."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .formula_text import split_top_level
from .frequency_percentage import _display
from .geometry_exact import compact, formula_key, value
from .step_verifier import MAX_TEXT
from .visual_context import VISUAL_CONDITIONS_HEADING


STEM_LEAF = '7208002'
HISTOGRAM = '7208017'
FREQUENCY_POLYGON = '7208024'
RELATIVE_DISTRIBUTION = '7208045'
_UNIT = (1, 2, '08')
STATISTICS_VISUAL_TYPES = {
    STEM_LEAF: (_UNIT, '줄기와 잎 그림 읽기', '묻는 줄기와 잎을 찾고, 같은 잎도 나온 횟수만큼 세어 보세요.'),
    HISTOGRAM: (_UNIT, '히스토그램 읽기', '가로축의 계급과 세로축의 도수를 확인한 뒤 필요한 막대만 더해 보세요.'),
    FREQUENCY_POLYGON: (_UNIT, '도수분포다각형 읽기', '각 점이 놓인 계급값을 계급 범위로 바꾸고, 해당 도수를 읽어 보세요.'),
    RELATIVE_DISTRIBUTION: (_UNIT, '상대도수 분포 비교', '같은 계급 범위에서 각 집단의 상대도수를 비교해 보세요.'),
}
_DIMENSION = r'(?:cm|mm|km|kg|m|점|초|분|시간|편|권|회|개|명|살|일|타/분)'
_NUMBER = r'-?\d{1,5}(?:\.\d{1,4}|/[1-9]\d{0,4})?'
_CLASS_INTERVAL = re.compile(rf'({_NUMBER}){_DIMENSION}?(?:~|–|이상)({_NUMBER}){_DIMENSION}?(?:미만)?')
_REQUEST_INTERVAL = re.compile(rf'({_NUMBER}){_DIMENSION}?이상({_NUMBER}){_DIMENSION}?미만')
_THRESHOLD = re.compile(rf'({_NUMBER}){_DIMENSION}?(이상|미만|보다높은|보다큰|이하)')
_UNCERTAIN = re.compile(r'같아요|모르|안보|미확정|모호|추정|인지확인|아니라')
_SHAPES = {STEM_LEAF: '줄기와잎', HISTOGRAM: '히스토그램', FREQUENCY_POLYGON: '도수분포다각형'}
_COUNT = r'\d{1,5}'
_RAW_CUE = re.compile(r'줄기와\s*잎|히스토그램|도수\s*분포\s*다각형|상대\s*도수[^.。\n]{0,32}그래프')
_RELATIVE_GRAPH = re.compile(r'상대도수(?:그래프|(?:의)?분포[^.。]{0,25}그래프)')
_DRAWING = re.compile(r'(?:줄기와잎그림|히스토그램|도수분포다각형|상대도수그래프)(?:을|를|으로)'
                      r'(?:완성|그리|그려|만들|나타내|작성)')
_PART = re.compile(r'(?:\([1-9]\)|[⑴-⒇])(?=[가-힣])')
_GIVEN_TOTAL = re.compile(r'(?:학생|조사대상자|전체도수가|총)(\d{1,5})명|(?<!\d)(\d{1,5})명의학생')
_PROOF_LABEL = {
    '줄기별잎의개수': '줄기별 잎의 개수', '그림의줄기': '그림의 줄기', '조건에맞는자료': '조건에 맞는 자료',
    '최솟값과최댓값': '최솟값과 최댓값', '계급별도수': '계급별 도수', '첫계급경계': '첫 계급 경계',
    '상위학생수': '상위 학생 수', '위에서부터계급별도수': '위에서부터 계급별 도수', '부분도수': '부분 도수',
    '전체도수': '전체 도수', '선택한계급의도수': '선택한 계급의 도수', '계급별상대도수차': '계급별 상대도수 차',
    '가장큰상대도수': '가장 큰 상대도수', '그계급의학생수': '그 계급의 학생 수',
}


def _compact(text):
    text = compact(text).replace(r'\%', '%')
    return re.sub(rf'(?<=\d)~(?={_DIMENSION})', '', text)


def _chart_kind(text):
    found = {code for code, name in _SHAPES.items() if name in text}
    if _RELATIVE_GRAPH.search(text):
        found.add(RELATIVE_DISTRIBUTION)
    return found


def _number(text):
    if not re.fullmatch(_NUMBER, text):
        raise ValueError('Invalid measurement')
    return Fraction(text)


def _rate(text):
    if text.endswith('%'):
        return _number(text[:-1]) / 100
    return _number(text)


def _format_number(number):
    return ('-' if number < 0 else '') + _display(abs(Fraction(number)))


def _interval(text):
    found = _CLASS_INTERVAL.fullmatch(text)
    if not found:
        raise ValueError('Expected a class interval')
    lower, upper = map(_number, found.groups())
    if lower >= upper:
        raise ValueError('Invalid class boundaries')
    return lower, upper


def _interval_label(bounds):
    return '~'.join(map(_format_number, bounds))


def _rows(notes):
    visible = []
    unit = None
    mode = None
    for raw in notes.splitlines():
        line = compact(raw).rstrip('.。')
        if not line or line in _SHAPES.values() or line in {'상대도수그래프', '상대도수의분포'}:
            continue
        if match := re.fullmatch(rf'(?:줄기단위|계급의크기|계급폭)[:=]({_NUMBER}){_DIMENSION}?', line):
            number = _number(match[1])
            if number <= 0 or unit is not None and unit != number:
                raise ValueError('Conflicting scale')
            unit = number
            continue
        if line.startswith(('계급|', '줄기|', '계급값|')) and not visible:
            if mode is not None:
                raise ValueError('Duplicate table labels')
            mode = line
            continue
        columns = line.split('|')
        if len(columns) < 2 or not columns[0] or not all(columns[1:]):
            raise ValueError('Missing row or series')
        # Preserve boundaries between leaves, including repeated digits.
        visible.append((columns[0], *([part.strip() for part in raw.split('|')[1:]])))
    if not 2 <= len(visible) <= 32:
        raise ValueError('Missing graph rows')
    return visible, unit, mode


def _stem_rows(rows, mode):
    if mode not in {None, '줄기|잎'}:
        raise ValueError('Stem and leaf labels disagree')
    parsed = []
    for row in rows:
        if len(row) != 2 or not re.fullmatch(r'\d{1,3}', row[0]):
            raise ValueError('Invalid stem row')
        if row[1] in {'없음', '없다'}:
            parsed.append((int(row[0]), ()))
            continue
        leaves = re.split(r'[ ,，]+', row[1])
        if not leaves or any(not re.fullmatch(r'\d', leaf) for leaf in leaves):
            raise ValueError('Each leaf must be a separate digit')
        parsed.append((int(row[0]), tuple(sorted(map(int, leaves)))))
    if len({stem for stem, _ in parsed}) != len(parsed) or not any(leaves for _, leaves in parsed):
        raise ValueError('Repeated stems or empty data set')
    return tuple(sorted(parsed))


def _group_label(text):
    result = compact(text)
    if not re.fullmatch(r'[A-Za-z가-힣0-9]{1,18}', result):
        raise ValueError('Invalid series label')
    return result


def _class_data(rows, unit, header, code):
    relative = code == RELATIVE_DISTRIBUTION
    if relative:
        if not header or not header.startswith('계급|'):
            raise ValueError('Need distinct series names from the legend')
        _, *names = header.split('|')
        names = tuple(map(_group_label, names))
        if len(names) != 2 or names[0] == names[1]:
            raise ValueError('Need two different series')
    else:
        if header not in {None, '계급|도수', '계급값|도수'}:
            raise ValueError('Frequency chart labels disagree')
        names = ()
    midpoint = header == '계급값|도수'
    if midpoint and (code != FREQUENCY_POLYGON or unit is None):
        raise ValueError('Need real class bounds or midpoint spacing')

    data = []
    for bound, *values in rows:
        if len(values) != (2 if relative else 1):
            raise ValueError('One value is required per named series and class')
        if midpoint:
            center = _number(bound)
            bounds = center - unit / 2, center + unit / 2
        else:
            bounds = _interval(bound)
        if not relative and any(not re.fullmatch(_COUNT, item.strip()) for item in values):
            raise ValueError('Frequency is a whole number')
        amounts = tuple(_rate(item.strip()) if relative else Fraction(item.strip()) for item in values)
        if any(item < 0 or relative and item > 1 for item in amounts):
            raise ValueError('Invalid chart height')
        data.append((bounds, amounts))
    data.sort()
    width = data[0][0][1] - data[0][0][0]
    if (unit is not None and unit != width or any(upper - lower != width for (lower, upper), _ in data)
            or any(first[0][1] != second[0][0] for first, second in zip(data, data[1:]))):
        raise ValueError('Classes must be adjacent and equal in width')
    if any(sum(series) != 1 if relative else sum(series) <= 0 for series in zip(*(values for _, values in data))):
        raise ValueError('Chart totals disagree')
    return tuple(data), names


def _terms(expression):
    try:
        exact = value(expression)
        if set(exact) - {(1, 0)}:
            raise ValueError('Expected a rational answer')
        return exact.get((1, 0), Fraction(0))
    except (ArithmeticError, SyntaxError, TypeError) as error:
        raise ValueError('Unsupported answer arithmetic') from error


def _answer_value(text, kind):
    if kind in {'classes', 'list', 'series'} and text in {'없음', '없다'}:
        return ()
    if kind == 'name':
        return _group_label(text)
    if kind == 'classes':
        return tuple(sorted(_interval(part) for part in re.split(r'[,;、]', text)))
    if kind == 'class_count':
        bounds, count = text.split(',', 1)
        return _interval(bounds), _answer_value(count, 'number')
    if kind == 'list':
        if not re.fullmatch(r'\d{1,5}(?:[,;、]\d{1,5})*', text):
            raise ValueError('Expected a list of whole numbers')
        return tuple(map(int, re.split(r'[,;、]', text)))
    if kind == 'series':
        return tuple(_rate(part) for part in re.split(r'[,;、]', text))
    cleaned = re.sub(rf'{_DIMENSION}$', '', text)
    if kind == 'percent':
        return _terms(cleaned.removesuffix('%'))
    return _terms(cleaned)


@dataclass(frozen=True)
class VisualStatisticsProblem:
    type_code: str
    signature: tuple
    answer: object
    kind: str
    facts: tuple
    formulas: tuple = ()

    @property
    def key(self):
        return self.type_code, self.signature

    @property
    def instruction(self):
        labels = ', '.join(_PROOF_LABEL.get(label, label) for label, _, _ in self.facts)
        return f'{STATISTICS_VISUAL_TYPES[self.type_code][2]} 식을 쓰거나 “{labels}”에 해당하는 값을 이름과 함께 적어 주세요.'

    unreadable_step = '읽은 줄기·계급·도수를 이름과 함께 적고, 계산이 필요하면 식도 보여 주세요.'

    def is_work(self, text):
        return bool(re.search(r'\d|=|:', text) or self.kind == 'name' and re.fullmatch(r'[가-힣A-Za-z0-9 ]+', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('Statistics step is too long')
        text = _compact(text).strip('.。')
        sides = split_top_level(text, '=:')
        label = sides[0] if len(sides) > 1 else ''
        if fact := next((fact for fact in self.facts if fact[0] == label), None):
            if len(sides) != 2 or _answer_value(sides[1], fact[1]) != fact[2]:
                return False, False, 'visual_statistics_data', '계급과 눈금에 맞는 원본 자료를 다시 확인해 주세요.'
            resolved.add(label)
            return True, False, 'visual_statistics_evidence', '원본과 비교한 값이 맞아요. 구하는 값까지 적어 주세요.'
        if label in {'답', '정답', '전체도수', '도수', '부분도수', '백분율', '비율', '계급', '줄기', '잎', '차', '전체학생수'}:
            sides = sides[1:]
        if not sides:
            raise ValueError('Need a final answer')
        if any(_answer_value(part, self.kind) != self.answer for part in sides):
            return False, False, 'visual_statistics_result', '묻는 범위와 그 범위에 해당하는 자료를 확인해 보세요.'
        keys = {formula_key(part.removesuffix('%'), reduce_fractions=False) for part in sides}
        grounded = all(label in resolved for label, _, _ in self.facts) or any(
            formula_key(formula, reduce_fractions=False) in keys for formula in self.formulas)
        if require_reasoning and not grounded:
            return True, False, 'visual_statistics_reasoning_required', self.instruction
        return True, True, 'visual_statistics_correct', '읽은 자료와 구한 값이 일치해요.'

    def help(self, verification, action):
        if action == 'answer':
            result = (', '.join(_interval_label(bounds) for bounds in self.answer) if self.kind == 'classes' else
                      f'{_interval_label(self.answer[0])}, 도수 {_format_number(self.answer[1])}' if self.kind == 'class_count' else
                      ', '.join(map(str, self.answer)) if self.kind == 'list' else
                      self.answer if self.kind == 'name' else _format_number(self.answer))
            suffix = '%' if self.kind == 'percent' else ''
            return f'{self.instruction} 구하는 답은 {result or "없음"}{suffix}예요.'
        return self.instruction


def _stem_problem(body, rows, scale):
    counts = tuple(len(leaves) for _, leaves in rows)
    labels = tuple(stem for stem, _ in rows)
    _confirm_total(body, sum(counts))
    evidence = ('줄기별잎의개수', 'list', counts)
    formulas = ()
    if match := re.search(r'줄기가(\d{1,3})인잎(?:을)?모두', body):
        stem = int(match[1])
        answer = dict(rows)[stem]
        evidence = (f'줄기{stem}의잎', 'list', answer)
        goal, kind = ('leaves', stem), 'list'
    elif re.search(r'잎이가장많은줄기', body):
        if counts.count(max(counts)) != 1:
            raise ValueError('No unique stem has the most leaves')
        goal, kind, answer = ('largest_stem',), 'number', labels[counts.index(max(counts))]
    elif re.search(r'줄기(?:를)?모두', body):
        goal, kind, answer = ('stems',), 'list', labels
        evidence = ('그림의줄기', 'list', labels)
    elif not _THRESHOLD.search(body) and ('모두몇명' in body or '전체학생수' in body):
        goal, kind, answer = ('total',), 'number', sum(counts)
        formulas = ('+'.join(map(str, counts)),)
    else:
        if scale is None:
            raise ValueError('A numerical stem and leaf key is required')
        samples = tuple((stem * 10 + leaf) * scale / 10 for stem, leaves in rows for leaf in leaves)
        if match := _THRESHOLD.search(body):
            limit = _number(match[1])
            comparator = {'이상': lambda x: x >= limit, '미만': lambda x: x < limit,
                          '보다높은': lambda x: x > limit, '보다큰': lambda x: x > limit,
                          '이하': lambda x: x <= limit}[match[2]]
            chosen = tuple(number for number in samples if comparator(number))
            goal, kind, answer = ('count', match[2], limit), 'number', len(chosen)
            evidence = ('조건에맞는자료', 'series', chosen)
        elif '차' in body and ('가장좋은' in body or '가장큰' in body or '가장낮은' in body):
            low, high = min(samples), max(samples)
            goal, kind, answer = ('range',), 'number', high - low
            evidence = ('최솟값과최댓값', 'series', (low, high))
            formulas = (f'{_format_number(high)}-{_format_number(low)}',)
        else:
            return None
    return VisualStatisticsProblem(STEM_LEAF, (rows, scale, goal), answer, kind, (evidence,), formulas)


def _selected(body, data):
    if match := _REQUEST_INTERVAL.search(body):
        lower, upper = map(_number, match.groups())
    elif match := _THRESHOLD.search(body):
        if match[2] not in {'이상', '미만'}:
            raise ValueError('Whole classes use inclusive lower and exclusive upper bounds')
        number = _number(match[1])
        minimum, maximum = data[0][0][0], data[-1][0][1]
        lower, upper = (number, maximum) if match[2] == '이상' else (minimum, number)
    else:
        raise ValueError('A class boundary is required')
    buckets = [row for row in data if lower <= row[0][0] and row[0][1] <= upper]
    if not buckets or buckets[0][0][0] != lower or buckets[-1][0][1] != upper:
        raise ValueError('The request cuts through a displayed class')
    return buckets


def _frequency_problem(code, body, data):
    source = data
    if match := re.search(rf'계급을({_NUMBER}){_DIMENSION}?부터시작하여계급의크기를({_NUMBER}){_DIMENSION}?로', body):
        lower, width = map(_number, match.groups())
        maximum = data[-1][0][1]
        if lower != data[0][0][0] or width <= 0 or (maximum - lower) / width not in range(1, 33):
            raise ValueError('The regrouping does not cover the original graph')
        regrouped = []
        for index in range(int((maximum - lower) / width)):
            start, end = lower + index * width, lower + (index + 1) * width
            group = [row for row in data if start <= row[0][0] and row[0][1] <= end]
            if not group or group[0][0][0] != start or group[-1][0][1] != end:
                raise ValueError('Cannot split a displayed class')
            regrouped.append(((start, end), (sum(value[0] for _, value in group),)))
        data = tuple(regrouped)

    counts = tuple(row[1][0] for row in data)
    total = sum(counts)
    _confirm_total(body, total)
    facts = (('계급별도수', 'list', counts),)
    formulas = ()
    if '도수가가장큰계급' in body:
        peak = max(counts)
        if counts.count(peak) != 1:
            raise ValueError('No unique most frequent class')
        bounds = data[counts.index(peak)][0]
        if '그계급의도수' in body:
            goal, kind, answer = ('max_count', data), 'class_count', (bounds, peak)
        else:
            goal, kind, answer = ('max', data), 'classes', (bounds,)
    elif '계급의크기' in body:
        width = data[0][0][1] - data[0][0][0]
        lower, upper = map(_format_number, data[0][0])
        goal, kind, answer = ('width',), 'number', width
        facts = (('첫계급경계', 'series', data[0][0]),)
        formulas = (f'{upper}-{lower}',)
    elif match := re.search(r'많이본순서로전체의(\d{1,2})%이내.*몇편이상', body):
        top = total * int(match[1]) / 100
        cumulative = 0
        selected_counts = []
        for bounds, (frequency,) in reversed(data):
            cumulative += frequency
            selected_counts.append(frequency)
            if cumulative >= top:
                break
        if cumulative != top or not 0 < top < total:
            raise ValueError('The requested percentile splits a class')
        goal, kind, answer = ('top_limit', top), 'number', bounds[0]
        facts = (('상위학생수', 'number', top), ('위에서부터계급별도수', 'list', tuple(selected_counts)))
    elif any(token in body for token in ('전체학생수', '모두몇명', '전체도수', '전체는몇명')):
        goal, kind, answer = ('total',), 'number', total
        formulas = ('+'.join(map(_format_number, counts)),)
    else:
        selected = _selected(body, data)
        part = sum(row[1][0] for row in selected)
        subset = tuple(row[0] for row in selected)
        if '%' in body or '백분율' in body:
            rounding = '반올림하여일의자리' in body
            if '반올림' in body and not rounding:
                raise ValueError('Unsupported rounding convention')
            percentage = 100 * part / total
            rounded = int(percentage + Fraction(1, 2)) if rounding else percentage
            goal, kind, answer = ('percent', subset, rounding), 'percent', rounded
            facts = (('부분도수', 'number', part), ('전체도수', 'number', total))
            if not rounding or rounded == percentage:
                formulas = (f'({_format_number(part)}/{_format_number(total)})*100',
                            f'{_format_number(part)}*100/{_format_number(total)}')
        else:
            goal, kind, answer = ('subtotal', subset), 'number', part
            facts = (('선택한계급의도수', 'list', tuple(row[1][0] for row in selected)),)
            if len(selected) > 1:
                formulas = ('+'.join(_format_number(row[1][0]) for row in selected),)
    return VisualStatisticsProblem(code, (source, goal), answer, kind, facts, formulas)


def _relative_problem(body, data, names):
    first, second = names
    group = '|'.join(map(re.escape, names))
    if match := re.search(rf'({group})보다({group})(?:학생)?의상대도수가높은계급', body):
        compared = match.groups()
        if set(compared) != set(names):
            raise ValueError('Groups do not match the verified legend')
        low, high = (names.index(group) for group in compared)
        answer = tuple(bounds for bounds, amounts in data if amounts[high] > amounts[low])
        fact = tuple(amounts[high] - amounts[low] for _, amounts in data)
        goal, kind, facts, formulas = ('larger_classes', compared), 'classes', (('계급별상대도수차', 'series', fact),), ()
    elif match := re.search(rf'^({re.escape(first)}|{re.escape(second)})에서상대도수가가장큰계급의학생수가(\d+)명일때', body):
        name, count = match[1], int(match[2])
        peak = max(amounts[names.index(name)] for _, amounts in data)
        answer = count / peak
        if answer.denominator != 1 or count <= 0:
            raise ValueError('Relative frequency and group size disagree')
        goal, kind = ('population', name, count), 'number'
        facts = (('가장큰상대도수', 'series', (peak,)), ('그계급의학생수', 'number', count))
        formulas = (f'{count}/({_format_number(peak)})', f'{count}/({peak})')
    elif '어느쪽이더높' in body or '어느집단의비율이더높' in body:
        selected = _selected(body, data)
        rates = tuple(sum(column) for column in zip(*(amounts for _, amounts in selected)))
        if rates[0] == rates[1]:
            raise ValueError('The relative frequencies agree')
        answer = names[rates.index(max(rates))]
        goal, kind = ('larger_rate', tuple(bounds for bounds, _ in selected)), 'name'
        facts, formulas = tuple((f'{name}의비율', 'series', (rate,)) for name, rate in zip(names, rates)), ()
    elif '성적이더좋' in body:
        tails = tuple(tuple(sum(amounts[column] for _, amounts in data[index:])
                            for index in range(len(data))) for column in range(2))
        if tails[0] == tails[1]:
            raise ValueError('The distributions agree')
        order = next((index for index in range(2) if all(a >= b for a, b in zip(tails[index], tails[1 - index]))), None)
        if order is None:
            raise ValueError('Neither distribution is consistently higher')
        goal, kind, answer = ('higher_distribution',), 'name', names[order]
        facts = tuple((f'{name}의이상누적상대도수', 'series', tail) for name, tail in zip(names, tails))
        formulas = ()
    else:
        return None
    return VisualStatisticsProblem(RELATIVE_DISTRIBUTION, (data, names, goal), answer, kind, facts, formulas)


def _confirm_total(body, total):
    if any(int(first or second) != total for first, second in _GIVEN_TOTAL.findall(body)):
        raise ValueError('The stated number of students and the chart total disagree')


def prepare_statistics_visual(body, notes=''):
    if (not isinstance(body, str) or not isinstance(notes, str) or len(body) + len(notes) > 3000
            or not _RAW_CUE.search(f'{body}\n{notes}')):
        return None, None
    confirm = '원본에서 그림의 종류와 각 행·계급·눈금에 해당하는 수를 확인해 주세요.'
    try:
        prompt, conditions = _compact(body), _compact(notes)
    except ValueError:
        return None, confirm
    kinds = _chart_kind(prompt) | _chart_kind(conditions)
    if not kinds:
        return None, None
    if _DRAWING.search(prompt):
        return None, None
    if len(_PART.findall(prompt)) > 1:
        return None, '그림으로 답할 소문항 하나를 골라 주세요.'
    if len(kinds) != 1 or not notes.strip() or _UNCERTAIN.search(prompt + conditions):
        return None, confirm
    code, = kinds
    try:
        rows, unit, header = _rows(notes)
        if code == STEM_LEAF:
            problem = _stem_problem(prompt, _stem_rows(rows, header), unit)
        else:
            data, names = _class_data(rows, unit, header, code)
            problem = _relative_problem(prompt, data, names) if code == RELATIVE_DISTRIBUTION else _frequency_problem(code, prompt, data)
        if problem:
            return problem, None
    except (ArithmeticError, KeyError, ValueError):
        pass
    return None, STATISTICS_VISUAL_TYPES[code][2] + ' 원본에 표시된 범위와 수를 확인해 주세요.'


def read_statistics_visual(text):
    if not isinstance(text, str):
        return None
    body, _, notes = text.partition(VISUAL_CONDITIONS_HEADING)
    if not notes and '\n' in body:
        body, notes = body.split('\n', 1)
    return prepare_statistics_visual(body.strip(), notes.strip())[0]


def matches_statistics_visual_answer(problem, answer):
    if not isinstance(answer, str):
        return False
    try:
        first = re.split(r'\$\s*(?:/{2}|\([가-힣])', answer, maxsplit=1)[0]
        return _answer_value(_compact(first).strip('.。,，'), problem.kind) == problem.answer
    except (ArithmeticError, ValueError):
        return False

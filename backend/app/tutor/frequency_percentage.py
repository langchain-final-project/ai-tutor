"""한 계급표에서 경계가 확인된 구간의 백분율을 검증한다."""

from dataclasses import dataclass
from fractions import Fraction
from html.parser import HTMLParser
import re

from .frequency_problem import division_terms
from .step_verifier import _ExpressionIssue, expression_value, normalize_math_text
from .visual_context import VISUAL_CONDITIONS_HEADING


FREQUENCY_PERCENTAGE_TYPE = '7208011'
FREQUENCY_PERCENTAGE_STATUS = 'frequency_percentage'
_NUMBER = r'[0-9]{1,6}(?:\.[0-9]{1,4})?'
_COUNT = r'[0-9]{1,6}'
_UNIT = r'kg|cm|mm|m|초|분|시간|점|회|개|살'
_INTERVAL = re.compile(
    rf'(?P<lower>{_NUMBER}|\?)(?P<unit1>{_UNIT})?(?:(?:이상)?[~–-]|이상)'
    rf'(?P<upper>{_NUMBER})(?P<unit2>{_UNIT})?(?:미만)?'
)
_BOUND = rf'({_NUMBER})({_UNIT})?'
_ASK = re.compile(
    rf'(?:(?:몸무게|키|통학시간|기록|점수|계급)(?:가|이|은|는)|표를보고|표에서)'
    rf'(?:{_BOUND}이상(?:{_BOUND}미만)?|{_BOUND}미만)인학생(?:이|은)'
    r'전체(?:학생)?의몇%(?:인가|인지구(?:하여라|하시오|하세요))[?？.。]?\Z'
)
_TABLE = re.compile(r'<table\b[^>]*>.*?</table\s*>', re.S | re.I)
_LATEX = re.compile(r'\\begin\{(tabular|array)\}\{[^{}]*\}(.*?)\\end\{\1\}', re.S)
_LATEX_BOUNDARY = re.compile(r'\\(?:begin|end)\{(?:array|tabular)\}')
_HEADER = re.compile(rf'(몸무게|키|통학시간|봉사활동시간|기록|점수|계급)\(({_UNIT})\)')
_TOPIC = re.compile(r'도수\s*분포표')
_PLAIN_ROW = re.compile(
    rf'^\s*(?:\||(?:\$|\\\(|\\\[)?\s*(?:{_NUMBER}|\?)(?:\s*(?:{_UNIT}))?\s*(?:이상\s*)?(?:[~∼～–−-]|\\sim)|'
    rf'{_NUMBER}(?:\s*(?:{_UNIT}))?\s*이상\s*{_NUMBER}(?:\s*(?:{_UNIT}))?\s*(?:미만)?\s*[:：\t]|'
    r'(?:합계|(?:몸무게|키|통학\s*시간|기록|점수|계급)\s*\([^()]+\))\s*[:：])'
)
_PERCENT = re.compile(rf'(?:답[:=]?)?({_NUMBER}|{_COUNT}/{_COUNT}|\({_COUNT}/{_COUNT}\))%')
_RANGE_STEP = re.compile(r'(?:구간|계급|해당구간|선택한계급)[:=](.+)')
_STEP_LABEL = re.compile(r'(구간도수|해당도수|해당학생수|부분도수|합계|전체도수|전체학생수|백분율|비율|답|x|[A-Z□])[:=](.+)')
_PERCENT_FACTOR = re.compile(r'\*100(?![\d.])|(?<![\d.])100\*')
_STATED_TOTAL = re.compile(
    rf'학생(?:들)?({_COUNT})명(?:의|을|이|에대)|(?:전체학생(?:의?수)?|학생전체|전체도수|도수의(?:합계|총합))'
    rf'(?:는|은|가|이|[:=])({_COUNT})(?![\d.%])(?:명|개)?'
)
_FORMAT_PROMPT = '원본 표의 각 행을 “50~60: A”처럼 적고, 마지막 줄에 “합계: …”를 적어 주세요.'


def _compact(text):
    text = re.sub(r'\\(?:mathrm|text)\{~?([^{}]+)\}', r'\1', text)
    text = re.sub(r'\^\{(이상|미만)\}', r'\1', text)
    text = normalize_math_text(text).replace(r'\%', '%').replace(r'\sim', '~')
    text = text.translate(str.maketrans('∼～：，％', '~~:,%')).replace(r'\square', '□')
    if re.search(r'\d\s+\d', text):
        raise ValueError('Adjacent numbers require a separator')
    return re.sub(r'\s+', '', text)


class _Rows(HTMLParser):
    """두 열로 내보낸 표의 셀을 읽고 병합된 행과 중첩 구조를 보류한다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.rows = []
        self.cell = None
        self.widths = []

    def handle_starttag(self, tag, attrs):
        parent = self.stack[-1] if self.stack else None
        parents = {
            'table': {None}, 'caption': {'table'}, 'thead': {'table'}, 'tbody': {'table'},
            'tfoot': {'table'}, 'tr': {'table', 'thead', 'tbody', 'tfoot'}, 'td': {'tr'}, 'th': {'tr'},
        }
        if parent not in parents.get(tag, set()):
            raise ValueError('Unsupported table structure')
        self.stack.append(tag)
        if tag == 'tr':
            self.rows.append([])
            self.widths.append([])
        if tag in {'td', 'th'}:
            attrs = dict(attrs)
            width = attrs.get('colspan', '1')
            if attrs.get('rowspan', '1') != '1' or width not in {str(n) for n in range(1, 17)}:
                raise ValueError('Unsupported table span')
            self.cell = []
            self.widths[-1].append(width)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError('Unpaired table tags')
        if tag in {'td', 'th'}:
            self.rows[-1].append(''.join(self.cell))
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        elif data.strip() and self.stack[-1:] != ['caption']:
            raise ValueError('Unexpected text outside a cell')

    def read(self, text):
        self.feed(text)
        self.close()
        if self.stack or not self.rows or any(width != self.widths[0] for width in self.widths):
            raise ValueError('Unclosed or uneven table')
        return self.rows


@dataclass(frozen=True)
class FrequencyRow:
    lower: Fraction | None
    upper: Fraction
    count: int | str

    @property
    def interval(self):
        lower = '?' if self.lower is None else _display(self.lower)
        return f'{lower}~{_display(self.upper)}'


def _display(value):
    if value.denominator == 1:
        return str(value.numerator)
    for places in range(1, 9):
        scaled = value * 10 ** places
        if scaled.denominator == 1:
            digits = str(scaled.numerator).zfill(places + 1)
            return f'{digits[:-places]}.{digits[-places:]}'
    return str(value)


def _freq(value):
    if re.fullmatch(rf'{_COUNT}(?:명|개)?', value):
        return int(value.removesuffix('명').removesuffix('개'))
    if value in {'', '?', '□'} or re.fullmatch(r'[A-Z]', value):
        return '□' if value in {'', '?', '□'} else value
    raise ValueError('Invalid frequency cell')


def _row(interval, value, unit):
    match = _INTERVAL.fullmatch(interval)
    if not match or any(suffix and suffix != unit for suffix in (match['unit1'], match['unit2'])):
        raise ValueError('Invalid class interval')
    lower = None if match['lower'] == '?' else Fraction(match['lower'])
    return FrequencyRow(lower, Fraction(match['upper']), _freq(value))


def _cells(text):
    """Plain two-column confirmation or a bank's original HTML table."""
    if text.lstrip().lower().startswith('<table'):
        return _Rows().read(text)
    pairs = []
    for line in text.splitlines():
        line = line.lstrip().rstrip(' \r')
        if not line or re.fullmatch(r'[-| :\t]+', line):
            continue
        if line.startswith('|') or line.count('|') > 1:
            line = line.strip().removeprefix('|').removesuffix('|')
        pairs.append(re.split(r'[:：|\t]', line, maxsplit=1))
    return pairs


def _ask(text):
    compact = _compact(text)
    ask = _ASK.search(compact)
    if (not ask or '도수분포표' not in compact or compact.count('도수분포표') != 1
            or re.search(r'몇%|[?？]|(?:비율|백분율)을구', compact[:ask.start()])):
        return None
    lower, unit1, upper, unit2, only_upper, unit3 = ask.groups()
    units = {unit for unit in (unit1, unit2, unit3) if unit}
    if len(units) != 1:
        return None
    lower = Fraction(lower) if lower is not None else None
    upper = Fraction(upper or only_upper) if upper or only_upper else None
    if lower is not None and upper is not None and lower >= upper:
        return None
    return lower, upper, units.pop()


@dataclass(frozen=True)
class FrequencyTablePercentage:
    type_code = FREQUENCY_PERCENTAGE_TYPE
    lower: Fraction | None
    upper: Fraction | None
    unit: str
    rows: tuple[FrequencyRow, ...]
    total: int
    selected: tuple[FrequencyRow, ...]

    @property
    def blank(self):
        return next((row.count for row in self.rows if isinstance(row.count, str)), None)

    @property
    def missing_count(self):
        return self.total - sum(row.count for row in self.rows if isinstance(row.count, int))

    @property
    def subtotal(self):
        return sum(row.count if isinstance(row.count, int) else self.missing_count for row in self.selected)

    @property
    def answer(self):
        return Fraction(100 * self.subtotal, self.total)

    @property
    def key(self):
        return self.type_code, self.lower, self.upper, self.unit, self.total, (
            self.rows[0].lower if self.rows[0] in self.selected else None
        ), tuple(
            (row.upper, row.count if isinstance(row.count, int) else self.missing_count) for row in self.rows
        )

    @property
    def recommendation_text(self):
        lower = f'{_display(self.lower)}{self.unit} 이상 ' if self.lower is not None else ''
        upper = f'{_display(self.upper)}{self.unit} 미만' if self.upper is not None else ''
        rows = '\n'.join(f'{row.interval}: {row.count}' for row in self.rows)
        return (f'다음 도수분포표를 보고 {lower}{upper}인 학생은 전체의 몇 %인지 구하여라.\n'
                f'{rows}\n합계: {self.total}')

    @property
    def instruction(self):
        return '표에서 해당 구간의 도수를 확인하고, 전체 도수에 대한 백분율을 적어 보세요.'

    def matches_answer(self, text):
        try:
            match = _PERCENT.fullmatch(_compact(text).removesuffix(r'\\'))
            return bool(match and _number(match[1]) == self.answer)
        except ValueError:
            return False

    def is_work(self, text):
        try:
            value = _compact(text)
            return bool(_RANGE_STEP.fullmatch(value) or _STEP_LABEL.fullmatch(value)
                        or _PERCENT.fullmatch(value) or re.fullmatch(r'[.0-9()*/+=%\-]+', value))
        except ValueError:
            return False

    def has_reasoning(self, steps):
        for row in steps:
            if row['judgement'] != 'correct':
                continue
            if row['reason_code'] in {'frequency_range_verified', 'frequency_subtotal_verified'}:
                return True
            try:
                for part in re.split(r'[:=]', _compact(row['text']).removesuffix('%')):
                    calculation = re.sub(r'^100\*|\*100$', '', part)
                    if terms := division_terms(calculation):
                        if tuple(self._value(term) for term in terms) == (self.subtotal, self.total):
                            return True
            except ValueError:
                continue
        return False

    def check_step(self, text):
        try:
            value = _compact(text)
            if match := _RANGE_STEP.fullmatch(value):
                intervals = [self._step_bounds(interval) for interval in match[1].split(',')]
                expected = {(row.lower, row.upper) for row in self.selected}
                matches = len(intervals) == len(expected) and set(intervals) == expected
                return _step(matches, False, 'range', '선택한 계급이 물음의 범위와')
            if match := _STEP_LABEL.fullmatch(value):
                label, rhs = match.groups()
                if label in ('백분율', '비율', '답', 'x'):
                    percent = label != '비율' or rhs.endswith('%') or bool(_PERCENT_FACTOR.search(rhs))
                    expected = self.answer if percent else self.answer / 100
                    return _step(self._value(rhs.removesuffix('%')) == expected, percent, 'percentage' if percent else 'ratio',
                                 '백분율 계산과' if percent else '전체에 대한 비율과')
                if label in ('합계', '전체도수', '전체학생수'):
                    return _step(self._value(rhs.removesuffix('명')) == self.total, False, 'total', '표의 전체 도수와')
                if label == self.blank:
                    return _step(_number(rhs.removesuffix('명')) == self.missing_count, False, 'blank', '합계에서 구한 빈칸의 도수와')
                if label not in ('구간도수', '해당도수', '해당학생수', '부분도수'):
                    raise ValueError('Unrecognized label')
                return _step(self._value(rhs.removesuffix('명')) == self.subtotal, False, 'subtotal', '해당 계급의 도수 합과')
            if match := _PERCENT.fullmatch(value):
                return _step(_number(match[1]) == self.answer, True, 'percentage', '백분율 계산과')
            if '=' in value:
                return self._check_calculation(value)
        except _ExpressionIssue:
            raise
        except ValueError:
            pass
        blank = self.blank or '□'
        raise _ExpressionIssue('frequency_step_notation', f'“구간=시작값~끝값”, “{blank}=…” 또는 “구간도수=…”처럼 뜻을 적어 주세요. 마지막 답에는 %를 붙여 주세요.')

    def _step_bounds(self, text):
        row = _row(text, '0', self.unit)
        return row.lower, row.upper

    def _value(self, text):
        if self.blank:
            text = text.replace(self.blank, f'({self.missing_count})')
        return _number(text)

    def _check_calculation(self, text):
        left, right = text.split('=', 1)
        shown_as_percent = _PERCENT_FACTOR.search(left)
        if right.endswith('%') or ('/' in left and shown_as_percent):
            expected = self.answer if shown_as_percent else self.answer / 100
            correct = _number(right.removesuffix('%')) == self.answer and self._value(left) == expected
            return _step(correct, True, 'percentage', '백분율 계산과')
        if '/' in left:
            return _step(self._value(left) == _number(right) == self.answer / 100,
                         False, 'ratio', '전체에 대한 비율과')
        if self.blank and left.startswith(f'{self.total}-'):
            return _step(_number(left) == _number(right) == self.missing_count, False, 'blank', '빈칸 도수 계산과')
        return _step(self._value(left) == _number(right) == self.subtotal, False, 'subtotal', '해당 계급의 도수 합과')

    def help(self, verification, action):
        if action == 'answer':
            blank = f'합계에서 이미 적힌 도수를 빼면 {self.blank}={self.missing_count}이에요. ' if self.blank else ''
            intervals = ', '.join(row.interval for row in self.selected)
            return (f'{blank}{intervals} 계급의 도수 합은 {self.subtotal}이고, 전체 도수는 {self.total}이에요. '
                    f'{self.subtotal} ÷ {self.total} × 100을 계산하면 {_display(self.answer)}%예요.')
        prefix = verification['valid_prefix_until_step_id']
        confirmed = set()
        first_error = None
        for step in verification['steps']:
            if step['step_id'] == verification['first_error_step_id']:
                first_error = step['reason_code'].removeprefix('frequency_').removesuffix('_mismatch')
            if step['judgement'] == 'correct' and prefix:
                confirmed.add(step['reason_code'].removeprefix('frequency_').removesuffix('_verified'))
            if step['step_id'] == prefix:
                prefix = None
        needs_blank = any(isinstance(row.count, str) for row in self.selected)
        next_step = first_error or next((stage for stage in ('range', 'blank', 'subtotal', 'percentage')
                                         if stage not in confirmed and (stage != 'blank' or needs_blank)), 'percentage')
        bounds = '“이상”과 “미만”' if self.lower is not None and self.upper is not None else (
            '“이상”' if self.lower is not None else '“미만”'
        )
        message = {
            'range': f'물음에서 {bounds}을 보고 범위에 포함되는 계급의 행을 적어 볼까요?',
            'blank': '표의 합계에서 빈칸 빼고 적혀 있는 도수를 모두 빼면 어느 도수가 남을까요?',
            'subtotal': '고른 계급의 도수를 더해 보세요. 다른 범위에 있는 행을 넣지 않았는지 확인해 볼까요?',
            'total': '문제는 학생 전체를 기준으로 물어요. 표의 합계에 적힌 도수를 확인해 볼까요?',
            'ratio': '고른 계급의 도수 합을 분자로, 표의 전체 도수를 분모로 놓아 보세요.',
            'percentage': '고른 계급의 도수 합을 전체 도수로 나누고, 백분율로 바꾸는 계산을 확인해 볼까요?',
        }[next_step]
        if action == 'scaffold' and next_step == 'percentage':
            numerator = str(self.subtotal) if 'subtotal' in confirmed else '고른 계급의 도수 합'
            message = f'({numerator} ÷ {self.total}) × 100을 적고 계산해 보세요.'
        return f'앞 줄까지 맞아요. {message}' if first_error and confirmed else message


def _number(text):
    _, number = expression_value(text, '')
    return number


def _step(correct, complete, code, context):
    return (correct, complete and correct, f'frequency_{code}_{"verified" if correct else "mismatch"}',
            f'{context} 일치해요.' if correct else f'{context} 다른 값이 나왔어요.')


def _assemble(question, pairs, *, partial=False):
    lower, upper, unit = question
    rows, total = [], None
    for index, pair in enumerate(pairs):
        left, right = map(_compact, pair)
        if index == 0 and (header := _HEADER.fullmatch(left)):
            if header[2] != unit or right not in {'학생수(명)', '도수(명)', '도수', '학생수'}:
                raise ValueError('Conflicting table header')
            continue
        if total is not None:
            raise ValueError('Unexpected row after total')
        if left == '합계':
            total = _freq(right)
            continue
        rows.append(_row(left, right, unit))
    if len(rows) < 2 or len(rows) > 20 or not isinstance(total, int) or not total:
        raise ValueError('Frequency table needs at least two rows and a positive total')
    if any(row.lower is None and (lower is None or row.upper > lower) for row in rows):
        raise ValueError('Unconfirmed boundary may change selected intervals')
    if any(row.lower is not None and row.lower >= row.upper for row in rows):
        raise ValueError('Invalid interval order')
    if any(previous.upper >= row.upper or row.lower is not None and previous.upper != row.lower
           for previous, row in zip(rows, rows[1:])):
        raise ValueError('Frequency intervals need adjacent ordered boundaries')
    boundaries = {rows[0].lower, *(row.upper for row in rows)}
    if any(bound is not None and bound not in boundaries for bound in (lower, upper)):
        raise ValueError('A requested boundary cuts a row or falls outside the table')
    selected = tuple(row for row in rows if (lower is None or row.upper > lower) and (upper is None or row.upper <= upper))
    if not selected or any(row.lower is None for row in selected):
        raise ValueError('No fully confirmed interval matches the question')
    blank_count = sum(isinstance(row.count, str) for row in rows)
    known_total = sum(row.count for row in rows if isinstance(row.count, int))
    if (blank_count > 1 or known_total > total or partial and blank_count
            or not partial and not blank_count and known_total != total):
        raise ValueError('The row counts and total do not determine a single blank')
    return FrequencyTablePercentage(lower, upper, unit, tuple(rows), total, selected)


def _source_agrees(stem, problem, pairs, *, latex=False):
    stem = _compact(stem)
    if re.search(r'학생[0-9]+(?:\.[0-9]+)?%명', stem):
        return False
    if any(int(pupils or total) != problem.total for pupils, total in _STATED_TOTAL.findall(stem)):
        return False
    by_upper = {row.upper: row for row in problem.rows}
    for pair in pairs:
        if len(pair) != 2:
            if latex:
                continue
            return False
        try:
            left, right = map(_compact, pair)
            if left == '합계':
                if _freq(right) != problem.total:
                    return False
            elif header := _HEADER.fullmatch(left):
                if header[2] != problem.unit:
                    return False
            elif _INTERVAL.fullmatch(left):
                claimed = _row(left, right, problem.unit)
                confirmed = by_upper.get(claimed.upper)
                if (confirmed is None or isinstance(claimed.count, int) and claimed.count != confirmed.count
                        or isinstance(claimed.count, str) and isinstance(confirmed.count, str)
                        and claimed.count != confirmed.count and '□' not in {claimed.count, confirmed.count}
                        or confirmed.lower is not None and claimed.lower is not None and claimed.lower != confirmed.lower):
                    return False
        except ValueError:
            if not latex:
                return False
    return True


def _table_parts(text):
    matches = list(_TABLE.finditer(text))
    if len(matches) == 1:
        match, = matches
        return (text[:match.start()] + text[match.end():]).strip(), _cells(match[0]), False
    if len(matches) > 1 or '<table' in text.lower():
        raise ValueError('Exactly one table is supported')
    if match := _LATEX.search(text):
        if _LATEX.search(text, match.end()):
            raise ValueError('Exactly one table is supported')
        rows = match[2].replace(r'\hline', '').split(r'\\')
        return (text[:match.start()] + text[match.end():]).strip(), [row.split('&') for row in rows if row.strip()], True
    if _LATEX_BOUNDARY.search(text):
        raise ValueError('Unclosed frequency table')
    lines = text.splitlines()
    first_row = next((index for index, line in enumerate(lines) if _PLAIN_ROW.match(line)), len(lines))
    return '\n'.join(lines[:first_row]), _cells('\n'.join(lines[first_row:])), False


def confirmed_class_count(notes, lower, upper, rate):
    """학생이 선택한 [표]에서 시간과 도수가 명시된 계급 하나만 사용한다."""
    if not notes.startswith('[표]\n'):
        return None
    try:
        pairs = _cells(notes[4:].strip())
        if not 2 <= len(pairs) <= 22:
            return None
        header, frequency = map(_compact, pairs[0])
        if header not in {'기록(초)', '계급(초)'} or frequency not in {'도수(명)', '학생수(명)'}:
            return None
        count = total = previous = None
        known = 0
        blanks = False
        for pair in pairs[1:]:
            interval, cell = map(_compact, pair)
            if total is not None or cell.endswith('개'):
                return None
            if interval == '합계':
                total = _freq(cell)
                continue
            row = _row(interval, cell, '초')
            if (row.lower is None or row.lower >= row.upper
                    or previous is not None and previous != row.lower):
                return None
            previous = row.upper
            if isinstance(row.count, int):
                known += row.count
                if (row.lower, row.upper) == (lower, upper):
                    count = row.count
            else:
                blanks = True
        if not count or count > 9999 or (count * 100) % rate:
            return None
        inferred = count * 100 // rate
        if isinstance(total, int) and total != inferred or known > inferred:
            return None
        if total is not None and not blanks and known != inferred:
            return None
        return count
    except ValueError:
        return None


def source_frequency_counts(text, lower, upper, *, unit):
    """선택한 행에 적힌 도수만 비교한다. 빈 칸은 학생이 원본에서 확인할 수 있다."""
    counts = set()
    while text:
        text, pairs, _ = _table_parts(text)
        if not pairs:
            break
        for pair in pairs:
            # 잘못 붙은 숫자가 선택한 계급의 범위를 지워 버리지 않도록 분리한다.
            interval = _compact(re.sub(r'(?<=\d)\s+(?=\d)', ';', pair[0]))
            bounds = _INTERVAL.match(interval)
            if (not bounds or bounds['lower'] == '?' or
                    (Fraction(bounds['lower']), Fraction(bounds['upper'])) != (lower, upper)):
                continue
            if len(pair) != 2 or bounds.end() != len(interval):
                raise ValueError('Malformed selected frequency row')
            value = _compact(pair[1])
            if value in {'판독불가', '[판독불가]'}:
                value = ''
            if value.startswith('+') and value[1:].removesuffix('명').isdigit():
                value = value[1:]
            if isinstance(count := _row(interval, value, unit).count, int):
                counts.add(count)
    return counts


def read_frequency_percentage(text):
    """입력받은 두 열과 하나의 백분율 물음에서만 표 전체를 읽는다."""
    if len(text) > 10000 or not _TOPIC.search(text) or VISUAL_CONDITIONS_HEADING in text:
        return None
    try:
        stem, pairs, _ = _table_parts(text.split('①', 1)[0].strip())
        if question := _ask(stem):
            problem = _assemble(question, pairs)
            if _source_agrees(stem, problem, pairs):
                return problem
    except ValueError:
        pass
    return None


def prepare_frequency_percentage_photo(stem, notes):
    """사진 표에서는 학생이 확인한 행만 사용하며 필요한 범위가 없으면 확인을 요청한다."""
    try:
        question_text, original, latex = _table_parts(stem.split('①', 1)[0].strip())
        question = _ask(question_text)
    except ValueError:
        # 표를 읽지 못해도 확인할 물음이 선명하다면 모델 풀이로 넘기지 않는다.
        without_table = _TABLE.sub('', stem.split('①', 1)[0]).strip()
        try:
            if _ask(without_table):
                return None, '본문 표를 읽기 어려워요. 원본에서 계급, 도수와 합계를 대조한 뒤 본문의 표도 수정해 주세요.'
        except ValueError:
            pass
        return None, None
    if question is None:
        return None, None
    try:
        pairs = _cells(notes)
        if pairs and all(_compact(pair[0]) != '합계' for pair in pairs):
            return None, '확인한 표의 합계를 마지막 줄에 “합계: …”로 적어 주세요.'
        problem = _assemble(question, pairs)
    except ValueError:
        return None, _FORMAT_PROMPT
    if not _source_agrees(question_text, problem, original, latex=latex):
        return None, '본문 표와 확인란의 값이 달라요. 원본에서 계급 범위, 도수와 합계를 다시 확인해 주세요.'
    return problem, None

"""Ground proportional formulas in a known situation or in verified table entries."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .formula_text import split_top_level, unwrap_parentheses
from .graph_drawing import _VALUE, _compact
from .step_verifier import MAX_TEXT, expression_value

DIRECT_PROPORTION, INVERSE_PROPORTION = '7104024', '7104038'
PROPORTION_CONTEXT_TYPES = {
    DIRECT_PROPORTION: ((1, 1, '04'), '상황과 표에서 정비례 관계식 세우기',
                        'x가 0이 아닌 곳에서 y를 x로 나눈 값이 일정한지 확인해 보세요.'),
    INVERSE_PROPORTION: ((1, 1, '04'), '상황과 표에서 반비례 관계식 세우기',
                         'x와 y를 곱한 값이 일정한지 확인해 보세요.'),
}
_FORMULA_TASK = re.compile(r'(?:관계식(?:을|를)(?:각각)?구|관계(?:를|는)식으로나타내|관계를말하고식으로나타내)')
_PROPORTION_TASK = re.compile(r'(?:정비례인지반비례인지|정비례와반비례|두변수사이의관계|x와y(?:사이)?의관계를말)')
_CONTEXT_ASK = re.compile(
    r'(?:(?:두변수사이의관계|x와y(?:사이)?의관계)(?:를말하고|가정비례인지반비례인지말하고),?)?'
    r'(?:x와y(?:사이)?의)?관계식(?:을|를)구(?:하여라|하시오|하세요|해줘)'
)
_DIRECT_SPEED = re.compile(
    rf'(?:시속(?P<km>{_VALUE})km|분속(?P<m>{_VALUE})m)로달리는[^.]*?가'
    r'x(?P<time>시간|분)동안달린거리를y(?P<distance>km|m)(?:라고한다|라한다)'
)
_INVERSE_SPEED = re.compile(
    rf'(?P<total>{_VALUE})(?P<distance>km|m)를일정한속력으로이동하는데걸린시간을x(?P<time>시간|분)'
    r',속력을(?P<rate>시속|분속)y(?P=distance)(?:라고한다|라한다)'
)
_INVERSE_AREA = re.compile(
    rf'넓이가(?P<area>{_VALUE})(?P<unit>cm|m)(?:\^?2|²)로일정한직사각형의'
    r'가로를x(?P=unit),세로를y(?P=unit)(?:라고한다|라한다)'
)
_PAIR = rf'\(({_VALUE}),({_VALUE}|□|\?)\)'
_PAIRS = re.compile(rf'{_PAIR}(?:,{_PAIR}){{1,7}}')
_INLINE_ROWS = re.compile(rf'\(x,y\)=({_PAIR}(?:,{_PAIR}){{1,7}})')
_TABLE_FIELD = '좌표자료:'
_ANSWER_PREFIX = re.compile(r'^(?:답|정답|관계식|관계)(?:은|는)?[:=]')
_LABEL = re.compile(r'(정비례|반비례)(?:한다|이다|입니다|예요)?')
_MISSING_VALUE = re.compile(rf'x=({_VALUE})(?:일때,?|,)y=(.+)')
_MEASURES = {'속력': ('거리', '속력', '시간'), '넓이': ('넓이', '가로', '세로')}
_TABLE_LINE = re.compile(r'^좌표\s*자료\s*[:：]')


def _number(text):
    return expression_value(text, '')[1]


def _sections(text):
    prompt, rows = [], []
    for line in text.splitlines():
        if line := line.strip():
            (rows if _TABLE_LINE.match(line) else prompt).append(line)
    return ' '.join(prompt), rows


def _table_problem(text, raw):
    if not _PAIRS.fullmatch(raw):
        return None
    rows = sorted(((_number(x), None if y in ('□', '?') else _number(y)) for x, y in re.findall(_PAIR, raw)),
                  key=lambda row: row[0])
    if len({x for x, _ in rows}) != len(rows):
        return None
    known = tuple((x, y) for x, y in rows if y is not None)
    if sum(bool(x) for x, _ in known) < 2:
        return None
    ratios = {y / x for x, y in known if x}
    products = {x * y for x, y in known}
    direct = len(ratios) == 1 and 0 not in ratios and all(x or not y for x, y in known)
    inverse = len(products) == 1 and 0 not in products and all(x for x, _ in rows)
    if direct == inverse:
        return None
    constant, = ratios if direct else products
    missing = tuple(x for x, y in rows if y is None)
    if ('표의빈칸' in _compact(text)) != bool(missing):
        return None
    return ProportionContext(text, constant, direct, known, missing)


def _context_problem(text, statement):
    if match := _DIRECT_SPEED.fullmatch(statement):
        if match['km'] and (match['time'], match['distance']) == ('시간', 'km'):
            return ProportionContext(text, _number(match['km']), True, measure='속력')
        if match['m'] and (match['time'], match['distance']) == ('분', 'm'):
            return ProportionContext(text, _number(match['m']), True, measure='속력')
    if match := _INVERSE_SPEED.fullmatch(statement):
        if (match['distance'], match['time'], match['rate']) in {('km', '시간', '시속'), ('m', '분', '분속')}:
            return ProportionContext(text, _number(match['total']), False, measure='속력')
    if match := _INVERSE_AREA.fullmatch(statement):
        return ProportionContext(text, _number(match['area']), False, measure='넓이')
    return None


@dataclass(frozen=True)
class ProportionContext:
    source_text: str
    constant: Fraction
    direct: bool
    known: tuple[tuple[Fraction, Fraction], ...] = ()
    missing: tuple[Fraction, ...] = ()
    measure: str = ''

    @property
    def type_code(self):
        return DIRECT_PROPORTION if self.direct else INVERSE_PROPORTION

    @property
    def key(self):
        return self.type_code, self.constant, self.known, self.missing, self.measure

    @property
    def label(self):
        return '정비례' if self.direct else '반비례'

    @property
    def instruction(self):
        return PROPORTION_CONTEXT_TYPES[self.type_code][2]

    @property
    def unreadable_step(self):
        if self.measure:
            return '상황에서 성립하는 양의 관계와 y에 대한 식을 각각 적어 주세요.'
        return '표의 두 쌍으로 y÷x 또는 x×y를 계산한 줄과 y에 대한 식을 적어 주세요.'

    def is_work(self, text):
        return bool(re.search(r'[=×÷*/]|[정반]비례', text))

    def _failure(self, detail, message=None):
        return False, False, f'proportion_{detail}', message or self.instruction

    def _finish(self, resolved, require_reasoning):
        if 'formula' not in resolved:
            return True, False, 'proportion_progress', self.unreadable_step
        if any(('missing', x) not in resolved for x in self.missing):
            return True, False, 'proportion_table_incomplete', '표의 빈칸을 x값과 함께 적어 주세요.'
        if require_reasoning and ('measure' not in resolved if self.measure else
                                  sum(('row', x) in resolved for x, _ in self.known) < 2):
            return True, False, 'proportion_reason_needed', self.unreadable_step
        return True, True, 'proportion_complete', '두 양의 관계와 관계식을 확인했어요.'

    def _formula_matches(self, expression):
        if self.direct:
            return expression_value(expression, 'x') == (self.constant, 0)
        parts = split_top_level(unwrap_parentheses(expression), '/')
        if len(parts) != 2:
            return False
        numerator, denominator = parts
        coefficient, intercept = expression_value(denominator, 'x')
        return bool(coefficient and not intercept and _number(numerator) / coefficient == self.constant)

    def _calculate_table_rows(self, parts, resolved):
        operation = '/' if self.direct else '*'
        if parts[0] in {'y/x', 'xy', 'x*y', 'yx', 'y*x'}:
            if (parts[0] == 'y/x') != self.direct:
                return False
            parts = parts[1:]
        pairs = set()
        for index, expression in enumerate(parts):
            if _number(expression) != self.constant:
                return False
            split = split_top_level(unwrap_parentheses(expression), operation)
            if len(split) != 2:
                continue
            first, second = map(_number, split)
            given = (second, first) if self.direct else (first, second)
            if not self.direct and given not in self.known:
                given = given[::-1]
            if given in self.known and given[0]:
                pairs.add(given[0])
            elif index != len(parts) - 1:
                return False
        if not pairs:
            return False
        resolved.update(('row', x) for x in pairs)
        return True

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _ANSWER_PREFIX.sub('', _compact(text))
        if label := _LABEL.fullmatch(raw):
            return self._finish(resolved, require_reasoning) if label[1] == self.label else self._failure('relation')
        if match := _MISSING_VALUE.fullmatch(raw):
            x, values = _number(match[1]), match[2].split('=')
            rows = dict(self.known)
            if x not in rows and x not in self.missing:
                return self._failure('table_row', '표에 나오는 x값을 확인해 보세요.')
            expected = rows[x] if x in rows else self.constant * x if self.direct else self.constant / x
            if any(_number(value) != expected for value in values):
                return self._failure('table_value', '관계식에 이 x값을 대입해 y값을 다시 구해 보세요.')
            if x in self.missing:
                resolved.add(('missing', x))
            return self._finish(resolved, require_reasoning)
        if raw.startswith('y='):
            if not all(self._formula_matches(part) for part in raw[2:].split('=')):
                return self._failure('formula', '두 양이 어떻게 변하는지 확인하고 y에 대한 식을 다시 적어 보세요.')
            resolved.add('formula')
            return self._finish(resolved, require_reasoning)
        if self.measure:
            result, first, second = _MEASURES[self.measure]
            if raw in {f'{result}={first}*{second}', f'{result}={second}*{first}'}:
                resolved.add('measure')
                return self._finish(resolved, require_reasoning)
            if not self.direct and re.match(r'^(?:x\*?y|y\*?x)=', raw):
                if _number(raw.split('=', 1)[1]) != self.constant:
                    return self._failure('measure')
                resolved.add('measure')
                return self._finish(resolved, require_reasoning)
            if any(name in raw for name in _MEASURES[self.measure]):
                return self._failure('measure', '상황에서 어느 두 양을 곱해야 주어진 양을 얻는지 확인해 보세요.')
        elif '=' in raw and self._calculate_table_rows(raw.split('='), resolved):
            return self._finish(resolved, require_reasoning)
        else:
            return self._failure('table_reason', '같은 표에 있는 x와 y를 가져와 비 또는 곱을 계산해 보세요.')
        raise ValueError('Expected the relationship between the stated quantities')

    def help(self, verification, action):
        if action == 'answer':
            formula = f'{self.constant}x' if self.direct else f'{self.constant}/x'
            if self.measure:
                result, first, second = _MEASURES[self.measure]
                reason = f'{result}={first}×{second}을 이용해요.'
            else:
                first, second = [f'{y}÷{x}' if self.direct else f'{x}×{y}' for x, y in self.known if x][:2]
                reason = f'{first}와 {second}의 값은 모두 {self.constant}이에요.'
            blanks = ''.join(f' x={x}일 때 y={self.constant * x if self.direct else self.constant / x}예요.'
                             for x in self.missing)
            return f'{reason} 따라서 {self.label}하고 관계식은 y={formula}예요.{blanks}'
        error = next((step for step in verification['steps'] if step['step_id'] == verification['first_error_step_id']), None)
        return error['reason'] if error else self.instruction


def read_proportion_context(text):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        return None
    try:
        prompt, lines = _sections(text)
        raw = _compact(prompt)
        if not _FORMULA_TASK.search(raw):
            return None
        if lines or _INLINE_ROWS.search(raw):
            if not _PROPORTION_TASK.search(raw):
                return None
            compact_lines = [_compact(line) for line in lines]
            if len(compact_lines) == 1 and compact_lines[0].startswith(_TABLE_FIELD):
                return _table_problem(text, compact_lines[0][len(_TABLE_FIELD):])
            if not compact_lines and (inline := _INLINE_ROWS.search(raw)):
                tail = raw[inline.end():]
                if not re.match(r'[,;:.)\]]*[가-힣]', tail):
                    return None
                return _table_problem(text, inline[1])
            return None
        parts = re.split(r'\.(?!\d)', raw, maxsplit=1)
        problem = _context_problem(text, parts[0]) if len(parts) == 2 and _CONTEXT_ASK.fullmatch(parts[1]) else None
        return problem if problem is not None and problem.constant > 0 else None
    except (ArithmeticError, ValueError):
        return None


def prepare_proportion_context_photo(body, notes):
    prompt, photo_rows = _sections(body)
    try:
        heading = _compact(prompt)
    except ValueError:
        return None, None
    if not (_FORMULA_TASK.search(heading) and _PROPORTION_TASK.search(heading)
            and ('표' in heading or photo_rows or _INLINE_ROWS.search(heading))):
        return None, None
    # The confirmation field supplies the actual pairs, even if the OCR body already has a candidate table.
    heading = _INLINE_ROWS.sub('', heading) if _INLINE_ROWS.search(heading) else prompt
    _, rows = _sections(notes)
    target = '\n'.join((heading, *rows))
    if len(rows) == 1 and read_proportion_context(target) is not None:
        return target, None
    return None, '원본 표의 두 값과 빈칸을 확인해 주세요. 확인란에 “좌표 자료: (2, 8), (3, 12), (5, □)”처럼 한 줄에 적어 주세요.'


def matches_proportion_context_answer(problem, answer):
    if not isinstance(problem, ProportionContext) or not isinstance(answer, list) or not 1 <= len(answer) <= 12:
        return False
    try:
        resolved = set()
        checks = [problem.check_step(line, resolved, require_reasoning=True) for line in answer]
        return all(check[0] for check in checks) and checks[-1][1]
    except (ArithmeticError, TypeError, ValueError):
        return False

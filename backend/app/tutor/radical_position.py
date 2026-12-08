"""Verify an exact geometric length transfer on the number line."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .geometry_exact import compact, formula_key, rational, spelling, square_root, value
from .graph_drawing import _DRAWN, _PARTIAL, DrawingProblem
from .step_verifier import MAX_TEXT
from .visual_context import VISUAL_CONDITIONS_HEADING

RADICAL_POSITION = '9101028'
_TIP = '두 직각변으로 옮길 길이를 구한 뒤, 기준점에서 어느 방향으로 이동하는지 확인해 보세요.'
RADICAL_POSITION_TYPES = {RADICAL_POSITION: ((3, 1, '01'), '수직선에 무리수 표시하기', _TIP)}
_CONFIRM = '원본에서 정사각형의 한 변, 기준점의 좌표, 목표점이 기준점의 왼쪽인지 오른쪽인지 확인해 주세요.'
_FINISH = r'표시(?:하여라|하시오|하세요)|나타내(?:어라|시오|세요)'
_TRANSFER = rf'기준점(.+?)에서(왼쪽|오른쪽)으로이동한점([A-Z])(?:를|을)수직선(?:위)?에(?:{_FINISH})'
_PROMPT = re.compile(
    rf'(?:한변의길이가|한변이)(.+?)인정사각형의대각선(?:의)?길이만큼{_TRANSFER}'
)
_TRIANGLE = re.compile(rf'직각변의길이가(.+?)(?:,|과|와)(.+?)인직각삼각형의빗변(?:의)?길이만큼{_TRANSFER}')
_LABEL = re.compile(rf'정사각형의대각선(?:(?:의)?길이)?를?이용(?:하여|해)점([A-Z])(?:를|을)수직선(?:위)?에(?:{_FINISH})')
_ORIGINAL = re.compile(
    r'(?:다음그림은)?한변의길이가(.+?)인정사각형을수직선위에그린것이다\.'
    r'AB=AP이고점P의좌표가(.+?)일때,?점A의좌표를구(?:하여라|하시오|하세요)'
)
_NOTES = re.compile(r'점A는점P의(왼쪽|오른쪽)에있다\.;?(?:선분)?AB는정사각형의대각선이다')
_PARTS = {'정사각형한변': 'side', '기준점': 'origin', '이동방향': 'direction'}
_DIRECTION = {'왼쪽': 'left', '오른쪽': 'right'}
_MARK_FIELDS = frozenset({'kind', 'origin', 'direction', 'distance'})
_GRID_LIMIT = 12
_DISTANCE = re.compile(r'(?:[1-9][0-9]{0,2})?√(?:[0-9]{1,4}|\([0-9]{1,4}(?:/[1-9][0-9]{0,2})?\))(?:/[1-9][0-9]{0,2})?')
_DISTANCE_CLAIM = re.compile(r'^(?:정사각형의|직각삼각형의)?((?:대각선|빗변)(?:의길이)?|반지름|[A-Z]{2})(\^2)?=(.+)')


def _clean(text):
    return compact(text.replace('$', '')).rstrip('.。?？')


def _key(expression):
    return formula_key(expression, identities=True)


@dataclass(frozen=True)
class RadicalPosition(DrawingProblem):
    legs: tuple[Fraction, Fraction]
    origin: Fraction
    direction: str
    label: str
    diagonal_names: tuple[str, ...] = ()

    @property
    def key(self):
        return self.type_code, self.squared_distance, self.origin, self.direction

    @property
    def instruction(self):
        return _TIP

    @property
    def drawing(self):
        return {'kind': 'radical_position', 'x_min': -_GRID_LIMIT, 'x_max': _GRID_LIMIT, 'labels': [self.label]}

    @property
    def squared_distance(self):
        return sum(leg ** 2 for leg in self.legs)

    @property
    def measure_name(self):
        return '대각선' if self.legs[0] == self.legs[1] else '빗변'

    @property
    def distance(self):
        return square_root(self.squared_distance)

    @property
    def position(self):
        return value(self._coordinate())

    def _coordinate(self):
        sign = '-' if self.direction == 'left' else '+'
        return f'{self.origin}{sign}{spelling(self.distance)}'

    def check_drawing(self, payload):
        if set(payload) - _MARK_FIELDS or payload.get('kind') != 'radical_position':
            raise ValueError('Unsupported drawing data')
        origin, direction, distance = (payload.get(key) for key in ('origin', 'direction', 'distance'))
        if any(part is not None and (type(part) is not str or len(part) > 32) for part in (origin, direction, distance)):
            raise ValueError('Expected symbolic coordinates')
        if origin and rational(_clean(origin)) != self.origin:
            return False, False, 'radical_position_origin', '문제에서 기준이 되는 점의 좌표를 확인해 보세요.'
        if distance:
            distance = _clean(distance)
            if not _DISTANCE.fullmatch(distance) or value(distance) != self.distance:
                return (False, False, 'radical_position_distance',
                        f'옮기는 길이는 문제의 {self.measure_name}이에요. 소수 근삿값 대신 정확한 근호를 써 보세요.')
        if direction and direction != self.direction:
            return False, False, 'radical_position_direction', '목표점이 기준점의 어느 쪽에 있는지 확인해 보세요.'
        return _DRAWN if origin and direction and distance else _PARTIAL

    def check_work(self, text, resolved):
        text = _clean(text)
        if match := _DISTANCE_CLAIM.fullmatch(text):
            label, squared, work = match.groups()
            if label.isascii() and label not in self.diagonal_names:
                raise ValueError('Unknown diagonal')
            terms = work.split('=')
            expected = value(str(self.squared_distance)) if squared else self.distance
            if any(value(term) != expected for term in terms):
                return False, False, 'radical_position_proof', '두 직각변 길이를 각각 제곱해서 더해 보세요.'
            first, second = (f'({leg})' for leg in self.legs)
            square_sum = {f'{first}^2+{second}^2', f'{second}^2+{first}^2',
                          f'{first}*{first}+{second}*{second}', f'{second}*{second}+{first}*{first}'}
            if first == second:
                square_sum.update((f'2*{first}^2', f'2*{first}*{first}'))
            sufficient = square_sum if squared else {f'√({formula})' for formula in square_sum}
            if {_key(term) for term in terms} & {_key(formula) for formula in sufficient}:
                resolved.add('radical_diagonal_reasoning')
            return True, False, 'radical_position_diagonal', f'{self.measure_name} 길이를 확인했어요. 수직선에 위치를 표시해 주세요.'
        if match := re.fullmatch(rf'(?:점)?{self.label}(?:의좌표)?[:=](.+)', text):
            if value(match[1]) != self.position:
                return False, False, 'radical_position_coordinate', '기준점에서 방향에 맞게 대각선 길이를 더하거나 빼 보세요.'
            return True, False, 'drawing_input_needed', '좌표를 확인했어요. 수직선에도 위치를 표시해 주세요.'
        if self.matches_stored(text):
            return True, False, 'drawing_input_needed', '좌표를 확인했어요. 수직선에도 위치를 표시해 주세요.'
        raise ValueError('Expected a drawing or a diagonal calculation')

    def missing_evidence(self, resolved, require_reasoning):
        if require_reasoning and 'radical_diagonal_reasoning' not in resolved:
            return f'두 직각변을 이용해 {self.measure_name} 길이를 구한 식도 풀이 줄에 적어 주세요.'
        return None

    def matches_stored(self, answer):
        try:
            return value(_clean(answer)) == self.position
        except ValueError:
            return False

    def answer_help(self):
        first, second = self.legs
        direction = '왼쪽' if self.direction == 'left' else '오른쪽'
        return (f'{self.measure_name} 길이는 √(({first})²+({second})²)={spelling(self.distance)}예요. '
                f'기준점 {self.origin}에서 {direction}으로 그 길이만큼 옮기면 {self.label}의 좌표는 {self._coordinate()}예요.')


def _problem(source, side, origin, direction, label, names=(), *, other_side=None):
    legs = rational(side), rational(other_side if other_side is not None else side)
    origin = rational(origin)
    if origin.denominator != 1 or any(not 0 < leg <= 5 for leg in legs) or abs(origin) + sum(legs) > _GRID_LIMIT:
        raise ValueError('Outside the number line')
    if (direction := _DIRECTION.get(direction)) is None:
        raise ValueError('Expected a direction')
    return RadicalPosition(source.strip(), RADICAL_POSITION, legs, origin, direction, label, names)


def read_radical_position(text):
    if (not isinstance(text, str) or len(text) > MAX_TEXT or '수직선' not in text
            or not any(kind in text for kind in ('정사각형', '직각삼각형'))):
        return None
    body, divider, notes = text.partition(VISUAL_CONDITIONS_HEADING)
    lines = [line for line in body.splitlines() if line.strip()]
    if not lines:
        return None
    first, *givens = lines
    try:
        if not givens and not divider and (prompt := _PROMPT.fullmatch(_clean(first))):
            return _problem(text, *prompt.groups())
        if not givens and not divider and (triangle := _TRIANGLE.fullmatch(_clean(first))):
            side, other_side, *fields = triangle.groups()
            return _problem(text, side, *fields, other_side=other_side)
        if not givens and divider and (original := _ORIGINAL.fullmatch(_clean(first))) and (checked := _NOTES.fullmatch(_clean(notes))):
            return _problem(text, *original.groups(), checked[1], 'A', ('AB', 'BA', 'AP', 'PA'))
        if not (label := _LABEL.fullmatch(_clean(first))):
            return None
        fields = {}
        for line in (*givens, *(line for line in notes.splitlines() if line.strip())):
            key, separator, raw = _clean(line).partition(':')
            if not separator or key not in _PARTS or _PARTS[key] in fields:
                return None
            fields[_PARTS[key]] = raw
        if set(fields) == set(_PARTS.values()):
            return _problem(text, label=label[1], **fields)
    except (ArithmeticError, ValueError):
        return None
    return None


def prepare_radical_position_photo(body, notes):
    if (len(body) + len(notes) > MAX_TEXT or '수직선' not in body
            or not any(kind in body for kind in ('정사각형', '직각삼각형'))):
        return None, None
    source = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}' if notes else body
    if problem := read_radical_position(source):
        return problem, None
    first, *_ = body.strip().splitlines()
    prompt = _clean(first)
    if _LABEL.fullmatch(prompt):
        return None, _CONFIRM + ' 확인란에 ‘정사각형 한 변: 1’, ‘기준점: 0’, ‘이동 방향: 왼쪽’ 형태로 적어 주세요.'
    if _ORIGINAL.fullmatch(prompt):
        return None, ('원본에서 점 A가 점 P의 어느 쪽인지, AB가 정사각형의 대각선인지 확인해 주세요. '
                      '확인란에 ‘점 A는 점 P의 (왼쪽 또는 오른쪽)에 있다. 선분 AB는 정사각형의 대각선이다.’처럼 적어 주세요.')
    return None, None


def matches_radical_position_answer(problem, answer):
    if not isinstance(problem, RadicalPosition):
        return False
    if isinstance(answer, str):
        return problem.matches_stored(answer)
    if not isinstance(answer, list) or not 1 <= len(answer) <= 3:
        return False
    try:
        resolved = set()
        checked = [problem.check_step(line, resolved, require_reasoning=True) for line in answer]
    except (AttributeError, ArithmeticError, ValueError):
        return False
    return all(result[0] for result in checked) and checked[-1][1]

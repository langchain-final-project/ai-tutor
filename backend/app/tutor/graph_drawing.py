"""수직선과 좌표평면에 학생이 표시한 결과를 정확한 분수로 검증한다."""

import json
import re
from dataclasses import dataclass
from fractions import Fraction
from math import lcm

from .linear_inequality import (
    LinearInequality,
    check_inequality_step,
    read_inequality_step,
    read_linear_inequality,
)
from .linear_system import _row
from .step_verifier import (
    MAX_TEXT,
    expression_notation,
    expression_value,
    normalize_math_text,
)

NUMBER_LINE = '7102006'
COORDINATE_PLANE = '7104003'
PROPORTION_LINE = '7104015'
INEQUALITY_RAY = '8103013'
SLOPE_LINE = '8105032'
AXIS_PARALLEL_LINE = '8105070'

DRAWING_TYPES = {
    NUMBER_LINE: ((1, 1, '02'), '수직선 위에 유리수 표시하기', '0과 눈금을 기준으로 각 수의 위치를 표시해 보세요.'),
    COORDINATE_PLANE: ((1, 1, '04'), '좌표평면 위에 점 표시하기', '가로로 x좌표만큼, 세로로 y좌표만큼 이동해 점을 표시해 보세요.'),
    PROPORTION_LINE: ((1, 1, '04'), '정비례 그래프 그리기', 'x에 값을 넣어 y를 구한 뒤, 원점과 다른 한 점을 지나게 직선을 그려 보세요.'),
    INEQUALITY_RAY: ((2, 1, '03'), '일차부등식의 해를 수직선에 나타내기', '부등식을 푼 뒤 경계점, 포함 여부, 방향을 표시해 보세요.'),
    SLOPE_LINE: ((2, 1, '05'), '기울기와 y절편으로 직선 그리기', 'y절편을 표시하고 기울기를 이용해 직선 위의 다른 점을 찾아 보세요.'),
    AXIS_PARALLEL_LINE: ((2, 1, '05'), '축에 평행한 직선 그리기',
                         '방정식을 x 또는 y의 값이 일정한 식으로 정리하고 직선 위의 서로 다른 두 점을 표시해 보세요.'),
}

_MARK_ASK = r'(?:표시|나타내|찍어)(?:하여라|하시오|하세요|해보세요|어라|시오|세요|라)'
_LINE_ASK = r'(?:그려(?:라|보세요|주세요)|그리(?:시오|세요)|나타내(?:어라|시오|세요))'
_NUMBER = r'[+\-]?(?:[0-9]{1,7}(?:\.[0-9]{1,7})?|\.[0-9]{1,7})(?:/[+\-]?[0-9]{1,7}(?:\.[0-9]{1,7})?)?'
_VALUE = rf'(?:{_NUMBER}|[+\-]?\({_NUMBER}\))'
_LOCATE_NUMBER = re.compile(rf'(?:다음)?수직선(?:위)?에(?:다음)?(?:수(?:를(?:각각)?)?|점(?:을(?:각각)?)?)?(.+?)(?:을|를)?(?:각각)?{_MARK_ASK}')
_LOCATE_PLANE = re.compile(rf'(?:다음)?좌표평면(?:위)?에(?:다음)?(?:점(?:을(?:각각)?)?)?(.+?)(?:을|를)?(?:각각)?{_MARK_ASK}')
_LOCATE_REVERSED = re.compile(rf'(?:다음)?(?:수|점)?(.+?)(?:을|를)(수직선|좌표평면)(?:위)?에(?:각각)?{_MARK_ASK}')
_RAY_ASK = re.compile(
    rf'(?:다음)?(?:(?:일차)?부등식)?(.+?)'
    r'(?:의해를(?:구(?:하고|하여|한(?:뒤|후))(?:이를|그해를)?)?|[을를]풀고,?(?:그)?해를)'
    rf'수직선(?:위)?에{_MARK_ASK}'
)
_LINE_FORMULA = re.compile(
    rf'(?:다음)?(?:(정비례)(?:관계를나타내는식|관계|식)?|일차함수(?:의식)?|함수(?:의식)?)?y=(.+?)'
    rf'(의기울기와y절편을구하고(?:이를이용하여|이를이용해)?)?(?:의|를)?그래프(?:를|로){_LINE_ASK}'
)
_LINE_GIVENS = re.compile(
    rf'(?:다음)?기울기(?:가|는)({_VALUE})(?:이고|,|이며)y절편(?:이|은)({_VALUE})인'
    rf'(?:(?:일차)?함수의그래프를|직선을){_LINE_ASK}'
)
_AXIS_FORMULA = re.compile(
    rf'(?:다음)?(?:(?:일차)?방정식|직선의방정식|식)?([xy0-9.()+*/=\-]+)'
    rf'(?:의|을|를)?그래프(?:를|로)(?:좌표평면(?:위)?에)?{_LINE_ASK}'
)
_WORK_FINISH = re.compile(r'^(?:풀이|답|정답)[:：]')
_DRAWING_PREFIX = re.compile(r'^(?:@drawing\s+|그래프\s*[:：]\s*)')
_RELATIONS = {'le': '<=', 'leq': '<=', 'ge': '>=', 'geq': '>=', 'lt': '<', 'gt': '>'}
_RELATION_COMMAND = re.compile(r'\\(leq?|geq?|lt|gt)(?![A-Za-z])')


def _compact(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Use a short expression')
    text = _RELATION_COMMAND.sub(lambda match: _RELATIONS[match[1]], text)
    text = normalize_math_text(text.translate(str.maketrans('，：。．', ',:..')))
    if re.search(r'[0-9]\s+[0-9]', text):
        raise ValueError('Separated digits')
    return ''.join(expression_notation(text).split()).rstrip('.?？')


def _fraction(text):
    if not re.fullmatch(_VALUE, text):
        raise ValueError('Expected a number')
    return expression_value(text, '')[1]


def _submitted_fraction(value):
    if isinstance(value, str) or type(value) is int and abs(value) <= 100:
        return _fraction(str(value))
    raise ValueError('Expected a bounded coordinate')


def _coordinate(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError('Expected two coordinates')
    return tuple(map(_submitted_fraction, value))


def _grid_range(values):
    magnitude = max(map(abs, values), default=0)
    extent = next((limit for limit in (5, 10, 15, 20) if magnitude < limit), None)
    if extent is None:
        raise ValueError('Outside the drawing grid')
    return -extent, extent


def _grid(kind, x, y=(), *, labels=()):
    x_min, x_max = _grid_range(x)
    drawing = {'kind': kind, 'x_min': x_min, 'x_max': x_max}
    if y:
        drawing['y_min'], drawing['y_max'] = _grid_range(y)
    divisions = lcm(*(value.denominator for value in (*x, *y)))
    if divisions > 12 or max(x_max, drawing.get('y_max', 0)) * divisions > 100:
        raise ValueError('Too many grid subdivisions')
    if divisions > 1:
        drawing['subdivisions'] = divisions
    if labels:
        drawing['labels'] = list(labels)
    return drawing


def _reject_repeated_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Repeated drawing label')
    return result


def _drawing_payload(text):
    if prefix := _DRAWING_PREFIX.match(text):
        payload = json.loads(text[prefix.end():], parse_float=str, object_pairs_hook=_reject_repeated_keys)
        if not isinstance(payload, dict):
            raise ValueError('Expected drawing data')
        return payload
    return None


_DRAWN = True, True, 'drawing_complete', '그림이 문제의 조건을 만족해요.'
_PARTIAL = True, False, 'drawing_partial', '아직 입력하지 않은 점이나 방향을 표시해 주세요.'


@dataclass(frozen=True)
class DrawingProblem:
    source_text: str
    type_code: str

    unreadable_step = '풀이 줄을 수정하거나 문제 아래의 그림 입력에서 답을 표시해 주세요.'
    max_step_length = MAX_TEXT

    @property
    def instruction(self):
        return DRAWING_TYPES[self.type_code][2]

    def is_work(self, text):
        return bool(_DRAWING_PREFIX.match(text.strip()) or re.search(r'[0-9]|기울기|절편', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = text.strip()
        if len(text) > self.max_step_length:
            raise ValueError('Use a short drawing step')
        if (payload := _drawing_payload(text)) is not None:
            checked = self.check_drawing(payload)
            # The latest submitted drawing replaces the previous one. A partial
            # replacement cannot inherit a complete graph from earlier work.
            resolved.discard('verified_drawing')
            if checked[1]:
                resolved.add('verified_drawing')
                if needed := self.missing_evidence(resolved, require_reasoning):
                    return True, False, 'drawing_reason_needed', needed
            return checked
        return self.check_work(_WORK_FINISH.sub('', _compact(text)), resolved)

    def drawing_complete(self, rows, resolved, require_reasoning):
        """Join the drawing and its calculations without reordering student steps."""
        if 'verified_drawing' not in resolved or self.missing_evidence(resolved, require_reasoning):
            return False
        for row in rows:
            if row['reason_code'] in {'drawing_reason_needed', 'curve_reasoning_required'}:
                row.update(reason_code=_DRAWN[2], reason=_DRAWN[3])
        return True

    def check_work(self, text, resolved):
        if self.matches_stored(text):
            return True, False, 'drawing_input_needed', '좌표를 확인했어요. 그림 입력에 같은 위치를 표시해 주세요.'
        raise ValueError('Use the drawing input')

    def missing_evidence(self, resolved, require_reasoning):
        return None

    def help(self, verification, action):
        if action == 'answer':
            return self.answer_help()
        errors = {row['step_id']: row['reason'] for row in verification['steps'] if row['judgement'] == 'incorrect'}
        return errors.get(verification['first_error_step_id'], self.instruction)


def _number_labels(body):
    if values := _value_list(body):
        if len(values) > 6:
            raise ValueError('Too many number line positions')
        return tuple(zip('ABCDEF', values))
    items = body.replace('와', ',').replace('과', ',').split(',')
    labels = []
    for item in items:
        match = re.fullmatch(rf'(?:점)?([A-Z])(?:=({_VALUE})|\(({_VALUE})\))', item)
        if not match:
            raise ValueError('Missing number line label')
        labels.append((match[1], _fraction(match[2] or match[3])))
    return tuple(labels)


def _value_list(body):
    parts = body.split(',')
    return tuple(map(_fraction, parts)) if all(re.fullmatch(_VALUE, part) for part in parts) else ()


def _point_labels(body):
    pattern = re.compile(rf'(?:점)?([A-Z])?(?:=)?\(({_VALUE}),({_VALUE})\)(?:,|와|과|및|$)')
    labels, end = [], 0
    for match in pattern.finditer(body):
        if match.start() != end or len(labels) >= 6:
            raise ValueError('Unexpected text between points')
        labels.append((match[1] or 'ABCDEF'[len(labels)], (_fraction(match[2]), _fraction(match[3]))))
        end = match.end()
    if not labels or end != len(body):
        raise ValueError('Missing coordinates')
    return tuple(labels)


@dataclass(frozen=True)
class PointDrawing(DrawingProblem):
    points: tuple

    @property
    def key(self):
        # 점 이름이나 제시 순서를 바꿔도 같은 위치를 표시하는 과제다.
        return self.type_code, tuple(sorted(point for _, point in self.points))

    @property
    def drawing(self):
        labels, points = zip(*self.points)
        if self.type_code == NUMBER_LINE:
            return _grid('number_line', points, labels=labels)
        x, y = zip(*points)
        return _grid('coordinate_plane', x, y, labels=labels)

    def check_drawing(self, payload):
        submitted = payload.get('points', {})
        expected = dict(self.points)
        if payload.keys() - {'points'} or not isinstance(submitted, dict) or submitted.keys() - expected.keys():
            raise ValueError('Unknown drawing label')
        convert = _submitted_fraction if self.type_code == NUMBER_LINE else _coordinate
        for label, point in self.points:
            if label in submitted and submitted[label] is not None and convert(submitted[label]) != point:
                return False, False, 'drawing_point_location', f'{label}의 위치를 문제에서 제시한 값과 비교해 보세요.'
        return _DRAWN if all(label in submitted and submitted[label] is not None for label in expected) else _PARTIAL

    def matches_stored(self, answer):
        if self.type_code == NUMBER_LINE:
            values = _value_list(answer)
            if values:
                return values == tuple(value for _, value in self.points)
            written = _number_labels(answer)
        else:
            if answer.startswith('('):
                return tuple(value for _, value in _point_labels(answer)) == tuple(value for _, value in self.points)
            written = _point_labels(answer)
        return len(written) == len(self.points) and dict(written) == dict(self.points)

    def answer_help(self):
        positions = [f'{label}={point}' if self.type_code == NUMBER_LINE else f'{label}({point[0]}, {point[1]})'
                     for label, point in self.points]
        return ', '.join(positions) + '에 표시해요.'


def _line_values(expression):
    slope, intercept = expression_value(expression, 'x')
    if not slope:
        raise ValueError('Expected a nonconstant line')
    return slope, intercept


def _check_line_points(payload, on_line, wrong_message):
    points = payload.get('points', [])
    if payload.keys() - {'points'} or not isinstance(points, list) or len(points) > 2:
        raise ValueError('Expected at most two line points')
    points = list(map(_coordinate, points))
    if any(not on_line(*point) for point in points):
        return False, False, 'drawing_line_point', wrong_message
    if len(points) != 2:
        return _PARTIAL
    if points[0] == points[1]:
        return False, False, 'drawing_distinct_points', '직선이 정해지도록 서로 다른 두 점을 표시해 주세요.'
    return _DRAWN


@dataclass(frozen=True)
class StraightLineDrawing(DrawingProblem):
    slope: Fraction
    intercept: Fraction
    identify_parameters: bool = False

    @property
    def key(self):
        # 정비례와 일차함수 이름만 달라도 그릴 직선이 같으면 동일한 과제다.
        return 'draw_line', self.slope, self.intercept

    @property
    def drawing(self):
        return _grid('straight_line', (Fraction(0), Fraction(1)),
                     (self.intercept, self.intercept + self.slope, self.intercept - self.slope))

    def _on_line(self, x, y):
        return y == self.slope * x + self.intercept

    def check_drawing(self, payload):
        return _check_line_points(payload, self._on_line, '직선을 그을 점이 문제의 기울기와 y절편에 맞는지 확인해 보세요.')

    def check_work(self, text, resolved):
        if parameters := _line_parameter_answer(text):
            for name, value in parameters:
                expected = self.slope if name == '기울기' else self.intercept
                if value != expected:
                    return False, False, 'drawing_line_parameter', f'{name}을 확인해 보세요.'
            resolved.update(name for name, _ in parameters)
            return True, False, 'drawing_line_parameters', '기울기나 y절편을 확인했어요. 그래프도 표시해 보세요.'
        if substituted := re.fullmatch(rf'x=({_VALUE})(?:일때|이면|,|:)y=(.+)', text):
            x, y = _fraction(substituted[1]), expression_value(substituted[2], '')[1]
            if not self._on_line(x, y):
                return False, False, 'drawing_line_substitution', '주어진 x값을 식에 넣어 y값을 다시 계산해 보세요.'
            if x:
                resolved.add('line_point_checked')
            return True, False, 'drawing_line_substituted', '대입으로 구한 점을 확인했어요.'
        if text.startswith('y=') and re.fullmatch(r'y=[0-9x.()+*/\-]+', text):
            slopes = _line_values(text[2:])
            if slopes != (self.slope, self.intercept):
                return False, False, 'drawing_line_equation', '그래프에 대응하는 식을 다시 확인해 보세요.'
            return True, False, 'drawing_line_equation_checked', '직선의 식을 확인했어요. 그래프도 표시해 보세요.'
        return super().check_work(text, resolved)

    def missing_evidence(self, resolved, require_reasoning):
        if self.identify_parameters and not {'기울기', 'y절편'} <= resolved:
            return '그래프와 함께 문제에서 물은 기울기와 y절편을 풀이 줄에 적어 주세요.'
        if require_reasoning and 'line_point_checked' not in resolved:
            return 'x가 0이 아닌 값을 대입하고, 그 x좌표와 계산한 y좌표를 풀이 줄에 적어 주세요.'
        return None

    def matches_stored(self, answer):
        if params := _line_parameter_answer(answer, decorated=True):
            return dict(params) == {'기울기': self.slope, 'y절편': self.intercept}
        written = re.sub(r'^두점', '', answer)
        written = re.sub(r'(?:을|를)?(?:직선으로연결한다|지나는직선)$', '', written)
        if written.startswith('y=') and 'x' in written:
            return _line_values(written[2:]) == (self.slope, self.intercept)
        points = [list(map(str, value)) for _, value in _point_labels(written)]
        return self.check_drawing({'points': points})[1]

    def answer_help(self):
        return (f'기울기는 {self.slope}, y절편은 {self.intercept}예요. '
                f'두 점 (0, {self.intercept}), (1, {self.slope + self.intercept})을 지나는 직선을 그어요.')


def _line_parameter_answer(answer, *, decorated=False):
    if decorated:
        answer = re.sub(r'\((?:함수)?그래프\)$', '', answer)
    parameters = []
    for part in answer.split(','):
        if match := re.fullmatch(rf'(기울기|y절편)(?:[:=]|는|은)({_VALUE})', part):
            parameters.append((match[1], _fraction(match[2])))
        else:
            return ()
    if len(parameters) == len(dict(parameters)):
        return parameters
    raise ValueError('Repeated line parameter')


def _axis_parameters(equation):
    x, y, constant = _row(equation)
    if bool(x) == bool(y):
        return None
    return ('x', constant / x) if x else ('y', constant / y)


@dataclass(frozen=True)
class AxisParallelDrawing(DrawingProblem):
    variable: str
    constant: Fraction

    @property
    def key(self):
        return 'draw_axis_line', self.variable, self.constant

    @property
    def drawing(self):
        fixed, free = (self.constant,), (Fraction(0), Fraction(1))
        return _grid('straight_line', fixed, free) if self.variable == 'x' else _grid('straight_line', free, fixed)

    def _on_line(self, x, y):
        return (x if self.variable == 'x' else y) == self.constant

    def check_drawing(self, payload):
        return _check_line_points(payload, self._on_line, f'정리한 식과 각 점의 {self.variable}좌표가 같은지 확인해 보세요.')

    def check_work(self, text, resolved):
        if '=' not in text:
            return super().check_work(text, resolved)
        if not self.matches_stored(text):
            return False, False, 'drawing_axis_equation', '식을 정리했을 때 x와 y 중 어느 좌표의 값이 일정한지 다시 확인해 보세요.'
        first, second = text.split('=')
        if any(side.strip('()') == self.variable and not re.search(r'[xy]', other)
               for side, other in ((first, second), (second, first))):
            resolved.add('axis_line_value_checked')
        return True, False, 'drawing_axis_equation_checked', '주어진 직선의 식을 확인했어요. 같은 좌표값을 가진 두 점을 표시해 보세요.'

    def missing_evidence(self, resolved, require_reasoning):
        if require_reasoning and 'axis_line_value_checked' not in resolved:
            return '그래프와 함께 x 또는 y의 값이 일정하다는 식을 풀이 줄에 적어 주세요.'
        return None

    def matches_stored(self, answer):
        if '=' in answer:
            return _axis_parameters(answer) == (self.variable, self.constant)
        points = [list(map(str, value)) for _, value in _point_labels(answer)]
        return self.check_drawing({'points': points})[1]

    def answer_help(self):
        if self.variable == 'x':
            points = f'({self.constant}, 0), ({self.constant}, 1)'
        else:
            points = f'(0, {self.constant}), (1, {self.constant})'
        return f'{self.variable}={self.constant}로 정리돼요. 두 점 {points}을 지나는 직선을 그려요.'


@dataclass(frozen=True)
class RayDrawing(DrawingProblem):
    inequality: LinearInequality

    @property
    def key(self):
        return self.type_code, self.inequality.original.solution

    @property
    def drawing(self):
        return _grid('inequality_ray', (self.inequality.original.boundary,))

    def check_drawing(self, payload):
        if payload.keys() - {'endpoint', 'closed', 'direction'}:
            raise ValueError('Unexpected ray data')
        endpoint, closed, direction = (payload.get(key) for key in ('endpoint', 'closed', 'direction'))
        boundary, relation = self.inequality.original.solution
        if endpoint is not None and _submitted_fraction(endpoint) != boundary:
            return False, False, 'drawing_ray_boundary', '부등식을 푼 뒤 경계점의 위치를 확인해 보세요.'
        if closed is not None and type(closed) is not bool:
            raise ValueError('Expected a boundary inclusion choice')
        if closed is not None and closed != ('=' in relation):
            return False, False, 'drawing_ray_inclusion', '경계값이 해에 포함되는지 확인해 보세요.'
        if direction is not None and direction not in ('left', 'right'):
            raise ValueError('Expected a ray direction')
        if direction is not None and direction != ('right' if relation.startswith('>') else 'left'):
            return False, False, 'drawing_ray_direction', '경계보다 큰 수와 작은 수 중 해가 되는 쪽을 확인해 보세요.'
        return _DRAWN if all(value is not None for value in (endpoint, closed, direction)) else _PARTIAL

    def check_work(self, text, resolved):
        correct, complete, code, message = check_inequality_step(self.inequality, text)
        if correct and complete:
            resolved.add('ray_solution')
        return correct, False, code, message

    def missing_evidence(self, resolved, require_reasoning):
        if require_reasoning and not self.inequality.original.complete and 'ray_solution' not in resolved:
            return '수직선에 표시하기 전에 부등식을 풀어 해의 범위를 한 줄에 적어 주세요.'
        return None

    def matches_stored(self, answer):
        variable = self.inequality.variable
        answer = re.sub(r'\\end\{array\}(?=\s*\$?\s*$)', '', answer)
        answer = re.sub(r'\\\\|\\(?:Leftrightarrow|Rightarrow|implies)(?![A-Za-z])', ' ', answer)
        answer = normalize_math_text(_RELATION_COMMAND.sub(lambda match: _RELATIONS[match[1]], answer))
        # 풀이까지 들어 있는 은행 정답은 마지막으로 따로 적힌 해만 대조한다.
        if any(word in answer for word in ('또는', '혹은', '그리고')):
            return False
        if final := re.search(rf'(?<!\S){variable}\s*(?:<=|>=|[<>≤≥])\s*{_VALUE}\s*$', answer):
            answer = final[0]
        step = read_inequality_step(answer, variable)
        return step.complete and step.solution == self.inequality.original.solution

    def answer_help(self):
        boundary, relation = self.inequality.original.solution
        direction = '오른쪽' if relation.startswith('>') else '왼쪽'
        point = '닫힌' if '=' in relation else '열린'
        return f'{self.inequality.variable}{relation}{boundary}이므로 {boundary}에 {point} 점을 표시하고 {direction}으로 뻗어요.'


def _point_drawing(source, body, planar):
    points = _point_labels(body) if planar else _number_labels(body)
    if not 1 <= len(points) <= 6 or len(points) != len(dict(points)):
        return None
    return PointDrawing(source, COORDINATE_PLANE if planar else NUMBER_LINE, points)


def read_graph_drawing(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or not any(
        word in text for word in ('수직선', '좌표평면', '그래프', '기울기')
    ):
        return None
    try:
        body = _compact(text)
        problem = None
        if (match := _AXIS_FORMULA.fullmatch(body)) and (parameters := _axis_parameters(match[1])):
            problem = AxisParallelDrawing(text, AXIS_PARALLEL_LINE, *parameters)
        elif match := _RAY_ASK.fullmatch(body):
            if inequality := read_linear_inequality(match[1]):
                problem = RayDrawing(text, INEQUALITY_RAY, inequality)
        elif match := _LOCATE_NUMBER.fullmatch(body):
            problem = _point_drawing(text, match[1], False)
        elif match := _LOCATE_PLANE.fullmatch(body):
            problem = _point_drawing(text, match[1], True)
        elif match := _LOCATE_REVERSED.fullmatch(body):
            problem = _point_drawing(text, match[1], match[2] == '좌표평면')
        elif match := _LINE_FORMULA.fullmatch(body):
            slope, intercept = _line_values(match[2])
            if not (match[1] and intercept):
                code = PROPORTION_LINE if match[1] else SLOPE_LINE
                problem = StraightLineDrawing(text, code, slope, intercept, bool(match[3]))
        elif match := _LINE_GIVENS.fullmatch(body):
            slope, intercept = map(_fraction, match.groups())
            if slope:
                problem = StraightLineDrawing(text, SLOPE_LINE, slope, intercept)
        # 입력 눈금으로 나타낼 수 있는 문제만 연다.
        if problem and problem.drawing:
            return problem
    except (ValueError, ArithmeticError):
        return None
    return None


def matches_graph_drawing_answer(problem, answer):
    if not isinstance(problem, DrawingProblem) or not isinstance(answer, str) or not answer.strip():
        return False
    try:
        answer = re.sub(r'^\s*\((?:정답|해답)\)\s*', '', answer.strip()).rstrip(' \\')
        if (payload := _drawing_payload(answer)) is not None:
            return problem.check_drawing(payload)[1]
        return problem.matches_stored(answer if isinstance(problem, RayDrawing)
                                     else _WORK_FINISH.sub('', _compact(answer)))
    except (ValueError, ArithmeticError):
        return False

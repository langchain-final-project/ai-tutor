"""Verify student-plotted reciprocal graphs and parabolas with exact coordinates."""

import hashlib
import re
from dataclasses import dataclass
from fractions import Fraction

from .formula_text import MATH_SPAN, split_top_level, unwrap_parentheses
from .graph_drawing import (
    _DRAWN,
    _LINE_ASK,
    _VALUE,
    DrawingProblem,
    _coordinate,
    _grid_range,
    _submitted_fraction,
    matches_graph_drawing_answer,
)
from .quadratic import _compact, _polynomial
from .quadratic_function_practice import _vertex
from .step_verifier import MAX_TEXT

RECIPROCAL_DRAWING, PARABOLA_DRAWING, PARABOLA_TRANSLATED_DRAWING = '7104026', '9104008', '9104038'
CURVE_TYPES = {
    RECIPROCAL_DRAWING: ((1, 1, '04'), '반비례 그래프 그리기',
                         '양수와 음수인 x값을 식에 넣어 보세요. x가 0일 때는 식의 값이 정해질까요?'),
    PARABOLA_DRAWING: ((3, 1, '04'), '기본 포물선 그리기',
                      '꼭짓점과 대칭축에서 같은 거리인 두 점을 표시해 보세요.'),
    PARABOLA_TRANSLATED_DRAWING: ((3, 1, '04'), '평행이동한 포물선 그리기',
                      '꼭짓점을 찾고, 대칭축에서 같은 거리만큼 떨어진 두 x값을 식에 넣어 보세요.'),
}
_X_MAX, _Y_MAX = 8, 10
_CURVE_ASK = re.compile(
    r'(?:다음)?(?:x의값의범위가실수전체일때,?)?(?:좌표평면(?:위)?에)?'
    r'(?P<family>반비례|이차함수|함수|포물선)?(?:관계를나타내는식|관계식|관계|식)?'
    r'(?:y=|f\(x\)=)(?P<expression>[0-9x()+*/.^-]+?)(?:의|을|를)?그래프(?:를|로)'
    rf'(?:(?:다음)?좌표평면(?:위)?에)?{_LINE_ASK}'
)
_SUBSTITUTED = re.compile(rf'x=({_VALUE})(?:일때,?|이면,?|되면,?|,|:)y=(.+)')
_NUMBERED_PART = re.compile(r'\(\s*([1-9])\s*\)')
_PART_NUMBERS = str.maketrans({chr(0x2474 + i): f'({i + 1})' for i in range(9)})


def _value(text):
    notation = text.replace('^(2)', '^2').replace('²', '^2')
    value, linear, square = _polynomial(notation, 'x').coefficients
    if linear or square or 'x' in text:
        raise ValueError('Expected a constant calculation')
    return value


def _curve_expression(expression):
    unsigned = expression[1:] if expression.startswith(('-', '+')) else expression
    quotient = split_top_level(unwrap_parentheses(unsigned), '/')
    if len(quotient) == 2 and unwrap_parentheses(quotient[1]) == 'x':
        coefficient = _value(quotient[0])
        if coefficient:
            return RECIPROCAL_DRAWING, -coefficient if expression.startswith('-') else coefficient, None
        raise ValueError('Expected a nonzero reciprocal coefficient')
    coefficients = _polynomial(expression, 'x').coefficients
    vertex = _vertex(coefficients)
    code = PARABOLA_TRANSLATED_DRAWING if any(vertex) else PARABOLA_DRAWING
    return code, coefficients[2], vertex


def _incomplete(message):
    return True, False, 'drawing_partial', message


@dataclass(frozen=True)
class CurveDrawing(DrawingProblem):
    coefficient: Fraction
    vertex: tuple[Fraction, Fraction] | None

    @property
    def key(self):
        key = self.type_code, self.coefficient
        return (*key, *self.vertex) if self.vertex not in (None, (0, 0)) else key

    @property
    def drawing(self):
        x_max, y_max = _X_MAX, _Y_MAX
        if self.vertex is not None:
            xs, ys = zip(*self.model_points())
            if max(map(abs, xs)) > x_max:
                _, x_max = _grid_range(xs)
            if max(map(abs, ys)) > y_max:
                _, y_max = _grid_range(ys)
        return {'kind': 'curve', 'x_min': -x_max, 'x_max': x_max, 'y_min': -y_max, 'y_max': y_max}

    @property
    def instruction(self):
        return CURVE_TYPES[self.type_code][2]

    @property
    def reciprocal(self):
        return self.vertex is None

    def evaluate(self, x):
        if self.vertex is None:
            return self.coefficient / x
        h, k = self.vertex
        return self.coefficient * (x - h) ** 2 + k

    def model_points(self):
        if self.vertex is None:
            candidates = [(Fraction(x), self.evaluate(Fraction(x))) for x in range(1, _X_MAX + 1)]
            usable = sorted((point for point in candidates if abs(point[1]) <= _Y_MAX and point[1].denominator <= 24),
                            key=lambda point: (point[1].denominator, point[0]))
            if len(usable) < 2:
                raise ValueError('Outside the drawing grid')
            points = usable[:2]
            return [(-x, -y) for x, y in points] + points

        h, k = self.vertex
        candidates = []
        for distance in (Fraction(1), Fraction(2), Fraction(3), Fraction(1, 2), Fraction(1, 4)):
            y = self.evaluate(h + distance)
            points = [(h - distance, y), self.vertex, (h + distance, y)]
            if any(abs(value) >= 20 or value.denominator > 1000 for point in points for value in point):
                continue
            fits_default = all(abs(x) <= _X_MAX and abs(y) <= _Y_MAX for x, y in points)
            candidates.append((not fits_default, max(value.denominator for point in points for value in point), distance, points))
        if not candidates:
            raise ValueError('Outside the drawing grid')
        return min(candidates)[-1]

    def check_drawing(self, payload):
        positions, connection = payload.get('points', []), payload.get('connection')
        if (payload.keys() - {'points', 'connection', 'break_x'} or not isinstance(positions, list)
                or len(positions) > 5 or connection not in (None, 'continuous', 'separated')
                or ('break_x' in payload and connection != 'separated')):
            raise ValueError('Expected points and a connection mode')
        seen = set()
        grid = self.drawing
        for index, point in enumerate(positions, 1):
            if point is None:
                continue
            x, y = _coordinate(point)
            if abs(x) > grid['x_max'] or abs(y) > grid['y_max']:
                return False, False, 'drawing_curve_bounds', f'{index}번 점을 보이는 좌표평면 안에 표시해 주세요.'
            if self.reciprocal and not x:
                return False, False, 'drawing_curve_domain', f'{index}번 점에서 x=0을 넣으면 식의 분모가 어떻게 되는지 확인해 보세요.'
            if y != self.evaluate(x):
                return False, False, 'drawing_curve_point', f'{index}번 점의 x좌표를 식에 넣어 y좌표를 다시 확인해 보세요.'
            if x in seen:
                return False, False, 'drawing_distinct_points', '서로 다른 x좌표에 점을 표시해 주세요.'
            seen.add(x)
        expected = 'separated' if self.reciprocal else 'continuous'
        if connection and connection != expected:
            check = ('x=0에서도 y값이 정해지는지 살펴보세요.' if self.reciprocal
                     else '그래프가 꼭짓점에서도 이어지는지 확인해 보세요.')
            return False, False, 'drawing_curve_connection', check
        if self.reciprocal:
            if 'break_x' in payload and _submitted_fraction(payload['break_x']) != 0:
                return False, False, 'drawing_curve_break', '어느 x값에서 분모가 0이 되는지 확인해 보세요.'
            if sum(x < 0 for x in seen) < 2 or sum(x > 0 for x in seen) < 2:
                return _incomplete('x가 음수인 곳과 양수인 곳에 각각 서로 다른 점을 두 개 이상 표시해 주세요.')
        else:
            h, _ = self.vertex
            if h not in seen or not min(seen) < h < max(seen):
                return _incomplete('꼭짓점과 대칭축 양옆에 한 점씩 표시해 주세요.')
        if connection is None:
            return _incomplete('표시한 점을 어떻게 이어야 할지 선택해 주세요.')
        if self.reciprocal and 'break_x' not in payload:
            return _incomplete('그래프가 끊어지는 곳의 x좌표를 입력해 주세요.')
        return _DRAWN

    def check_work(self, text, resolved):
        if substituted := _SUBSTITUTED.fullmatch(text):
            x = _value(substituted[1])
            if self.reciprocal and not x:
                return False, False, 'drawing_curve_domain', '반비례식에서 분모가 0이 되지 않는 x값을 골라 보세요.'
            y = self.evaluate(x)
            if any(_value(claim) != y for claim in substituted[2].split('=')):
                return False, False, 'drawing_curve_substitution', '주어진 x값을 식에 넣어 y값과 계산을 다시 확인해 보세요.'
            if x != (0 if self.vertex is None else self.vertex[0]):
                resolved.add('curve_point_checked')
            return True, False, 'drawing_curve_substituted', '대입해 구한 좌표를 확인했어요. 이제 그래프에 점을 표시해 주세요.'
        return super().check_work(text, resolved)

    def check_step(self, text, resolved, *, require_reasoning=False):
        # Preserve the independent-assessment reason used by the shared tutor policy.
        ok, complete, code, message = super().check_step(text, resolved, require_reasoning=require_reasoning)
        if code == 'drawing_reason_needed':
            code = 'curve_reasoning_required'
        return ok, complete, code, message

    def missing_evidence(self, resolved, require_reasoning):
        if require_reasoning and 'curve_point_checked' not in resolved:
            excluded = '0이 아닌' if self.reciprocal else '꼭짓점의 x좌표와 다른'
            return f'풀이 줄에 {excluded} x값과 식에 대입해 구한 y값을 함께 적어 주세요. 예시 형식은 x=2, y=계산한 값이에요.'
        return None

    def help(self, verification, action):
        if action != 'answer' and not verification.get('first_error_step_id') and verification['steps']:
            latest = verification['steps'][-1]
            if latest['reason_code'] in {'drawing_partial', 'curve_reasoning_required'}:
                return latest['reason']
        return super().help(verification, action)

    def matches_stored(self, answer):
        return False  # A stored answer must include the student drawing and its connection.

    def answer_help(self):
        if self.reciprocal:
            description = 'x=0에서 이어지지 않는 두 곡선으로 그려요.'
        else:
            description = '꼭짓점과 양쪽 점을 이어 하나의 곡선으로 그려요.'
        return ', '.join(f'({x}, {y})' for x, y in self.model_points()) + '에 점을 표시해요. ' + description


def read_curve_drawing(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or '그래프' not in text:
        return None
    try:
        match = _CURVE_ASK.fullmatch(_compact(text))
        if not match:
            return None
        code, coefficient, vertex = _curve_expression(match['expression'])
        family = match['family']
        if family in {'반비례', '이차함수', '포물선'} and (family == '반비례') != (vertex is None):
            return None
        problem = CurveDrawing(text, code, coefficient, vertex)
        problem.model_points()
        return problem
    except (ValueError, ArithmeticError):
        return None


def curated_curve_target(row, entry):
    """Check a reviewed model graph against the formula in its original numbered task."""
    target, part = entry['target_text'], entry.get('subquestion')
    if (row['question_type'] != '단답형' or row['subquestion_number'] is not None
            or entry.get('source_choice') is not None or type(part) is not int or not 1 <= part <= 9
            or hashlib.sha256(row['answer_text'].encode()).hexdigest() != entry.get('source_model_text_sha256')):
        return None
    body = row['question_text'].translate(_PART_NUMBERS)
    parts = _NUMBERED_PART.split(body)
    if not parts[1:] or (problem := read_curve_drawing(target)) is None or problem.type_code != entry['type_code']:
        return None
    selected = [prompt for number, prompt in zip(parts[1::2], parts[2::2]) if int(number) == part]
    if not selected:
        return None
    formulas = [_compact(next(group for group in match.groups() if group is not None))
                for prompt in selected for match in MATH_SPAN.finditer(prompt)]
    equations = [formula[2:] for formula in formulas if formula.startswith('y=')]
    try:
        expected = problem.type_code, problem.coefficient, problem.vertex
        if not equations or any(_curve_expression(equation) != expected for equation in equations):
            return None
    except (ValueError, ArithmeticError):
        return None
    if '그래프를그려' not in ''.join(body.split()) and not all('그려' in text for text in selected):
        return None
    if matches_graph_drawing_answer(problem, entry['verified_model_answer']):
        return target
    return None

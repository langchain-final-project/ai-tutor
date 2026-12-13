"""일차함수의 입력·출력을 기존 대입과 일차방정식 검증에 연결한다."""

from dataclasses import dataclass, replace
from fractions import Fraction
import re

from .coordinate_problem import CoordinateProblem, check_coordinate_step, coordinate_choice, coordinate_help, read_coordinate_problem
from .guided_feedback import verified_hint_steps
from .line_reasoning import (EXTENDED_LINE_REMEDIATION, EXTENDED_LINE_TYPES, ExtendedLineProblem, check_extended_line_step,
                             extended_line_help, implicit_line_choice, read_extended_line_problem)
from .linear_system import LinearSystem, check_system_step, linear_system_choice, read_linear_system, system_help
from .linear_transform import LinearTransform, PROPORTIONAL_POINT_TYPE
from .reciprocal_problem import ReciprocalPointProblem, read_reciprocal_point
from .step_verifier import MAX_TEXT, _ExpressionIssue, _equation, _equation_sides, _tokens, expression_notation, expression_parts, expression_value, normalize_math_text
from .substitution_problem import _parse
from .system_setup_problem import SystemSetupProblem, check_system_setup_step, read_system_setup_problem, system_setup_help
from .weighted_count_problem import WeightedCountProblem, check_weighted_count_step, read_weighted_count_problem, weighted_count_help


LINEAR_FUNCTION_TYPE = '8105010'
LINEAR_FUNCTION_UNIT = (2, 1, '05')
INTERCEPT_TYPE = '8105020'
SLOPE_TYPE = '8105025'
FORMULA_SLOPE_TYPE = '8105024'
SLOPE_INTERCEPT_TYPE = '8105043'
PARALLEL_INTERCEPT_TYPE = '8105044'
SLOPE_POINT_TYPE = '8105045'
PARALLEL_POINT_TYPE = '8105046'
TWO_POINTS_TYPE = '8105047'
TWO_INTERCEPTS_TYPE = '8105050'
GRAPH_STATUS = 'linear_graph'
PARALLEL_TYPES = {PARALLEL_INTERCEPT_TYPE, PARALLEL_POINT_TYPE}
LINE_EQUATION_TYPES = {SLOPE_INTERCEPT_TYPE, SLOPE_POINT_TYPE, TWO_POINTS_TYPE, TWO_INTERCEPTS_TYPE} | PARALLEL_TYPES
GRAPH_TYPES = {
    INTERCEPT_TYPE: '일차함수의 그래프의 x절편, y절편',
    SLOPE_TYPE: '두 점을 지나는 직선의 기울기',
    SLOPE_INTERCEPT_TYPE: '기울기와 y절편이 주어질 때 일차함수의 식 구하기',
    SLOPE_POINT_TYPE: '기울기와 한 점이 주어질 때 일차함수의 식 구하기',
    TWO_POINTS_TYPE: '두 점이 주어질 때 일차함수의 식 구하기',
    TWO_INTERCEPTS_TYPE: 'x절편과 y절편이 주어질 때 일차함수의 식 구하기',
    PARALLEL_INTERCEPT_TYPE: '평행한 직선의 식과 y절편이 주어질 때 일차함수의 식 구하기',
    PARALLEL_POINT_TYPE: '평행한 직선의 식과 한 점이 주어질 때 일차함수의 식 구하기',
    FORMULA_SLOPE_TYPE: '일차함수의 그래프의 기울기',
    **EXTENDED_LINE_TYPES,
}
GRAPH_REMEDIATION = {
    INTERCEPT_TYPE: 'x절편은 y=0인 식을 풀고, y절편은 x=0을 대입해요.',
    SLOPE_TYPE: '두 점의 좌표를 같은 순서로 빼고, y의 변화량을 x의 변화량으로 나눠요.',
    SLOPE_INTERCEPT_TYPE: 'y=ax+b에서 x의 계수 a는 기울기, x=0일 때 남는 b는 y절편이에요.',
    SLOPE_POINT_TYPE: '주어진 기울기를 x의 계수로 쓰고, 점의 두 좌표를 x와 y에 대입해 상수항을 구해요.',
    TWO_POINTS_TYPE: '두 점의 y 변화량을 x 변화량으로 나눠 기울기를 구하고, 한 점의 좌표를 식에 넣어요.',
    TWO_INTERCEPTS_TYPE: 'x절편은 (x절편, 0), y절편은 (0, y절편)인 점이에요. 이 두 점을 지나는 직선의 기울기를 구해요.',
    PARALLEL_INTERCEPT_TYPE: '평행한 직선은 기울기가 같아요. 확인한 기울기와 주어진 y절편을 함수식에 넣어요.',
    PARALLEL_POINT_TYPE: '평행한 직선은 기울기가 같아요. 주어진 점의 좌표를 대입해 상수항을 구해요.',
    FORMULA_SLOPE_TYPE: 'y를 한쪽에 정리하면 x의 계수가 기울기예요.',
    **EXTENDED_LINE_REMEDIATION,
}
_EXPRESSION = r'[x0-9.\s()+*/-]+'
_VALUE = r'[0-9.\s()+*/-]+'
_STEM = re.compile(
    rf'(?:다음\s*)?(?:(?:일차\s*)?함수|(?P<direct>정비례\s*(?:관계(?:식)?|식)?))\s*'
    rf'(?:y\s*=\s*(?:f\s*\(\s*x\s*\)\s*(?:에서|에\s*대하여)\s*)?(?=f))?'
    rf'(?P<left>y|f\s*\(\s*x\s*\))\s*=\s*(?P<expression>{_EXPRESSION})'
)
_ASK = r'의\s*값(?:을\s*구(?:하여라|하시오|하세요|해\s*보세요)|은)?\s*[.。?]?'
_ASSIGNMENT = re.compile(rf'(?P<given>[xy])\s*=\s*(?P<value>{_VALUE})\s*일\s*때\s*[,，]?\s*(?P<ask>[xy])\s*{_ASK}')
_OUTPUT = re.compile(rf'f\s*\(\s*(?P<value>{_VALUE})\s*\)\s*{_ASK}')
_INPUT = re.compile(
    rf'f\s*\(\s*(?P<unknown>[A-Za-z])\s*\)\s*=\s*(?P<value>{_VALUE})\s*일\s*때\s*[,，]?\s*'
    rf'(?:상수\s*)?(?P=unknown)\s*{_ASK}'
)


def _prompt(text):
    if len(text) > MAX_TEXT or not ('함수' in text or '정비례' in text):
        return None
    try:
        text = re.sub(r'\s*(?:\\square|□)\s*$', '', normalize_math_text(text)).strip()
        return expression_notation(text.replace(r'\{', '{').replace(r'\}', '}'))
    except _ExpressionIssue:
        return None


def linear_function_choice_stem(text):
    """함수식 하나를 공유하는 소문항의 공통 조건을 꺼낸다."""
    prompt = _prompt(text)
    if prompt and (stem := _STEM.match(prompt)) and not stem['direct'] and re.fullmatch(
        r'\s*(?:일\s*때|에\s*대하여)\s*[,，]?\s*다음(?:을|의\s*값을)\s*구(?:하여라|하시오|하세요)[.。:：]?\s*',
        prompt[stem.end():],
    ):
        return f"일차함수 ${stem['left']}={stem['expression'].strip()}$에 대하여 "
    return None


def read_linear_function(source_text):
    prompt = _prompt(source_text)
    stem = _STEM.match(prompt) if prompt else None
    if stem is None:
        return None
    task = re.sub(r'^\s*(?:에\s*대하여|에서|에\s*관하여|일\s*때)\s*[,，]?\s*', '', prompt[stem.end():]).strip()
    left = ''.join(stem['left'].split())
    expression = stem['expression'].strip()
    assigned = _ASSIGNMENT.fullmatch(task) if left == 'y' else None
    requested_output = _OUTPUT.fullmatch(task) if left == 'f(x)' else None
    requested_input = _INPUT.fullmatch(task) if left == 'f(x)' else None
    try:
        if (assigned and assigned['given'] == 'x' and assigned['ask'] == 'y') or requested_output:
            slope, intercept = expression_value(expression, 'x')
            if not slope or (stem['direct'] and intercept):
                return None
            value_text = (assigned or requested_output)['value'].strip()
            value = expression_value(value_text, '')[1]
            problem = _parse({'x': value}, expression)
            label = 'y' if assigned else f"f({''.join(value_text.split())})"
            code = PROPORTIONAL_POINT_TYPE if stem['direct'] else LINEAR_FUNCTION_TYPE
            return replace(problem, source_text=source_text, result_label=label, learning_type=code) if problem else None
        if stem['direct']:
            return None
        if (assigned and assigned['given'] == 'y' and assigned['ask'] == 'x') or requested_input:
            value = expression_value((assigned or requested_input)['value'], '')[1]
            unknown = 'x' if assigned else requested_input['unknown']
            label = 'y' if assigned else f'f({unknown})'
            expression = expression.replace('x', unknown)
            return LinearTransform.from_equation(
                source_text, LINEAR_FUNCTION_TYPE, unknown, f'{label}={expression}',
                f'{value}={expression}', given=(label, value),
            )
    except _ExpressionIssue:
        return None
    return None


_GRAPH = r'(?:일차\s*함수의\s*그래프|직선)'
_ASK_INTERCEPTS = r'(?:의\s*그래프)?(?:에서|의)\s*x\s*절편\s*(?:과|및|,)\s*y\s*절편을\s*(?:각각\s*)?구(?:하여라|하시오|하세요)'
_ASK_SLOPE = r'(?:의\s*)?기울기(?:를\s*구(?:하여라|하시오|하세요)|(?:를\s*구하면|는)\s*\?)'
_POINT = rf'(?:[A-Z]\s*)?\(\s*({_VALUE})\s*,\s*({_VALUE})\s*\)'
_TWO_POINTS = rf'{_POINT}\s*(?:와|과|,)\s*{_POINT}'
_LINE_TASK = r'일차\s*함수의\s*식을\s*구(?:하여라|하시오|하세요)'
_LINE_REQUEST = re.compile(
    rf'^(.+?)\s*(?:직선을\s*그래프로\s*하는\s*)?'
    rf'(?:{_LINE_TASK}|일차\s*함수의\s*식(?:은|을\s*구하면|으로\s*옳은\s*것을\s*고르면)\s*\?)$', re.S,
)
_LINE_GIVENS = re.compile(
    rf'기울기\s*(?:가|는|:)\s*(?P<slope>{_VALUE})\s*(?:(?:이고|이며)\s*)?[,，]?\s*'
    rf'(?:y\s*절편\s*(?:이|은|:)\s*(?P<intercept>{_VALUE})\s*(?:인)?'
    rf'|점\s*{_POINT}\s*(?:을|를)\s*지나는)'
)
_LINE_POINTS = re.compile(rf'(?:다음\s*)?두\s*점\s*{_TWO_POINTS}\s*(?:을|를)\s*지나는(?:\s*직선의)?')
_PARALLEL = re.compile(
    rf'(?:(?:일차\s*함수|직선)\s*y\s*=\s*(?P<base>{_EXPRESSION})\s*(?:의\s*그래프\s*)?'
    rf'|두\s*점\s*{_TWO_POINTS}\s*(?:을|를)\s*지나는\s*직선\s*)'
    rf'(?:에|와|과)\s*평행(?:하고|하며)\s*[,，]?\s*(?P<remaining>.+)', re.S)
_PARALLEL_INTERCEPT = re.compile(rf'y\s*절편\s*(?:이|은)\s*(?P<value>{_VALUE})\s*인')
_PARALLEL_POINT = re.compile(rf'점\s*{_POINT}\s*(?:을|를)\s*지나는')
_AXIS_INTERCEPTS = re.compile(
    rf'x\s*절편\s*(?:이|은|:)\s*({_VALUE})\s*(?:이고|이며|[,，])\s*'
    rf'y\s*절편\s*(?:이|은|:)\s*({_VALUE})\s*(?:인)?(?:\s*직선)?'
)


@dataclass(frozen=True)
class GraphProblem:
    source_text: str
    type_code: str
    answers: tuple[Fraction, ...]
    expression: str = ''
    change: tuple[Fraction, Fraction] = ()
    point: tuple[Fraction, Fraction] | None = None

    @property
    def instruction(self):
        if self.type_code == SLOPE_TYPE:
            return '두 점의 변화량으로 기울기를 구해 적어 주세요.'
        if self.type_code in LINE_EQUATION_TYPES:
            return '주어진 조건을 이용해 y를 x의 식으로 나타내 주세요.'
        if self.type_code == FORMULA_SLOPE_TYPE:
            return '함수식에서 기울기를 찾아 적어 주세요.'
        return 'x절편과 y절편을 각각 적어 주세요. 예: x절편=2, y절편=3'

    @property
    def key(self):
        if self.type_code == SLOPE_TYPE:
            return self.type_code, self.points
        if self.type_code == FORMULA_SLOPE_TYPE:
            return self.type_code, self.answers, self.intercept
        if self.type_code in LINE_EQUATION_TYPES:
            return 'linear_function_equation', self.answers
        return self.type_code, self.answers

    points: tuple[tuple[Fraction, Fraction], ...] = ()
    intercept: Fraction | None = None


def _graph_text(text):
    return expression_notation(normalize_math_text(text)).strip(' .。')


def _parallel_problem(source, conditions):
    parallel = _PARALLEL.fullmatch(conditions)
    if not parallel:
        return None
    if parallel['base']:
        slope, base_intercept = expression_value(parallel['base'], 'x')
    else:
        x1, y1, x2, y2 = (expression_value(value, '')[1] for value in parallel.groups()[1:5])
        if x1 == x2:
            return None
        slope = (y2 - y1) / (x2 - x1)
        base_intercept = y1 - slope * x1
    if not slope:
        return None
    remaining = parallel['remaining'].strip()
    if intercept := _PARALLEL_INTERCEPT.fullmatch(remaining):
        value = expression_value(intercept['value'], '')[1]
        return GraphProblem(source, PARALLEL_INTERCEPT_TYPE, (slope, value)) if value != base_intercept else None
    elif match := _PARALLEL_POINT.fullmatch(remaining):
        point = tuple(expression_value(value, '')[1] for value in match.groups())
    else:
        return None
    x, y = point
    value = y - slope * x
    return GraphProblem(source, PARALLEL_POINT_TYPE, (slope, value), point=point) if value != base_intercept else None


def _read_line_equation(source, body):
    body = re.sub(r'^다음\s*중\s*', '', body)
    request = _LINE_REQUEST.fullmatch(body)
    if not request:
        short = re.fullmatch(r'(.+?)\s*(?:직선의\s*식|일차함수의\s*그래프의\s*식)을\s*구(?:하여라|하시오|하세요)', body)
        return _parallel_problem(source, short[1].strip()) if short else None
    conditions = re.sub(r'\s*직선\s*$', '', request[1].strip())
    if parallel := _parallel_problem(source, conditions):
        return parallel
    if specified := _LINE_POINTS.fullmatch(conditions):
        x1, y1, x2, y2 = (expression_value(value, '')[1] for value in specified.groups())
        points, code = ((x1, y1), (x2, y2)), TWO_POINTS_TYPE
    elif specified := _AXIS_INTERCEPTS.fullmatch(conditions):
        x, y = (expression_value(value, '')[1] for value in specified.groups())
        points, code = ((x, Fraction(0)), (Fraction(0), y)), TWO_INTERCEPTS_TYPE
    else:
        points = ()
    if points:
        (x1, y1), (x2, y2) = points
        dx, dy = x2 - x1, y2 - y1
        if not dx or not dy:
            return None
        slope = dy / dx
        return GraphProblem(source, code, (slope, y1 - slope * x1),
                            change=(dx, dy), point=points[0], points=points)
    givens = _LINE_GIVENS.fullmatch(conditions)
    if givens is None:
        return None
    slope = expression_value(givens['slope'], '')[1]
    if not slope:
        return None
    if givens['intercept'] is not None:
        intercept = expression_value(givens['intercept'], '')[1]
        return GraphProblem(source, SLOPE_INTERCEPT_TYPE, (slope, intercept))
    x, y = (expression_value(value, '')[1] for value in givens.groups()[2:])
    intercept = _equation(f'{y}=({slope})*({x})+b', 'b')['root']
    return GraphProblem(source, SLOPE_POINT_TYPE if x else SLOPE_INTERCEPT_TYPE, (slope, intercept), point=(x, y))


def read_graph_problem(text):
    if len(text) > MAX_TEXT:
        return None
    if system := read_linear_system(text):
        return system
    if line := read_extended_line_problem(text):
        return line
    if reciprocal := read_reciprocal_point(text):
        return reciprocal
    if setup := read_system_setup_problem(text):
        return setup
    if weighted := read_weighted_count_problem(text):
        return weighted
    if coordinate := read_coordinate_problem(text):
        return coordinate
    if not any(term in text for term in ('절편', '기울기', '함수', '평행')):
        return None
    try:
        body = _graph_text(text)
        if direct := re.fullmatch(rf'(?:다음\s*)?일차\s*함수\s*y\s*=\s*({_EXPRESSION})\s*(?:의\s*그래프)?\s*{_ASK_SLOPE}', body):
            slope, intercept = expression_value(direct[1], 'x')
            if slope:
                return GraphProblem(text, FORMULA_SLOPE_TYPE, (slope,), intercept=intercept)
        if match := re.fullmatch(rf'(?:다음\s*)?일차\s*함수\s*y\s*=\s*({_EXPRESSION})\s*{_ASK_INTERCEPTS}', body):
            expression = match[1].strip()
            x = _equation(f'0={expression}', 'x')['root']
            if x is not None:
                return GraphProblem(text, INTERCEPT_TYPE, (x, expression_value(expression, 'x')[1]), expression)
        elif match := re.fullmatch(rf'(?:다음\s*)?두\s*점\s*{_TWO_POINTS}\s*(?:을|를)\s*지나는\s*{_GRAPH}\s*{_ASK_SLOPE}', body):
            x1, y1, x2, y2 = (expression_value(value, '')[1] for value in match.groups())
            dx, dy = x2 - x1, y2 - y1
            if dx:
                return GraphProblem(text, SLOPE_TYPE, (dy / dx,), change=(dx, dy),
                                    points=tuple(sorted(((x1, y1), (x2, y2)))))
        stem, *options = body.split('①', 1)
        return _read_line_equation(text, stem.strip() if options else body)
    except _ExpressionIssue:
        return None
    return None


def graph_choice(prefix, part):
    """공통 지시문이 있는 소문항을 조건이 완전한 한 문제로 만든다."""
    if coordinate := coordinate_choice(prefix, part):
        return coordinate
    if system := linear_system_choice(prefix, part):
        return system
    if not any(term in prefix for term in ('절편', '기울기', '함수')):
        return None
    try:
        header = _graph_text(prefix)
        if implicit := implicit_line_choice(prefix, part):
            return implicit
    except _ExpressionIssue:
        return None
    if re.fullmatch(rf'다음\s*일차\s*함수의\s*그래프{_ASK_INTERCEPTS}', header):
        return f'일차함수 {part.strip()}의 그래프에서 x절편과 y절편을 각각 구하여라.'
    if re.fullmatch(rf'다음\s*두\s*점을\s*지나는\s*{_GRAPH}\s*{_ASK_SLOPE}', header):
        points = re.sub(r'\s*(?:\\square|□)\s*\$?\s*$', '', part).strip().strip('$').strip()
        return f'두 점 ${points}$을 지나는 직선의 기울기를 구하여라.'
    if re.fullmatch(rf'다음\s*일차\s*함수의\s*그래프{_ASK_SLOPE}', header):
        return f'일차함수 {part.strip()}의 그래프의 기울기를 구하여라.'
    if re.fullmatch(
        rf'(?:다음(?:을\s*그래프로\s*하는|\s*직선을\s*그래프로\s*하는|\s*주어진\s*기울기와\s*한\s*점을\s*지나는)\s*{_LINE_TASK}'
        rf'|(?:기울기와\s*y\s*절편이\s*다음과\s*같을\s*때\s*[,]?\s*'
        rf'|x\s*절편과\s*y\s*절편이\s*다음과\s*같은\s*직선을\s*그래프로\s*하는\s*){_LINE_TASK})', header,
    ):
        conditions = re.sub(r'\s*직선\s*$', '', part.strip())
        return conditions + ' 일차함수의 식을 구하여라.'
    return None


def graph_choice_stem(text):
    """선택형 원문에서 문항 본문을 분리한다."""
    stem = re.split(r'[①-⑳]|(?<![A-Za-z0-9\\])\([1-9]\d?\)', text, 1)[0].strip()
    stem = re.sub(r'^다음\s*중\s*', '', stem)
    return stem.replace('기울기들 구하면?', '기울기를 구하면?')


def _slope_terms(text, *, only_quotient=False):
    tokens = [token.value for token in _tokens(text, '')]
    while tokens and tokens[0] == '(' and tokens[-1] == ')':
        depth = 0
        for index, token in enumerate(tokens):
            depth += (token == '(') - (token == ')')
            if depth == 0:
                break
        if index != len(tokens) - 1:
            break
        tokens = tokens[1:-1]
    depth = 0
    divisions = []
    for index, token in enumerate(tokens):
        if depth == 0:
            if token == '/':
                divisions.append(index)
            elif only_quotient and token in {'+', '-', '*'} and index and tokens[index - 1] != '/':
                return None
        depth += (token == '(') - (token == ')')
    if len(divisions) == 1:
        split = divisions[0]
        return tuple(expression_value(''.join(side), '')[1] for side in (tokens[:split], tokens[split + 1:]))
    return None


def _slope_parts(text):
    text = re.sub(r'^답\s*[:：]?\s*', '', _graph_text(text))
    return expression_parts(re.sub(r'^(?:기울기|m)\s*[:：=]\s*', '', text), '')


def _check_line_equation(problem, text):
    slope, intercept = problem.answers
    slope_error = 'line_slope_changed', 'y를 한쪽에 정리했을 때 x의 계수가 주어진 기울기와 달라요.'
    intercept_error = 'line_intercept_changed', '상수항과 문제에 주어진 조건을 확인해 주세요.'
    text = re.sub(r'\bf\s*\(\s*x\s*\)', 'y', text)
    if re.fullmatch(r'y\s*=\s*[am]\s*\*?\s*x\s*\+\s*b', text):
        return True, False, 'line_template', '일차함수의 식을 세우는 형태를 적었어요.'
    if assignment := re.fullmatch(r'(?:[am]|기울기)\s*[:=]\s*(.+)', text):
        value = expression_value(assignment[1], '')[1]
        if value != slope:
            return False, False, *slope_error
        return True, False, 'line_slope_known', '주어진 기울기를 확인했어요.'
    if template := re.fullmatch(r'y\s*=\s*(.+)\s*\+\s*b', text):
        actual_slope, constant = expression_value(template[1], 'x')
        if actual_slope != slope:
            return False, False, *slope_error
        if constant:
            return False, False, *intercept_error
        return True, False, 'line_slope_known', '확인한 기울기를 x의 계수에 넣었어요.'
    if 'b' in text and 'x' not in text and 'y' not in text:
        parsed = _equation(text, 'b')
        if parsed['root'] != intercept:
            return False, False, *intercept_error
        progress = 'line_intercept_known' if parsed['complete'] else 'line_intercept_work'
        return True, False, progress, '상수항을 구하는 풀이를 확인했어요.'

    # 두 문자의 계수를 같은 파서에서 읽어 등식의 양쪽을 한 번에 비교한다.
    left, right = _equation_sides(text, 'xy')
    y_coefficient = left.second_coefficient - right.second_coefficient
    if not y_coefficient:
        raise _ExpressionIssue('graph_notation', 'y가 들어 있는 식을 확인해 주세요.')
    if right.coefficient - left.coefficient != slope * y_coefficient:
        return False, False, *slope_error
    if right.constant - left.constant != intercept * y_coefficient:
        return False, False, *intercept_error
    left_text, right_text = text.split('=')
    complete = (left_text.strip() == 'y' and 'y' not in right_text
                or right_text.strip() == 'y' and 'y' not in left_text)
    return True, complete, 'verified_line_equation', '주어진 조건과 같은 직선을 나타내요.'


def check_graph_step(problem, text, resolved):
    if isinstance(problem, ExtendedLineProblem):
        return check_extended_line_step(problem, text, resolved)
    if isinstance(problem, ReciprocalPointProblem):
        return problem.check_step(text, resolved)
    if isinstance(problem, SystemSetupProblem):
        return check_system_setup_step(problem, text, resolved)
    if isinstance(problem, WeightedCountProblem):
        return check_weighted_count_step(problem, text, resolved)
    if isinstance(problem, LinearSystem):
        return check_system_step(problem, text, resolved)
    if isinstance(problem, CoordinateProblem):
        return check_coordinate_step(problem, text)
    if problem.type_code in {SLOPE_TYPE, FORMULA_SLOPE_TYPE}:
        parts = _slope_parts(text)
        matches = all(value[1] == problem.answers[0] for _, value in parts)
        if not matches:
            if problem.type_code == FORMULA_SLOPE_TYPE:
                return False, False, 'slope_value_changed', GRAPH_REMEDIATION[problem.type_code]
            dx, dy = problem.change
            if dy and any(_slope_terms(part) in ((dy, -dx), (-dy, dx)) for part, _ in parts):
                return False, False, 'slope_point_order', '두 좌표의 차를 같은 점 순서로 구했는지 확인해 주세요.'
            return False, False, 'slope_value_changed', '두 점의 y 변화량을 x 변화량으로 나눈 값과 달라요.'
        final = ''.join(parts[-1][0].split())
        number = r'[+-]?(?:\d+(?:/\d+|\.\d*)?|\.\d+)'
        complete = re.fullmatch(rf'{number}|[+-]?\({number}\)', final) is not None
        return True, complete, 'verified_slope', '주어진 직선의 기울기와 같은 값이에요.'

    text = re.sub(r'^답\s*[:：]?\s*', '', _graph_text(text))
    if problem.type_code in LINE_EQUATION_TYPES:
        return _check_line_equation(problem, text)

    parts = re.split(r'[,，]', text)
    if len(parts) == 2 and all(not re.search('[A-Za-z가-힣]', part) for part in parts):
        parts = [f'{axis}={part}' for axis, part in zip('xy', parts)]
    checked = set()
    for part in parts:
        part = re.sub(r'\s*절편\s*[:：=]\s*', '=', part.strip())
        if match := re.fullmatch(r'([xy])\s*=\s*(.+)', part):
            axis, value = match.groups()
            if axis == 'y' and 'x' in value:
                matches = expression_value(value, 'x') == expression_value(problem.expression, 'x')
            else:
                matches = expression_value(value, '')[1] == problem.answers['xy'.index(axis)]
                if matches:
                    checked.add(axis)
        elif 'x' in part and 'y' not in part:
            parsed = _equation(part, 'x')
            matches = parsed['root'] == problem.answers[0]
            if matches and parsed['complete']:
                checked.add('x')
        else:
            raise _ExpressionIssue('graph_notation', 'x절편과 y절편을 구분해 적어 주세요.')
        if not matches:
            return False, False, 'intercept_value_changed', '축과 만나는 점에서는 다른 쪽 좌표가 0이에요. 대입한 값을 확인해 주세요.'
    resolved.update(checked)
    return True, resolved == {'x', 'y'}, 'verified_intercepts', '이 줄의 식이나 절편을 확인했어요.'


def slope_progress(problem, verification):
    """현재 풀이의 연속된 유효 구간에서 두 변화량과 최종 계산의 근거를 찾는다."""
    dx, dy = problem.change
    point_order_step_id = None
    for row in verification['steps']:
        if row['skipped']:
            continue
        if row['judgement'] != 'correct':
            break
        if any(_slope_terms(part, only_quotient=True) in ((dy, dx), (-dy, -dx))
               for part, _ in _slope_parts(row['text'])):
            point_order_step_id = row['step_id']
            break
    return {'point_order_step_id': point_order_step_id,
            'calculation_complete': verification['judgement'] == 'correct' and verification['completion'] == 'complete'}


def _line_help(problem, verification, action):
    if action == 'answer':
        slope, intercept = problem.answers
        coefficient = 'x' if slope == 1 else '-x' if slope == -1 else (
            f'{slope}x' if slope.denominator == 1 else f'({slope})*x')
        constant = (f'+{intercept}' if intercept > 0 else str(intercept)) if intercept else ''
        if problem.point is not None:
            x, y = problem.point
            explanation = f'점 ({x}, {y})를 지나므로 {y}=({slope})*({x})+b예요. 이 식에서 b={intercept}예요.'
            if problem.change:
                dx, dy = problem.change
                explanation = f'y의 변화량 {dy}를 x의 변화량 {dx}(으)로 나눈 기울기는 {slope}예요. ' + explanation
        else:
            explanation = f'x의 계수는 기울기 {slope}이고 상수항은 y절편 {intercept}예요.'
        prefix = '평행한 두 직선의 기울기는 같아요. ' if problem.type_code in PARALLEL_TYPES else ''
        return f'일차함수의 식은 y={coefficient}{constant}예요. {prefix}{explanation}'
    preceding, error = verified_hint_steps(verification)
    if error and error['reason_code'] == 'line_slope_changed':
        if problem.type_code in PARALLEL_TYPES:
            return '평행한 직선은 기울기가 같아요. 주어진 직선의 기울기와 방금 적은 식의 x의 계수를 비교해 볼까요?'
        if problem.change:
            return '두 점의 좌표 차를 같은 순서로 구했나요? y의 변화량을 x의 변화량으로 나눠 기울기를 확인해 볼까요?'
        return 'y를 한쪽에 정리하면 x의 계수가 기울기예요. 표시된 줄에서 그 계수가 문제에 나온 기울기와 같은지 확인해 볼까요?'
    if error and error['reason_code'] == 'line_intercept_changed':
        if problem.point is not None:
            return '직선 위의 점은 함수식을 만족해요. 표시된 줄에서 점의 좌표를 넣었을 때 양쪽 값이 같은지 확인해 볼까요?'
        return 'x가 0이면 x가 붙은 항이 사라져요. 표시된 줄의 상수항이 주어진 y절편과 같은지 확인해 볼까요?'
    stage = preceding['reason_code'] if preceding else None
    if stage == 'line_slope_known':
        return ('기울기를 확인했어요. 이제 점의 두 좌표를 x와 y에 대입해 볼까요?'
                if problem.point is not None
                else '기울기를 확인했어요. 주어진 y절편을 식의 어느 자리에 써야 할까요?')
    if stage == 'line_intercept_work':
        return '상수항을 구하는 등식을 확인했어요. 양변에 같은 연산을 해서 b를 혼자 남겨 볼까요?'
    if stage == 'line_intercept_known':
        return '상수항을 구했어요. 구한 상수항과 주어진 기울기를 한 함수식에 써 볼까요?'
    if stage == 'verified_line_equation':
        return '같은 직선을 나타내는 등식이에요. y만 한쪽에 남겨서 함수식으로 정리해 볼까요?'
    if problem.change:
        return GRAPH_REMEDIATION[problem.type_code] + ' 먼저 두 점의 좌표를 확인해 볼까요?'
    return GRAPH_REMEDIATION[problem.type_code] + (
        ' 주어진 점의 좌표를 어디에 넣으면 될까요?' if problem.point is not None
        else ' 기울기와 y절편은 식의 어느 자리에 들어갈까요?')


def graph_follow_up(problem, question):
    """확인된 조건에서 이유를 설명할 수 있는 질문에 계산 결과 없이 답한다."""
    if not re.search(r'왜|이유', question):
        return None
    if problem.type_code == SLOPE_TYPE and re.search(r'순서|반대|부호', question):
        return '두 점의 순서를 함께 바꾸면 분자와 분모에 각각 −1을 곱한 셈이라 나눈 값이 같아요.'
    if problem.type_code == SLOPE_TYPE and re.search(r'수평|(?:높이|y\s*(?:좌표|값)).{0,8}같', question):
        return 'y좌표가 같으면 두 점은 같은 높이에 있어요. 기울기의 분자는 두 높이의 차이예요.'
    if problem.type_code in LINE_EQUATION_TYPES and problem.point is not None and re.search(r'대입|좌표', question):
        return ('직선 위의 점은 그 직선의 함수식을 만족해요. 점의 두 좌표를 x와 y에 넣으면 '
                '이미 알고 있는 기울기와 함께 상수항을 구할 수 있어요.')
    if problem.type_code in {SLOPE_INTERCEPT_TYPE, PARALLEL_INTERCEPT_TYPE} and re.search(r'y\s*절편|상수항', question):
        return 'y축 위의 점에서는 x가 0이라 x항이 사라져요. 이때 남는 상수항이 y절편이에요.'
    return None


def graph_help(problem, verification, action, *, progress=None):
    if isinstance(problem, ExtendedLineProblem):
        return extended_line_help(problem, verification, action)
    if isinstance(problem, ReciprocalPointProblem):
        return problem.help(verification, action)
    if isinstance(problem, SystemSetupProblem):
        return system_setup_help(problem, verification, action)
    if isinstance(problem, WeightedCountProblem):
        return weighted_count_help(problem, verification, action)
    if isinstance(problem, LinearSystem):
        return system_help(problem, verification, action)
    if isinstance(problem, CoordinateProblem):
        return coordinate_help(problem, action)
    if problem.type_code in LINE_EQUATION_TYPES:
        return _line_help(problem, verification, action)
    if problem.type_code == FORMULA_SLOPE_TYPE:
        if action == 'answer':
            return f'기울기는 {problem.answers[0]}이에요. {GRAPH_REMEDIATION[problem.type_code]}'
        return GRAPH_REMEDIATION[problem.type_code]
    if action == 'answer':
        if problem.type_code == SLOPE_TYPE:
            dx, dy = problem.change
            return f'기울기는 {problem.answers[0]}이에요. y의 변화량 {dy}를 x의 변화량 {dx}(으)로 나눠요.'
        x, y = problem.answers
        return f'x절편은 {x}, y절편은 {y}예요. y=0인 식을 풀고, 함수식에 x=0을 대입해요.'
    if problem.type_code == SLOPE_TYPE:
        if any(row.get('reason_code') == 'slope_point_order' for row in verification['steps']):
            return '분자와 분모 모두 같은 점에서 출발해 보세요. y₂−y₁이면 x₂−x₁을 써야 해요.'
        if progress and verification['judgement'] == 'correct' and progress['point_order_step_id']:
            return '두 변화량을 같은 점 순서로 적었어요. 지금 적은 분자의 값을 분모의 값으로 나눠 기울기를 정리해 볼까요?'
        return 'x와 y의 변화량을 같은 점 순서로 각각 구해 볼까요? 기울기는 y의 변화량을 x의 변화량으로 나눈 값이에요.'
    return 'x축 위에서는 y=0이고 y축 위에서는 x=0이에요. 아직 적지 않은 절편에 해당하는 값을 대입해 볼까요?'

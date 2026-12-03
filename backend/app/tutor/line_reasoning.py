"""일차방정식의 그래프와 교점 뒤의 풀이를 정확한 계수로 확인한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .guided_feedback import verified_hint_steps
from .linear_system import LINE_INTERSECTION, LinearSystem, check_system_step, solve_system_rows, system_row_key, _row
from .step_verifier import (MAX_TEXT, _ExpressionIssue, _equation, _equation_sides,
                            expression_notation, expression_parts, expression_value, is_simplified_expression,
                            normalize_math_text)


LINE_REWRITE = '8105061'
LINE_FEATURES = '8105062'
LINE_THROUGH_INTERSECTION = '8105079'
CONCURRENT_LINES = '8105080'
LINE_FINAL_NEEDS_WORK = 'line_final_needs_work'
EXTENDED_LINE_TYPES = {
    LINE_REWRITE: '일차방정식을 y=ax+b의 꼴로 고치기',
    LINE_FEATURES: '일차방정식의 그래프의 기울기, x절편, y절편',
    LINE_THROUGH_INTERSECTION: '두 직선의 교점을 지나는 직선의 방정식',
    CONCURRENT_LINES: '한 점에서 만나는 세 직선',
}
EXTENDED_LINE_REMEDIATION = {
    LINE_REWRITE: 'x항과 상수항을 옮기고 y의 계수로 양변을 나누어 보세요.',
    LINE_FEATURES: 'y만 한쪽에 남기면 기울기와 y절편을 읽을 수 있어요. x절편을 구할 때는 y=0을 넣어요.',
    LINE_THROUGH_INTERSECTION: '두 직선의 식을 연립해서 두 식을 모두 만족하는 점을 구해 보세요.',
    CONCURRENT_LINES: '미지수가 없는 두 직선의 식을 연립해 공통으로 지나는 점을 구해 보세요.',
}
_ASK = r'구(?:하여라|하시오|하세요|하면)'
_EQUATION = r'[xy0-9.\s()+*/=-]+'
_PARAMETER_EQUATION = r'[a-z0-9.\s()+*/=-]+'
_NUMBER = r'[0-9.\s()+*/-]+'
_IMPLICIT_LINE = r'일차\s*방정식'
_LINE_KIND = rf'(?:{_IMPLICIT_LINE}|직선)'
_EQUATION_PAIR = rf'({_EQUATION})\s*(?:[,，]|와|과)\s*({_EQUATION})'
_POINT = rf'(?:점\s*)?(?:[A-Z]\s*)?\(({_NUMBER}),\s*({_NUMBER})\)'
_LINE_TASK = (
    rf'(?:직선의\s*방정식|직선을\s*그래프로\s*하는\s*일차함수의\s*식)(?:을\s*{_ASK}|은)'
)
_REWRITE = re.compile(
    rf'(?:다음\s*)?{_IMPLICIT_LINE}\s*({_EQUATION})\s*[을를]\s*(?:일차함수\s*)?'
    rf'y\s*=\s*(?:f\s*\(\s*x\s*\)|a\s*x\s*\+\s*b)\s*의\s*꼴로\s*'
    r'(?:나타낸\s*것은|(?:나타내|고치)(?:라|어라|시오|세요|면)|고쳐라)'
    rf'|다음\s*일차함수\s*중\s*그\s*그래프가\s*{_IMPLICIT_LINE}\s*({_EQUATION})'
    r'\s*의\s*그래프와\s*같은\s*것은'
)
_FEATURE = r'(?:기울기|[xy]\s*절편)'
_FEATURE_LIST = rf'({_FEATURE}(?:\s*(?:와|과|및|,)\s*{_FEATURE}){{0,2}})'
_FEATURE_LABEL = re.compile(rf'({_FEATURE})\s*[:=：]\s*(.+)')
_FEATURES = re.compile(
    rf'(?:다음\s*)?{_IMPLICIT_LINE}\s*({_EQUATION})\s*의\s*'
    r'(?:해를\s*좌표평면\s*위에\s*나타낼\s*때\s*,\s*|그래프\s*(?:의|에서)\s*)'
    rf'{_FEATURE_LIST}\s*(?:[을를]\s*(?:각각\s*|차례로\s*)?(?:바르게\s*구한\s*것은|{_ASK})|[은는])'
)
_FEATURE_CHOICE = re.compile(
    rf'다음\s*{_IMPLICIT_LINE}의\s*그래프의\s*{_FEATURE_LIST}\s*[을를]\s*(?:각각\s*|차례로\s*)?{_ASK}'
)
_THROUGH_HEAD = (
    rf'두\s*{_LINE_KIND}\s*{_EQUATION_PAIR}\s*의\s*(?:그래프의\s*)?교점'
)
_THROUGH_POINT = re.compile(
    rf'{_THROUGH_HEAD}\s*[과와]\s*{_POINT}\s*[을를]\s*지나는\s*{_LINE_TASK}'
)
_THROUGH_SLOPE = re.compile(
    rf'{_THROUGH_HEAD}\s*[을를]\s*지나고\s*,?\s*'
    rf'(?:기울기가\s*({_NUMBER})\s*인\s*|{_LINE_KIND}\s*({_EQUATION})\s*(?:의\s*그래프)?'
    rf'\s*(?:와|과|에)\s*평행한\s*){_LINE_TASK}'
)
_PARAMETER_TASK = (
    rf'(?:일\s*)?때\s*,?\s*(?:상수\s*)?([a-wz])\s*의\s*값(?:은|을\s*{_ASK})'
)
_CONCURRENT_POINT = re.compile(
    rf'{_THROUGH_HEAD}\s*이\s*직선\s*({_PARAMETER_EQUATION})\s*위에\s*있을\s*{_PARAMETER_TASK}'
)
_CONCURRENT_REVERSED = re.compile(
    rf'{_IMPLICIT_LINE}\s*({_PARAMETER_EQUATION})\s*의\s*그래프가\s*'
    rf'(?:두\s*직선\s*{_EQUATION_PAIR}\s*의|연립방정식\s*{_EQUATION_PAIR}\s*의\s*두\s*방정식의)'
    rf'\s*그래프의\s*교점을\s*지날\s*{_PARAMETER_TASK}'
)
_CONCURRENT_THREE = re.compile(
    rf'세\s*(?:일차\s*)?(?:방정식|직선)\s*({_PARAMETER_EQUATION})\s*,\s*'
    rf'({_PARAMETER_EQUATION})\s*,\s*({_PARAMETER_EQUATION})\s*(?:의\s*그래프가|이)\s*'
    rf'한\s*점에서\s*만날\s*{_PARAMETER_TASK}'
)
_ARRAY = re.compile(r'(?:\\\{\s*)?\\begin\{(?:array|cases|aligned)\}(?:\{[lcr]+\})?(.*?)'
                    r'\\end\{(?:array|cases|aligned)\}\s*(?:\\\}|\.(?=\s*의))?', re.S)


@dataclass(frozen=True)
class ExtendedLineProblem:
    source_text: str
    type_code: str
    answers: tuple[Fraction, ...]
    equation: str
    fields: tuple[str, ...] = ()
    intersection: LinearSystem | None = None
    parameter: str = ''
    explicit_y: bool = False

    @property
    def instruction(self):
        if self.type_code == LINE_REWRITE:
            return '식을 바꾼 과정을 적고 y만 한쪽에 남겨 주세요.'
        if self.type_code == LINE_FEATURES:
            return '식을 정리한 과정과 ' + ', '.join(self.fields) + '을 차례로 적어 주세요.'
        return ('두 직선의 교점을 먼저 적고 그 점을 이용해 ' +
                ('구하는 직선의 식' if self.type_code == LINE_THROUGH_INTERSECTION else '미지수의 값') +
                '을 적어 주세요.')

    @property
    def key(self):
        if self.intersection:
            # 다른 직선의 조건으로 이어지는 과정을 구분하고 식의 단순 배수는 합친다.
            return self.type_code, self.intersection.key, self.answers
        return self.type_code, system_row_key(_row(self.equation)), self.fields


def _text(text):
    return expression_notation(normalize_math_text(text)).strip(' .。?？')


def _value(text):
    return expression_value(text, '')[1]


def _features(text):
    return tuple(re.sub(r'\s+', '', field) for field in re.findall(_FEATURE, text))


def implicit_line_choice(prefix, part):
    if header := _FEATURE_CHOICE.fullmatch(_text(prefix)):
        return f'일차방정식 {part.strip()}의 그래프의 {header[1]}을 차례로 구하여라.'
    return None


def _implicit_problem(source, body):
    if rewrite := _REWRITE.fullmatch(body):
        equation = rewrite[1] or rewrite[2]
        fields, code = (), LINE_REWRITE
    elif features := _FEATURES.fullmatch(body):
        equation = features[1]
        fields, code = _features(features[2]), LINE_FEATURES
    else:
        return None
    a, b, c = _row(equation)
    if not a or not b or len(set(fields)) != len(fields):
        return None
    values = {'기울기': -a / b, 'x절편': c / a, 'y절편': c / b}
    answers = tuple(values[field] for field in fields) if fields else (values['기울기'], values['y절편'])
    return ExtendedLineProblem(source, code, answers, equation, fields)


def _intersection(source, first, second):
    rows = (_row(first), _row(second))
    point = solve_system_rows(rows)
    return LinearSystem(source, LINE_INTERSECTION, (first, second), rows, point) if point is not None else None


def _through_problem(source, body):
    points = _THROUGH_POINT.fullmatch(body)
    conditions = points or _THROUGH_SLOPE.fullmatch(body)
    intersection = _intersection(source, *conditions.groups()[:2]) if conditions else None
    if intersection is None:
        return None
    x, y = intersection.answers
    explicit_y = '일차함수의' in body
    if points:
        px, py = map(_value, points.groups()[2:])
        if (px, py) == (x, y):
            return None
        a, b = py - y, x - px
    elif conditions[4]:
        a, b, base_constant = _row(conditions[4])
        if not (a or b):
            return None
    else:
        a, b = -_value(conditions[3]), Fraction(1)
    if explicit_y and (not a or not b):
        return None
    c = a * x + b * y
    if not points and conditions[4] and base_constant == c:
        return None  # 한 점에서 만나거나 일치하는 직선은 평행 조건과 맞지 않는다.
    answer = system_row_key((a, b, c))
    equation = f'({a})x+({b})y={c}'
    return ExtendedLineProblem(source, LINE_THROUGH_INTERSECTION, answer, equation,
                               intersection=intersection, explicit_y=explicit_y)


def _parameter_problem(source, body):
    if match := _CONCURRENT_POINT.fullmatch(body):
        first, second, equation, parameter = match.groups()
    elif match := _CONCURRENT_REVERSED.fullmatch(body):
        equation, first, second, alt_first, alt_second, parameter = match.groups()
        first, second = (first, second) if first else (alt_first, alt_second)
    elif match := _CONCURRENT_THREE.fullmatch(body):
        *equations, parameter = match.groups()
        if sum(parameter in equation for equation in equations) != 1:
            return None
        equation = next(equation for equation in equations if parameter in equation)
        first, second = (other for other in equations if other != equation)
    else:
        return None
    intersection = _intersection(source, first, second)
    if intersection is None:
        return None
    x, y = intersection.answers
    substituted = equation.translate(str.maketrans({'x': f'({x})', 'y': f'({y})'}))
    value = _equation(substituted, parameter)['root']
    if value is None or not any(_row(equation.replace(parameter, f'({value})'))[:2]):
        return None
    return ExtendedLineProblem(source, CONCURRENT_LINES, (value,), substituted,
                               intersection=intersection, parameter=parameter)


def read_extended_line_problem(source):
    stem = re.split(r'[①-⑳]', source, maxsplit=1)[0]
    if len(stem) > MAX_TEXT or not re.search(rf'{_IMPLICIT_LINE}|교점|한\s*점에서', stem):
        return None
    try:
        normalized = normalize_math_text(stem)
        normalized = re.sub(r'\s*(?:\\square|□)\s*$', '', normalized)
        normalized = _ARRAY.sub(lambda match: re.sub(r'\\+', ',', match[1]), normalized)
        body = expression_notation(normalized).strip(' .。?？')
        return _implicit_problem(source, body) or _through_problem(source, body) or _parameter_problem(source, body)
    except _ExpressionIssue:
        return None


def _isolated_y(text):
    left, right = text.split('=')
    if left.strip() == 'y' and 'y' not in right:
        return right.strip()
    if right.strip() == 'y' and 'y' not in left:
        return left.strip()
    return None


def _simplified_y(text):
    expression = _isolated_y(text)
    if expression is None:
        return False
    # 계수·상수의 숫자 괄호는 부호와 분수를 나타낼 때도 그대로 허용한다.
    number = r'(?:\d+(?:\.\d*)?|\.\d+)'
    expression = re.sub(rf'\(([+-]?{number}(?:/{number})?)\)', r'\1', ''.join(expression.split()))
    expression = expression.replace('+-', '-').replace('-+', '-').replace('--', '+').replace('++', '+')
    return is_simplified_expression(expression, 'x')


def _equation_answer(text):
    return re.sub(r'\bf\s*\(\s*x\s*\)', 'y', text)


def _feature_answers(problem, text):
    parts = re.split(r'[,，]', text)
    labelled = [_FEATURE_LABEL.fullmatch(part.strip()) for part in parts]
    if all(labelled):
        pairs = [(''.join(item[1].split()), item[2]) for item in labelled]
        if len({field for field, _ in pairs}) != len(pairs) or any(field not in problem.fields for field, _ in pairs):
            raise _ExpressionIssue('line_feature_notation', '문제에서 묻는 기울기와 절편만 구분해서 적어 주세요.')
    elif len(parts) == len(problem.fields) and not re.search(r'[A-Za-z가-힣]', text):
        pairs = list(zip(problem.fields, parts))
    else:
        return None
    return {field: all(value[1] == problem.answers[problem.fields.index(field)] for _, value in expression_parts(value, ''))
            for field, value in pairs}


def _step(matches, complete, code, message):
    return matches, matches and complete, code, message


def _changed_line():
    return _step(False, False, 'line_rearrangement_changed', '이 식은 원래 일차방정식과 다른 직선을 나타내요.')


def _sides_key(text):
    return frozenset((part.coefficient, part.second_coefficient, part.constant) for part in _equation_sides(text, 'xy'))


def _features_progress(problem, resolved):
    all_values = resolved.issuperset(problem.fields)
    if 'work' in resolved:
        return all_values, 'line_features_values'
    return False, LINE_FINAL_NEEDS_WORK if all_values else 'line_features_needs_work'


def _check_implicit(problem, text, resolved):
    if problem.fields and (provided := _feature_answers(problem, text)) is not None:
        if wrong := next((field for field, matches in provided.items() if not matches), None):
            code = {'기울기': 'line_feature_slope', 'x절편': 'line_feature_x', 'y절편': 'line_feature_y'}[wrong]
            return _step(False, False, code, f'이 줄의 {wrong}을 식과 비교해 보세요.')
        resolved.update(provided)
        complete, code = _features_progress(problem, resolved)
        return _step(True, complete, code, '이 줄에서 적은 기울기나 절편을 확인했어요.')
    if problem.fields:
        for axis in 'xy':
            if axis + '절편' in problem.fields and axis in text and ('x' if axis == 'y' else 'y') not in text:
                answer = problem.answers[problem.fields.index(axis + '절편')]
                parsed = _equation(text, axis)
                if parsed['root'] != answer:
                    return _step(False, False, 'line_feature_' + axis, '축에서 0이 되는 좌표를 넣어 등식을 확인해 보세요.')
                if parsed['complete']:
                    resolved.add(axis + '절편')
                else:
                    resolved.add('work')
                complete, code = _features_progress(problem, resolved)
                return _step(True, complete, 'line_feature_work_verified' if 'work' in resolved else code,
                             '축에 해당하는 좌표를 구하는 등식을 확인했어요.')
    copied = _sides_key(problem.equation)
    original = system_row_key(_row(problem.equation))
    equations = re.split(r'\s*(?:⇒|→|->|\\(?:Rightarrow|Longrightarrow|implies)\b)\s*', text)
    work = 'work' in resolved
    for equation in equations:
        row = _row(equation)
        if system_row_key(row) != original:
            return _changed_line()
        simplified = _simplified_y(equation)
        if _sides_key(equation) != copied and (problem.fields or not simplified):
            work = True
    if work:
        resolved.add('work')
    if problem.fields:
        return _step(True, work and resolved.issuperset(problem.fields),
                     'line_feature_work_verified' if work else 'line_rewrite_copied',
                     '같은 직선을 나타내는 식을 확인했어요.')
    code = 'line_rearrangement_verified' if work else LINE_FINAL_NEEDS_WORK if simplified else 'line_rewrite_copied'
    return _step(True, work and simplified, code,
                 '같은 직선을 나타내는 식을 확인했어요.')


def _check_intersection(problem, text, resolved):
    text = re.sub(r'^교점\s*(?:[:=：]|은)?\s*', '', text)
    text = re.sub(r'^[A-Z]\s*=?\s*(?=\()', '', text)
    matches, complete, system_code, reason = check_system_step(problem.intersection, text, resolved)
    if complete:
        resolved.add('intersection')
    code = 'line_intersection_changed'
    if matches:
        code = ('line_intersection_verified' if complete else
                'line_intersection_one_value' if system_code == 'system_one_value' else 'line_intersection_work')
    return _step(matches, False, code, reason)


def _check_through(problem, text, resolved):
    a, b, c = problem.answers
    work_code = 'line_target_work' if 'intersection' in resolved else 'line_target_needs_intersection'
    if match := re.fullmatch(r'(기울기|[am])\s*[:=：]\s*(.+)', text):
        matches = bool(b) and all(value[1] == -a / b for _, value in expression_parts(match[2], ''))
        return _step(matches, False, work_code if matches else 'line_target_slope',
                     '구하는 직선의 기울기와 이 줄을 비교해 보세요.')
    if b and (template := re.fullmatch(r'y\s*=\s*(.+)\s*\+\s*b', text)):
        matches = expression_value(template[1], 'x') == (-a / b, 0)
        return _step(matches, False, work_code if matches else 'line_target_slope',
                     '확인한 기울기를 x의 계수에 넣어 보세요.')
    if b and 'b' in text and 'y' not in text and 'x' not in text:
        matches = _equation(text, 'b')['root'] == c / b
        return _step(matches, False, work_code if matches else 'line_target_intercept',
                     '교점의 좌표를 넣어 얻는 상수항과 비교해 보세요.')
    equation = _equation_answer(text)
    row = _row(equation)
    if system_row_key(row) == problem.answers:
        final = not problem.explicit_y or _isolated_y(equation) is not None
        code = 'line_target_verified' if 'intersection' in resolved else (
            LINE_FINAL_NEEDS_WORK if final else 'line_target_needs_intersection')
        return _step(True, 'intersection' in resolved and final,
                     code,
                     '구하는 직선과 같은 식이에요.')
    a, b, c = row
    x, y = problem.intersection.answers
    if not (a or b) or a * x + b * y != c:
        return _step(False, False, 'line_target_point', '이 식이 확인한 교점을 지나는지 점의 두 좌표를 넣어 보세요.')
    return _step(False, False, 'line_target_slope', '교점을 지나면서 나머지 점이나 기울기 조건도 만족하는지 확인해 보세요.')


def _check_parameter(problem, text, resolved):
    if problem.parameter in text and not re.search('[xy]', text):
        equation = _equation(text, problem.parameter)
        matches, final = equation['root'] == problem.answers[0], equation['complete']
    elif re.fullmatch(_NUMBER, text):
        matches, final = _value(text) == problem.answers[0], True
    else:
        return _check_intersection(problem, text, resolved)
    code = ('line_parameter_verified' if final else 'line_parameter_work') if 'intersection' in resolved else (
        LINE_FINAL_NEEDS_WORK if final else 'line_target_needs_intersection')
    return _step(matches, 'intersection' in resolved and final, code if matches else 'line_parameter_changed',
                 '교점의 좌표를 넣어 얻는 미지수의 값과 비교해 보세요.')


def check_extended_line_step(problem, source, resolved):
    text = _equation_answer(re.sub(r'^(?:(?:정?답)(?:은)?|직선(?:의\s*식)?)\s*[:：]?\s*', '', _text(source)))
    if problem.intersection is None:
        return _check_implicit(problem, text, resolved)
    if re.match(r'^(?:교점|(?:[A-Z]\s*=?\s*)?\(|[xy]\s*=\s*[^xy=]+[,，])', text) and re.search('[,，]', text):
        return _check_intersection(problem, text, resolved)
    if re.fullmatch(r'[xy]\s*=\s*[^xy=]+', text):
        if problem.type_code == LINE_THROUGH_INTERSECTION:
            target = _check_through(problem, text, resolved)
            if target[0]:
                if 'intersection' not in resolved:
                    _check_intersection(problem, text, resolved)
                return target
        return _check_intersection(problem, text, resolved)
    if problem.type_code == CONCURRENT_LINES:
        return _check_parameter(problem, text, resolved)
    if 'intersection' in resolved or re.match(r'^(?:기울기|[amb]\s*=)', text):
        return _check_through(problem, text, resolved)
    target = _check_through(problem, text, resolved) if text.count('=') == 1 else None
    return target if target and target[0] else _check_intersection(problem, text, resolved)


def is_extended_line_bank_answer(problem, raw_answer):
    answer = raw_answer.strip()
    displayed = re.match(r'\$(.*?)\$|\\\[(.*?)\\\]', answer, re.S)
    if displayed and not problem.fields:
        answer = (displayed[1] or displayed[2]).split(r'\text', 1)[0].strip().removesuffix('(').strip()
    try:
        text = _equation_answer(_text(answer.rstrip('\\ ')))
        if problem.fields:
            features = _feature_answers(problem, text)
            return bool(features and set(features) == set(problem.fields) and all(features.values()))
        if problem.type_code == CONCURRENT_LINES:
            return _value(text) == problem.answers[0]
        if problem.type_code == LINE_THROUGH_INTERSECTION:
            matches, complete, _, _ = _check_through(problem, text, {'intersection'})
            return matches and complete
        return _isolated_y(text) is not None and system_row_key(_row(text)) == system_row_key(_row(problem.equation))
    except (ValueError, ArithmeticError):
        return False


def _line_answer(slope, intercept):
    coefficient = 'x' if slope == 1 else '-x' if slope == -1 else (
        f'{slope}x' if slope.denominator == 1 else f'({slope})x')
    constant = f'+{intercept}' if intercept > 0 else str(intercept) if intercept else ''
    return f'y={coefficient}{constant}' if slope else f'y={intercept}'


def extended_line_help(problem, verification, action):
    code = problem.type_code
    if action == 'answer':
        if code == LINE_REWRITE:
            return f'y항만 한쪽에 두고 그 계수로 양변을 나누면 {_line_answer(*problem.answers)}예요.'
        if code == LINE_FEATURES:
            result = ', '.join(f'{field}={value}' for field, value in zip(problem.fields, problem.answers))
            return f'{EXTENDED_LINE_REMEDIATION[code]} 계산 결과는 {result}예요.'
        x, y = problem.intersection.answers
        if code == CONCURRENT_LINES:
            return f'두 직선의 교점은 ({x}, {y})예요. 세 번째 식에 넣은 {problem.equation}에서 {problem.parameter}={problem.answers[0]}이에요.'
        a, b, c = problem.answers
        equation = _line_answer(-a / b, c / b) if b else f'x={x}'
        return f'두 직선의 교점은 ({x}, {y})예요. 그 점과 나머지 조건에 맞는 직선은 {equation}이에요.'
    preceding, error = verified_hint_steps(verification)
    stage = preceding['reason_code'] if preceding else None
    if error:
        reason = error['reason_code']
        if reason.startswith('line_intersection_'):
            return '표시된 줄의 식이나 좌표를 처음 두 직선의 식과 각각 비교해 볼까요?'
        if reason == 'line_parameter_changed':
            return '세 번째 직선의 식에서 교점의 x좌표와 y좌표를 각각 어느 자리에 넣었는지 확인해 볼까요?'
        if reason.startswith('line_target_'):
            return '표시된 줄이 교점을 지나는지, 문제에서 더 준 점이나 기울기도 만족하는지 확인해 볼까요?'
        if reason == 'line_feature_x':
            return 'x축에서 y는 어떤 값일까요? 그 값을 원래 식에 넣은 줄을 다시 확인해 볼까요?'
        if reason in {'line_feature_y', 'line_feature_slope'}:
            return 'y를 한쪽에 남긴 식에서 x의 계수와 상수항을 각각 확인해 볼까요?'
        return '표시된 줄에서 항을 옮길 때의 부호와 y의 계수로 나눈 항을 확인해 볼까요?'
    if stage == 'line_parameter_work':
        return '좌표를 대입한 등식에서 미지수가 한쪽에 혼자 남도록 양변을 정리해 볼까요?'
    if stage == 'line_intersection_one_value':
        return '구한 좌표 하나를 원래 직선의 식에 넣어 나머지 좌표를 구해 볼까요?'
    if stage in {'line_intersection_verified', 'line_target_work', 'line_parameter_verified'}:
        if code == CONCURRENT_LINES:
            return '확인한 교점의 x와 y를 미지수가 들어 있는 직선의 식에 각각 넣어 볼까요?'
        return '확인한 교점과 나머지 조건을 이용해 구하는 직선의 기울기와 상수항을 정리해 볼까요?'
    if stage == 'line_rearrangement_verified':
        return '양변에 같은 계산을 해서 y의 계수가 1인 식을 만들어 볼까요?'
    if code == LINE_REWRITE and stage == LINE_FINAL_NEEDS_WORK:
        return 'x항과 상수항을 옮긴 등식이나 y의 계수로 양변을 나눈 과정을 적어 볼까요?'
    if stage in {'line_feature_work_verified', 'line_features_values'}:
        return '정리한 식과 축에서 0이 되는 좌표를 이용해 아직 적지 않은 기울기나 절편을 구해 볼까요?'
    if code == LINE_FEATURES:
        if problem.fields == ('x절편',):
            return 'x축 위에서 y가 어떤 값인지 생각하고 원래 식에 넣어 볼까요?'
        return 'x항과 상수항을 옮기고 y만 한쪽에 남기는 등식을 적어 볼까요?'
    return EXTENDED_LINE_REMEDIATION[code]

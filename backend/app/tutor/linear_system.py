"""두 일차식의 공통 해를 기존 계수 해석으로 검증한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .step_verifier import MAX_TEXT, _ExpressionIssue, _equation_sides, expression_notation, expression_value, normalize_math_text


SYSTEM_UNIT = (2, 1, '04')
SUBSTITUTION_SYSTEM = '8104011'
ISOLATE_THEN_SUBSTITUTE_SYSTEM = '8104012'
PARENTHESIZED_SYSTEM = '8104015'
FRACTION_SYSTEM = '8104016'
DECIMAL_SYSTEM = '8104017'
MIXED_SYSTEM = '8104018'
PROPORTION_SYSTEM = '8104019'
CHAINED_EQUALITIES_SYSTEM = '8104020'
ELIMINATION_SYSTEM = '8104053'
LINE_INTERSECTION = '8105077'
SYSTEM_ASSESSMENT_TYPES = {ISOLATE_THEN_SUBSTITUTE_SYSTEM, PROPORTION_SYSTEM, CHAINED_EQUALITIES_SYSTEM, LINE_INTERSECTION}
SYSTEM_TYPES = {
    SUBSTITUTION_SYSTEM: '연립방정식의 풀이-대입법',
    ISOLATE_THEN_SUBSTITUTE_SYSTEM: 'y=ax+b의 꼴이 없는 연립방정식을 대입법으로 풀기',
    PARENTHESIZED_SYSTEM: '복잡한 연립방정식의 풀이(1)-괄호',
    FRACTION_SYSTEM: '복잡한 연립방정식의 풀이(2)-계수가 분수',
    DECIMAL_SYSTEM: '복잡한 연립방정식의 풀이(3)-계수가 소수',
    MIXED_SYSTEM: '복잡한 연립방정식의 풀이(4)-계수가 분수와 소수인 경우',
    PROPORTION_SYSTEM: '복잡한 연립방정식의 풀이(5)-비례식',
    CHAINED_EQUALITIES_SYSTEM: '복잡한 연립방정식의 풀이(6)-A=B=C꼴',
    ELIMINATION_SYSTEM: '연립방정식의 풀이-가감법',
    LINE_INTERSECTION: '두 직선의 교점 구하기',
}
SYSTEM_REMEDIATION = '한 식을 다른 식에 대입하거나 두 식을 더하고 빼서 문자 하나를 없애요. 구한 값을 원래 식에 넣어 나머지 문자를 구해요.'
_ARRAY = re.compile(r'\\(?:begin|end)\{(?:cases|array|aligned|gathered)\}(?:\{[lcr]+\})?|\\(?:left|right)\s*\\?[{}.]')
_SYSTEM_HEAD = r'\s*(?:다음\s*)?연립\s*(?:일차)?방정식'
_SYSTEM_TASK = r'(?:[을를]\s*(?:(?:대입법|가감법)을?\s*(?:이용하여\s*|으로\s*)?)?풀(?:어라|으시오|어\s*보세요|\s*때,\s*해는)|[을를]\s*푸시오|의\s*해를\s*구(?:하여라|하시오|하면|하세요))'
_GRAPH_TASK = r'의\s*그래프의\s*교점의\s*좌표를\s*구(?:하여라|하시오)'
_LINE = r'[xy0-9.\s()+*/=-]+'
_INTERSECTION = re.compile(
    rf'(?:두\s*)?일차방정식\s*({_LINE})\s*(?:,|과|와)\s*({_LINE})'
    r'\s*의\s*그래프(?:의\s*교점의|가\s*한\s*점에서\s*만난다고\s*할\s*때\s*[,]?\s*교점의'
    r'|는\s*(?:다음\s*그림과\s*같이\s*)?점\s*(?P<point>[A-Z])\s*에서\s*만난다\.\s*이때\s*[,]?\s*점\s*(?P=point)\s*의)'
    r'\s*좌표를\s*구(?:하여라|하시오)',
)
_VARIABLES = 'xy'
_ASSIGNMENT = re.compile(r'\s*([xy])\s*=\s*(.+?)\s*')
_VALUE = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:\s*/\s*\d+)?'


@dataclass(frozen=True)
class LinearSystem:
    source_text: str
    type_code: str
    equations: tuple[str, str]
    rows: tuple[tuple[Fraction, Fraction, Fraction], ...]
    answers: tuple[Fraction, Fraction]
    point_name: str | None = None

    @property
    def key(self):
        # 식 순서, 양변 바꾸기, 식 전체에 같은 수를 곱한 정도는 중복으로 본다.
        return 'linear_system', _source_relation_keys(self)

    @property
    def instruction(self):
        return '풀이를 한 줄씩 적고, 마지막에 x와 y의 값 또는 (x, y)를 적어 주세요.'


@dataclass(frozen=True, kw_only=True)
class EqualAxisTriangleIntersection(LinearSystem):
    area: int
    intercept: int

    @property
    def instruction(self):
        return '넓이로 두 절편을 구하고, 선분의 식과 교점의 좌표를 적어 주세요.'


def _row(text):
    left, right = _equation_sides(text, _VARIABLES)
    return left.coefficient - right.coefficient, left.second_coefficient - right.second_coefficient, right.constant - left.constant


def system_row_key(row):
    scale = next((value for value in row if value), 1)
    return tuple(value / scale for value in row)


def solve_system_rows(rows):
    """두 일차방정식의 교점이 유일하면 정확한 좌표를 반환한다."""
    (a, b, c), (d, e, f) = rows
    determinant = a * e - b * d
    if not determinant:
        return None
    return Fraction(e * c - b * f, determinant), Fraction(a * f - d * c, determinant)


def _source_relation_keys(problem):
    rows = problem.rows
    if problem.type_code == CHAINED_EQUALITIES_SYSTEM:
        # A=B와 B=C를 더해 얻는 A=C도 세 식의 순서를 바꿀 때 유지된다.
        rows = (*rows, tuple(a + b for a, b in zip(*rows)))
    return frozenset(map(system_row_key, rows))


def _unwrap_braces(text):
    if not (text.startswith('{') and text.endswith('}')):
        return text
    depth = 0
    for index, character in enumerate(text):
        depth += (character == '{') - (character == '}')
        if depth == 0:
            return text[1:-1].strip() if index == len(text) - 1 else text
    return text


def _system_body(source):
    head = re.match(_SYSTEM_HEAD, source)
    if not head:
        return None
    tail = source[head.end():]
    if match := re.fullmatch(rf'\s*\$([^$]+)\$\s*(?:{_SYSTEM_TASK}|{_GRAPH_TASK})\s*[.。?]?\s*', tail, re.S):
        body = match[1]
    elif match := re.fullmatch(rf'\s*{_SYSTEM_TASK}\s*[.。:：]?\s*(.+?)\s*[.。?]?\s*', tail, re.S):
        body = match[1]
    elif match := re.fullmatch(rf'\s*(.+?)\s*{_SYSTEM_TASK}\s*[.。?]?\s*', tail, re.S):
        body = match[1].strip()
    else:
        return None
    body = re.sub(r'\\+(?=left|right|begin|end|frac|dfrac|tfrac|quad)', r'\\', body)
    body = _ARRAY.sub('', body).strip().strip('$').strip()
    return re.split(r'\\{2,4}(?:\[[^\]]+\])?|\n|[;；,，]', _unwrap_braces(body))


def linear_system_choice(prefix, part):
    """소문항 각각에 공통 풀이 방법을 포함한다."""
    if re.fullmatch(rf'{_SYSTEM_HEAD}{_SYSTEM_TASK}\s*[.。]?\s*', prefix):
        return prefix.strip() + ' ' + part.strip()
    return None


def _chained_equations(text):
    terms = [term.strip() for term in text.split('=')]
    if len(terms) != 3 or not all(terms):
        raise _ExpressionIssue('invalid_syntax', '등호로 이어진 세 식을 확인해 주세요.')
    first, second, third = terms
    return f'{first}={second}', f'{second}={third}'


def _compile_relation(equation):
    """비례식은 교차곱과 원래 비의 분모 조건을 함께 보존한다."""
    if ':' not in equation:
        return equation, ()
    sides = equation.split('=')
    if len(sides) != 2 or any(side.count(':') != 1 for side in sides):
        raise _ExpressionIssue('invalid_syntax', '비례식의 양변을 각각 두 항의 비로 적어 주세요.')
    (a, b), (c, d) = (tuple(part.strip() for part in side.split(':')) for side in sides)
    if not all((a, b, c, d)):
        raise _ExpressionIssue('invalid_syntax', '비례식에서 빠진 항을 확인해 주세요.')
    return f'({a})*({d})=({b})*({c})', (_row(f'{b}=0'), _row(f'{d}=0'))


def _satisfies(row, values):
    a, b, c = row
    x, y = values
    return a * x + b * y == c


def _has_isolated_variable(equation):
    sides = tuple(equation.split('='))
    return any((variable := re.fullmatch(r'[\s(+]*([xy])[\s)]*', side)) and variable[1] not in other
               for side, other in (sides, sides[::-1]))


def _substitution_from_source(problem, equation, remaining):
    """원래 식에서 정리한 표현을 다른 식의 양변에 넣은 결과와 비교한다."""
    if _VARIABLES[1 - remaining] in equation:
        return False
    written = frozenset(expression_value(side, _VARIABLES[remaining]) for side in equation.split('='))
    for index, row in enumerate(problem.rows):
        factor = row[1 - remaining]
        if not factor:
            continue
        isolated_slope, isolated_offset = -row[remaining] / factor, row[2] / factor
        other = _equation_sides(problem.equations[1 - index], _VARIABLES)
        substituted = set()
        for part in other:
            coefficients = (part.coefficient, part.second_coefficient)
            multiplier = coefficients[1 - remaining]
            substituted.add((coefficients[remaining] + multiplier * isolated_slope,
                             part.constant + multiplier * isolated_offset))
        if written == substituted:
            return True
    return False


def _record_system_reasoning(problem, equations, rows, resolved):
    if problem.type_code not in SYSTEM_ASSESSMENT_TYPES or isinstance(problem, EqualAxisTriangleIntersection):
        return
    keys = _source_relation_keys(problem)
    for equation, row in zip(equations, rows):
        if ':' in equation or '：' in equation:
            continue  # 원래 비례식을 옮겨 적은 줄은 교차곱으로 쓴 등식과 구분한다.
        key = system_row_key(row)
        isolated = _has_isolated_variable(equation)
        single_variable = bool(row[0]) != bool(row[1])
        if problem.type_code == ISOLATE_THEN_SUBSTITUTE_SYSTEM:
            remaining = 0 if row[0] else 1
            if ((key in keys and isolated) or (single_variable and not isolated
                                              and _substitution_from_source(problem, equation, remaining))):
                resolved.add('system_calculation')
        elif key in keys:
            resolved.add(('system_written_row', key))
        elif single_variable and not isolated:
            resolved.add('system_calculation')


def system_has_reasoning(problem, resolved):
    """검증된 연립방정식 풀이의 근거를 현재 확인한 줄에서 읽는다."""
    if 'system_calculation' in resolved:
        return True
    return sum(('system_written_row', key) in resolved for key in _source_relation_keys(problem)) >= 2


def read_linear_system(source):
    if len(source) > MAX_TEXT or not any(word in source for word in ('연립', '교점', '만난다')):
        return None
    try:
        point_name = None
        if body := _system_body(source):
            normalized = tuple(expression_notation(_unwrap_braces(normalize_math_text(line))).replace('：', ':')
                               for line in body)
            if len(normalized) == 1 and '교점' not in source:
                normalized = _chained_equations(normalized[0])
                code = CHAINED_EQUALITIES_SYSTEM
            elif len(normalized) != 2:
                return None
            else:
                fraction = any('/' in line or re.search(r'\\[dt]?frac', line) for line in body)
                decimal = any(re.search(r'\.\d+', line) for line in body)
                brackets = any(re.search(r'[\[(]', line) for line in body)
                code = (LINE_INTERSECTION if '교점' in source else PROPORTION_SYSTEM if any(':' in line for line in normalized) else
                        ELIMINATION_SYSTEM if '가감법' in source else MIXED_SYSTEM if fraction and decimal else
                        FRACTION_SYSTEM if fraction else DECIMAL_SYSTEM if decimal else PARENTHESIZED_SYSTEM if brackets else
                        SUBSTITUTION_SYSTEM)
        elif match := _INTERSECTION.fullmatch(normalize_math_text(source).strip(' .。?')):
            normalized, code = (expression_notation(match[1]), expression_notation(match[2])), LINE_INTERSECTION
            point_name = match['point']
        else:
            return None
        if code != PROPORTION_SYSTEM and any(':' in equation for equation in normalized):
            return None
        compiled = tuple(map(_compile_relation, normalized))
        equations = tuple(equation for equation, _ in compiled)
        rows = tuple(map(_row, equations))
        if code == SUBSTITUTION_SYSTEM and '대입법' in source and not any(map(_has_isolated_variable, equations)):
            code = ISOLATE_THEN_SUBSTITUTE_SYSTEM
        values = solve_system_rows(rows)
        if values is not None and not any(_satisfies(row, values) for _, denominators in compiled for row in denominators):
            return LinearSystem(source, code, equations, rows, values, point_name)
    except _ExpressionIssue:
        pass
    return None


def _assignment_pair(parts):
    assignments = [_ASSIGNMENT.fullmatch(part) for part in parts]
    if all(assignments) and {item[1] for item in assignments} == set(_VARIABLES):
        numbers = {item[1]: expression_value(item[2], '')[1] for item in assignments}
        return numbers['x'], numbers['y']
    return None


def check_system_step(problem, text, resolved):
    text = expression_notation(normalize_math_text(text))
    text = re.sub(r'^답\s*[:：]?\s*', '', text).strip(' .。')
    if isinstance(problem, EqualAxisTriangleIntersection):
        intermediate = _check_axis_triangle_step(problem, text)
        if intermediate is not None:
            return intermediate
        text = re.sub(r'^P\s*(?:=\s*)?(?=\()', '', text)
    elif problem.point_name and text.startswith(problem.point_name) and text[1:].lstrip().startswith('('):
        text = text[1:].lstrip()
    parts = re.split(r'[,，;；]', text)
    x, y = problem.answers
    if len(parts) == 2:
        coordinate_pair = text.startswith('(') and text.endswith(')')
        if coordinate_pair:
            values = tuple(expression_value(part, '')[1] for part in (parts[0][1:], parts[1][:-1]))
        else:
            values = _assignment_pair(parts)
        if values is not None:
            if values == (x, y):
                if not coordinate_pair and problem.type_code in SYSTEM_ASSESSMENT_TYPES:
                    _record_system_reasoning(problem, parts, tuple(map(_row, parts)), resolved)
                resolved.update(_VARIABLES)
                return True, True, 'verified_system_solution', '두 값이 원래 두 식을 모두 만족해요.'
            if isinstance(problem, EqualAxisTriangleIntersection):
                first, second = (a * values[0] + b * values[1] == c for a, b, c in problem.rows)
                if first and not second:
                    return False, False, 'axis_triangle_second_line', '주어진 직선식은 만족해요. 같은 좌표를 선분 AB의 식에도 대입해 볼까요?'
            return False, False, 'system_pair_changed', '구한 두 값을 원래 두 식에 각각 넣어 확인해 주세요.'
    chained = problem.type_code == CHAINED_EQUALITIES_SYSTEM and len(parts) == 1 and text.count('=') == 2
    if chained:
        parts = _chained_equations(text)
    clauses = [_compile_relation(equation.replace('：', ':')) if problem.type_code == PROPORTION_SYSTEM
               else (equation, ()) for equation in parts]
    rows = [_row(equation) for equation, _ in clauses]
    if any(_satisfies(row, problem.answers) for _, denominators in clauses for row in denominators):
        return False, False, 'system_proportion_denominator', '비례식의 두 비에서 뒤쪽 항이 0이 되는지 확인해 주세요.'
    setup = None
    if problem.type_code in {PROPORTION_SYSTEM, CHAINED_EQUALITIES_SYSTEM}:
        keys = set(map(system_row_key, rows))
        setup_keys = _source_relation_keys(problem)
        if len(rows) == 2 and (len(keys) != 2 or not keys.issubset(setup_keys)):
            return False, False, 'system_setup_equation', '세운 두 식이 원래 주어진 관계를 각각 나타내는지 확인해 주세요.'
        setup = keys & setup_keys
    for row in rows:
        if not _satisfies(row, problem.answers):
            return False, False, 'system_equation_changed', '이 줄의 등식은 원래 두 식의 공통 해를 유지하지 않아요.'
    if not chained:
        _record_system_reasoning(problem, parts, rows, resolved)
    if len(parts) == 1 and (match := _ASSIGNMENT.fullmatch(text)) and re.fullmatch(rf'{_VALUE}|\({_VALUE}\)', match[2]):
        resolved.add(match[1])
        if resolved.issuperset(_VARIABLES):
            return True, True, 'verified_system_solution', '두 값이 원래 두 식을 모두 만족해요.'
        return True, False, 'system_one_value', '한 문자의 값이 맞아요. 다른 문자의 값도 구해 주세요.'
    if setup:
        resolved.update(setup)
        if len(resolved & setup_keys) >= 2:
            return True, False, 'verified_system_setup', '원래 주어진 두 관계를 등식으로 확인했어요.'
        return True, False, 'verified_system_relation', '원래 조건 한 가지를 나타내는 등식이에요.'
    if (problem.type_code == ISOLATE_THEN_SUBSTITUTE_SYSTEM and len(parts) == 1
            and _has_isolated_variable(text)
            and system_row_key(rows[0]) in map(system_row_key, problem.rows)):
        return True, False, 'verified_system_isolation', '원래 식을 한 문자에 관해 정리했어요.'
    return True, False, 'verified_system_equation', '이 등식은 원래 두 식의 공통 해를 유지해요.'


def _check_axis_triangle_step(problem, text):
    compact = re.sub(r'\s+', '', text).replace('^{2}', '^2').replace('²', '^2')
    number = r'[0-9.()+*/\-]+'
    if match := re.fullmatch(rf'(?:t\^2/2|\(t\*t\)/2|t\*t/2|1/2\*t\*t)=({number})', compact):
        correct = expression_value(match[1], '')[1] == problem.area
        return correct, False, 'axis_triangle_area', '삼각형의 넓이와 식을 비교해 주세요.'
    if match := re.fullmatch(rf't\^2=({number})', compact):
        correct = expression_value(match[1], '')[1] == 2 * problem.area
        return correct, False, 'axis_triangle_square', '넓이 식의 양변에 2를 곱한 결과를 확인해 주세요.'
    if match := re.fullmatch(rf'(?:t|OA(?:=OB)?|OB)=({number})', compact):
        correct = expression_value(match[1], '')[1] == problem.intercept
        return correct, False, 'axis_triangle_length', '확인한 넓이를 이용해 두 변의 공통 길이를 확인해 주세요.'
    if match := re.fullmatch(rf'([AB])=?\(({number}),({number})\)', compact):
        expected = (0, problem.intercept) if match[1] == 'A' else (problem.intercept, 0)
        actual = tuple(expression_value(value, '')[1] for value in match.groups()[1:])
        return actual == expected, False, 'axis_triangle_intercept', '각 점이 놓인 축과 절편의 길이를 확인해 주세요.'
    if match := re.fullmatch(r'AB[:：](.+)', compact):
        a, b, c = _row(match[1])
        return a != 0 and a == b and c == a * problem.intercept, False, 'axis_triangle_line', '선분의 식이 두 절편을 모두 지나는지 확인해 주세요.'
    return None


def _axis_triangle_help(problem, verification, action):
    if action == 'answer':
        a, b = problem.answers
        return (f'교점은 P=({a}, {b})예요. OA와 OB의 공통 길이를 t라 두면 '
                f't²/2={problem.area}이고, 양의 길이 t={problem.intercept}예요. '
                f'그래서 선분 AB의 끝점은 A=(0, {problem.intercept}), B=({problem.intercept}, 0)이고, '
                f'이를 지나는 식은 {problem.equations[1]}이에요. '
                f'주어진 식 {problem.equations[0]}에서 오른쪽을 y 자리에 넣어 x={a}, y={b}를 구해요. '
                '두 식을 만족하고 두 끝점 사이에 있으므로 선분과의 교점이에요.')
    rows = [row for row in verification['steps'] if not row.get('skipped')]
    error = next((row for row in rows if row['step_id'] == verification['first_error_step_id']), None)
    if error and error['reason_code'] == 'axis_triangle_second_line' and action == 'scaffold':
        return (f'선분 AB는 {problem.equations[1]} 위에 있어요. 적은 점의 두 좌표를 더한 값과 '
                '식의 오른쪽 값이 같은지 비교해 볼까요?')
    if error and error['reason_code'] == 'system_pair_changed':
        return (f'교점은 주어진 직선 {problem.equations[0]}과 선분이 놓인 직선 '
                f'{problem.equations[1]}을 모두 만족해요. 쓴 좌표를 두 식에 각각 대입해 볼까요?')
    if error and error['reason_code'].startswith('axis_triangle_'):
        return error['reason']
    if rows and rows[-1]['reason_code'] == 'axis_triangle_line':
        return '선분 AB의 식을 확인했어요. 주어진 직선식을 이 식에 대입해 교점을 구해 볼까요?'
    if rows and any(row['reason_code'].startswith('system_') or row['reason_code'] == 'verified_system_equation'
                    for row in rows):
        return '앞에서 구한 두 직선의 식을 동시에 만족하도록 한 식을 다른 식에 대입해 볼까요?'
    if rows and rows[-1]['reason_code'] == 'axis_triangle_intercept':
        return '확인한 절편을 이용해 선분 AB의 식을 적어 볼까요?'
    if rows and rows[-1]['reason_code'] == 'axis_triangle_square':
        return '제곱한 값을 구했어요. 두 변의 공통 길이는 양수이므로 어떤 값을 골라야 할까요?'
    if rows and rows[-1]['reason_code'] == 'axis_triangle_length':
        return '공통 길이를 확인했어요. 두 점 중 어느 점의 x좌표가 0이고 어느 점의 y좌표가 0인가요?'
    if rows or action == 'scaffold':
        return (f'높이와 밑변을 같은 길이 t로 두면 삼각형의 넓이는 t²/2예요. '
                f'넓이가 {problem.area}일 때 양의 길이 t를 어떻게 구할까요?')
    return (f'OA와 OB의 공통 길이를 t로 두면 넓이가 {problem.area}라는 조건을 어떤 식으로 쓸 수 있을까요? '
            '두 축이 이루는 각을 살펴보세요.')


def check_stored_system_answer(problem, answer):
    if match := re.match(r'^\s*\$([^$]+)\$\s*(?:\$|에서|이므로)', answer):
        answer = match[1]
    normalized = normalize_math_text(answer).strip()
    options = re.split(r'\s*또는\s*', normalized)
    return all(check_system_step(problem, option.rstrip('\\').strip(), set())[:2] == (True, True)
               for option in options)


def system_help(problem, verification, action):
    if isinstance(problem, EqualAxisTriangleIntersection):
        return _axis_triangle_help(problem, verification, action)
    if action == 'answer':
        a, b = problem.answers
        setup = {
            PROPORTION_SYSTEM: '비례식의 외항과 내항을 곱해 등식을 세워요. 구한 값에서 두 비의 뒤쪽 항은 0이 아니에요. ',
            CHAINED_EQUALITIES_SYSTEM: '등호로 이어진 세 식을 첫째와 둘째, 둘째와 셋째로 나누어 두 등식을 세워요. ',
            ISOLATE_THEN_SUBSTITUTE_SYSTEM: '한 식을 한 문자에 관해 정리한 뒤 다른 식에 대입해요. ',
        }.get(problem.type_code, '')
        return setup + f'두 식에 공통인 해는 x={a}, y={b}예요. 이 값들을 원래 두 식에 각각 대입하면 등식이 성립해요.'
    if verification['first_error_step_id']:
        error = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        if error and error['reason_code'] in {'system_proportion_denominator', 'system_setup_equation'}:
            return error['reason']
        return '표시된 줄을 이전에 쓴 식과 비교해 보세요. 대입하거나 두 식을 더하고 뺄 때 각 항의 부호를 확인해 볼까요?'
    reasons = {row.get('reason_code') for row in verification['steps']}
    if 'system_one_value' in reasons:
        return '이미 구한 값을 원래 두 식 중 계산하기 쉬운 식에 대입해 볼까요?'
    if 'verified_system_setup' in reasons:
        return '두 등식이 원래 조건과 맞아요. 이제 대입하거나 두 식을 더하고 빼면 어느 문자부터 없앨 수 있을까요?'
    if 'verified_system_relation' in reasons:
        return '첫 관계를 등식으로 옮겼어요. 아직 옮기지 않은 관계도 한 줄로 적어 볼까요?'
    if 'verified_system_isolation' in reasons:
        return '한 문자를 정리했어요. 그 값을 다른 식의 같은 문자 자리에 넣어 볼까요?'
    if problem.type_code == PROPORTION_SYSTEM:
        return '비례식에서 외항의 곱과 내항의 곱을 등호로 연결해 보세요. 각 비의 뒤쪽 항은 0일 수 없어요.'
    if problem.type_code == CHAINED_EQUALITIES_SYSTEM:
        return '연달아 등호로 묶인 세 식 중 첫째와 둘째, 둘째와 셋째를 각각 연결해 두 등식을 세워 볼까요?'
    if problem.type_code == ISOLATE_THEN_SUBSTITUTE_SYSTEM:
        return '한 식을 골라 x와 y 중 계수를 정리하기 쉬운 문자 하나를 왼쪽에 혼자 남겨 보세요.'
    if action == 'scaffold':
        if problem.type_code == ELIMINATION_SYSTEM:
            return '두 식에서 한 문자의 계수를 비교해 보세요. 어느 식에 어떤 수를 곱하면 더하거나 뺄 때 그 문자가 없어질까요?'
        if problem.type_code == LINE_INTERSECTION:
            return '교점은 두 직선에 모두 놓여요. 두 식을 동시에 만족하는 x와 y를 어떻게 찾을 수 있을까요?'
        return '한 식에 x 또는 y가 혼자 있는지 먼저 보세요. 있다면 오른쪽 식 전체를 괄호로 묶어 다른 식의 그 문자 자리에 넣을 수 있어요.'
    return '한 문자만 남기려면 한 식에서 구한 표현을 다른 식 어디에 넣거나, 두 식을 어떻게 더하고 빼면 될까요?'

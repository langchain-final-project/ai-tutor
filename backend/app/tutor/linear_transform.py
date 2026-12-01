"""대입과 교차곱으로 세운 등식을 공통 일차방정식 검증에 연결한다."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .coordinate_problem import _PAIR
from .linear_inequality import _RELATION, _notation as _inequality_notation, read_inequality_step
from .step_verifier import (
    MAX_TEXT, _ExpressionIssue, _equation, _equation_result, _equation_sides, _tokens,
    expression_notation, expression_value, normalize_math_text,
)


PARAMETER_TYPE = '7103057'
PROPORTION_TYPE = '7103052'
SHARED_ROOT_TYPE = '7103058'
TRANSPOSITION_TYPE = '7103044'
PROPORTIONAL_POINT_TYPE = '7104020'
INEQUALITY_CONSTANT_TYPE = '8103018'
INEQUALITY_COEFFICIENT_TYPE = '8103020'
SHARED_RANGE_TYPE = '8103022'
INEQUALITY_TRANSFORM_TYPES = {INEQUALITY_CONSTANT_TYPE, INEQUALITY_COEFFICIENT_TYPE, SHARED_RANGE_TYPE}
NEW_TRANSFORM_TYPES = {TRANSPOSITION_TYPE, PROPORTIONAL_POINT_TYPE} | INEQUALITY_TRANSFORM_TYPES
TRANSFORM_TYPES = {PARAMETER_TYPE, PROPORTION_TYPE, SHARED_ROOT_TYPE} | NEW_TRANSFORM_TYPES
TRANSFORM_STATUS = 'linear_equation_transform'
_FORMULA = r'[A-Za-z0-9\s.()+*/-]+'
_EQUATION = rf'{_FORMULA}={_FORMULA}'
_RATIO = rf'{_FORMULA}:{_FORMULA}={_FORMULA}:{_FORMULA}'
_HEAD = r'(?:다음\s*)?(?:(?P<declared>[A-Za-z])\s*에\s*대한\s*)?(?:일차\s*)?방정식\s*'
_GIVEN = rf'(?P<given>[A-Za-z])\s*=\s*(?P<value>{_FORMULA})'
_ASK = r'(?:상수\s*)?(?P<variable>[A-Za-z])\s*의\s*값을\s*구(?:하여라|하시오|하세요)'
_PARAMETER = (
    re.compile(rf'{_HEAD}(?P<equation>{_EQUATION})\s*의\s*해(?:가|는)\s*{_GIVEN}\s*(?:일\s*때|이다[.。]\s*이때)\s*[,，.。]?\s*{_ASK}[.。]?'),
    re.compile(rf'{_HEAD}의\s*해가\s*{_GIVEN}\s*일\s*때\s*[,，.。]?\s*{_ASK}[.。]?\s*(?P<equation>{_EQUATION})'),
)
_PROPORTION = (
    re.compile(rf'(?:다음\s*)?(?:비례식\s*)?(?P<ratio>{_RATIO})\s*(?:[을를]\s*만족(?:시키는|하는)|일\s*때\s*[,，]?)\s*{_ASK}[.。]?'),
    re.compile(rf'다음\s*비례식을\s*만족(?:시키는|하는)\s*{_ASK}[.。]?\s*(?P<ratio>{_RATIO})'),
    re.compile(rf'(?:다음\s*)?비례식\s*(?P<ratio>{_RATIO})\s*[을를]\s*풀(?:어라|으시오|어보세요)[.。]?'),
    re.compile(rf'(?:다음\s*)?비례식을\s*풀(?:어라|으시오|어보세요)[.。]?\s*(?P<ratio>{_RATIO})'),
)
_ASK_SHARED = r'(?:상수\s*)?(?P<variable>[A-Za-z])\s*의\s*값(?:을\s*구(?:하여라|하시오|하세요)|은)'
_SHARED_ROOT = (
    re.compile(rf'(?:다음\s*)?(?:일차\s*방정식\s*)?(?P<first>{_EQUATION})\s*의\s*해가\s*'
               rf'(?:일차\s*방정식\s*)?(?P<second>{_EQUATION})\s*의\s*해와\s*같을\s*때\s*[,，]?\s*{_ASK_SHARED}[.。?]?'),
    re.compile(rf'(?:다음\s*)?두\s*(?:일차\s*)?방정식\s*(?P<first>{_EQUATION})\s*[,，]\s*'
               rf'(?P<second>{_EQUATION})\s*의\s*해가\s*(?:서로\s*)?같을\s*때\s*[,，]?\s*{_ASK_SHARED}[.。?]?'),
    re.compile(rf'(?:다음\s*)?(?:[A-Za-z]\s*에\s*대한\s*)?두\s*(?:일차\s*)?방정식의\s*해가\s*(?:서로\s*)?같을\s*때\s*[,，]?\s*'
               rf'{_ASK_SHARED}[.。?]?\s*(?P<first>{_EQUATION})\s*[,，]\s*(?P<second>{_EQUATION})'),
)
_TRANSPOSITION = re.compile(
    rf'방정식\s*({_EQUATION})\s*(?:을|를)\s*(?:풀기\s*위해\s*)?이항(?:하여\s*정리하였더니|을\s*이용하여)\s*'
    rf'({_EQUATION})\s*(?:의\s*꼴로\s*나타낼\s*때|[가이]\s*되었다[.。]\s*이때)\s*[,]?\s*'
    rf'(?:상수\s*)?([ab])\s*의\s*값(?:을\s*구(?:하여라|하시오)|은|을\s*구하면)',
)
_PROPORTIONAL_POINT = re.compile(
    rf'(?:다음\s*)?함수\s*y\s*=\s*({_FORMULA})\s*의\s*그래프'
    rf'(?:가\s*점\s*{_PAIR}\s*[을를]\s*지날\s*때|위에\s*점\s*{_PAIR}\s*(?:가|이)?\s*있을\s*때)'
    rf'\s*[,]?\s*{_ASK_SHARED}',
)
_INEQUALITY = r'[a-z0-9.\s()+*/<>=-]+'
_GIVEN_RANGE = re.compile(
    rf'(?:일차)?부등식\s*({_INEQUALITY})\s*의\s*해가\s*({_INEQUALITY})\s*일\s*때\s*[,]?\s*{_ASK_SHARED}',
)
_SHARED_RANGE = re.compile(
    rf'(?:두\s*)?(?:일차)?부등식\s*({_INEQUALITY})\s*(?:,|과|와)\s*({_INEQUALITY})\s*의\s*해가\s*'
    rf'서로\s*같을\s*때\s*[,]?\s*{_ASK_SHARED}',
)
TRANSFORM_INSTRUCTIONS = {
    TRANSPOSITION_TYPE: '원래 등식의 문자항을 한쪽에 모으고, 문제에서 주어진 형태와 비교해 값을 적어 주세요.',
    PROPORTIONAL_POINT_TYPE: '점의 두 좌표를 함수식에 넣은 등식을 적고, 남은 문자를 구해 주세요.',
    **{code: '해의 경계에서 양변이 같아지는 등식을 세우고, 남은 문자의 값을 구해 주세요.'
       for code in INEQUALITY_TRANSFORM_TYPES},
}


def _notation(text):
    if len(text) > MAX_TEXT:
        raise _ExpressionIssue('expression_limit', '한 줄의 수식이 너무 깁니다.')
    value = normalize_math_text(text).translate(str.maketrans('：∶', '::'))
    return expression_notation(value.replace(r'\{', '{').replace(r'\}', '}'))


def _substitute(equation, given, value, variable):
    # 공백과 생략 곱셈의 의미를 유지한 채 확인된 문자만 바꾼다.
    return ' '.join(f'({value})' if token.value == given else token.value
                    for token in _tokens(equation, given + variable) if not token.implicit)


@dataclass(frozen=True)
class LinearTransform:
    source_text: str
    type_code: str
    variable: str
    original_relation: str
    equation: str
    setup_sides: tuple[tuple[Fraction, Fraction], tuple[Fraction, Fraction]]
    answer: Fraction
    given: tuple[str, Fraction] | None = None
    divisors: tuple[str, ...] = ()
    first_equation: str | None = None
    reference_inequality: str | None = None

    @classmethod
    def from_equation(cls, source_text, type_code, variable, original_relation, equation, *, given=None, divisors=(),
                      first_equation=None, reference_inequality=None):
        sides = _equation_sides(equation, variable)
        answer = _equation_result(*sides)['root']
        if answer is None:
            return None
        if any(coefficient * answer + constant == 0 for coefficient, constant in
               (expression_value(divisor, variable) for divisor in divisors)):
            return None
        values = tuple((side.coefficient, side.constant) for side in sides)
        return cls(source_text, type_code, variable, original_relation, equation, values, answer,
                   given, divisors, first_equation, reference_inequality)


def _shared_root_problem(source_text, match):
    variable = match['variable']
    first, second = match['first'].strip(), match['second'].strip()
    first_names, second_names = (set(re.findall(r'[A-Za-z]', equation)) for equation in (first, second))
    if variable in first_names:
        first, second, first_names, second_names = second, first, second_names, first_names
    if len(first_names) != 1 or variable in first_names or second_names != first_names | {variable}:
        return None
    name = next(iter(first_names))
    root = _equation(first, name)['root']
    if root is None:
        return None
    problem = LinearTransform.from_equation(source_text, SHARED_ROOT_TYPE, variable, second,
                                             _substitute(second, name, root, variable),
                                             given=(name, root), first_equation=first)
    # 상수를 되넣었을 때 두 번째 식에도 같은 유일해가 남아야 한다.
    if problem and _equation(_substitute(second, variable, problem.answer, name), name)['root'] == root:
        return problem
    return None


def _transposition_problem(source, match):
    first, template, variable = (value.strip() for value in match.groups())
    if set(re.findall('[a-z]', first)) != {'x'} or set(re.findall('[a-z]', template)) != {'x', variable}:
        return None
    original = _equation(first, 'x')
    root = original['root']
    if root is None:
        return None
    problem = LinearTransform.from_equation(source, TRANSPOSITION_TYPE, variable, template,
                                            _substitute(template, 'x', root, variable),
                                            given=('x', root), first_equation=first)
    if problem:
        rearranged = _equation(_substitute(template, variable, problem.answer, 'x'), 'x')
        # 이항으로 정리할 때 문자항과 상수항의 차는 유지된다. 등식의 양변을 바꾼 경우도 인정한다.
        terms = original['coefficient'], original['constant']
        if (rearranged['coefficient'], rearranged['constant']) in (terms, tuple(-term for term in terms)):
            return problem
    return None


def _proportional_point_problem(source, match):
    formula, x, y, other_x, other_y, variable = match.groups()
    x, y = (x, y) if x is not None else (other_x, other_y)
    if variable in {'x', 'y'} or set(re.findall('[a-z]', x + y)) != {variable}:
        return None
    slope, intercept = expression_value(formula, 'x')
    if not slope or intercept:
        return None
    return LinearTransform.from_equation(source, PROPORTIONAL_POINT_TYPE, variable,
                                         f'y={formula.strip()}', f'({slope})*({x})=({y})')


def _inequality_problem(source, text):
    match = _GIVEN_RANGE.fullmatch(text)
    shared = False
    if match is None:
        match = _SHARED_RANGE.fullmatch(text)
        shared = True
    if match is None:
        return None
    raw, reference, variable = (value.strip() for value in match.groups())
    if shared and variable in reference:
        raw, reference = reference, raw
    if variable == 'x' or set(re.findall('[a-z]', raw)) != {'x', variable} or set(re.findall('[a-z]', reference)) != {'x'}:
        return None
    bounds = read_inequality_step(reference, 'x')
    if not shared and not bounds.complete:
        return None
    parts = _RELATION.split(raw)
    if len(parts) != 3:
        return None
    left, relation, right = parts
    equality = f'{left}={right}'
    if shared:
        code = SHARED_RANGE_TYPE
    else:
        def coefficient(value):
            return _equation(_substitute(equality, variable, value, 'x'), 'x')['coefficient']

        code = INEQUALITY_COEFFICIENT_TYPE if coefficient(0) != coefficient(1) else INEQUALITY_CONSTANT_TYPE
    problem = LinearTransform.from_equation(
        source, code, variable, raw, _substitute(equality, 'x', bounds.boundary, variable),
        given=('x', bounds.boundary), reference_inequality=reference,
    )
    if problem:
        # 경계만 같으면 반대 방향이나 등호가 다른 해가 될 수 있다. 원래 부등식에서 범위까지 대조한다.
        substituted = relation.join(_substitute(side, variable, problem.answer, 'x') for side in (left, right))
        if read_inequality_step(substituted, 'x').solution == bounds.solution:
            return problem
    return None


def read_linear_transform(source_text):
    if not any(word in source_text for word in ('해', '이항', '그래프', ':', '：', '∶')):
        return None
    try:
        text = re.sub(r'\s*(?:\\square|□)\s*$', '', _notation(source_text)).strip()
        stem = text.split('①', 1)[0].strip(' .。?？')
        if '이항' in stem and (match := _TRANSPOSITION.fullmatch(stem)):
            return _transposition_problem(source_text, match)
        if '그래프' in stem and (match := _PROPORTIONAL_POINT.fullmatch(stem)):
            return _proportional_point_problem(source_text, match)
        if '부등식' in stem and '해' in stem:
            return _inequality_problem(source_text, _inequality_notation(stem))
        if '같' in text and (match := next((m for pattern in _SHARED_ROOT
                                          if (m := pattern.fullmatch(text.split('①', 1)[0].strip()))), None)):
            return _shared_root_problem(source_text, match)
        given, divisors = None, ()
        if match := next((m for pattern in _PARAMETER if (m := pattern.fullmatch(text))), None):
            fields = match.groupdict()
            name = fields['given']
            variable = fields['variable']
            raw = match['equation'].strip(' .。')
            if name == variable or fields['declared'] not in {None, name} or set(re.findall('[A-Za-z]', raw)) != {name, variable}:
                return None
            value = expression_value(fields['value'], '')[1]
            given = name, value
            equation = _substitute(raw, name, value, variable)
            code = PARAMETER_TYPE
        elif match := next((m for pattern in _PROPORTION if (m := pattern.fullmatch(text))), None):
            raw = match['ratio'].strip(' .。')
            variables = set(re.findall('[A-Za-z]', raw))
            if len(variables) != 1:
                return None
            variable = next(iter(variables))
            if match.groupdict().get('variable') not in {None, variable}:
                return None
            a, b, c, d = (part.strip() for part in re.split('[:=]', raw))
            equation = f'({a})*({d})=({b})*({c})'
            divisors = b, d
            code = PROPORTION_TYPE
        else:
            return None

        problem = LinearTransform.from_equation(source_text, code, variable, raw, equation, given=given, divisors=divisors)
        if problem and given and not _equation(_substitute(raw, variable, problem.answer, given[0]), given[0])['coefficient']:
            return None
        return problem
    except _ExpressionIssue:
        return None


def check_transform_step(problem, text, setup_checked):
    if problem.reference_inequality:
        text = _inequality_notation(text)
        if _RELATION.search(text):
            if ''.join(text.split()) == ''.join(problem.original_relation.split()):
                return True, False, 'transform_given', setup_checked
            step = read_inequality_step(text, 'x')
            reference = read_inequality_step(problem.reference_inequality, 'x')
            matches = step.solution == reference.solution
            return matches, False, 'transform_given' if matches else 'transform_first_error', setup_checked
    else:
        text = _notation(text)
    if not setup_checked:
        if ''.join(text.split()) == ''.join(problem.original_relation.split()):
            return True, False, 'transform_given', False
        if problem.given:
            name, value = problem.given
            if problem.first_equation and set(re.findall(r'[A-Za-z]', text)) == {name}:
                sides = _equation_sides(text, name)
                equation = _equation_result(*sides)
                matches = equation['root'] == value
                if matches and problem.type_code == TRANSPOSITION_TYPE:
                    template = _substitute(problem.original_relation, problem.variable, problem.answer, name)
                    expected = _equation_sides(template, name)
                    actual_values = tuple((side.coefficient, side.constant) for side in sides)
                    expected_values = tuple((side.coefficient, side.constant) for side in expected)
                    if actual_values in (expected_values, expected_values[::-1]):
                        return True, False, 'transform_setup', True
                code = 'transform_given' if equation['complete'] else 'transform_first_equation'
                return matches, False, code if matches else 'transform_first_error', False
            if match := re.fullmatch(rf'{re.escape(name)}\s*=\s*([0-9.\s()+*/-]+)', text):
                matches = expression_value(match[1], '') == (0, value)
                return matches, False, 'transform_given' if matches else 'transform_setup', False
    if '=' not in text and not re.search('[A-Za-z:]', text):
        text = f'{problem.variable}={text}'
    sides = _equation_sides(text, problem.variable)
    parsed = _equation_result(*sides)
    matches = parsed['root'] == problem.answer
    if setup_checked:
        return matches, parsed['complete'], 'transform_solve', True
    observed = tuple((side.coefficient, side.constant) for side in sides)
    # 분모를 없애기 위해 양변 전체에 같은 수를 곱한 첫 식도 인정한다.
    actual = (*observed[0], *observed[1])
    for expected in (problem.setup_sides, problem.setup_sides[::-1]):
        reference = (*expected[0], *expected[1])
        scale = next(actual[index] / value for index, value in enumerate(reference) if value)
        if scale and actual == tuple(value * scale for value in reference):
            return True, parsed['complete'], 'transform_setup', True
    if parsed['complete'] and matches:
        return True, False, 'transform_show_setup', False
    return False, False, 'transform_setup', False

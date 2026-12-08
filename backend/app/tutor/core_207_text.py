"""다항식의 항, 등식의 종류, 세로 평행이동, 연립방정식의 해를 검증한다."""

import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from .algebra_practice import (
    _math_text,
    _parse,
    _signed_addends,
    _spelling,
    _times,
    _value,
)
from .formula_text import split_top_level
from .linear_system import solve_system_rows
from .step_verifier import MAX_TEXT

POLYNOMIAL_PARTS = '7103022'
EQUATION_KIND = '7103038'
VERTICAL_SHIFT = '8105018'
POINT_ON_VERTICAL_SHIFT = '8105019'
SPECIAL_SYSTEM = '8104029'
CORE_207_TEXT_TYPES = {
    POLYNOMIAL_PARTS: ((1, 1, '03'), '다항식의 항과 계수',
                       '부호를 포함해 각 항을 나누고, 문자가 없는 항이나 해당 문자를 곱한 수를 확인해 보세요.'),
    EQUATION_KIND: ((1, 1, '03'), '방정식과 항등식 구분',
                    '양변을 정리해서 특정 값에서만 성립하는지, 항상 성립하는지 확인해 보세요.'),
    VERTICAL_SHIFT: ((2, 1, '05'), '일차함수 그래프의 세로 평행이동',
                     '기울기는 그대로 두고, 이동한 만큼 y절편에 더한 식을 적어 보세요.'),
    POINT_ON_VERTICAL_SHIFT: ((2, 1, '05'), '평행이동한 직선 위의 점',
                             '기울기는 그대로 두고, 이동한 직선의 식에 점의 좌표를 대입해 보세요.'),
    SPECIAL_SYSTEM: ((2, 1, '04'), '연립일차방정식의 특수한 해',
                     '두 식의 x, y 계수를 맞춘 뒤 양변을 빼면 어떤 등식이 남는지 확인해 보세요.'),
}

_PART_LABEL = r'항(?:의개수)?|상수항|[A-Za-z](?:\^\(?[0-9]+\)?)?의계수'
_PART_TARGET = re.compile(rf'(?:다음)?다항식(.+?)(?:에서|의|에대하여)({_PART_LABEL})(?:을|를)?(?:구하여라|구하시오|구하세요|말하여라|말하시오|적으시오)')
_PART_LINE = re.compile(rf'({_PART_LABEL})(?:은|는)?[:=](.+)')
_CHOICE_TARGET = re.compile(r'다음(?:<보기>)?중(?:에서)?(방정식|항등식)(?:을|인것을)(?:모두)?(?:골라라|고르시오)[.:]?(.+)')
_EQUATION_TARGET = re.compile(
    r'(?:다음)?등식(.+?)(?:은|는|이|을|를)?(?:방정식인지항등식인지|방정식과항등식으로)'
    r'(?:구분하여라|구별하여라|구분하시오|구별하시오|판단하여라)'
)
_CHOICE = re.compile(r'([㉠-㉩])')
_SHIFT_TARGET = re.compile(
    r'(?:다음)?일차함수(y=.+?)의그래프를y축(?:의)?방향으로(.+?)만큼평행이동'
    r'(?:하여라|하시오|하면|하였더니|한)(.*)'
)
_SHIFT_RESULT = re.compile(r'(?:일차함수)?(y=.+?)(?:의그래프와일치|의그래프가(?:되|된)|의그래프와같)')
_SHIFT_POINT = re.compile(
    r'(?:그래프가)?점\((.+?)\)(?:을|를)(?:지날때|지나면|지난다(?:고(?:할때|한다))?)'
    r'[.,]?(?:이때,?)?(?:상수)?([A-Za-z])의값을구(?:하여라|하시오|하세요)'
)
_VALUE_ASK = re.compile(r'^.*?([A-Za-z])의값을구(?:하여라|하시오|하세요)$')
_MULTI_ASK = re.compile(r'^.*?([A-Za-z]),([A-Za-z])의값을각각구(?:하여라|하시오|하세요)$')
_SYSTEM_TARGET = re.compile(
    r'(?:다음)?연립(?:일차)?방정식(.+?),(.+?)'
    r'(?:의해를구(?:하여라|하시오|하세요)|을풀(?:어라|으시오)|'
    r'의해가없는지(?:또는|,)?무수히많은지(?:판단하여라|판단하시오)|'
    r'의해가무수히많(?:을때|기위한)[,]?(.*))'
)
_ANSWER = re.compile(r'^(?:정답|답)(?:은)?[:=]')


def _clean(text):
    return _math_text(text.translate(str.maketrans('，：；。', ',:;.'))).rstrip('.?!')


def _poly(text):
    result, excluded = _value(_parse(text))
    if excluded:
        raise ValueError('Variable denominator is not supported here')
    return result


def _difference(left, right, factor=1):
    return {key: value for key in left.keys() | right.keys()
            if (value := left.get(key, 0) - factor * right.get(key, 0))}


def _frozen(poly):
    return tuple(sorted(poly.items()))


def _equation(text):
    left, right = text.split('=')
    return _poly(left), _poly(right)


def _same_constraint(first, second):
    if first.keys() != second.keys():
        return False
    if not first:
        return True
    key = next(iter(first))
    ratio = first[key] / second[key]
    return all(first[key] == ratio * second[key] for key in first)


def _split_polynomial(poly, *axes):
    """x·y 계수와 상수항을 남은 문자에 대한 식으로 분리한다."""
    rows = [{} for _ in range(len(axes) + 1)]
    for monomial, coefficient in poly.items():
        names = tuple((letter, power) for letter, power in monomial if letter in axes)
        if not names:
            rows[-1][monomial] = coefficient
        elif len(names) == 1 and names[0][1] == 1:
            rest = tuple(part for part in monomial if part != names[0])
            rows[axes.index(names[0][0])][rest] = coefficient
        else:
            raise ValueError('Only affine coordinate equations are supported')
    return tuple(rows)


def _line(formula):
    if not formula.startswith('y='):
        raise ValueError('An explicit function formula is required')
    slope, offset = _split_polynomial(_poly(formula[2:]), 'x')
    if not slope or any(letter == 'y' for row in (slope, offset) for term in row for letter, _ in term):
        raise ValueError('An affine nonconstant function is required')
    return slope, offset


def _shifted_line(formula, amount):
    slope, offset = _line(formula)
    return slope, _difference(offset, _poly(amount), -1)


def _parameters(constraints, variables):
    rows = []
    for constraint in constraints:
        coefficients = [constraint.get(((name, 1),), Fraction()) for name in variables]
        constant = constraint.get((), Fraction())
        if sum(bool(value) for value in coefficients) + bool(constant) != len(constraint):
            raise ValueError('The parameter constraints must be linear')
        rows.append((*coefficients, -constant))
    if len(variables) == 1:
        result = next(((b / a,) for a, b in rows if a), None)
    else:
        result = next((value for pair in combinations(rows, 2) if (value := solve_system_rows(pair))), None)
    if result is None or any(sum(a * b for a, b in zip(row[:-1], result)) != row[-1] for row in rows):
        raise ValueError('The parameters are not uniquely determined')
    return result


def _line_parameters(formula, constraints, variables):
    result = _parameters(constraints, variables)
    values = dict(zip(variables, result))
    substituted = re.sub(r'[A-Za-z]', lambda letter: f'({values[letter[0]]})' if letter[0] in values else letter[0], formula)
    _line(substituted)
    return result


def _asked_parameters(text):
    if multiple := _MULTI_ASK.fullmatch(text):
        return multiple.groups()
    if one := _VALUE_ASK.fullmatch(text):
        return (one[1],)
    return ()


def _parameter_answer(text, variables):
    def number(expression):
        value = _poly(expression)
        if value.keys() - {()}:
            raise ValueError('A numeric parameter value is required')
        return value.get((), Fraction())

    parts = text.split(',')
    if len(variables) == 1 and len(parts) == 1 and '=' not in parts[0]:
        return {variables[0]: number(parts[0])}
    keyed = tuple(part.split('=', 1) for part in parts)
    if any(len(part) != 2 for part in keyed):
        return None
    names = {part[0] for part in keyed}
    if not names <= set(variables) or len(keyed) != len(names):
        return None
    return {name: number(value) for name, value in keyed}


class Core207TextProblem:
    @property
    def instruction(self):
        return CORE_207_TEXT_TYPES[self.type_code][2]

    @property
    def unreadable_step(self):
        return self.instruction

    def is_work(self, text):
        return bool(re.search(r'[0-9=㉠-㉩]|항등식|방정식|상수항|계수|해가없|해가\s*없|무수', text))

    def help(self, verification, action):
        if action == 'answer':
            return f'{self.instruction} 풀이 결과는 ‘{self.answer_help}’예요.'
        error = verification['first_error_step_id']
        return next((row['reason'] for row in verification['steps'] if row['step_id'] == error), self.instruction)

    def _done(self, checked, require_reasoning):
        if require_reasoning and not checked:
            return True, False, 'core207_reason_required', self.instruction
        return True, True, 'core207_answer_checked', '구한 답을 확인했어요.'

    def _wrong(self):
        return False, False, 'core207_wrong_answer', self.instruction

    def _check_parameters(self, written, resolved, checked, require_reasoning):
        expected = dict(zip(self.variables, self.expected))
        if any(expected[key] != value for key, value in written.items()):
            return self._wrong()
        resolved.update(('parameter', key) for key in written)
        if any(('parameter', key) not in resolved for key in expected):
            return True, False, 'core207_parameter_remaining', '찾은 값을 확인했어요. 남은 상수도 구해 보세요.'
        return self._done(checked, require_reasoning)


@dataclass(frozen=True)
class PolynomialParts(Core207TextProblem):
    terms: tuple
    goal: str
    type_code = POLYNOMIAL_PARTS

    @property
    def key(self):
        return self.type_code, tuple(sorted(self.terms)), self.goal

    def _expected(self, label):
        if label == '항':
            return tuple(sorted(self.terms))
        if label == '항의개수':
            return Fraction(len(self.terms))
        monomial = () if label == '상수항' else next(iter(_poly(label.removesuffix('의계수'))))
        return sum((value for term, value in self.terms if term == monomial), Fraction())

    def _given_matches(self, label, value):
        if label == '항':
            polynomials = [_poly(part) for part in value.split(',')]
            terms = tuple(sorted(next(iter(poly.items())) for poly in polynomials if len(poly) == 1))
            return len(terms) == len(polynomials) and terms == self._expected(label)
        scalar = _poly(value.removesuffix('개'))
        return scalar.keys() <= {()} and scalar.get((), Fraction()) == self._expected(label)

    @property
    def answer_help(self):
        answer = self._expected(self.goal)
        return ', '.join(_spelling(dict((term,))) for term in answer) if self.goal == '항' else str(answer)

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _ANSWER.sub('', _clean(text))
        line = _PART_LINE.fullmatch(raw)
        label, value = line.groups() if line else (self.goal, raw)
        if not self._given_matches(label, value):
            return self._wrong()
        if label != self.goal:
            # ‘있지 않은 문자의 계수는 0’만 적은 경우에는 실제 항을 구분한 근거가 없다.
            if label in {'항', '항의개수'} or self._expected(label) != 0:
                resolved.add(label)
            return True, False, 'core207_polynomial_step', '항에서 어떤 수나 문자가 쓰였는지 확인했어요.'
        return self._done(bool(resolved), require_reasoning)


def _kind(text):
    if '=' not in text:
        return '둘다아님', None
    left, right = _equation(text)
    names = set(re.findall('[A-Za-z]', text))
    if not names:
        return '둘다아님', None
    delta = _difference(left, right)
    if not delta:
        return '항등식', None
    if len(names) != 1:
        raise ValueError('One-variable linear equations only')
    name, = names
    coefficient = delta.get(((name, 1),))
    if coefficient and delta.keys() <= {((name, 1),), ()}:
        return '방정식', (name, -delta.get((), 0) / coefficient)
    if delta.keys() <= {()}:
        return '둘다아님', None
    raise ValueError('One-variable linear equations only')


def _kind_label(text):
    return {'방': '방정식', '항': '항등식', 'X': '둘다아님', '×': '둘다아님'}.get(text, text)


@dataclass(frozen=True)
class EquationKind(Core207TextProblem):
    choices: tuple
    goal: str | None
    type_code = EQUATION_KIND

    @property
    def key(self):
        return self.type_code, tuple(sorted(form for _, form in self.choices)), self.goal

    @property
    def selected(self):
        return tuple(label for label, form in self.choices if _kind(form)[0] == self.goal)

    @property
    def answer_help(self):
        return ', '.join(self.selected) if self.goal else _kind(self.choices[0][1])[0]

    def is_work(self, text):
        return super().is_work(text) or text in {'항', '방', 'X', '×'}

    def _basis(self, form, explanation):
        kind, root = _kind(form)
        written_left, written_right = _equation(explanation)
        if kind == '항등식':
            expected, _ = _equation(form)
            return written_left == written_right and (written_left == expected or not written_left) and explanation != form
        if kind == '방정식':
            name, value = root
            variable, constant = {((name, 1),): Fraction(1)}, {(): value} if value else {}
            return (written_left, written_right) in ((variable, constant), (constant, variable))
        if '=' in form:
            delta = _difference(*_equation(form))
            return bool(delta) and delta.keys() <= {()} and _same_constraint(_difference(written_left, written_right), delta)
        return False

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _ANSWER.sub('', _clean(text))
        options = dict(self.choices)
        if self.goal:
            if line := re.fullmatch(r'([㉠-㉩]):(.+)', raw):
                if line[1] not in options or not self._basis(options[line[1]], line[2]):
                    return self._wrong()
                resolved.add(line[1])
                return True, False, 'core207_classification_step', '해당 식의 성립 조건을 확인했어요.'
            if sorted(raw.split(',')) != sorted(self.selected):
                return self._wrong()
            return self._done(set(self.selected) <= resolved, require_reasoning)
        form = self.choices[0][1]
        if '=' in raw:
            if not self._basis(form, raw):
                return self._wrong()
            resolved.add('basis')
            return True, False, 'core207_classification_step', '등식이 성립하는 조건을 확인했어요.'
        if _kind_label(raw) != _kind(form)[0]:
            return self._wrong()
        return self._done('basis' in resolved, require_reasoning)


@dataclass(frozen=True)
class VerticalShift(Core207TextProblem):
    before: str
    amount: str
    after: str
    variables: tuple
    type_code = VERTICAL_SHIFT

    @property
    def key(self):
        return self.type_code, tuple(map(_frozen, _line(self.before))), _frozen(_poly(self.amount)), self.variables

    @property
    def expected(self):
        before_slope, shifted = _shifted_line(self.before, self.amount)
        if not self.variables:
            return before_slope, shifted
        after_slope, after_offset = _line(self.after)
        constraints = _difference(before_slope, after_slope), _difference(shifted, after_offset)
        return _line_parameters(self.before, constraints, self.variables)

    @property
    def answer_help(self):
        if self.variables:
            return ', '.join(f'{name}={value}' for name, value in zip(self.variables, self.expected))
        return f'y={self.before[2:]}+({self.amount})'

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _ANSWER.sub('', _clean(text))
        if proof := re.fullmatch(r'(기울기|이동전y절편|이동후y절편|이동량)(?:은|는)?[:=](.+)', raw):
            slope, offset = _line(self.before)
            expected = {'기울기': slope, '이동전y절편': offset,
                        '이동후y절편': _difference(offset, _poly(self.amount), -1), '이동량': _poly(self.amount)}
            if _poly(proof[2]) != expected[proof[1]]:
                return self._wrong()
            resolved.add(proof[1])
            return True, False, 'core207_shift_step', '평행이동에서 기울기와 y절편을 확인했어요.'
        if self.variables:
            if raw.startswith('y='):
                if _line(raw) != _shifted_line(self.before, self.amount):
                    return self._wrong()
                resolved.add('이동후y절편')
                return True, False, 'core207_shift_step', '이동한 함수식을 확인했어요. 모르는 상수도 구해 보세요.'
            if (written := _parameter_answer(raw, self.variables)) is not None:
                checked = '이동후y절편' in resolved or {'이동전y절편', '이동량'} <= resolved
                return self._check_parameters(written, resolved, checked, require_reasoning)
            shifted_offset = _shifted_line(self.before, self.amount)[1]
            after_offset = _line(self.after)[1]
            constraint = _difference(shifted_offset, after_offset)
            if constraint and _same_constraint(_difference(*_equation(raw)), constraint):
                resolved.add('이동후y절편')
                return True, False, 'core207_shift_step', '이동한 y절편이 주어진 y절편과 같다는 식을 확인했어요.'
            return self._wrong()
        if _line(raw) != self.expected:
            return self._wrong()
        checked = '이동후y절편' in resolved or {'이동전y절편', '이동량'} <= resolved
        return self._done(checked, require_reasoning)


@dataclass(frozen=True)
class ShiftedLinePoint(Core207TextProblem):
    before: str
    amount: str
    coordinates: tuple
    variables: tuple
    type_code = POINT_ON_VERTICAL_SHIFT

    @property
    def key(self):
        expressions = (*_line(self.before), _poly(self.amount), *map(_poly, self.coordinates))
        return self.type_code, tuple(map(_frozen, expressions)), self.variables

    @property
    def substituted(self):
        slope, offset = _shifted_line(self.before, self.amount)
        x, y = map(_poly, self.coordinates)
        return _difference(_times(slope, x), offset, -1), y

    @property
    def expected(self):
        return _line_parameters(self.before, (_difference(*self.substituted),), self.variables)

    @property
    def answer_help(self):
        return f'{self.variables[0]}={self.expected[0]}'

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _ANSWER.sub('', _clean(text))
        if raw.startswith('y='):
            if _line(raw) != _shifted_line(self.before, self.amount):
                return self._wrong()
            return True, False, 'shifted_line_formula', '이동한 함수식을 확인했어요. 이제 점의 좌표를 대입해 보세요.'
        if not raw.startswith('대입:') and (written := _parameter_answer(raw, self.variables)) is not None:
            return self._check_parameters(written, resolved, 'shifted_line_point' in resolved, require_reasoning)
        substituted = self.substituted
        if _equation(raw.removeprefix('대입:')) not in (substituted, substituted[::-1]):
            return self._wrong()
        resolved.add('shifted_line_point')
        return True, False, 'shifted_line_point', '이동한 직선에 점의 좌표를 대입한 식을 확인했어요.'


@dataclass(frozen=True)
class SpecialSystem(Core207TextProblem):
    equations: tuple
    variables: tuple
    type_code = SPECIAL_SYSTEM

    @property
    def key(self):
        polynomials = []
        for body in self.equations:
            diff = _difference(*_equation(body))
            first = diff[min(diff)]
            polynomials.append(tuple((key, coefficient / first) for key, coefficient in _frozen(diff)))
        return self.type_code, tuple(sorted(polynomials)), self.variables

    @property
    def rows(self):
        return tuple(_split_polynomial(_difference(*_equation(text)), 'x', 'y') for text in self.equations)

    @property
    def multiplier(self):
        first, second = self.rows
        factor = next((b[()] / a[()] for a, b in zip(first[:2], second[:2])
                       if a.keys() == b.keys() == {()} and a[()] and b[()]), None)
        if factor is None:
            raise ValueError('At least one coordinate coefficient must be fixed on both rows')
        return factor

    @property
    def constraints(self):
        first, second = self.rows
        return tuple(_difference(b, a, self.multiplier) for a, b in zip(first, second))

    @property
    def expected(self):
        constraints = self.constraints
        if self.variables:
            return _parameters(constraints, self.variables)
        if any(constraints[:2]) or constraints[2].keys() - {()}:
            raise ValueError('This type only covers parallel or identical lines')
        return '해가없다' if constraints[2] else '해가무수히많다'

    @property
    def answer_help(self):
        if self.variables:
            return ', '.join(f'{name}={value}' for name, value in zip(self.variables, self.expected))
        return '해가 없다' if self.expected == '해가없다' else '해가 무수히 많다'

    def check_step(self, text, resolved, *, require_reasoning=False):
        raw = _ANSWER.sub('', _clean(text))
        constraints = self.constraints
        if self.variables and (written := _parameter_answer(raw, self.variables)) is not None:
            checked = all(not constraint or index in resolved for index, constraint in enumerate(constraints))
            return self._check_parameters(written, resolved, checked, require_reasoning)
        if '=' in raw:
            raw = re.sub(r'^(?:[xy]계수|상수항)(?:비교)?[:=]', '', raw)
            written = _difference(*_equation(raw))
            if self.variables:
                found = {index for index, row in enumerate(constraints) if row and _same_constraint(written, row)}
            else:
                residual = constraints[2].get((), 0)
                compact_constants = {abs(residual), abs(residual * self.multiplier.denominator)}
                found = {2} if written.keys() <= {()} and abs(written.get((), 0)) in compact_constants else set()
            if not found:
                if any(_same_constraint(written, _difference(*_equation(equation))) for equation in self.equations):
                    return True, False, 'core207_system_step', '원래 식과 같은 관계예요. 다른 식과 계수를 비교해 보세요.'
                return self._wrong()
            resolved.update(found)
            return True, False, 'core207_system_step', '두 식의 계수와 상수항을 비교했어요.'
        if raw != self.expected:
            return self._wrong()
        return self._done(bool(resolved), require_reasoning)


def read_core_207_text(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or not any(
            word in text for word in ('다항식', '항등식', '방정식', '평행이동', '연립')):
        return None
    try:
        raw = _clean(text).removesuffix('(단,a,b는상수)')
        if part := _PART_TARGET.fullmatch(raw):
            terms = []
            for sign, term in _signed_addends(_parse(part[1])):
                poly, excluded = _value(term)
                if excluded or len(poly) != 1:
                    return None
                (monomial, amount), = poly.items()
                terms.append((monomial, sign * amount))
            return PolynomialParts(tuple(terms), part[2])
        if choices := _CHOICE_TARGET.fullmatch(raw):
            pieces = _CHOICE.split(choices[2])
            options = tuple((label, value.strip(',')) for label, value in zip(pieces[1::2], pieces[2::2]))
            if len({label for label, _ in options}) == len(options) >= 2 and not pieces[0] and all(value for _, value in options):
                problem = EquationKind(options, choices[1])
                if problem.selected:
                    return problem
        if equation := _EQUATION_TARGET.fullmatch(raw):
            _ = _kind(equation[1])
            return EquationKind((('', equation[1]),), None)
        if shift := _SHIFT_TARGET.fullmatch(raw):
            if point := _SHIFT_POINT.fullmatch(shift[3]):
                coordinates = tuple(split_top_level(point[1], ','))
                if len(coordinates) == 2 and point[2] not in ('x', 'y'):
                    problem = ShiftedLinePoint(shift[1], shift[2], coordinates, (point[2],))
                    _ = problem.expected
                    return problem
            elif shifted := _SHIFT_RESULT.match(shift[3]):
                variables = _asked_parameters(shift[3][shifted.end():])
                if variables:
                    problem = VerticalShift(shift[1], shift[2], shifted[1], variables)
                    _ = problem.expected
                    return problem
            elif shift[3] in ('', '그래프의식을구하여라', '그래프의식을구하시오', '그래프의식을구하세요'):
                problem = VerticalShift(shift[1], shift[2], '', ())
                slope, offset = problem.expected
                if slope.keys() == {()} and offset.keys() <= {()}:
                    return problem
        if system := _SYSTEM_TARGET.fullmatch(raw):
            variables = _asked_parameters(system[3]) if system[3] else ()
            if not system[3] or variables:
                problem = SpecialSystem(system.group(1, 2), variables)
                _ = problem.expected
                return problem
    except (ArithmeticError, ValueError):
        pass
    return None


def matches_core_207_text_answer(problem, answer):
    try:
        answer = re.sub(r'(?:\\\s*)+\$?\s*$', '', answer.strip())
        if isinstance(problem, EquationKind) and not problem.goal and '=' in answer:
            return _clean(answer) == problem.choices[0][1]
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError):
        return False

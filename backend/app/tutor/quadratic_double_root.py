"""Check the single parameter appearing in the constant term of a quadratic."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .algebra_practice import (
    _degree,
    _math_text,
    _merge,
    _parse,
    _product_parts,
    _spelling,
    _value,
)
from .quadratic_methods import _discriminant


QUADRATIC_DOUBLE_ROOT = '9103012'
QUADRATIC_DOUBLE_ROOT_TYPES = {
    QUADRATIC_DOUBLE_ROOT: ((3, 1, '03'), '중근을 갖도록 계수 정하기',
                            '한쪽을 0으로 정리해 계수를 확인해요. 판별식이 0이 되거나 제곱식이 0이 되는 조건을 적어 보세요.'),
}
_PROMPT = re.compile(
    r'(?:다음)?(?:([a-z])에대한)?이차방정식([^가-힣]+?)(?:이|가)?'
    r'중근을(?:가질때|갖도록하는|가지도록하는|갖게하는|가지게하는|가지려면)[,，]?'
    r'(?:상수)?([a-z])의값(?:을구(?:하여라|하시오|하세요|해보세요|하라)|은[?？])'
    r'(?:\(단,?\3는상수\))?'
)
_STEP_CUE = re.compile(r'^(?:답(?:은)?|정답(?:은)?|따라서|그러므로|∴|중근이므로|완전제곱식으로정리하면)[,，:：]?')
_D_FORM = 'double_root_discriminant_written'
_D_ZERO = 'double_root_discriminant_zero'
_SQUARE = 'double_root_square_written'
_SQUARE_ZERO = 'double_root_square_zero'
_ANSWER = 'double_root_parameter_answer'
_FORMULAS = {'D': (1, 'b^2-4ac'), 'D/4': (4, "b'^2-ac")}


def _polynomial(text):
    polynomial, excluded = _value(_parse(text))
    if excluded:
        raise ValueError('Variable divisors are not supported')
    return polynomial


def _same_equation(first, second):
    if first.keys() != second.keys():
        return False
    term = next(iter(second))
    scale = first[term] / second[term]
    return all(first[key] == scale * number for key, number in second.items())


def _written_square(text, variable):
    parts = _product_parts(_parse(text))
    dependents = [part for part in parts if _degree(_value(part)[0])]
    if len(dependents) != 1:
        return False
    part, = dependents
    if part.op != '^' or _value(part.b)[0] != {(): Fraction(2)}:
        return False
    base, _ = _value(part.a)
    return set(base) <= {(), ((variable, 1),)} and ((variable, 1),) in base


@dataclass(frozen=True)
class QuadraticDoubleRoot:
    source_text: str
    variable: str
    parameter: str
    original: tuple
    discriminant: tuple
    answer: Fraction
    root: Fraction
    given_square: bool

    type_code = QUADRATIC_DOUBLE_ROOT
    unreadable_step = '판별식 D를 구한 식이나 이차방정식을 완전제곱식으로 고친 식을 적어 주세요.'

    @property
    def key(self):
        poly = dict(self.original)
        a = poly[((self.variable, 2),)]
        signature = tuple(poly.get(key, 0) / a for key in (((self.variable, 1),), (), ((self.parameter, 1),)))
        return 'quadratic_double_root', signature

    @property
    def instruction(self):
        return QUADRATIC_DOUBLE_ROOT_TYPES[self.type_code][2]

    def is_work(self, text):
        return bool(re.search(r'[=0-9^²]|판별식|중근', text))

    def _mentions(self, polynomial, symbol):
        return any(name == symbol for term in polynomial for name, _ in term)

    def _check_equation(self, texts, polys, resolved):
        original, discriminant = dict(self.original), dict(self.discriminant)
        for left_text, right_text, left, right in zip(texts, texts[1:], polys, polys[1:]):
            if left == right:
                continue
            direct = (left_text, right) if left_text in {self.parameter, self.variable} else (right_text, left)
            if direct[0] in {self.parameter, self.variable} and set(direct[1]) <= {()}:
                name, number = direct[0], direct[1].get((), 0)
                if number != (self.answer if name == self.parameter else self.root):
                    return False
                if name == self.parameter:
                    resolved.add(_ANSWER)
                continue
            difference = _merge(left, right, -1)
            if self._mentions(difference, self.variable):
                if not _same_equation(difference, original):
                    return False
                if any(_written_square(a, self.variable) and not self._mentions(b, self.variable)
                       for a, b in ((left_text, right), (right_text, left))):
                    resolved.add(_SQUARE)
            else:
                if _degree(difference) > 1:
                    raise ValueError('Use a linear parameter condition')
                if not _same_equation(difference, discriminant):
                    return False
                if not left or not right:
                    if difference in (discriminant, {key: -value for key, value in discriminant.items()}):
                        resolved.update((_D_FORM, _D_ZERO))
                    if _SQUARE in resolved or self.given_square:
                        resolved.add(_SQUARE_ZERO)
        return True

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _STEP_CUE.sub('', _math_text(text.strip().rstrip('.。')))
        text = re.sub(r'^판별식(?=D)', '', text)
        text = re.sub(r'^판별식(?=[:：=])', 'D', text)
        text = re.sub(r'^(D(?:/4)?)[:：]', r'\1=', text)
        parts = text.removeprefix('=').split('=')
        if len(parts) > 7 or any(not part for part in parts):
            raise ValueError('Expected a short equation chain')
        local = set(resolved)
        formula = _FORMULAS.get(parts[0]) if len(parts) > 1 else None
        texts = parts
        if formula:
            divisor, symbolic = formula
            texts = parts[2:] if parts[1] == symbolic else parts[1:]
        allowed = {self.variable, self.parameter}
        if any(set(re.findall(r'[A-Za-z]', part)) - allowed for part in texts):
            return False, False, 'double_root_variable_changed', '방정식의 미지수와 구하는 상수의 이름을 그대로 써 주세요.'
        polys = list(map(_polynomial, texts))
        if formula:
            discriminant = {key: coefficient / divisor for key, coefficient in self.discriminant}
            if any(poly and poly != discriminant for poly in polys):
                return False, False, 'double_root_discriminant_error', '판별식에 들어가는 이차항·일차항·상수항의 계수를 다시 확인해 보세요.'
            if discriminant in polys:
                local.add(_D_FORM)
            if {} in polys:
                local.add(_D_ZERO)
        elif len(parts) == 1:
            if set(polys[0]) - {()}:
                raise ValueError('Write a parameter equation or its value')
            if polys[0].get((), 0) != self.answer:
                return False, False, 'double_root_parameter_error', self.instruction
            local.add(_ANSWER)
        elif not self._check_equation(texts, polys, local):
            return False, False, 'double_root_equation_error', self.instruction
        resolved.update(local)
        if _ANSWER not in resolved:
            return True, False, 'double_root_step', self.instruction
        justified = {_D_FORM, _D_ZERO} <= resolved or _SQUARE_ZERO in resolved
        if require_reasoning and not justified:
            return True, False, 'double_root_reasoning_required', '중근이 되도록 판별식을 0으로 놓은 식이나 제곱식이 0이 되는 조건을 적어 주세요.'
        return True, True, 'double_root_parameter_verified', '중근이 되도록 하는 상수의 값을 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            return f'중근을 가지므로 판별식 {_spelling(dict(self.discriminant))}=0을 풀면 {self.parameter}={self.answer}예요.'
        first = verification.get('first_error_step_id')
        row = next((row for row in verification.get('steps', ()) if row['step_id'] == first), None)
        return row['reason'] if row else self.instruction


def read_quadratic_double_root(text):
    if not isinstance(text, str) or '중근' not in text or '이차방정식' not in text:
        return None
    try:
        match = _PROMPT.fullmatch(_math_text(text.strip().rstrip('.。')))
        if not match or match[2].count('=') != 1:
            return None
        parameter = match[3]
        variable_names = set(re.findall(r'[A-Za-z]', match[2])) - {parameter}
        if len(variable_names) != 1:
            return None
        variable, = variable_names
        if match[1] not in (None, variable):
            return None
        left, right = match[2].split('=')
        polynomial = _merge(_polynomial(left), _polynomial(right), -1)
        quadratic, linear, parameter_term = ((variable, 2),), ((variable, 1),), ((parameter, 1),)
        if set(polynomial) - {quadratic, linear, parameter_term, ()} or not {quadratic, parameter_term} <= polynomial.keys():
            return None
        a, b, c, slope = (polynomial.get(key, Fraction(0)) for key in (quadratic, linear, (), parameter_term))
        discriminant = {term: value for term, value in (((), _discriminant((c, b, a))), (parameter_term, -4 * a * slope))
                        if value}
        given_square = any(_written_square(side, variable) and not re.search(variable, other)
                           for side, other in ((left, right), (right, left)))
        answer = (b * b / (4 * a) - c) / slope
        return QuadraticDoubleRoot(text.strip(), variable, parameter, tuple(sorted(polynomial.items())),
                                   tuple(sorted(discriminant.items())), answer, -b / (2 * a), given_square)
    except (ArithmeticError, ValueError):
        return None


def matches_quadratic_double_root_answer(problem, answer):
    if not isinstance(answer, str):
        return False
    try:
        answer = answer.strip().strip('$').rstrip('\\').strip()
        checked, complete, _, _ = problem.check_step(answer, set())
        return checked and complete
    except (ArithmeticError, ValueError):
        return False

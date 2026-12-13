"""Exact reasoning for text-defined parabolas and their graph properties."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .formula_text import MATH_SPAN, top_level_separators, unwrap_parentheses
from .geometry_exact import compact, formula_key
from .quadratic import _polynomial
from .radical_practice import has_numbered_practice_parts
from .step_verifier import MAX_TEXT

FUNCTION_VALUE, POINT, TRANSLATE, COMPLETE_SQUARE = '9104004', '9104007', '9104024', '9104035'
AXIS, VERTEX, MONOTONIC, FIT_VERTEX = '9104036', '9104037', '9104039', '9104041'
GLOBAL_EXTREMA = '9104053'
_GUIDES = {
    FUNCTION_VALUE: ('이차함수의 함숫값과 미지수', '함수식에 알려진 입력값을 대입해서 조건과 맞는 등식을 만드세요.'),
    POINT: ('이차함수의 그래프 위의 점', '점의 x좌표와 y좌표를 함수식에 각각 대입해 보세요.'),
    TRANSLATE: ('포물선의 평행이동', '꼭짓점의 좌표는 이동한 만큼 바뀌고 이차항의 계수는 유지돼요.'),
    COMPLETE_SQUARE: ('이차함수를 완전제곱으로 정리하기', '이차항의 계수를 묶고, 괄호 안의 x의 계수의 절반을 제곱해 더하고 빼 보세요.'),
    AXIS: ('이차함수의 대칭축', '꼭짓점의 x좌표를 먼저 구하고 축을 x=꼭짓점의 x좌표로 적어 보세요.'),
    VERTEX: ('이차함수의 꼭짓점', '완전제곱식이 0이 되는 x좌표를 먼저 찾고, 그때의 y좌표를 확인해 보세요.'),
    MONOTONIC: ('이차함수의 증가와 감소', '대칭축을 구하고 이차항 계수의 부호에 따라 어느 쪽이 증가하는지 살펴보세요.'),
    FIT_VERTEX: ('꼭짓점과 한 점으로 이차함수의 식 구하기', '꼭짓점을 이용해 식의 형태를 정한 뒤 나머지 한 점을 대입해 이차항의 계수를 구해 보세요.'),
    GLOBAL_EXTREMA: ('이차함수의 최댓값과 최솟값', '식을 완전제곱으로 정리하고 그래프가 어느 방향으로 열리는지 확인해 보세요.'),
}
QUADRATIC_FUNCTION_TYPES = {code: ((3, 1, '04'), *guide) for code, guide in _GUIDES.items()}

_SYMBOLS = 'abchkpq'
_EXPRESSION = r'[0-9.a-z()+*/^-]+'
_UNSIGNED = r'\d+(?:\.\d+)?(?:/\d+)?'
_NUM = rf'(?:[+-]?(?:{_UNSIGNED}|\([+-]?{_UNSIGNED}\)))'
_VERTEX_FORM = re.compile(rf'(?:[+-]?|{_NUM}\*?)(?:x|\(x[+-]{_NUM}\))\^2(?:/{_NUM})?(?:[+-]{_NUM})?')
_FUNCTION = re.compile(rf'(?:y=)?f\(x\)=(?P<rhs>{_EXPRESSION})|y=(?P<plain>{_EXPRESSION})')
_COORDINATE = re.compile(rf'(?<!짓)점(?:의좌표(?:가|는|이|를)?|[A-Z])?\(({_EXPRESSION}),({_EXPRESSION})\)')
_COORDINATE_PAIR = re.compile(rf'\(({_EXPRESSION}),({_EXPRESSION})\)')
_VERTEX_COORDINATE = re.compile(rf'꼭짓점(?:의좌표)?(?:가|이|는)?\(({_NUM}),({_NUM})\)')
_VERTEX_ANSWER = re.compile(rf'\(?({_NUM}),({_NUM})\)?(?:,x=({_NUM}))?')
_TASK = r'구(?:하여라|하라|하시오|하세요|해줘|해보세요|해라|해)'
_OUTPUT_AT = re.compile(
    rf'(?:에서|에대하여|일때),?(?:x=({_NUM})일때,?y|f\(({_NUM})\))의?값(?:을{_TASK}|은)'
)
_EXTREMUM_LABEL = r'최댓값|최솟값'
_EXTREMUM_TASK = re.compile(
    rf'(?:의(?:그래프의)?|일때[,，]?)(?:(?:정의역이실수전체|실수전체)에서)?'
    rf'(?P<label>{_EXTREMUM_LABEL})(?:(?P<link>또는|과|,)(?P<other>{_EXTREMUM_LABEL}))?'
    rf'(?:(?:을|를)(?:각각)?{_TASK}|(?:과그때의x의?값을|을구하고[,，]?그때의x의?값을){_TASK})'
)
_EXTREMUM_CLAIM = re.compile(rf'({_EXTREMUM_LABEL})(?:은|는|이|가)?(?:[=:：])?({_NUM}|없(?:다|음|어요))')
_PARABOLA_OPENING = re.compile(r'(?:그래프는|포물선은)?(위|아래)로(?:볼록(?:이다|하다)?|열린다|열림)')
_VALUE_CONDITION = re.compile(rf'f\(({_EXPRESSION})\)=({_NUM})(?=일때|이며|이고|,)')
_MONOTONIC_TASK = re.compile(r'x(?:의)?값이증가(?:할때|하면)[,，]?y(?:의)?값(?:은|이|도)?(증가|감소)하는x(?:의)?값의범위')
_UNSUPPORTED_GRAPH = re.compile(
    r'(?:다음|아래|위의|오른쪽)그림|좌표평면에그|그래프를그려|그래프를보고|빠진부분'
    r'|대칭(?:이동|변환|시키|시킨)|(?:원점|[xy]축)에(?:대해|대하여)대칭'
)


def _normalize(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Quadratic function text too long')
    text = re.sub(r'\\text\s*\{\s*또는\s*\}', '또는', text)
    text = re.sub(r'\\(?:quad|qquad)|\\[ ]|\\\\', '', text)
    text = re.sub(r'\\begin\{(?:aligned|array)\}(?:\{[lcr]+\})?|\\end\{(?:aligned|array)\}|&', '', text)
    text = text.replace('－', '-').replace('−', '-').replace('﹣', '-').replace('–', '-')
    text = text.replace('≤', '<=').replace('≥', '>=')
    text = compact(text)
    return text.replace('[', '(').replace(']', ')').strip('.。?!:：')


def _number(text):
    parsed = _polynomial(text.strip(), '_')
    if parsed.degree:
        raise ValueError('Expected a rational number')
    return parsed.coefficients[0]


def _formula(text):
    return _polynomial(text, 'x').coefficients


def _format(value):
    return str(value) if value.denominator == 1 else f'({value})'


def _shift_term(h):
    return f'(x-{_format(h)})' if h > 0 else f'(x+{_format(-h)})' if h < 0 else 'x'


def _vertex_text(a, h, k):
    leading = '' if a == 1 else '-' if a == -1 else _format(a)
    result = leading + _shift_term(h) + '^2'
    return result + (f'+{_format(k)}' if k > 0 else f'-{_format(-k)}' if k < 0 else '')


def _evaluate(coefficients, x):
    c, b, a = coefficients
    return (a * x + b) * x + c


def _vertex(coefficients):
    _, b, a = coefficients
    if not a:
        raise ValueError('A must be nonzero')
    h = -b / (2 * a)
    return h, _evaluate(coefficients, h)


def _coordinates(first, second):
    return _number(first), _number(second)


def _substitute(formula, bindings):
    return re.sub(r'[a-z]', lambda match: f'({bindings[match[0]]})' if match[0] in bindings else match[0], formula)


def _solve(left, right, symbol):
    equation = _polynomial(left, symbol).plus(_polynomial(right, symbol), -1)
    c, b, a = equation.coefficients
    if a:
        return tuple(sorted(equation.roots()))
    return (-c / b,) if b else ()


def _point_setup(formula, x, y, symbol):
    left, right = _substitute(formula, {'x': x}), str(y)
    answers = _solve(left, right, symbol)
    if symbol in formula and symbol != 'x':
        answers = tuple(answer for answer in answers if _formula(_substitute(formula, {symbol: answer}))[2])
    return answers, (left, right, symbol)


def _formulas(text):
    return tuple(expression for match in _FUNCTION.finditer(text)
                 if (expression := (match['rhs'] or match['plain']).rstrip('.')) and expression != 'f(x)')


def _ask_number(body):
    match = re.search(rf'(?:상수|정수|양수|음수)?([{_SYMBOLS}])의값(?:을|를)?(?:모두)?{_TASK}', body)
    return match[1] if match else None


def _limit(values, prompt, symbol):
    if f'양수{symbol}' in prompt:
        return tuple(value for value in values if value > 0)
    if f'음수{symbol}' in prompt:
        return tuple(value for value in values if value < 0)
    if f'정수{symbol}' in prompt:
        return tuple(value for value in values if value.denominator == 1)
    return values


def _looks_fixed(expression):
    return set(re.findall(r'[a-z]', expression)) <= {'x'}


def _task_vertex(body):
    return bool(re.search(rf'꼭짓점의좌표(?:와축의방정식을각각|(?:을|를)){_TASK}', body))


def _task_axis(body):
    return bool(re.search(rf'(?:대칭축|축)의?방정식(?:을|를){_TASK}', body))


def _task_equation(body):
    return bool(re.search(rf'(?:그래프|포물선|이차함수)의식(?:을|를){_TASK}|(?:함수|식)을y=a', body))


def _axis_value(body):
    return re.search(rf'축의방정식(?:이|은)x=({_NUM})', body)


def _axis_calculation(expression, a, b):
    text = unwrap_parentheses(expression)
    for index in top_level_separators(text, '/'):
        left, right = map(unwrap_parentheses, (text[:index], text[index + 1:]))
        if re.search(r'[a-z]', left + right):
            return (left, right.replace('*', '')) in {('-b', '2a'), ('b', '-2a')}
        try:
            operands = _number(left), _number(right)
        except (ValueError, ArithmeticError):
            continue
        if operands in ((-b, 2 * a), (b, -2 * a)):
            return True
    return False


def _expanded_for_completion(expression, prompt):
    candidate = unwrap_parentheses(expression)
    # The source is sometimes restated with a multiplication symbol or harmless
    # parentheses around coefficients. The grouped x term is also valid work.
    def display(text):
        return re.sub(r'\((\d+)\)', r'\1', unwrap_parentheses(text.replace('*', '')))

    return (display(candidate) == display(prompt)
            or bool(re.fullmatch(rf'(?:[+-]?|{_NUM}\*?)\(x\^2[+-]{_NUM}\*?x(?:[+-]{_NUM})*\)(?:[+-]{_NUM})?',
                                 candidate)))


@dataclass(frozen=True)
class ParabolaPractice:
    source_text: str
    type_code: str
    formula: str
    coefficients: tuple
    goal: str
    answer: tuple
    symbol: str = ''
    setup: tuple = ()
    inputs: tuple = ()
    shape: tuple = ()
    vertex_form_required: bool = False

    unreadable_step = '좌표는 (x,y)로 묶고, 대입한 식이나 이차함수 식은 등호를 넣어서 적어 주세요.'

    @property
    def instruction(self):
        return _GUIDES[self.type_code][1]

    @property
    def key(self):
        return self.type_code, self.formula, self.coefficients, self.goal, self.answer, self.setup, self.inputs, self.shape

    def is_work(self, text):
        return bool(re.search(r'\d|[xyfapqhk]=|꼭짓점|대칭축|축|증가|감소|최[댓솟]값|열린다|볼록', text))

    def _assessment(self, work, resolved, require_reasoning):
        goal = self.goal
        if goal == 'extremum':
            return self._check_extremum(work, resolved, require_reasoning)
        if goal == 'formula' and work.startswith('y='):
            lines = work[2:].split('=')
            parsed = tuple(map(_formula, lines))
            if any(item != self.answer for item in parsed):
                return False, False, 'parabola_changed_function', '대입 조건이나 괄호 속 부호를 확인해 보세요.'
            if self.vertex_form_required and not _VERTEX_FORM.fullmatch(lines[-1]):
                return True, False, 'parabola_complete_square_form', '식을 한 개의 완전제곱과 상수의 합으로 정리해 보세요.'
            if (self.type_code == COMPLETE_SQUARE and lines[0] != lines[-1]
                    and _expanded_for_completion(lines[0], self.formula)):
                resolved.add('parabola_setup')
        elif goal == 'scalar' and (scalar := _scalar_submission(work, self.symbol)):
            submitted = set(scalar)
            if tuple(sorted(submitted)) != self.answer:
                if submitted < set(self.answer):
                    return True, False, 'parabola_other_root', '조건을 만족하는 다른 x값도 함께 확인해 보세요.'
                return False, False, 'parabola_wrong_value', '문제에 주어진 값을 함수식에 다시 대입해 보세요.'
        elif goal in ('vertex', 'vertex_axis') and (coordinate := _VERTEX_ANSWER.fullmatch(work)):
            point = _coordinates(*coordinate.groups()[:2])
            axis = _number(coordinate[3]) if coordinate[3] else None
            if point != self.answer or axis is not None and axis != self.answer[0]:
                return False, False, 'parabola_wrong_vertex', '완전제곱 부분이 0이 되는 x값과 그때 y값을 확인해 보세요.'
            if goal == 'vertex_axis' and axis is None and 'parabola_axis' not in resolved:
                return True, False, 'parabola_axis_missing', '꼭짓점과 축의 방정식을 각각 적어 주세요.'
        elif goal == 'axis' and (match := re.fullmatch(rf'x=({_NUM})', work)):
            if _number(match[1]) != self.answer[0]:
                return False, False, 'parabola_wrong_axis', '대칭축은 꼭짓점의 x좌표를 지나야 해요.'
        elif goal == 'interval' and (interval := _interval(work)):
            if interval != self.answer:
                return False, False, 'parabola_wrong_interval', '축을 기준으로 계수의 부호와 어느 쪽에서 변하는지 확인해 보세요.'
        else:
            return None
        return self._finish(resolved, require_reasoning)

    def _finish(self, resolved, require_reasoning):
        if self.goal == 'extremum':
            labels, needs_axis = self.shape
            if not all(('parabola_extremum', label) in resolved for label in labels) or (
                needs_axis and 'parabola_axis' not in resolved
            ):
                return True, False, 'parabola_extremum_incomplete', '묻는 최댓값·최솟값과 필요한 x값을 모두 적어 주세요.'
            shown = ('parabola_extremum_form' in resolved or
                     {'parabola_opening', 'parabola_axis'} <= resolved and
                     (re.fullmatch(_VERTEX_FORM, self.formula) or 'parabola_setup' in resolved))
            if require_reasoning and not shown:
                return True, False, 'parabola_reasoning_required', self.instruction
            return True, True, 'parabola_verified', '꼭짓점과 그래프가 열리는 방향을 확인했어요.'
        if (require_reasoning and self.goal in ('axis', 'vertex', 'vertex_axis')
                and self.setup and 'parabola_parameter' not in resolved):
            return True, False, 'parabola_reasoning_required', '주어진 점을 대입해 이차함수의 미지수를 어떻게 구했는지 적어 주세요.'
        if require_reasoning and 'parabola_setup' not in resolved:
            return True, False, 'parabola_reasoning_required', '답을 확인했어요. 주어진 조건을 사용한 대입이나 변형 식을 적어 주세요.'
        return True, True, 'parabola_verified', '함수식과 조건이 답과 일치해요.'

    def _check_extremum(self, work, resolved, require_reasoning):
        labels, _ = self.shape
        a = self.coefficients[2]
        if opening := _PARABOLA_OPENING.fullmatch(work):
            direction = opening[1]
            # 위로 볼록한 포물선은 아래 방향으로 열린다.
            opens_up = (direction == '위') != ('볼록' in work)
            if opens_up != (a > 0):
                return False, False, 'parabola_wrong_opening', '이차항의 계수 부호와 그래프가 열리는 방향을 확인해 보세요.'
            resolved.add('parabola_opening')
            return self._finish(resolved, require_reasoning)
        h, k = self.answer
        expected = {'최댓값': k if a < 0 else None, '최솟값': k if a > 0 else None}
        work = work.replace('일때', ',')
        fields = tuple(field for field in re.split(r'[,;]', work) if field)
        if len(labels) == 1 and len(fields) == 1 and re.fullmatch(rf'{_NUM}|없(?:다|음|어요)', work):
            fields = (labels[0] + work,)
        if not fields or not any(_EXTREMUM_CLAIM.fullmatch(field) for field in fields):
            return None
        confirmed = set()
        for field in fields:
            if claim := _EXTREMUM_CLAIM.fullmatch(field):
                label, stated = claim.groups()
                proposed = None if stated.startswith('없') else _number(stated)
                if proposed != expected[label]:
                    return False, False, 'parabola_wrong_extremum', '꼭짓점의 높이와 그래프가 어느 방향으로 열리는지 다시 확인해 보세요.'
                confirmed.add(('parabola_extremum', label))
            elif axis := re.fullmatch(rf'x=({_NUM})', field):
                if _number(axis[1]) != h:
                    return False, False, 'parabola_wrong_axis', '극값을 갖는 x값은 꼭짓점의 x좌표예요.'
                confirmed.add('parabola_axis')
            else:
                raise ValueError('Expected an extremum label or x value')
        resolved.update(confirmed)
        return self._finish(resolved, require_reasoning)

    def _check_function(self, work, resolved):
        if not work.startswith('y='):
            return None
        formulas = work[2:].split('=')
        if len(formulas) > 6:
            raise ValueError('Too many equalities')
        if self.goal == 'formula' and self.type_code == FIT_VERTEX and any('a' in item for item in formulas):
            h, k = self.shape
            c0, b0, a0 = _formula(_vertex_text(Fraction(1), h, Fraction(0)))
            for raw in formulas:
                a_bound = _formula(_substitute(raw, {'a': Fraction(1)}))
                a_zero = _formula(_substitute(raw, {'a': Fraction(0)}))
                if a_bound != (c0 + k, b0, a0) or a_zero != (k, 0, 0):
                    return False, False, 'parabola_changed_vertex', '정한 식에서 꼭짓점이 주어진 점과 일치하는지 확인해 보세요.'
            resolved.add('parabola_vertex_template')
            return True, False, 'parabola_vertex_template', '주어진 꼭짓점을 식으로 연결했어요.'
        if not self.coefficients or any(_formula(raw) != self.coefficients for raw in formulas):
            return False, False, 'parabola_changed_function', '이 줄에서 함수식의 값이 달라졌어요. 부호와 상수항을 확인해 보세요.'
        if (self.goal in ('vertex', 'vertex_axis', 'axis', 'interval', 'extremum') and _VERTEX_FORM.fullmatch(formulas[-1])
                and formulas[-1] != self.formula):
            resolved.add('parabola_setup')
            if self.goal == 'extremum':
                resolved.add('parabola_extremum_form')
                labels, _ = self.shape
                if any(('parabola_extremum', label) in resolved for label in labels):
                    return self._finish(resolved, True)
        return True, False, 'parabola_equivalent_function', '함수의 값이 유지되는 식을 확인했어요.'

    def _check_axis_step(self, work, resolved, require_reasoning):
        if not self.coefficients or not work.startswith('x=') or self.goal == 'scalar' and self.symbol == 'x':
            return None
        h, _ = _vertex(self.coefficients)
        c, b, a = self.coefficients
        parts = work[2:].split('=')
        if len(parts) > 6:
            raise ValueError('Too many equalities')
        values = [_number(_substitute(part, {'a': a, 'b': b, 'c': c})) for part in parts]
        if any(item != h for item in values):
            return False, False, 'parabola_wrong_axis', '계수의 부호를 확인하고 꼭짓점을 지나는 x값을 구해 보세요.'
        calculations = tuple(_axis_calculation(part, a, b) for part in parts)
        if any(not valid and re.search(r'[ab]', part) for part, valid in zip(parts, calculations)):
            return False, False, 'parabola_wrong_axis', 'x의 계수에 마이너스를 붙이고 이차항 계수의 두 배로 나눠 보세요.'
        stated_axis = not re.search(r'[ab]', parts[-1])
        if not stated_axis:
            return True, False, 'parabola_axis_formula', '계수를 대입해 대칭축의 x값을 적어 주세요.'
        if any(calculations):
            resolved.add('parabola_setup')
        resolved.add('parabola_axis')
        if self.goal == 'axis':
            return self._finish(resolved, require_reasoning)
        if self.goal == 'extremum':
            return self._finish(resolved, require_reasoning)
        return True, False, 'parabola_axis', '대칭축을 확인했어요. 이어서 필요한 값을 구해 보세요.'

    def _check_setup(self, work, resolved):
        if not self.setup or '=' not in work:
            return None
        given_left, given_right, symbol = self.setup
        if self.type_code == FUNCTION_VALUE:
            work = re.sub(r'f\(([^()]+)\)', lambda match: _substitute(self.formula, {'x': match[1]}), work)
        if self.type_code == AXIS and self.inputs:
            work = work.replace('x=', f'{self.inputs[0]}=')
        sides = work.split('=')
        if len(sides) > 6 or not any(symbol in side for side in sides):
            return None
        original = _polynomial(given_left, symbol).plus(_polynomial(given_right, symbol), -1)
        wrong = False
        evidence = False
        reference = original.coefficients
        lead_index = original.degree
        roots = self.answer if self.goal == 'scalar' and symbol == self.symbol else _solve(given_left, given_right, symbol)
        for left, right in zip(sides, sides[1:]):
            equation = _polynomial(left, symbol).plus(_polynomial(right, symbol), -1)
            if equation.degree == original.degree and equation.coefficients[lead_index]:
                expected = tuple(value / reference[lead_index] for value in reference)
                actual = tuple(value / equation.coefficients[lead_index] for value in equation.coefficients)
                evidence |= expected == actual
                wrong |= expected != actual
            elif any(_number(_substitute(left, {symbol: root})) != _number(_substitute(right, {symbol: root}))
                     for root in roots):
                wrong = True
        if wrong:
            return False, False, 'parabola_wrong_substitution', '점의 x좌표와 y좌표를 각각 대입했는지 확인해 보세요.'
        if evidence:
            # A naked final assignment does not establish how the point was used.
            meaningful = any(side not in (symbol, str(self.answer[0])) for side in sides)
            if meaningful:
                lesson = 'parabola_parameter' if self.goal in ('axis', 'vertex', 'vertex_axis') else 'parabola_setup'
                resolved.add(lesson)
        return True, False, 'parabola_substituted', '주어진 점에서 성립하는 식을 확인했어요.'

    def _check_numeric(self, work, resolved):
        if '=' not in work:
            return None
        sides = work.split('=')
        if len(sides) > 6:
            raise ValueError('Too many equalities')
        used = set()
        values = []
        for side in sides:
            def evaluate_call(match):
                if not self.coefficients:
                    raise ValueError('Unknown function')
                x = _number(match[1])
                used.add(x)
                return _format(_evaluate(self.coefficients, x))

            changed = re.sub(r'f\(([^()]+)\)', evaluate_call, side)
            if changed == side and (pair := re.fullmatch(r'y\(([^()]+)\)', side)):
                changed = evaluate_call(pair)
            values.append(_number(changed))
        if any(item != values[0] for item in values):
            return False, False, 'parabola_value_changed', '함수식에 넣은 x값과 계산 순서를 확인해 보세요.'
        if self.type_code == FUNCTION_VALUE and len(self.inputs) == 2:
            previous, current = self.inputs
            for x in used & set(self.inputs):
                resolved.add(('parabola_input', x))
            before = _evaluate(self.coefficients, previous)
            after = _evaluate(self.coefficients, current)
            differences = {
                f'f({_format(current)})-f({_format(previous)})',
                f'f({current})-f({previous})',
            }
            both_observed = all(('parabola_input', x) in resolved for x in self.inputs)
            arithmetic_difference = re.fullmatch(rf'({_NUM})-({_NUM})', sides[0])
            if (sides[0] in differences or both_observed and arithmetic_difference
                    and (_number(arithmetic_difference[1]), _number(arithmetic_difference[2])) == (after, before)):
                resolved.add('parabola_setup')
                if re.fullmatch(_NUM, sides[-1]) and values[-1] == self.answer[0]:
                    return True, True, 'parabola_verified', '두 함숫값의 차를 확인했어요.'
        elif self.goal == 'scalar' and used & set(self.inputs):
            resolved.add('parabola_setup')
            if re.fullmatch(_NUM, sides[-1]) and values[-1] in self.answer:
                return True, True, 'parabola_verified', '함수식에 값을 대입해 답을 확인했어요.'
        return True, False, 'parabola_numeric_step', '계산 결과가 맞아요. 문제의 조건과 답을 연결해 보세요.'

    def _check_output(self, work, resolved, require_reasoning):
        x, = self.inputs
        if match := re.fullmatch(rf'x=({_NUM})', work):
            return (_number(match[1]) == x, False, 'parabola_input', '문제에서 주어진 x값을 확인해 보세요.')
        if call := re.match(rf'f\(({_NUM})\)=', work):
            if _number(call[1]) != x:
                return False, False, 'parabola_wrong_input', '함수에 넣을 x값을 확인해 보세요.'
            work = work[call.end():]
        parts = work.removeprefix('y=').split('=')
        if len(parts) > 6 or any(not part for part in parts):
            raise ValueError('Expected a short chain of numeric expressions')
        if any(_number(part) != self.answer[0] for part in parts):
            return False, False, 'parabola_value_changed', '함수식에 넣은 값과 제곱 및 부호를 확인해 보세요.'
        # A matching number alone cannot establish how the input was substituted.
        setup = formula_key(_substitute(self.formula, {'x': x}))
        if setup and any(formula_key(part) == setup for part in parts):
            resolved.add('parabola_setup')
        if not re.fullmatch(_NUM, parts[-1]) or (require_reasoning and 'parabola_setup' not in resolved):
            return True, False, 'parabola_output_work', 'x값을 대입한 식과 계산한 함숫값을 모두 적어 주세요.'
        return True, True, 'parabola_verified', '주어진 x에서의 함숫값을 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _normalize(text).lstrip('=')
        work = re.sub(r'^(?:정답|답|꼭짓점의좌표|꼭짓점|축의방정식|대칭축)(?:은|는)?[:：=]?', '', work)
        work = re.sub(r',(?:축의방정식|대칭축)(?:은|는)?[:：=]?(?=x=)', ',', work)
        if self.goal == 'output':
            return self._check_output(work, resolved, require_reasoning)
        if (self.goal == 'formula' and self.type_code == FIT_VERTEX and work.startswith('y=')
                and 'a' in work):
            return self._check_function(work, resolved)
        if result := self._assessment(work, resolved, require_reasoning):
            return result
        if result := self._check_function(work, resolved):
            return result
        if result := self._check_axis_step(work, resolved, require_reasoning):
            return result
        if result := self._check_setup(work, resolved):
            return result
        if self.type_code == TRANSLATE and (match := re.fullmatch(rf'\(({_NUM}),({_NUM})\)', work)):
            if _coordinates(*match.groups()) != self.shape:
                return False, False, 'parabola_wrong_shift', 'x와 y의 이동 방향을 각각 확인해 보세요.'
            resolved.add('parabola_setup')
            return True, False, 'parabola_shifted_vertex', '평행이동한 꼭짓점을 확인했어요.'
        if result := self._check_numeric(work, resolved):
            return result
        raise ValueError('Unreadable quadratic-function step')

    def help(self, verification, action):
        if self.goal == 'output' and action == 'answer':
            x, = self.inputs
            substitution = _substitute(self.formula, {'x': x})
            return f'x={x}을 대입하면 y={substitution}={self.answer[0]}이에요.'
        if self.type_code == FUNCTION_VALUE and len(self.inputs) == 2 and self.coefficients:
            first, second = self.inputs
            if action == 'answer':
                before, after = (_evaluate(self.coefficients, x) for x in self.inputs)
                return (f'y={self.formula}에 대입하면 f({first})={before}, f({second})={after}예요. '
                        f'y의 증가량은 나중 값에서 처음 값을 뺀 {after}-({before})={after-before}예요.')
            if action == 'scaffold' and verification.get('completion') == 'no_work':
                return f'x에 {first}와 {second}를 각각 대입해 보세요. f({second})에서 f({first})를 빼면 어떤 값이 될까요?'
        if action == 'answer':
            if self.goal == 'formula':
                h, k = _vertex(self.answer)
                return f'y={_vertex_text(self.answer[2], h, k)}예요.'
            if self.goal in ('vertex', 'vertex_axis'):
                h, k = self.answer
                return f'꼭짓점은 ({h},{k}), 대칭축은 x={h}예요.'
            if self.goal == 'axis':
                return f'대칭축은 x={self.answer[0]}예요.'
            if self.goal == 'interval':
                return f'x{self.answer[0]}{self.answer[1]} 범위예요.'
            if self.goal == 'extremum':
                h, k = self.answer
                finite = '최솟값' if self.coefficients[2] > 0 else '최댓값'
                values = ', '.join(f'x={h}에서 {label} {k}' if label == finite else f'{label} 없음'
                                   for label in self.shape[0])
                return f'y={_vertex_text(self.coefficients[2], h, k)}이에요. 답은 {values}이에요.'
            return ', '.join(map(str, self.answer)) + '예요.'
        return self.instruction


def _interval(work):
    if pair := re.fullmatch(rf'x([<>])({_NUM})', work):
        return pair[1], _number(pair[2])
    if pair := re.fullmatch(rf'({_NUM})([<>])x', work):
        return ('>' if pair[2] == '<' else '<'), _number(pair[1])
    return None


def _scalar_submission(work, symbol):
    pieces = re.split(r'또는|이거나|,', work)
    result = []
    for piece in pieces:
        piece = piece.removeprefix(symbol + '=') if symbol else piece
        if piece.startswith('±'):
            result.extend((_number(piece[1:]), -_number(piece[1:])))
        elif re.fullmatch(_NUM, piece):
            result.append(_number(piece))
        else:
            return None
    return result


def _build(source, body, formula):
    fixed = _formula(formula) if formula and _looks_fixed(formula) else None
    if fixed is not None and not fixed[2]:
        return None
    if fixed and (function := _FUNCTION.search(body)):
        if (re.fullmatch(r'(?:다음)?(?:이차함수|함수)?', body[:function.start()])
                and (output := _OUTPUT_AT.fullmatch(body[function.end():]))):
            x = _number(output[1] or output[2])
            return ParabolaPractice(source, FUNCTION_VALUE, formula, fixed, 'output',
                                    (_evaluate(fixed, x),), inputs=(x,))
        if (re.fullmatch(r'(?:다음)?(?:이차함수|함수)?', body[:function.start()])
                and (extrema := _EXTREMUM_TASK.fullmatch(body[function.end():]))):
            label, link, other = extrema.groups()
            if other == label:
                return None
            if link == '또는':
                label, other = ('최솟값' if fixed[2] > 0 else '최댓값'), None
            return ParabolaPractice(source, GLOBAL_EXTREMA, formula, fixed, 'extremum', _vertex(fixed),
                                    shape=(tuple(value for value in (label, other) if value), '그때의x' in extrema[0]))
    ask = _ask_number(body)
    task_equation = _task_equation(body)
    task_vertex = _task_vertex(body)
    vertex_point = _VERTEX_COORDINATE.search(body)
    named_point = _COORDINATE.search(body)
    translation = '평행이동' in body
    if translation and (not fixed or not task_equation or named_point or body.count('평행이동') != 1):
        return None
    point_count = len(_COORDINATE_PAIR.findall(body))
    if point_count > (2 if vertex_point and named_point and task_equation else 1):
        return None
    # A given vertex and a second point fit the parabola even if the prompt also
    # shows the requested symbolic form.
    if task_equation and vertex_point and named_point and '지나' in body:
        h, k = _coordinates(*vertex_point.groups())
        x, y = _coordinates(*named_point.groups())
        if x == h or y == k:
            return None
        a = (y - k) / (x - h) ** 2
        result = _formula(_vertex_text(a, h, k))
        setup = (f'a*({_format(x)}-{_format(h)})^2+({_format(k)})', str(y), 'a')
        return ParabolaPractice(source, FIT_VERTEX, '', result, 'formula', result, setup=setup,
                                shape=(h, k), vertex_form_required='y=a(x-p)^2+q의꼴' in body)
    if formula is None:
        return None
    if fixed and task_equation and (translation or '모양이같' in body):
        h, k = _vertex(fixed)
        if vertex_point:
            h, k = _coordinates(*vertex_point.groups())
        else:
            move = re.search(rf'x축(?:의)?방향으로({_NUM})만큼[,및과와]?y축(?:의)?방향으로({_NUM})만큼', body)
            if not move:
                return None
            dx, dy = _coordinates(*move.groups())
            h, k = h + dx, k + dy
        result = _formula(_vertex_text(fixed[2], h, k))
        return ParabolaPractice(source, TRANSLATE, formula, result, 'formula', result, shape=(h, k))
    if fixed and re.search(r'(?:꼴|표준형)(?:로|으로)?(?:나타내|고쳐|바꾸)', body):
        return ParabolaPractice(source, COMPLETE_SQUARE, formula, fixed, 'formula', fixed, vertex_form_required=True)
    if fixed and (monotonic := _MONOTONIC_TASK.search(body)):
        h, _ = _vertex(fixed)
        increasing = monotonic[1] == '증가'
        return ParabolaPractice(source, MONOTONIC, formula, fixed, 'interval',
                                ('>' if (fixed[2] > 0) == increasing else '<', h))
    if vertex_point and not named_point and '지나' in body and 'y절편' in body:
        return None
    if task_vertex or _task_axis(body):
        setup = ()
        if fixed is None:
            symbols = set(re.findall(r'[a-z]', formula)) - {'x'}
            if named_point and len(symbols) == 1:
                symbol = next(iter(symbols))
                x, y = _coordinates(*named_point.groups())
                found, setup = _point_setup(formula, x, y, symbol)
                if len(found) != 1:
                    return None
                fixed = _formula(_substitute(formula, {symbol: found[0]}))
            else:
                return None
        h, k = _vertex(fixed)
        if task_vertex:
            return ParabolaPractice(source, VERTEX, formula, fixed, 'vertex_axis' if '좌표와축' in body else 'vertex',
                                    (h, k), setup=setup, inputs=(h,))
        return ParabolaPractice(source, AXIS, formula, fixed, 'axis', (h,), setup=setup)
    if ask and (axis := _axis_value(body)):
        h = _number(axis[1])
        # At a vertex 2ax+b is zero. A finite difference has the same linear relation.
        centered = _substitute(formula, {'x': h + 1})
        reflected = _substitute(formula, {'x': h - 1})
        values = _solve(centered, reflected, ask)
        if len(values) == 1 and _formula(_substitute(formula, {ask: values[0]}))[2]:
            return ParabolaPractice(source, AXIS, formula, (), 'scalar', values, ask, (centered, reflected, ask),
                                   inputs=(h,))
        return None
    if fixed and (delta := re.search(rf'x(?:의)?값이({_NUM})에서({_NUM})로(?:증가|변)할때.*y(?:의)?값(?:의)?증가량', body)):
        first, second = _coordinates(*delta.groups())
        answer = _evaluate(fixed, second) - _evaluate(fixed, first)
        return ParabolaPractice(source, FUNCTION_VALUE, formula, fixed, 'scalar', (answer,), inputs=(first, second))
    condition_rows = list(_VALUE_CONDITION.finditer(body)) if ask else []
    if len(condition_rows) > 1:
        return None
    points = []
    if condition_rows:
        points.append((FUNCTION_VALUE, *condition_rows[0].groups()))
    if ask and named_point:
        points.append((POINT, *named_point.groups()))
    for code, raw_x, raw_y in points:
        x = _number(raw_x) if _looks_fixed(raw_x) and 'x' not in raw_x else raw_x
        y = _number(raw_y) if _looks_fixed(raw_y) and 'x' not in raw_y else raw_y
        values, setup = _point_setup(formula, x, y, ask)
        if values := _limit(values, body, ask):
            inputs = (x,) if code == POINT and isinstance(x, Fraction) else ()
            return ParabolaPractice(source, code, formula, fixed or (), 'scalar', values, ask, setup, inputs=inputs)
    return None


def read_quadratic_function_practice(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        return None
    if not re.search(r'이차\s*함수|포물선|[xyf]\s*=.*(?:\^\s*\{?2|²)', text, re.S):
        return None
    try:
        if has_numbered_practice_parts(text):
            return None
        body = _normalize(text)
        if _UNSUPPORTED_GRAPH.search(body):
            return None
        formulas = _formulas(body)
        if len(formulas) > 1 and (len(formulas) != 2 or formulas[1] != 'a(x-p)^2+q' or '꼴' not in body):
            return None
        return _build(text, body, formulas[0] if formulas else None)
    except (ArithmeticError, TypeError, ValueError, SyntaxError):
        return None


def matches_quadratic_function_answer(problem, answer):
    def correct(candidate):
        try:
            return problem.check_step(candidate, set())[:2] == (True, True)
        except (ArithmeticError, TypeError, ValueError, SyntaxError):
            return False

    if problem.goal == 'formula':
        alternatives = re.split(r'\\text\s*\{\s*또는\s*\}|또는|혹은', answer)
        if len(alternatives) > 1:
            return all(map(correct, alternatives))
    if problem.goal == 'extremum':
        answer = re.split(r'(?<!^)\\\[|(?<!^)\\begin\{(?:aligned|array)\}', answer, maxsplit=1)[0]
    choices = [answer]
    first = MATH_SPAN.match(answer.lstrip())
    if first:
        content = next(group for group in first.groups() if group is not None)
        choices.append(content)
        if re.match(r'\s*\\begin\{(?:aligned|array)\}', content):
            choices.append(re.split(r'\\\\(?=\s|&|$)', content, maxsplit=1)[0])
    return any(map(correct, choices))

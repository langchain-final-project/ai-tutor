"""Exact checks for one-variable factorization and factorable quadratic equations."""

from dataclasses import dataclass
from fractions import Fraction
from math import isqrt
import re

from .step_verifier import MAX_DEPTH, MAX_TEXT, expression_notation, normalize_math_text


QUADRATIC_FACTOR_TYPE = '9102033'
QUADRATIC_SOLVE_TYPE = '9103006'
QUADRATIC_FACTOR_ERROR = 'quadratic_factorization_changed'
QUADRATIC_TYPES = {QUADRATIC_FACTOR_TYPE, QUADRATIC_SOLVE_TYPE}
_TOKEN = re.compile(r'(?:[0-9]{1,10}(?:\.[0-9]{1,10})?|\.[0-9]{1,10})|[A-Za-z]|[+*/()^-]')
_FACTOR_TASK = r'인수분해(?:하(?:여라|시오|세요)|해보세요)'
_SOLVE_TASK = r'(?:풀어(?:라|보세요|주세요)|푸시오|구(?:하여라|하시오|하세요))'
_SUBQUESTION = re.compile(r'\(([1-9][0-9]?)\)')
_NUMBER_MARKS = str.maketrans({chr(0x2474 + i): f'({i + 1})' for i in range(20)})
_NUMBER_SIZE = 256


@dataclass(frozen=True)
class _Polynomial:
    coefficients: tuple[Fraction, Fraction, Fraction]
    factored: bool = False
    square: bool = False

    @property
    def degree(self):
        return 2 if self.coefficients[2] else 1 if self.coefficients[1] else 0

    def monic(self):
        return tuple(value / self.coefficients[2] for value in self.coefficients)

    def plus(self, other, sign):
        return _Polynomial(tuple(a + sign * b for a, b in zip(self.coefficients, other.coefficients)))

    def scale(self, multiplier):
        return _Polynomial(tuple(value * multiplier for value in self.coefficients), self.factored, self.square)

    def times(self, other):
        if self.degree + other.degree > 2:
            raise ValueError('Only quadratic or lower degree is supported')
        if self.degree == 0:
            return other.scale(self.coefficients[0])
        if other.degree == 0:
            return self.scale(other.coefficients[0])
        c, b, _ = self.coefficients
        f, e, _ = other.coefficients
        return _Polynomial((c * f, b * f + c * e, b * e), factored=True)

    def roots(self):
        c, b, a = self.monic()
        discriminant = b * b - 4 * a * c
        if discriminant < 0:
            raise ValueError('Only rational real roots are supported')
        numerator, denominator = isqrt(discriminant.numerator), isqrt(discriminant.denominator)
        if numerator**2 != discriminant.numerator or denominator**2 != discriminant.denominator:
            raise ValueError('Only rational real roots are supported')
        radical = Fraction(numerator, denominator)
        return frozenset({(-b + radical) / 2, (-b - radical) / 2})


def _constant(value):
    return _Polynomial((Fraction(value), Fraction(0), Fraction(0)))


def _compact(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Expression is too long')
    text = re.sub(r'\^\s*\{\s*2\s*\}', '^2', text).replace('²', '^2').replace('·', '*')
    normal = expression_notation(normalize_math_text(text)).rstrip(' \\')
    if re.search(r'[0-9]\s+[0-9]|[A-Za-z]\s+[0-9]', normal):
        raise ValueError('Separated digits or ambiguous exponent')
    return ''.join(normal.split()).rstrip('.。?!')


class _Parser:
    def __init__(self, text, variable):
        self.variable = variable
        self.tokens = _TOKEN.findall(text)
        self.index = 0
        if len(self.tokens) > 120 or ''.join(self.tokens) != text:
            raise ValueError('Unsupported polynomial notation')

    def current(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else ''

    def expression(self, depth):
        result = self.product(depth)
        while (operator := self.current()) in ('+', '-'):
            self.index += 1
            result = result.plus(self.product(depth), 1 if operator == '+' else -1)
        return result

    def product(self, depth):
        result = self.factor(depth)
        previous = self.tokens[self.index - 1]
        while operator := self.current():
            implicit = operator in (self.variable, '(')
            if not implicit and operator not in ('*', '/'):
                break
            if implicit and previous == '/':
                raise ValueError('Ambiguous implicit multiplication after division')
            if not implicit:
                self.index += 1
            other = self.factor(depth)
            if operator == '/':
                if other.degree or not other.coefficients[0]:
                    raise ValueError('Expected a nonzero constant divisor')
                result = result.scale(1 / other.coefficients[0])
            else:
                result = result.times(other)
            previous = operator
            if any(max(x.numerator.bit_length(), x.denominator.bit_length()) > _NUMBER_SIZE for x in result.coefficients):
                raise ValueError('Polynomial coefficients exceed the supported range')
        return result

    def factor(self, depth):
        if depth > MAX_DEPTH:
            raise ValueError('Expression is nested too deeply')
        if (token := self.current()) in ('+', '-'):
            self.index += 1
            return self.factor(depth + 1).scale(1 if token == '+' else -1)
        self.index += 1
        if token == '(':
            result = self.expression(depth + 1)
            if self.current() != ')':
                raise ValueError('Unbalanced parentheses')
            self.index += 1
        elif token == self.variable:
            result = _Polynomial((Fraction(0), Fraction(1), Fraction(0)))
        else:
            result = _constant(token)
        if self.current() == '^':
            self.index += 1
            if self.current() != '2':
                raise ValueError('Only the square exponent is supported')
            self.index += 1
            square = result.times(result)
            result = _Polynomial(square.coefficients, square.factored, square.factored)
        return result


def _polynomial(text, variable):
    parser = _Parser(text, variable)
    result = parser.expression(0)
    if parser.current():
        raise ValueError('Could not read the whole expression')
    return result


def _branches(text):
    return re.split(r'또는|이거나|(?<![A-Za-z])or(?![A-Za-z])|[,，;]', text)


_FINAL_LABEL = re.compile(r'^(?:최종)?(?:정답|답|해)(?:은|는)?[:：=]?')


def _work_text(text):
    # Keep the distinction between a single branch and a declared solution set.
    body, declared = _FINAL_LABEL.subn('', _compact(text))
    if declared:
        body = re.sub(r'(?:입니다|이에요|예요|이다)$', '', body)
    return body, bool(declared)


def _factor_text(a, roots, variable):
    if len(roots) == 1:
        roots = tuple(roots) * 2
    factors = []
    for root in sorted(roots):
        offset = -root
        suffix = f'+{offset}' if offset > 0 else str(offset) if offset < 0 else ''
        factors.append(f'({variable}{suffix})')
    coefficient = '' if a == 1 else '-' if a == -1 else f'({a})' if a.denominator != 1 else str(a)
    return coefficient + ''.join(factors)


@dataclass(frozen=True)
class QuadraticProblem:
    source_text: str
    type_code: str
    variable: str
    original: _Polynomial
    roots: frozenset[Fraction]
    source_zero_form: bool = False
    factoring_required: bool = False

    preserve_answer_prefix = True
    unreadable_step = '이 줄의 식과 등호를 확인해 주세요. 두 해는 각각 적거나 ‘또는’으로 이어서 적을 수 있어요.'

    @property
    def key(self):
        # 인수분해에서 본 같은 식을 방정식의 독립 풀이 문항으로 다시 제시하지 않는다.
        return 'quadratic', self.original.monic()

    @property
    def instruction(self):
        if self.type_code == QUADRATIC_FACTOR_TYPE:
            return '주어진 이차식을 두 일차식의 곱으로 나타내 보세요.'
        if self.factoring_required:
            return '이차식을 인수분해한 뒤, 각 인수가 0이 될 때의 해를 구해 보세요.'
        return '식을 정리하고, 해를 구한 과정을 순서대로 적어 보세요.'

    def is_work(self, text):
        return (re.search(r'[0-9=＝()（）^²]', text) is not None
                and re.fullmatch(r'[A-Za-z0-9\s,，;.+*/(){}\[\]=^±²\\$\-−‒﹣－×÷（）＝·또는이거나답해은:：]+', text) is not None)

    def _matches(self, polynomial):
        return polynomial.degree == 2 and polynomial.monic() == self.original.monic()

    def _verify_factorization(self, text):
        parts = [_polynomial(part, self.variable) for part in text.split('=')]
        factored = any(part.factored for part in parts)
        if any(part.coefficients != self.original.coefficients for part in parts):
            return (False, False, QUADRATIC_FACTOR_ERROR if factored else 'quadratic_expression_changed',
                    '두 식을 전개해서 일차항과 상수항의 부호와 계수가 처음 식과 같은지 확인해 보세요.')
        if parts[-1].factored:
            return True, True, 'quadratic_factored', '전개해서 원래 이차식과 같음을 확인했어요.'
        return (True, False, 'quadratic_factorization_incomplete',
                '원래 식과 같아요. 두 일차식의 곱으로 나타내 보세요.')

    def _check_roots(self, text, resolved, *, require_reasoning, require_factoring, declared=False):
        roots = set()
        answers_only = True
        for branch in _branches(text):
            expressions = (branch.replace('±', '+'), branch.replace('±', '-')) if branch.count('±') == 1 else (branch,)
            for expression in expressions:
                parts = expression.split('=')
                if len(parts) == 1:
                    value = _polynomial(parts[0], self.variable)
                    if value.degree:
                        raise ValueError('Expected a numeric root')
                    roots.add(value.coefficients[0])
                elif len(parts) == 2:
                    left, right = (_polynomial(part, self.variable) for part in parts)
                    difference = left.plus(right, -1)
                    if difference.degree == 2:
                        return None
                    if difference.degree != 1:
                        raise ValueError('Expected a linear branch')
                    roots.add(-difference.coefficients[0] / difference.coefficients[1])
                    answers_only &= ((parts[0] == self.variable and right.degree == 0)
                                     or (parts[1] == self.variable and left.degree == 0))
                else:
                    raise ValueError('Expected a single equality')
        if roots - self.roots:
            return False, False, 'quadratic_wrong_root', '적은 값을 원래 식에 넣었을 때 양변이 같은지 확인해 보세요.'
        if declared and roots != self.roots:
            return False, False, 'quadratic_missing_root', '최종 답에서 빠진 해가 있어요. 각 인수가 0이 되는 값을 모두 적어 보세요.'
        if not answers_only:
            return True, False, 'quadratic_root_branch', '이 조건에서 문자를 혼자 남기고, 나머지 해도 확인해 보세요.'
        resolved.update(('root', root) for root in roots)
        if not all(('root', root) in resolved for root in self.roots):
            return True, False, 'quadratic_root_incomplete', '적은 해는 맞아요. 다른 해가 있는지도 확인해 보세요.'
        if require_factoring and 'factored' not in resolved:
            return True, False, 'quadratic_factor_reasoning_required', '두 일차식의 곱으로 바꾼 줄도 적어 주세요.'
        if require_reasoning and not ({'factored', 'square'} & resolved):
            return True, False, 'quadratic_reasoning_required', '두 해를 구한 과정도 식으로 적어 주세요.'
        return True, True, 'quadratic_roots', '원래 방정식의 해를 모두 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        # A conclusion after a complete set restates that set. Before then
        # students can derive each branch on a separate line.
        conclusion = text.startswith('∴') and all(('root', root) in resolved for root in self.roots)
        text, declared = _work_text(text.removeprefix('∴'))
        if self.type_code == QUADRATIC_FACTOR_TYPE:
            return self._verify_factorization(text)
        ready_to_factor = self.source_zero_form or 'zero_form' in resolved
        if ready_to_factor and self.variable in text and '=' not in text and len(_branches(text)) == 1:
            product = _polynomial(text, self.variable)
            if product.factored:
                text += '=0'
        if '±' not in text and len(parts := text.split('=')) == 2 and len(_branches(text)) == 1:
            left, right = (_polynomial(part, self.variable) for part in parts)
            if max(left.degree, right.degree) == 2:
                difference = left.plus(right, -1)
                zero_side, other = (right, left) if right.degree == 0 else (left, right)
                zero_form = zero_side.coefficients == (0, 0, 0)
                if self._matches(difference):
                    if zero_form:
                        resolved.add('zero_form')
                        if other.factored:
                            resolved.add('factored')
                            return (True, False, 'quadratic_factored',
                                    '곱이 0이면 각 인수 중 적어도 하나가 0이에요. 인수마다 가능한 해를 구해 보세요.')
                    if zero_side.degree == 0 and other.square:
                        resolved.add('square')
                        return (True, False, 'quadratic_square',
                                '제곱의 값에서 나올 수 있는 부호를 모두 살펴보세요.')
                    return True, False, 'quadratic_equivalent', '앞 식과 같은 해를 갖는 식이에요. 이어서 해를 구해 보세요.'
                if ready_to_factor:
                    if zero_form and other.factored:
                        return (False, False, QUADRATIC_FACTOR_ERROR,
                                '두 인수를 다시 곱해서 이차항, 일차항, 상수항을 비교해 보세요.')
                    if left.degree == right.degree == 2 and (left.factored or right.factored):
                        original, factored = (right, left) if left.factored else (left, right)
                        if self._matches(original):
                            if original.coefficients == factored.coefficients:
                                resolved.add('factored')
                                return True, False, 'quadratic_factored', '이 곱이 0이 되는 두 조건을 확인해 보세요.'
                            return (False, False, QUADRATIC_FACTOR_ERROR,
                                    '인수를 전개해서 일차항과 상수항의 부호와 계수를 확인해 보세요.')
                return False, False, 'quadratic_equation_changed', '양변에 적용한 계산을 확인해서 해를 유지해 보세요.'
        result = self._check_roots(text, resolved, require_reasoning=require_reasoning,
                                   require_factoring=self.factoring_required, declared=declared or conclusion)
        if result is None:
            raise ValueError('A quadratic equation must be entered on its own line')
        return result

    def matches_answer(self, text):
        text, _ = _work_text(text)
        if self.type_code == QUADRATIC_FACTOR_TYPE:
            return self._verify_factorization(text)[:2] == (True, True)
        result = self._check_roots(text, set(), require_reasoning=False, require_factoring=False)
        return result is not None and result[:2] == (True, True)

    def help(self, verification, action):
        if action == 'answer':
            factors = _factor_text(self.original.coefficients[2], self.roots, self.variable)
            if self.type_code == QUADRATIC_FACTOR_TYPE:
                return f'{factors}로 인수분해돼요. 두 인수를 전개하면 원래 식이 나와요.'
            answers = ' 또는 '.join(f'{self.variable}={root}' for root in sorted(self.roots))
            return f'한쪽을 0으로 정리한 뒤 인수분해하면 {factors}=0이에요. 각 인수를 0으로 두면 {answers}예요.'
        checked = [row for row in verification['steps'] if not row['skipped']]
        first = next((row for row in checked if row['step_id'] == verification['first_error_step_id']), None)
        if first or checked:
            return (first or checked[-1])['reason']
        if self.type_code == QUADRATIC_FACTOR_TYPE:
            return '상수항을 만드는 두 수의 곱부터 생각해 보세요. 그 두 수를 더했을 때 일차항의 계수가 되는지도 확인해요.'
        if self.source_zero_form:
            return '한쪽이 이미 0이에요. 다른 쪽의 이차식을 인수분해할 수 있을까요?'
        return '양변에서 같은 식을 빼서 한쪽이 0이 되게 정리해 보세요.'


def _quadratic_problem(source, body, *, factor=False, factoring_required=False):
    variables = set(re.findall(r'[A-Za-z]', body))
    if len(variables) != 1:
        return None
    variable = variables.pop()
    sides = [_polynomial(side, variable) for side in body.split('=')]
    if factor and len(sides) == 1:
        original, = sides
        if original.degree != 2 or original.coefficients[2] != 1 or original.factored:
            return None
        return QuadraticProblem(source, QUADRATIC_FACTOR_TYPE, variable, original, original.roots())
    if not factor and len(sides) == 2:
        left, right = sides
        original = left.plus(right, -1)
        if original.degree != 2:
            return None
        return QuadraticProblem(source, QUADRATIC_SOLVE_TYPE, variable, original, original.roots(),
                                left.coefficients == (0, 0, 0) or right.coefficients == (0, 0, 0), factoring_required)
    return None


def read_quadratic(text):
    if '=' not in text and '＝' not in text and '인수분해' not in text:
        return None
    try:
        value = _compact(text)
        if match := re.fullmatch(rf'(?:다음(?:이차)?식을|다음을)?{_FACTOR_TASK}[.:：]?(.+)', value):
            return _quadratic_problem(text, match[1], factor=True)
        if match := re.fullmatch(rf'(?:이차식)?(.+?)(?:을|를){_FACTOR_TASK}', value):
            return _quadratic_problem(text, match[1], factor=True)
        direction = re.fullmatch(r'(인수분해를이용하여|인수분해로)(.+)', value)
        if direction:
            value = direction[2]
        if match := re.fullmatch(rf'다음(?:이차)?방정식을{_SOLVE_TASK}[.:：]?(.+)', value):
            value = match[1]
        elif match := re.fullmatch(rf'(?:이차방정식)?(.+?)(?:의해를|을|를){_SOLVE_TASK}', value):
            value = match[1]
        return _quadratic_problem(text, value, factoring_required=bool(direction))
    except ValueError:
        return None


def quadratic_choices(text):
    """소문항의 조건을 원문 그대로 유지하고, 확인 가능한 항목만 선택하도록 한다."""
    from .quadratic_methods import read_quadratic_method

    numbered = text.translate(_NUMBER_MARKS)
    markers = list(_SUBQUESTION.finditer(numbered))
    if len(markers) < 2 or [int(mark[1]) for mark in markers] != list(range(1, len(markers) + 1)):
        return ()
    header = numbered[:markers[0].start()].strip().rstrip('$').rstrip()
    if '인수분해' not in header and '방정식' not in header:
        return ()
    ends = [mark.start() for mark in markers[1:]] + [len(numbered)]
    choices = []
    for mark, end in zip(markers, ends):
        part = numbered[mark.end():end].strip().strip('$').strip()
        target = f'{header} {part}'
        if read_quadratic_method(target) or read_quadratic(target):
            choices.append({'id': f'subquestion-{mark[1]}', 'label': f'({mark[1]})',
                            'display_text': part, 'target_text': target})
    return choices


def quadratic_bank_choice(text, marked, type_code, choice):
    """정답으로 표시된 원문 보기에서 단독 풀이가 가능한 식만 꺼낸다."""
    if type(choice) is not int or not 1 <= choice <= 20:
        return None
    if not re.fullmatch(r'[①-⑳](?:\s*,\s*[①-⑳])*', marked.strip()):
        return None
    if chr(ord('①') + choice - 1) not in marked:
        return None
    matches = list(re.finditer(r'[①-⑳]', text))
    if [item[0] for item in matches] != [chr(ord('①') + index) for index in range(len(matches))]:
        return None
    if choice > len(matches):
        return None
    end = matches[choice].start() if choice < len(matches) else len(text)
    answer = text[matches[choice - 1].end():end].strip()
    header = _compact(text[:matches[0].start()])
    if type_code == QUADRATIC_FACTOR_TYPE:
        if not re.fullmatch(r'다음중인수분해가옳게된것을모두고르면\?\(정답[0-9]+개\)', header):
            return None
        polynomial, separator, factors = _compact(answer).partition('=')
        if separator and factors:
            return f'다음 식을 인수분해하여라. {polynomial}', factors
    elif type_code == QUADRATIC_SOLVE_TYPE:
        match = re.fullmatch(r'이차방정식(.+?)(?:을|를)풀면', header)
        if match is None:
            match = re.fullmatch(r'이차방정식(.+?)의해는', header)
        if match:
            return f'이차방정식 {match[1]}을 풀어라.', answer
    return None

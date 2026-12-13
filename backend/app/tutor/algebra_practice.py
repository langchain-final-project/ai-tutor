"""Bounded exact arithmetic and proof checks for middle-school algebra practice."""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, isqrt

from .step_verifier import MAX_TEXT, expression_notation, normalize_math_text

POWER_PRODUCT, POWER_POWER, POWER_QUOTIENT = '8102001', '8102002', '8102003'
MONOMIAL, POLY_ADD, QUADRATIC_ADD, DISTRIBUTE, POLY_DIVIDE = (
    '8102020', '8102027', '8102030', '8102035', '8102036',
)
NESTED_BRACKETS = '8102031'
COMMON, PERFECT_SQUARE, DIFFERENCE_OF_SQUARES, NONMONIC = '9102028', '9102029', '9102032', '9102035'
DISTRIBUTION_ERROR = 'algebra_distribution_error'
EXPONENT_ERROR = 'algebra_exponent_error'
FACTOR_ERROR = 'algebra_factor_error'
_POWER_TYPES = {POWER_PRODUCT, POWER_POWER, POWER_QUOTIENT}
_FACTOR_TYPES = {COMMON, PERFECT_SQUARE, DIFFERENCE_OF_SQUARES, NONMONIC}
_PROVED = 'algebra_anchored'
_RULES = {
    POWER_PRODUCT: ('같은 밑의 거듭제곱의 곱셈', '밑이 같은 인수를 모아서 지수를 더해 보세요.'),
    POWER_POWER: ('거듭제곱의 거듭제곱', '괄호 안의 지수와 괄호 밖의 지수를 곱해 보세요.'),
    POWER_QUOTIENT: ('같은 밑의 거듭제곱의 나눗셈', '밑이 0이 아닌지 확인하고, 나누어지는 식의 지수에서 나누는 식의 지수를 빼 보세요.'),
    MONOMIAL: ('단항식의 곱셈과 나눗셈', '계수는 계수끼리, 같은 문자의 거듭제곱은 지수법칙으로 정리해 보세요.'),
    POLY_ADD: ('다항식의 덧셈과 뺄셈', '빼는 식의 부호를 각 항에 적용한 다음 문자와 지수가 같은 항끼리 모아 보세요.'),
    QUADRATIC_ADD: ('이차식의 덧셈과 뺄셈', '괄호를 풀고 문자와 지수가 같은 항끼리 계수를 계산해 보세요.'),
    NESTED_BRACKETS: ('여러 겹의 괄호가 있는 식 정리하기', '안쪽 괄호부터 풀고, 괄호 앞의 빼기 기호가 안의 모든 항에 적용되는지 확인해 보세요.'),
    DISTRIBUTE: ('단항식과 다항식의 곱셈', '괄호 밖의 단항식을 괄호 안의 모든 항에 곱해 보세요.'),
    POLY_DIVIDE: ('다항식과 단항식의 나눗셈', '다항식의 각 항을 같은 단항식으로 나눠 보세요.'),
    COMMON: ('공통인수로 묶어 인수분해하기', '모든 항에 들어 있는 공통인수를 찾고, 각 항에서 나머지 인수를 확인해 보세요.'),
    PERFECT_SQUARE: ('완전제곱식의 인수분해', '두 제곱항의 밑을 찾고, 가운데 항이 두 밑의 곱의 2배인지 확인해 보세요.'),
    DIFFERENCE_OF_SQUARES: ('제곱의 차의 인수분해', '두 제곱항의 밑을 찾아 합과 차의 곱으로 써 보세요.'),
    NONMONIC: ('이차항 계수가 1이 아닌 이차식의 인수분해', '두 일차식의 곱을 전개해 세 계수가 원래 식과 같은지 확인해 보세요.'),
}
ALGEBRA_TYPES = {
    code: ((3, 1, '02') if code in _FACTOR_TYPES else (2, 1, '02'), name, guide)
    for code, (name, guide) in _RULES.items()
}
_CUE_BY_TYPE = {
    POWER_PRODUCT: '같은 밑의 거듭제곱을 곱하는 지수법칙으로',
    POWER_POWER: '거듭제곱의 거듭제곱을 정리하는 지수법칙으로',
    POWER_QUOTIENT: '같은 밑의 거듭제곱을 나누는 지수법칙으로',
    MONOMIAL: '단항식의 곱셈과 나눗셈으로',
    POLY_ADD: '다항식의 덧셈과 뺄셈으로',
    QUADRATIC_ADD: '이차식의 덧셈과 뺄셈으로',
    NESTED_BRACKETS: '안쪽 괄호부터 풀어서',
    DISTRIBUTE: '단항식과 다항식의 곱셈으로',
    POLY_DIVIDE: '다항식과 단항식의 나눗셈으로',
    COMMON: '공통인수로 묶어',
    PERFECT_SQUARE: '완전제곱식으로',
    DIFFERENCE_OF_SQUARES: '제곱의 차를 이용하여',
    NONMONIC: '두 일차식의 곱으로',
}
_CUES = {cue.replace(' ', ''): code for code, cue in _CUE_BY_TYPE.items()}
_CUES['단항식과다항식의곱셈을'] = DISTRIBUTE
_NUMBER = re.compile(r'(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})')
_TOKEN = re.compile(r'[A-Za-z+*/÷^()\-]|' + _NUMBER.pattern)
_MAX_TOKEN_COUNT = 160
_MAX_POWER = 64
_MAX_TERMS = 80
_MAX_COEFFICIENT_BITS = 512
_SIMPLE = r'(?:간단히(?:하(?:여라|시오|세요|라)|하면)|계산(?:하(?:여라|시오|세요|라)|하면)|(?:바르게)?전개(?:하(?:여라|시오|세요|라)|하면))'
_FACTOR = r'인수분해(?:하(?:여라|시오|세요|라)|하면|해보세요)'
_TASK = rf'(?:{_SIMPLE}|{_FACTOR})'
_PREFIX = re.compile(rf'(?:(?:다음(?:의)?(?:다항식|이차식|식)?)(?:을|를)?|(?:다항식|이차식|식)(?:을|를))?({_TASK})[.。:：]*')
_SUFFIX = re.compile(rf'(?:(?:을|를))?({_TASK})[.。?？:：]*$')
_PART = re.compile(r'(?<![A-Za-z0-9^])\(\$?([1-9][0-9]?)\$?\)(?=\s|\$|[가-힣])')
_NUMBER_MARKS = str.maketrans({chr(0x2474 + i): f'({i + 1}) ' for i in range(20)})
_PUNCT = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789')


def _math_text(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Algebra text too long')
    text = re.sub(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+', lambda m: '^' + m[0].translate(_PUNCT), text)
    text = re.sub(r'\^\s*\{\s*([+-]?[0-9]+)\s*\}', r'^(\1)', text)
    text = text.replace(r'\div', '⟋').replace('÷', '⟋').replace('·', '*').replace('–', '-')
    text = text.replace(r'\{', '{').replace(r'\}', '}').strip()
    text = re.sub(r'(?:\\\s*)+$', '', text)
    normalized = expression_notation(normalize_math_text(text)).replace('⟋', '÷')
    if re.search(r'\d\s+\d|[A-Za-z]\s+\d', normalized):
        raise ValueError('Ambiguous separated symbols')
    return ''.join(normalized.split())


@dataclass(frozen=True)
class _Expr:
    op: str
    a: object
    b: object = None


class _Parser:
    def __init__(self, text):
        self.tokens = _TOKEN.findall(text)
        self.index = 0
        if not text or len(self.tokens) > _MAX_TOKEN_COUNT or ''.join(self.tokens) != text:
            raise ValueError('Unsupported algebra notation')

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else ''

    def pop(self):
        token = self.peek()
        self.index += 1
        return token

    def sum(self, depth=0):
        value = self.product(depth)
        while self.peek() in ('+', '-'):
            operator = self.pop()
            value = _Expr(operator, value, self.product(depth))
        return value

    def product(self, depth):
        value = self.implicit(depth)
        while self.peek() in ('*', '/', '÷'):
            operator = self.pop()
            right = self.unary(depth) if operator == '/' else self.implicit(depth)
            if operator == '/' and self.peek() and (self.peek().isalpha() or self.peek() == '('):
                raise ValueError('A denominator with juxtaposed factors needs parentheses')
            value = _Expr(operator, value, right)
        return value

    def implicit(self, depth):
        value = self.unary(depth)
        while self.peek() and (self.peek().isalpha() or self.peek() == '('):
            value = _Expr('*', value, self.unary(depth))
        return value

    def unary(self, depth):
        if depth > 25:
            raise ValueError('Algebra expression is too deeply nested')
        if self.peek() in ('+', '-'):
            operator = self.pop()
            value = self.unary(depth + 1)
            return _Expr('neg', value) if operator == '-' else value
        value = self.atom(depth)
        if self.peek() == '^':
            self.pop()
            value = _Expr('^', value, self.unary(depth + 1))
        return value

    def atom(self, depth):
        token = self.pop()
        if token == '(':
            value = self.sum(depth + 1)
            if self.pop() != ')':
                raise ValueError('Unbalanced algebra parentheses')
            return value
        if token.isalpha():
            return _Expr('symbol', token)
        if _NUMBER.fullmatch(token):
            return _Expr('number', Fraction(token))
        raise ValueError('Expected a number, variable or expression')


def _parse(text):
    parser = _Parser(_math_text(text))
    expression = parser.sum()
    if parser.peek():
        raise ValueError('Unexpected algebra token')
    return expression


def _merge_powers(left, right, multiplier=1):
    terms = dict(left)
    for name, power in right:
        terms[name] = terms.get(name, 0) + power * multiplier
    return tuple(sorted((name, power) for name, power in terms.items() if power))


def _add_term(poly, term, coefficient):
    coefficient += poly.get(term, 0)
    if len(term) > 5 or sum(abs(power) for _, power in term) > _MAX_POWER:
        raise ValueError('Algebra powers exceed the supported range')
    if coefficient:
        if max(coefficient.numerator.bit_length(), coefficient.denominator.bit_length()) > _MAX_COEFFICIENT_BITS:
            raise ValueError('Algebra coefficient exceeds the supported range')
        poly[term] = coefficient
        if len(poly) > _MAX_TERMS:
            raise ValueError('Algebra expression has too many terms')
    else:
        poly.pop(term, None)


def _times(left, right):
    result = {}
    for first, a in left.items():
        for second, b in right.items():
            _add_term(result, _merge_powers(first, second), a * b)
    return result


def _divide(left, right, excluded):
    if len(right) != 1:
        raise ValueError('Only nonzero monomial divisors are supported')
    (divisor, factor), = right.items()
    excluded.update(name for name, _ in divisor)
    result = {}
    for key, coefficient in left.items():
        _add_term(result, _merge_powers(key, divisor, -1), coefficient / factor)
    return result


def _constant(poly):
    if set(poly) - {()}:
        raise ValueError('Expected a numerical constant')
    return poly.get((), Fraction())


def _eval(node, excluded):
    op = node.op
    if op == 'number':
        return {(): node.a} if node.a else {}
    if op == 'symbol':
        return {((node.a, 1),): Fraction(1)}
    first = _eval(node.a, excluded)
    if op == 'neg':
        return {term: -coefficient for term, coefficient in first.items()}
    second = _eval(node.b, excluded)
    if op in ('+', '-'):
        for term, coefficient in second.items():
            _add_term(first, term, coefficient if op == '+' else -coefficient)
        return first
    if op in ('/', '÷'):
        return _divide(first, second, excluded)
    if op == '*':
        return _times(first, second)
    exponent = _constant(second)
    if exponent.denominator != 1 or abs(exponent) > _MAX_POWER:
        raise ValueError('Only bounded integer exponents are supported')
    if exponent <= 0:
        _divide({(): Fraction(1)}, first, excluded)
    if exponent < 0:
        first = _divide({(): Fraction(1)}, first, excluded)
    count = abs(int(exponent))
    result = {(): Fraction(1)}
    while count:
        if count % 2:
            result = _times(result, first)
        count //= 2
        if count:
            first = _times(first, first)
    return result


def _value(expression):
    excluded = set()
    result = _eval(expression, excluded)
    return result, frozenset(excluded)


def _nodes(expression):
    yield expression
    if expression.op not in ('number', 'symbol'):
        yield from _nodes(expression.a)
        if expression.b is not None:
            yield from _nodes(expression.b)


def _sum_terms(expression):
    if expression.op in ('+', '-'):
        return (*_sum_terms(expression.a), *_sum_terms(expression.b))
    return (expression,)


def _addends(expression):
    if expression.op == '+':
        return (*_addends(expression.a), *_addends(expression.b))
    return (expression,)


def _product_parts(expression):
    if expression.op == '*':
        return (*_product_parts(expression.a), *_product_parts(expression.b))
    if expression.op == 'neg':
        if expression.a.op == 'number':
            return (_Expr('number', -expression.a.a),)
        return (_Expr('number', Fraction(-1)), *_product_parts(expression.a))
    return (expression,)


def _proof_shape(expression):
    if expression.op in ('number', 'symbol'):
        return expression.op, expression.a
    if expression.op in ('+', '*'):
        parts = _addends(expression) if expression.op == '+' else _product_parts(expression)
        identity = {} if expression.op == '+' else {(): Fraction(1)}
        parts = tuple(part for part in parts if _value(part)[0] != identity)
        if not parts:
            return 'number', Fraction(expression.op == '*')
        if len(parts) == 1:
            return _proof_shape(parts[0])
        return expression.op, tuple(sorted(map(_proof_shape, parts), key=repr))
    if expression.op in ('-', '/', '÷', '^'):
        identity = {} if expression.op == '-' else {(): Fraction(1)}
        if _value(expression.b)[0] == identity:
            return _proof_shape(expression.a)
    first = _proof_shape(expression.a)
    return (expression.op, first) if expression.b is None else (expression.op, first, _proof_shape(expression.b))


def _proof_expression(shape):
    op, *parts = shape
    if op in ('number', 'symbol'):
        return _Expr(op, parts[0])
    if op in ('+', '*'):
        head, *rest = parts[0]
        expression = _proof_expression(head)
        for part in rest:
            expression = _Expr(op, expression, _proof_expression(part))
        return expression
    return _Expr(op, *map(_proof_expression, parts))


def _proof_cost(expression, factoring):
    nodes = tuple(_nodes(expression))
    if factoring:
        return expression.op in ('+', '-'), len(nodes)
    # Distributing a sign, factor or divisor can add operations before terms combine.
    grouped_sums = sum(
        child is not None and child.op in ('+', '-') and any(part.op == 'symbol' for part in _nodes(child))
        for node in nodes
        for child in ((node.a, node.b) if node.op in ('neg', '*', '/', '÷') else
                      (node.b,) if node.op == '-' else ())
    )
    # Distributing a power over a product can increase the number of nodes.
    grouped_powers = sum(node.op == '^' and node.a.op == '*' for node in nodes)
    return grouped_sums, grouped_powers, len(nodes)


def _degree(poly):
    return max((sum(power for _, power in key) for key in poly), default=0)


def _common_monomial(poly):
    if len(poly) < 2:
        return (), Fraction(1)
    keys = tuple(map(dict, poly))
    powers = {name: min(key.get(name, 0) for key in keys) for name in keys[0]}
    shared = tuple(sorted((name, exponent) for name, exponent in powers.items() if exponent > 0))
    factor = gcd(*(value.numerator for value in poly.values())) if all(value.denominator == 1 for value in poly.values()) else 1
    return shared, Fraction(factor)


def _common_factor(poly):
    shared, scalar = _common_monomial(poly)
    return bool(shared) or scalar > 1


def _sqrt_fraction(value):
    if value < 0:
        return None
    n, d = isqrt(value.numerator), isqrt(value.denominator)
    return Fraction(n, d) if n * n == value.numerator and d * d == value.denominator else None


def _monomial_square(term, coefficient):
    root = _sqrt_fraction(abs(coefficient))
    if root and all(power % 2 == 0 for _, power in term):
        return tuple((name, power // 2) for name, power in term if power), root
    return None


def _square_identity(poly):
    if len(poly) != 3:
        return None
    squares = [(term, square) for term, n in poly.items() if n > 0 and (square := _monomial_square(term, n))]
    for index, (first, (a, n)) in enumerate(squares):
        for last, (b, m) in squares[index + 1:]:
            cross = _merge_powers(a, b)
            if cross not in (first, last) and abs(poly.get(cross, 0)) == 2 * n * m:
                return {a: n, b: m if poly[cross] > 0 else -m}
    return None


def _square_operand(expression):
    if expression.op == '^' and expression.b == _Expr('number', Fraction(2)):
        return _value(expression.a)[0]
    poly, _ = _value(expression)
    if len(poly) != 1:
        return None
    (term, coefficient), = poly.items()
    if coefficient > 0 and (square := _monomial_square(term, coefficient)):
        return dict([square])
    return None


def _difference_identity(expression, poly):
    if expression.op == '-':
        first, second = _square_operand(expression.a), _square_operand(expression.b)
        if first and second:
            return first, second
    if len(poly) == 2 and min(poly.values()) < 0 < max(poly.values()):
        positive, negative = sorted(poly.items(), key=lambda item: -item[1])
        first, second = _monomial_square(*positive), _monomial_square(*negative)
        if first and second:
            return dict([first]), dict([second])
    return None


def _quadratic_parts(poly):
    if _degree(poly) != 2 or len(poly) != 3:
        return None
    names = sorted({name for term in poly for name, _ in term})
    name = names[0] if names else ''
    if len(names) == 1:
        return (poly.get(((name, 2),), Fraction()), poly.get(((name, 1),), Fraction()), poly.get((), Fraction()))
    if len(names) == 2 and all(sum(p for _, p in term) == 2 for term in poly):
        other = names[1]
        return (poly.get(((name, 2),), Fraction()), poly.get(((name, 1), (other, 1)), Fraction()),
                poly.get(((other, 2),), Fraction()))
    return None


def _nonmonic_factor(poly):
    if parts := _quadratic_parts(poly):
        a, b, c = parts
        return a not in (0, 1) and _sqrt_fraction(b * b - 4 * a * c) is not None
    return False


def _shared_product_factor(expression):
    terms = [{tuple(sorted(poly.items())) for part in _product_parts(summand)
              if _degree(poly := _value(part)[0]) > 0} for summand in _sum_terms(expression)]
    if len(terms) > 1:
        shared = set.intersection(*terms)
        return min(shared) if shared else None
    return None


def _factor_families(expression, poly):
    result = set()
    if _common_factor(poly) or _shared_product_factor(expression):
        result.add(COMMON)
    if _square_identity(poly):
        result.add(PERFECT_SQUARE)
    if _difference_identity(expression, poly):
        result.add(DIFFERENCE_OF_SQUARES)
    if _nonmonic_factor(poly):
        result.add(NONMONIC)
    return result


def _factored(expression, code):
    factors = []
    scalar = Fraction(1)
    for part in _product_parts(expression):
        copies = 1
        if part.op == '^' and part.b == _Expr('number', Fraction(2)):
            copies = 2
            part = part.a
        elif part.op == '^' and (part.a.op != 'symbol' or part.b.op != 'number' or part.b.a < 2):
            return False
        poly, _ = _value(part)
        if _degree(poly) == 0:
            scalar *= _constant(poly) ** copies
        else:
            if part.op not in ('+', '-', 'symbol', '^') or _common_factor(poly):
                return False
            if code != COMMON and _degree(poly) != 1:
                return False
            factors.extend(tuple(sorted(poly.items())) for _ in range(copies))
    return len(factors) >= 2 or (code == COMMON and len(factors) == 1 and abs(scalar) not in (0, 1))


def _atom_form(expression, keep_number_power):
    if expression.op in ('symbol', 'number'):
        return (expression.op, expression.a)
    if (expression.op == '^' and expression.a.op in ('symbol', 'number')
            and expression.b.op == 'number' and expression.b.a.denominator == 1 and expression.b.a >= 2
            and (expression.a.op == 'symbol' or keep_number_power)):
        return (expression.a.op, expression.a.a)
    return None


def _word_form(expression, keep_number_power):
    atoms = [_atom_form(piece, keep_number_power) for piece in _product_parts(expression)]
    if any(atom is None for atom in atoms):
        return False
    if not keep_number_power and sum(atom[0] == 'number' for atom in atoms) > 1:
        return False
    if any(atom == ('number', 0) for atom in atoms) and len(atoms) > 1:
        return False
    powers = [atom for atom in atoms if atom[0] == 'symbol' or keep_number_power and atom[1] != -1]
    return len(set(powers)) == len(powers)


def _term_form(expression, keep_number_power):
    expression = expression.a if expression.op == 'neg' else expression
    if expression.op == '/':
        return (_word_form(expression.a, keep_number_power) and _word_form(expression.b, keep_number_power)
                and len(set(_value(expression.a)[0]) | set(_value(expression.b)[0])) <= 2
                and not ({node.a for node in _nodes(expression.a) if node.op == 'symbol'}
                         & {node.a for node in _nodes(expression.b) if node.op == 'symbol'})
                and not (expression.b.op == 'number' and expression.b.a == 1))
    factors = _product_parts(expression)
    fractions = [part for part in factors if part.op == '/' and _term_form(part, keep_number_power)
                 and not any(node.op == 'symbol' for node in _nodes(part))]
    if len(fractions) == 1:
        plain = [part for part in factors if part is not fractions[0]]
        atoms = [_atom_form(part, keep_number_power) for part in plain]
        return all(atom and atom[0] == 'symbol' for atom in atoms) and len(set(atoms)) == len(atoms)
    return _word_form(expression, keep_number_power)


def _simplified(expression, code):
    terms = _sum_terms(expression)
    if not all(_term_form(term, code in _POWER_TYPES) for term in terms):
        return False
    if len(terms) == 1:
        return True
    keys = [next(iter(_value(term)[0]), None) for term in terms]
    return None not in keys and len(set(keys)) == len(keys)


def _same_power_bases(expression, op):
    if expression.op != op:
        return False
    parts = _product_parts(expression) if op == '*' else (expression.a, expression.b)
    base = [piece.a if piece.op == '^' else piece for piece in parts]
    return (all(piece.op in ('number', 'symbol') for piece in base)
            and len(set(base)) < len(base) and any(piece.op == '^' for piece in parts))


def _additive_group_depth(expression):
    if expression.op not in ('+', '-', 'neg'):
        return 0
    if expression.op == 'neg':
        return _additive_group_depth(expression.a) + (expression.a.op in ('+', '-'))
    return max(_additive_group_depth(expression.a),
               _additive_group_depth(expression.b) + (expression.b.op in ('+', '-')))


def _math_families(expression, poly):
    op = expression.op
    operations = tuple(_nodes(expression))
    symbols = {part.a for part in operations if part.op == 'symbol'}
    families = []
    if any(part.op == '^' and part.a.op == '^' for part in operations):
        families.append(POWER_POWER)
    if (op == '^' and expression.a.op == '*' and symbols and len(poly) == 1
            and expression.b.op == 'number' and expression.b.a > 1):
        families.append(MONOMIAL)
    for part in operations:
        if part.op in ('/', '÷') and _same_power_bases(part, part.op):
            families.append(POWER_QUOTIENT)
            break
    if _same_power_bases(expression, '*'):
        families.append(POWER_PRODUCT)
    if op in ('+', '-'):
        if symbols and _degree(poly) <= 2 and _additive_group_depth(expression) >= 2:
            families.append(NESTED_BRACKETS)
        if 2 <= max(_degree(_value(term)[0]) for term in _sum_terms(expression)) <= 2:
            families.append(QUADRATIC_ADD)
        elif symbols and _degree(poly) <= 1:
            families.append(POLY_ADD)
    if op in ('*', '/', '÷'):
        left, right = _value(expression.a)[0], _value(expression.b)[0]
        if op == '*' and min(len(left), len(right)) == 1 and max(len(left), len(right)) > 1 and symbols:
            families.append(DISTRIBUTE)
        elif op in ('/', '÷') and len(left) > 1 and len(right) == 1 and () not in right:
            families.append(POLY_DIVIDE)
        if len(poly) == 1 and symbols and any(part.op == '^' for part in operations):
            families.append(MONOMIAL)
    return families


def _goal(text):
    expression = _math_text(text.strip().rstrip('.。:：?？'))
    forced = None
    for cue, code in _CUES.items():
        if expression.startswith(cue):
            expression = expression.removeprefix(cue)
            forced = code
            break
    action = ''
    if match := _PREFIX.match(expression):
        action, expression = match[1], expression[match.end():]
    elif match := _SUFFIX.search(expression):
        action, expression = match[1], expression[:match.start()]
    if forced and not action:
        raise ValueError('Missing algebra task')
    return expression.rstrip('.。:：?？'), action, forced


def algebra_target(type_code, expression):
    """Give a confirmed bank subquestion its individual learner-facing task."""
    action = '인수분해하여라' if type_code in _FACTOR_TYPES else '간단히 하여라'
    return f'{_CUE_BY_TYPE[type_code]} 다음 식을 {action}. ${expression}$'


def _distribution_mistake(expression, original, attempted, code):
    if code in (POLY_ADD, QUADRATIC_ADD, NESTED_BRACKETS) and expression.op == '-':
        opposite, _ = _value(_Expr('+', expression.a, expression.b))
        changed = {term for term in original.keys() | attempted.keys()
                   if attempted.get(term, 0) != original.get(term, 0)}
        return bool(changed) and all(attempted.get(term, 0) == opposite.get(term, 0) for term in changed)
    if code in (DISTRIBUTE, POLY_DIVIDE) and len(original) >= 2:
        changed = [term for term in original if original[term] != attempted.get(term)]
        return (attempted.keys() <= original.keys() and 0 < len(changed) < len(original)
                and all(attempted.get(term, 0) in (0, -original[term]) for term in changed))
    return False


def _spelling(poly):
    parts = []
    for key, value in sorted(poly.items(), key=lambda item: (-sum(power for _, power in item[0]), item[0])):
        numerator = ''.join(name + (f'^{power}' if power > 1 else '') for name, power in key if power > 0)
        denominator = ''.join(name + (f'^{abs(power)}' if power < -1 else '')
                              for name, power in key if power < 0)
        coefficient = abs(value)
        if coefficient.numerator != 1 or not numerator:
            numerator = str(coefficient.numerator) + numerator
        if coefficient.denominator != 1:
            denominator = str(coefficient.denominator) + denominator
        sign = '-' if value < 0 else '+' if parts else ''
        parts.append(sign + numerator + (f'/({denominator})' if denominator else ''))
    return ''.join(parts) or '0'


def _signed_addends(expression, sign=1):
    if expression.op in ('+', '-'):
        yield from _signed_addends(expression.a, sign)
        yield from _signed_addends(expression.b, sign if expression.op == '+' else -sign)
    else:
        yield sign, expression


def _merge(left, right, sign):
    merged = dict(left)
    for term, coefficient in right.items():
        _add_term(merged, term, coefficient * sign)
    return merged


def _joined_factors(first, second):
    return f'({_spelling(first)})({_spelling(second)})'


def _factored_answer(problem):
    expression, code, poly = problem.expression, problem.type_code, dict(problem.terms)
    if code == PERFECT_SQUARE:
        return f'({_spelling(_square_identity(poly))})^2'
    if code == DIFFERENCE_OF_SQUARES:
        first, second = _difference_identity(expression, poly)
        return _joined_factors(_merge(first, second, 1), _merge(first, second, -1))
    if code == COMMON:
        powers, scalar = _common_monomial(poly)
        if powers or scalar != 1:
            divisor = {powers: scalar}
            return f'{_spelling(divisor)}({_spelling(_divide(poly, divisor, set()))})'
        common = _shared_product_factor(expression)
        if common:
            quotient = {}
            for sign, summand in _signed_addends(expression):
                remaining = [_value(part)[0] for part in _product_parts(summand)]
                remaining.remove(dict(common))
                product = {(): Fraction(1)}
                for part in remaining:
                    product = _times(product, part)
                quotient = _merge(quotient, product, sign)
            return _joined_factors(dict(common), quotient)
    if code == NONMONIC:
        a, b, c = _quadratic_parts(poly)
        radical = _sqrt_fraction(b * b - 4 * a * c)
        roots = [(-b + sign * radical) / (2 * a) for sign in (-1, 1)]
        names = sorted({n for term in poly for n, _ in term})
        primary = ((names[0], 1),)
        secondary = ((names[1], 1),) if len(names) == 2 else ()
        scale = a / (roots[0].denominator * roots[1].denominator)
        factors = [{primary: Fraction(root.denominator), secondary: Fraction(-root.numerator)}
                   if root else {primary: Fraction(1)} for root in roots]
        prefix = '' if scale == 1 else '-' if scale == -1 else f'({_spelling({(): scale})})'
        return prefix + _joined_factors(*factors)
    return None


@dataclass(frozen=True)
class AlgebraPractice:
    source_text: str
    type_code: str
    expression: _Expr
    terms: tuple
    excluded: frozenset

    unreadable_step = '한 줄에 식 하나를 적거나 등호로 계산을 이어 주세요. 나누는 식이 여러 인수면 괄호로 묶어 주세요.'

    @property
    def key(self):
        # 같은 수식의 다른 문제 지시문도 새 원본으로 세지 않는다.
        if self.type_code in _FACTOR_TYPES or self.type_code in (POLY_ADD, QUADRATIC_ADD):
            return 'algebra', self.type_code in _FACTOR_TYPES, self.terms, self.excluded
        return 'algebra', _proof_shape(self.expression), self.excluded

    @property
    def instruction(self):
        guide = _RULES[self.type_code][1]
        if self.excluded:
            restrictions = ', '.join(name + '≠0' for name in sorted(self.excluded))
            guide = f'{restrictions}인 범위에서 계산해요. {guide}'
        return guide

    def is_work(self, text):
        return len(text) <= MAX_TEXT and bool(re.search(r'[0-9=^×÷+\-()≠]|^\s*[A-Za-z]\s*$', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        proved = _PROVED in resolved
        resolved.discard(_PROVED)
        text = _math_text(re.sub(r'^(?:답(?:은)?|정답(?:은)?)\s*[:：]?\s*', '', text.strip()))
        if re.fullmatch(r'[A-Za-z]≠0(?:[,，][A-Za-z]≠0)*', text):
            if set(re.findall(r'[A-Za-z]', text)) <= self.excluded:
                if proved:
                    resolved.add(_PROVED)
                return True, False, 'algebra_domain', '문자가 0이 될 수 없는 조건을 확인했어요. 이제 식을 정리해 보세요.'
            return False, False, 'algebra_domain_error', '원래 나누는 식을 다시 보고 0이 될 수 없는 문자만 확인해 보세요.'
        parts = text.removeprefix('=').rstrip('.。').split('=')
        if len(parts) > 8 or any(not part for part in parts):
            raise ValueError('Expected a short chain of equivalent expressions')
        expressions = [_parse(part) for part in parts]
        original = dict(self.terms)
        code = self.type_code
        for expression in expressions:
            value, excluded = _value(expression)
            if excluded - self.excluded:
                return False, False, 'algebra_domain_error', '원래 식에 없던 문자로 나누면 원래 식이 성립하는 범위가 바뀌어요.'
            if value != original:
                reason = ('algebra_expression_error', '이 식을 정리했을 때 원래 식과 각 항이 같은지 확인해 보세요.')
                if _distribution_mistake(self.expression, original, value, code):
                    reason = (DISTRIBUTION_ERROR, '괄호 밖의 수나 부호가 괄호 안의 모든 항에 적용됐는지 확인해 보세요.')
                elif code in _FACTOR_TYPES:
                    reason = (FACTOR_ERROR, '적은 인수를 전개해서 원래 식의 모든 항을 얻는지 확인해 보세요.')
                elif code in _POWER_TYPES:
                    reason = (EXPONENT_ERROR, _RULES[code][1])
                return False, False, *reason
        factoring = code in _FACTOR_TYPES
        checker = _factored if factoring else _simplified
        complete = checker(expressions[-1], code)
        if require_reasoning:
            original_shape = _proof_shape(self.expression)
            shapes = [_proof_shape(expression) for expression in expressions]
            if code == NESTED_BRACKETS:
                originals = _proof_cost(_proof_expression(original_shape), factoring)
                rewrites = (_proof_expression(shape) for shape in (shapes[:-1] if complete else shapes))
                if proved or any(not checker(rewrite, code) and _proof_cost(rewrite, factoring) < originals for rewrite in rewrites):
                    resolved.add(_PROVED)
            elif complete and shapes[-1] != original_shape and (proved or original_shape in shapes[:-1]):
                resolved.add(_PROVED)
            elif not complete and shapes[-1] != original_shape:
                # Cosmetic padding around a finished answer is still only an answer.
                intermediate = _proof_expression(shapes[-1])
                if (not checker(intermediate, code)
                        and _proof_cost(intermediate, factoring)
                        < _proof_cost(_proof_expression(original_shape), factoring)):
                    resolved.add(_PROVED)
            if complete and _PROVED not in resolved:
                return True, False, 'algebra_reasoning_required', '원래 식을 어떤 식으로 바꾸었는지 한 줄 이상 보여 주세요.'
        if complete:
            return True, True, 'algebra_complete', '원래 식과 값이 같고, 요구한 꼴로 정리했어요.'
        return True, False, 'algebra_incomplete', self.instruction

    def help(self, verification, action):
        if action == 'answer':
            answer = _factored_answer(self) if self.type_code in _FACTOR_TYPES else _spelling(dict(self.terms))
            if answer:
                return f'{_RULES[self.type_code][1]} 정리한 식은 {answer}이에요.'
        steps = [row for row in verification['steps'] if not row['skipped']]
        row = next((row for row in steps if row['step_id'] == verification['first_error_step_id']), None)
        return (row or steps[-1])['reason'] if steps else self.instruction


def read_algebra_practice(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or any(char in text for char in '①②③④⑤'):
        return None
    numbered = text.translate(_NUMBER_MARKS)
    if [int(mark[1]) for mark in _PART.finditer(numbered)][:2] == [1, 2]:
        return None
    try:
        body, action, forced = _goal(text)
        expression = _parse(body)
        poly, excluded = _value(expression)
        if '인수분해' in action:
            if excluded or _factored(expression, COMMON):
                return None
            families = _factor_families(expression, poly)
            if forced:
                code = forced if forced in families else None
            else:
                code = next((kind for kind in (PERFECT_SQUARE, DIFFERENCE_OF_SQUARES, COMMON, NONMONIC) if kind in families), None)
        else:
            families = _math_families(expression, poly)
            if forced is None and _degree(poly) <= 1 and len({node.a for node in _nodes(expression) if node.op == 'symbol'}) == 1:
                families = [kind for kind in families if kind not in {POLY_ADD, DISTRIBUTE, NESTED_BRACKETS}]
            code = forced if forced in families else next(iter(families), None) if forced is None else None
        if code is None or code not in _FACTOR_TYPES and _simplified(expression, code):
            return None
        return AlgebraPractice(text.strip(), code, expression, tuple(sorted(poly.items())), excluded)
    except (ArithmeticError, ValueError):
        return None


def algebra_choices(text):
    """Keep confirmed numbered algebra items distinct from a single expression."""
    numbered = text.translate(_NUMBER_MARKS)
    marks = list(_PART.finditer(numbered))
    if len(marks) < 2 or [int(mark[1]) for mark in marks] != list(range(1, len(marks) + 1)):
        return ()
    if len(marks) > 10:
        return ()
    header = numbered[:marks[0].start()].rstrip('$').strip()
    if not re.search(_TASK, re.sub(r'\s+', '', header)):
        return ()
    choices = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(numbered)
        part = numbered[mark.end():end].strip()
        target = f'{header} {part}'
        if read_algebra_practice(target):
            choices.append({'id': f'subquestion-{mark[1]}', 'label': f'({mark[1]})',
                            'display_text': part, 'target_text': target})
    return choices


def matches_algebra_answer(problem, answer):
    options = [answer.strip()]
    # Some short-answer rows follow their first mathematical line with worked solutions.
    for pattern in (r'^[.\s$]*(?:\\)?\[?\s*\\begin\{array\}\{[lcr]+\}\s*(.+?)\\\\',
                    r'^\s*\$(.+?)\$\s*(?=[가-힣$]|\\\[)'):
        if match := re.match(pattern, answer, re.DOTALL):
            options.append(match[1].strip())
    for variant in options:
        try:
            if problem.check_step(variant, set())[:2] == (True, True):
                return True
        except (ArithmeticError, ValueError):
            continue
    return False

"""Exact checks for expanding two middle-school linear factors."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction

from .algebra_practice import (
    DISTRIBUTION_ERROR,
    _Expr,
    _degree,
    _goal,
    _math_text,
    _nodes,
    _parse,
    _product_parts,
    _proof_expression,
    _proof_shape,
    _signed_addends,
    _simplified,
    _spelling,
    _sum_terms,
    _term_form,
    _times,
    _value,
)


BINOMIAL_SQUARE = '9102007'
CONJUGATE_PRODUCT = '9102008'
LINEAR_PRODUCT = '9102009'

POLYNOMIAL_EXPANSION_TYPES = {
    BINOMIAL_SQUARE: ((3, 1, '02'), '합과 차의 제곱 전개하기',
                      '괄호의 두 항을 각각 제곱하고, 가운데에는 두 항의 곱을 두 번 적어 보세요.'),
    CONJUGATE_PRODUCT: ((3, 1, '02'), '합과 차의 곱 전개하기',
                         '부호가 반대인 두 항을 찾아 곱해 보세요. 가운데 항끼리는 어떻게 될까요?'),
    LINEAR_PRODUCT: ((3, 1, '02'), '두 일차식의 곱 전개하기',
                     '첫 괄호의 각 항을 두 번째 괄호의 모든 항에 곱한 뒤 동류항을 모아 보세요.'),
}
_TASK_CUE = re.compile(r'^\s*(곱셈\s*공식|분배\s*법칙|합과\s*차의\s*곱\s*공식|[합차]의\s*제곱\s*공식)'
                       r'\s*(?:[을를]?\s*(?:이용|사용)(?:하여|해)|(?:으)?로)\s*')
_WORK_CUE = re.compile(
    r'^(곱셈공식|분배법칙|합차공식|합과차의곱(?:공식)?|합의제곱(?:공식)?|차의제곱(?:공식)?|완전제곱공식)'
    r'(?:으로|로|에따라|을이용하여|를이용하여)[,，:：]?'
)
_ANSWER = re.compile(r'^(?:답|정답)(?:은|이)?\s*[:：]?\s*')
_POSSIBLE_EXPANSION = re.compile(r'[)\]}](?:[\s$]|\\[,;! ])*(?:[\[(\{^²*×·]|\\(?:left\b|cdot\b|times\b|[\[(\{]))')
_PROVED = 'expansion_distributed'


def _binomial(expression):
    parts = _sum_terms(expression)
    if len(parts) != 2 or not all(_term_form(part, False) for part in parts):
        return None
    terms, excluded = _value(expression)
    return terms if not excluded and len(terms) == 2 and _degree(terms) == 1 else None


def _factors(expression):
    if expression.op == '^' and expression.b == _Expr('number', Fraction(2)):
        return expression.a, expression.a
    if expression.op == '*' and len(parts := _product_parts(expression)) == 2:
        return parts
    return ()


def _binomial_factors(expression):
    factors = _factors(expression)
    if not factors or not all(terms := tuple(_binomial(factor) for factor in factors)):
        return None
    return factors, terms


def _expansion_type(factors):
    left, right = factors
    if left == right:
        return BINOMIAL_SQUARE
    if left.keys() == right.keys() and sorted(left[key] / right[key] for key in left) == [-1, 1]:
        return CONJUGATE_PRODUCT
    return LINEAR_PRODUCT


def _contributions(left, right):
    groups = defaultdict(list)
    for first in left.items():
        for second in right.items():
            product = _times(dict([first]), dict([second]))
            term, coefficient = next(iter(product.items()))
            groups[term].append(coefficient)
    return tuple((power, tuple(sorted(coefficients))) for power, coefficients in sorted(groups.items()))


def _direct_products(factors):
    left, right = (tuple(part for _, part in _signed_addends(factor)) for factor in factors)
    products = tuple(_Expr('*', a, b) for a in left for b in right)
    shapes = Counter(map(_proof_shape, products))
    result = set(shapes)
    for product in products:
        if _proof_shape(product.a) == _proof_shape(product.b):
            result.add(_proof_shape(_Expr('^', product.a, _Expr('number', Fraction(2)))))
        if shapes[_proof_shape(product)] == 2:
            two = _Expr('number', Fraction(2))
            result.update((_proof_shape(_Expr('*', two, product)),
                           _proof_shape(_Expr('*', two, _parse(_spelling(_value(product)[0]))))))
    return frozenset(result)


def _distributed(expression, contributions, products):
    groups = defaultdict(list)
    grounded = False
    for sign, part in _signed_addends(expression):
        poly, _ = _value(part)
        if len(poly) != 1 or any(node.op in ('+', '-') for node in _nodes(part)):
            return False
        term, coefficient = next(iter(poly.items()))
        groups[term].append(sign * coefficient)
        grounded |= not _term_form(part, False) and _proof_shape(part) in products
    for term, expected in contributions:
        total = sum(expected)
        actual = tuple(sorted(groups.pop(term, ())))
        if actual not in (expected, (total,) if total else ()):
            return False
        grounded |= len(actual) > 1
    return grounded and not groups


def _valid_rule(code, rule):
    if rule.startswith(('합차', '합과차')):
        return code == CONJUGATE_PRODUCT
    if '제곱' in rule:
        return code == BINOMIAL_SQUARE
    return True


def _missing_or_reversed_product(terms, expected, contributions):
    products = dict(contributions)
    changes = {key: expected.get(key, 0) - terms.get(key, 0) for key in expected.keys() | terms.keys()
               if expected.get(key, 0) != terms.get(key, 0)}
    for key, difference in changes.items():
        one_term = products.get(key, ())
        group = (*one_term, sum(one_term)) if len(one_term) > 1 else one_term
        if not any(difference in (value, 2 * value) for value in group):
            return False
    return bool(changes)


@dataclass(frozen=True)
class PolynomialExpansion:
    source_text: str
    type_code: str
    variables: frozenset[str]
    terms: tuple
    contributions: tuple
    products: frozenset

    unreadable_step = '식을 한 줄에 적거나 등호를 써서 전개한 식을 이어 주세요.'

    @property
    def key(self):
        names = sorted(self.variables)
        shapes = []
        for order in (names, names[::-1]):
            terms = tuple(sorted((tuple(sorted((order.index(name), power) for name, power in term)), coefficient)
                                 for term, coefficient in self.terms))
            shapes.append(terms)
        return 'polynomial_expansion', self.type_code, min(shapes)

    @property
    def instruction(self):
        return POLYNOMIAL_EXPANSION_TYPES[self.type_code][2]

    def is_work(self, text):
        return bool(re.search(r'[A-Za-z0-9=^×+\-()]', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _math_text(_ANSWER.sub('', text.strip()).rstrip('.。'))
        if cue := _WORK_CUE.match(text):
            if not _valid_rule(self.type_code, cue[1]):
                return False, False, 'expansion_wrong_rule', self.instruction
            text = text[cue.end():]
        parts = text.removeprefix('=').split('=')
        if not 1 <= len(parts) <= 8 or any(not part for part in parts):
            raise ValueError('Expected one expression or a short equality chain')

        expressions = [_parse(part) for part in parts]
        original = dict(self.terms)
        for expression in expressions:
            variables = {node.a for node in _nodes(expression) if node.op == 'symbol'}
            if variables - self.variables:
                return False, False, 'expansion_variable_changed', '원래 식의 문자를 대소문자까지 그대로 사용해 보세요.'
            value, excluded = _value(expression)
            if excluded:
                return False, False, 'expansion_domain_changed', '문자로 나누면 원래 식이 성립하는 범위가 바뀌어요.'
            if value != original:
                if _missing_or_reversed_product(value, original, self.contributions):
                    return False, False, DISTRIBUTION_ERROR, self.instruction
                return False, False, 'expansion_expression_error', '곱한 각 항의 계수와 부호를 다시 확인해 보세요.'

        answer = expressions[-1]
        complete = _simplified(answer, self.type_code)
        if require_reasoning:
            shapes = [_proof_shape(expression) for expression in expressions]
            if complete and any(_binomial_factors(expression) for expression in expressions[:-1]):
                resolved.add(_PROVED)
            for shape in shapes:
                intermediate = _proof_expression(shape)
                if (not _simplified(intermediate, self.type_code)
                        and _distributed(intermediate, self.contributions, self.products)):
                    resolved.add(_PROVED)
            if complete and _PROVED not in resolved:
                return True, False, 'expansion_reasoning_required', '원래 식과 전개한 식을 등호로 잇거나 항끼리 곱한 과정을 적어 주세요.'
        if complete:
            return True, True, 'expansion_complete', '각 항을 곱한 결과가 원래 식과 같고 동류항을 모았어요.'
        return True, False, 'expansion_incomplete', self.instruction

    def help(self, verification, action):
        if action == 'answer':
            return f'{self.instruction} 전개하고 동류항을 모으면 {_spelling(dict(self.terms))}이에요.'
        first = verification.get('first_error_step_id')
        row = next((row for row in verification.get('steps', ()) if row['step_id'] == first), None)
        return row['reason'] if row else self.instruction


def read_polynomial_expansion(text):
    if (not isinstance(text, str) or not _POSSIBLE_EXPANSION.search(text)
            or any(char in text for char in '①②③④⑤')):
        return None
    try:
        cue = _TASK_CUE.match(text)
        body, action, forced = _goal(text[cue.end():] if cue else text)
        if forced or '인수분해' in action:
            return None
        expression = _parse(body)
        factors_and_parts = _binomial_factors(expression)
        if factors_and_parts is None:
            return None
        factors, parts = factors_and_parts
        variables = frozenset(node.a for node in _nodes(expression) if node.op == 'symbol')
        if not 1 <= len(variables) <= 2:
            return None
        expanded, excluded = _value(expression)
        if excluded:
            return None
        code = _expansion_type(parts)
        if cue and not _valid_rule(code, ''.join(cue[1].split())):
            return None
        return PolynomialExpansion(text.strip(), code, variables, tuple(sorted(expanded.items())),
                                   _contributions(*parts), _direct_products(factors))
    except (ArithmeticError, ValueError):
        return None


def matches_polynomial_expansion_answer(problem, answer):
    try:
        checked, complete, _, _ = problem.check_step(answer, set())
        return checked and complete
    except (ArithmeticError, ValueError):
        return False

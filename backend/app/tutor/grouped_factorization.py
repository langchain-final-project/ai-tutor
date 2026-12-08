"""Check four-term grouping using the shared exact polynomial evaluator."""

import re
from dataclasses import dataclass

from .algebra_practice import (
    _common_monomial,
    _degree,
    _divide,
    _factored,
    _goal,
    _math_text,
    _merge,
    _nodes,
    _parse,
    _product_parts,
    _signed_addends,
    _spelling,
    _value,
)


GROUPED_FACTORIZATION = '9102047'
GROUPED_FACTORIZATION_TYPES = {
    GROUPED_FACTORIZATION: ((3, 1, '02'), '항을 묶어 공통인수 찾기',
                            '네 항을 두 쌍으로 묶어 보세요. 각 묶음에서 같은 인수가 나오면 그 인수를 밖으로 빼요.'),
}
_CUE = re.compile(r'^\s*(?:(?:두|두개씩)\s*)?항(?:을|씩)?\s*묶어(?:서)?\s*')
_STEP_CUE = re.compile(r'^(?:(?:항을|두항씩)?묶으면|공통인수로묶으면|인수분해하면|답(?:은)?|정답(?:은)?)[,，:：]?')
_GROUPED = 'factor_group_common'


def _frozen(poly):
    return tuple(sorted(poly.items()))


def _gcd_form(poly):
    powers, coefficient = _common_monomial(poly)
    if next(iter(sorted(poly.items())))[1] < 0:
        coefficient = -coefficient
    outer = {powers: coefficient}
    return outer, _divide(poly, outer, set())


def _groupings(terms):
    first, *others = terms
    groups = []
    for second in others:
        first_pair = dict((first, second))
        second_pair = dict(term for term in others if term != second)
        left, common = _gcd_form(first_pair)
        right, other = _gcd_form(second_pair)
        if common == other and _degree(common) == 1:
            groups.append((_frozen(common), _frozen(_merge(left, right, 1)),
                           frozenset((_frozen(first_pair), _frozen(second_pair)))))
    return tuple(groups)


def _explicit_grouping(expression, groupings):
    if expression.op not in ('+', '-'):
        return False
    left, right = expression.a, expression.b
    right_poly = _merge({}, _value(right)[0], 1 if expression.op == '+' else -1)
    pairs = frozenset((_frozen(_value(left)[0]), _frozen(right_poly)))
    for common, _, expected_pairs in groupings:
        if pairs == expected_pairs and all(_shows_common_factor(branch, common) for branch in (left, right)):
            return True
    return False


def _shows_common_factor(branch, common):
    for factor in _product_parts(branch):
        polynomial, _ = _value(factor)
        if _degree(polynomial) == 1:
            outer, inner = _gcd_form(polynomial)
            if outer.keys() == {()} and _frozen(inner) == common:
                return True
    return False


@dataclass(frozen=True)
class GroupedFactorization:
    source_text: str
    terms: tuple
    groupings: tuple
    variables: frozenset[str]

    type_code = GROUPED_FACTORIZATION
    unreadable_step = '네 항을 두 쌍으로 나눈 식이나 공통인수를 묶은 식을 등호로 적어 주세요.'

    @property
    def key(self):
        names = sorted(self.variables)
        variants = (tuple(sorted((tuple(sorted((order.index(name), power) for name, power in term)), coefficient)
                                 for term, coefficient in self.terms)) for order in (names, names[::-1]))
        return 'grouped_factorization', min(variants)

    @property
    def instruction(self):
        return GROUPED_FACTORIZATION_TYPES[self.type_code][2]

    def is_work(self, text):
        return bool(re.search(r'[A-Za-z0-9=^+\-()]', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = _STEP_CUE.sub('', _math_text(text.strip().rstrip('.。')))
        parts = text.removeprefix('=').split('=')
        if len(parts) > 8 or any(not part for part in parts):
            raise ValueError('Expected a short chain of equivalent expressions')
        expressions = [_parse(part) for part in parts]
        original = dict(self.terms)
        for expression in expressions:
            names = {node.a for node in _nodes(expression) if node.op == 'symbol'}
            if names - self.variables:
                return False, False, 'grouping_variable_changed', '원래 식의 문자를 대소문자까지 그대로 쓰세요.'
            poly, excluded = _value(expression)
            if excluded:
                return False, False, 'grouping_domain_changed', '문자로 나누지 않고 각 묶음의 공통인수를 찾으세요.'
            if poly != original:
                return False, False, 'grouping_factor_error', '묶은 식을 전개해 원래 식의 항과 부호를 모두 유지했는지 확인해 보세요.'
        complete = _factored(expressions[-1], self.type_code)
        if any(_explicit_grouping(expression, self.groupings) for expression in expressions):
            resolved.add(_GROUPED)
        if complete and require_reasoning and _GROUPED not in resolved:
            return True, False, 'grouping_reasoning_required', '두 묶음에서 같은 인수가 보이는 중간 식을 적어 주세요.'
        if complete:
            return True, True, 'grouping_complete', '두 묶음의 공통인수와 인수분해한 결과를 확인했어요.'
        return True, False, 'grouping_step', self.instruction

    def help(self, verification, action):
        if action == 'answer':
            common, remaining, _ = self.groupings[0]
            answer = f'({_spelling(dict(common))})({_spelling(dict(remaining))})'
            return f'{self.instruction} 인수분해하면 {answer}이에요.'
        first = verification.get('first_error_step_id')
        row = next((row for row in verification.get('steps', ()) if row['step_id'] == first), None)
        return row['reason'] if row else self.instruction


def read_grouped_factorization(text):
    if not isinstance(text, str) or '인수분해' not in text or any(mark in text for mark in '①②③④⑤'):
        return None
    try:
        body, action, forced = _goal(_CUE.sub('', text))
        if forced or '인수분해' not in action:
            return None
        expression = _parse(body)
        poly, excluded = _value(expression)
        summands = tuple(_signed_addends(expression))
        variables = frozenset(node.a for node in _nodes(expression) if node.op == 'symbol')
        if (excluded or len(summands) != 4 or len(poly) != 4 or len(variables) != 2 or _degree(poly) != 2
                or any(len(_value(part)[0]) != 1 for _, part in summands) or _common_monomial(poly) != ((), 1)):
            return None
        terms = _frozen(poly)
        groupings = _groupings(terms)
        return GroupedFactorization(text.strip(), terms, groupings, variables) if groupings else None
    except (ArithmeticError, ValueError):
        return None


def matches_grouped_factorization_answer(problem, answer):
    try:
        checked, complete, _, _ = problem.check_step(answer, set())
        return checked and complete
    except (ArithmeticError, TypeError, ValueError):
        return False

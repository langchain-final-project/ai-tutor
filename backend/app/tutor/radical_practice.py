"""Exact arithmetic and reasoning checks for middle-school radical problems."""

import re
from dataclasses import dataclass
from fractions import Fraction
from functools import cmp_to_key
from math import isqrt

from .algebra_practice import _parse, _spelling, _value
from .algebra_practice import _simplified as _algebra_simplified
from .formula_text import MATH_SPAN, top_level_separators, unwrap_parentheses
from .geometry_exact import compact, formula_key, rational_square_root, spelling, value
from .step_verifier import MAX_TEXT

ROOTS, PRINCIPAL, COMPARE, CLASSIFY = '9101002', '9101005', '9101021', '9101026'
REWRITE, RATIONALIZE, PRODUCT, ADD = '9101040', '9101044', '9101046', '9101052'
MULTIPLY_ROOTS, SIMPLIFY_THEN_ADD = '9101039', '9101053'
SIGNED_SQUARE_ROOTS, MIXED_RADICALS = '9101012', '9101060'
ROOTS_AND_SQUARES, RADICAL_DISTRIBUTION = '9101010', '9101057'
_RADICAL_RULES = {
    ROOTS: ('제곱근 구하기', '제곱해서 주어진 수가 되는 값을 찾고 가능한 부호를 확인해요.'),
    PRINCIPAL: ('근호를 사용하지 않고 나타내기', '근호 안을 제곱으로 나타내고 √가 0 이상인 값을 나타낸다는 점을 확인해요.'),
    COMPARE: ('제곱근의 대소 비교', '먼저 부호를 보고, 양수끼리는 제곱해서 비교해요. 음수끼리는 절댓값의 크기와 순서를 확인해요.'),
    CLASSIFY: ('유리수와 무리수로 구분하기', '각 수를 정리해 정수의 비로 나타낼 수 있는지 확인해요.'),
    PRODUCT: ('근호를 포함한 식의 곱셈과 나눗셈', '근호 안과 밖을 구분하고 나눗셈은 역수의 곱으로 바꿔요.'),
    REWRITE: ('근호 안의 제곱인수 꺼내기', '근호 안에 제곱수인 인수가 있는지 확인해요.'),
    RATIONALIZE: ('분모를 유리화하기', '분모에 근호가 사라지도록 같은 수를 분자와 분모에 곱해요.'),
    ADD: ('같은 근호를 가진 항의 덧셈과 뺄셈', '근호 안의 수가 같은 항끼리 계수를 더하거나 빼요.'),
    MULTIPLY_ROOTS: ('제곱근의 곱셈', '음이 아닌 제곱근끼리 곱할 때 근호 안의 수를 곱하고 제곱인수를 찾아요.'),
    SIMPLIFY_THEN_ADD: ('근호를 정리한 뒤 덧셈과 뺄셈', '각 근호에서 제곱인수를 꺼낸 뒤, 같은 근호끼리 계수를 계산해요.'),
    SIGNED_SQUARE_ROOTS: ('부호 조건에서 제곱식의 근호 정리', '제곱근은 음이 아니므로 제곱한 식의 밑에 절댓값을 붙이고 문제의 부호 조건을 적용해 보세요.'),
    MIXED_RADICALS: ('근호를 포함한 식의 혼합 계산', '괄호와 곱셈·나눗셈을 먼저 계산하고 같은 근호의 항끼리 모아 보세요.'),
    ROOTS_AND_SQUARES: ('제곱과 제곱근이 섞인 식 계산하기', '제곱을 근호로 묶은 식은 밑의 절댓값으로 바꾸고, 근호 자체의 제곱과 구분해 보세요.'),
    RADICAL_DISTRIBUTION: ('근호가 있는 식에 분배법칙 적용하기', '괄호 안의 각 항에 같은 인수를 곱하거나 같은 수로 나눈 뒤 근호를 정리해 보세요.'),
}
RADICAL_TYPES = {code: ((3, 1, '01'), *rule) for code, rule in _RADICAL_RULES.items()}

_REAL = (1, 0)
_EXPRESSION = r'[-+\d.√π*/()^]+'
_SORT = r'(?:대소(?:관계|를|를비교)|크기비교|비교하|부등호)'
_UNITS = re.compile(r'(?:개|가지)$')
_ORDERS = {'<': (-1,), '>': (1,), '≤': (-1, 0), '≥': (0, 1), '=': (0,)}
_REPEATING = re.compile(r'([0-9]*)\.\s*([0-9]*)(?:\s*\\dot\s*\{?([0-9])\}?|\s*\\overline\{([0-9]+)\})')
_NUMBER_MARKS = str.maketrans({chr(0x2474 + index): f'({index + 1})' for index in range(20)})
_PROMPT_PART = re.compile(r'(?<![\w^\\])\(([1-9]\d?)\)(?=\s|[$\\√가-힣])')
_ASK = r'구(?:하여라|하라|하시오|하세요|해줘|해라|해)'
_ROOT_TASK = re.compile(rf'({_EXPRESSION})의(양의|음의)?제곱근을(?:모두)?{_ASK}')
_ROOT_HEADER = re.compile(rf'다음수의(양의|음의)?제곱근을(?:모두)?{_ASK}[.。:]({_EXPRESSION})')
_SQUARE_TASK = re.compile(rf'제곱하면({_EXPRESSION})이되는(?:두수|수)(?:를)?(?:모두)?{_ASK}')
_PRODUCT_GOAL = re.compile(r'제곱근의곱셈(?:으로|을이용하(?:여|고)|을써서)')
_SIMPLIFY_SUM_GOAL = re.compile(r'근호(?:안(?:의수)?을|를)?(?:정리|간단히)한(?:뒤|다음)')
_SQUARED_RADICAL = re.compile(
    r'√\((?:\d+(?:\.\d+)?|\([+-]?[\d./]+\))\^2\)|\([+-]?√(?:\([^√()]+\)|\d+)\)\^2'
)
_NUMERIC_RADICAL = re.compile(rf'{_SQUARED_RADICAL.pattern}|√(?:\([^√()]+\)|\d+)')
_SIGNED_MONOMIAL_TASK = re.compile(
    r'(?:다음조건(?:에서|일때),?)?([a-z][<>]0(?:,[a-z][<>]0)*)(?:일때|이면),?'
    r'(?:(?:다음(?:식을|을)?|식을)간단히하(?:여라|시오|세요)[.:：]?(.+)'
    r'|(.+?)(?:을|를)(?:간단히하(?:여라|시오|세요)|근호(?:를)?없애어(?:나타내(?:어라|시오|세요)|써라)))'
)


def has_numbered_practice_parts(text):
    markers = [int(value) for value in _PROMPT_PART.findall(text.translate(_NUMBER_MARKS))]
    return len(markers) >= 2 and markers == list(range(1, len(markers) + 1))


def _normal(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Radical text too long')

    def repeating(match):
        whole, leading, dotted, barred = match.groups()
        repeat = dotted or barred
        base = Fraction(int((whole or '0') + leading), 10 ** len(leading))
        return f'({base + Fraction(int(repeat), 10 ** len(leading) * (10 ** len(repeat) - 1))})'

    text = _REPEATING.sub(repeating, text)
    text = text.replace(r'\left|', '|').replace(r'\right|', '|')
    text = text.replace('﹣', '-').replace('－', '-').replace('−', '-').replace('–', '-')
    text = text.replace('÷', '/').replace('∓', '±').replace(r'\pm', '±').replace(r'\mp', '±')
    text = text.replace(r'\leq', '≤').replace(r'\geq', '≥').replace(r'\le', '≤').replace(r'\ge', '≥')
    text = re.sub(r'\\begin\{(?:array|aligned)\}(?:\{[lcr]+\})?|\\end\{(?:array|aligned)\}|\\\\', '', text)
    # OCR 구분자만 정리하고 제곱근 안의 괄호는 보존한다.
    text = text.replace('[', '(').replace(']', ')') if '\\[' not in text else text
    return compact(text).replace('&', '').strip('.。?!:：')


def _parts(text):
    """Split a formula list or equality at top level."""
    start = 0
    result = []
    for index in top_level_separators(text, ',=<>≤≥', balanced=True):
        result.append((text[start:index], text[index]))
        start = index + 1
    return (*result, (text[start:], ''))


def _key(exact):
    return tuple(sorted(exact.items()))


def _same_presentation(expression):
    expression = re.sub(r'\((\d+(?:\.\d+)?)\)', r'\1', expression)
    expression = re.sub(r'\((√\d+(?:\.\d+)?)\)', r'\1', expression)
    return unwrap_parentheses(expression)


def _reduced_terms(source, work):
    """Recognize extraction of square factors without an explicit equals sign."""
    if not re.fullmatch(r'[+-]?√\d+(?:[+-]√\d+)+', source):
        return False
    reduced = _NUMERIC_RADICAL.sub(lambda m: spelling(value(m[0])), source)
    return reduced != source and work == reduced


def _number_list(text):
    text = re.sub(r'또는|이거나|혹은', ',', text)
    result = []
    for piece, mark in _parts(text):
        if not piece or mark not in (',', ''):
            raise ValueError('Expected a list of values')
        if piece.startswith('±'):
            result.extend([value(piece[1:]), value('-(' + piece[1:] + ')')])
        else:
            result.append(value(piece))
    if not result or len(result) > 20:
        raise ValueError('Invalid number list')
    return tuple(result)


def _compare(left, right):
    diff = dict(left)
    for name, coefficient in right.items():
        diff[name] = diff.get(name, Fraction(0)) - coefficient
    diff = {key: coefficient for key, coefficient in diff.items() if coefficient}
    if not diff:
        return 0
    if any(power for _, power in diff):
        raise ValueError('Cannot compare expressions with π')
    # Rational intervals bound every √n. Increase precision only when signs overlap.
    for scale in (10 ** 4, 10 ** 8, 10 ** 16, 10 ** 24, 10 ** 40):
        low = high = Fraction(0)
        for (base, _), coefficient in diff.items():
            bound = Fraction(isqrt(base * scale * scale), scale)
            width = Fraction(0 if base == 1 else 1, scale)
            low += coefficient * (bound if coefficient > 0 else bound + width)
            high += coefficient * (bound + width if coefficient > 0 else bound)
        if low > 0:
            return 1
        if high < 0:
            return -1
    raise ValueError('Values are too close to order safely')


def _related(left, sign, right):
    return _compare(left, right) in _ORDERS[sign]


def _arguments(text):
    spans = [next(part for part in match.groups() if part is not None) for match in MATH_SPAN.finditer(text)]
    return tuple(_normal(span) for span in spans)


def _after_task(prompt):
    separated = re.split(r'[.。:：](?=[-\d$\\√(π])', prompt, maxsplit=1)
    return separated[1] if len(separated) == 2 else ''


def _series_operands(prompt, spans):
    series = ','.join(spans) if spans else _after_task(prompt)
    return tuple(piece for piece, mark in _parts(series) if mark in (',', '')) if series else ()


def _simplified(expression):
    # Structural check: no arithmetic remains inside a radical or next to a denominator.
    pieces = re.findall(r'√(?:\(([^()]*)\)|(\d+))', expression)
    if expression.count('√') != len(pieces):
        return False
    for paren, number in pieces:
        radicand = paren or number
        if not radicand.isdecimal() or int(radicand) < 2:
            return False
        if tuple(value('√' + radicand)) != ((int(radicand), 0),):
            return False
    simplified_terms = []
    start = 0
    expression = expression.lstrip('+')
    for index in top_level_separators(expression, '+-'):
        if index and expression[index - 1] not in '+-*/':
            simplified_terms.append(expression[start:index])
            start = index
    simplified_terms.append(expression[start:])
    keys = [tuple(value(term)) for term in simplified_terms]
    if len(keys) > 1 and (any(len(term) != 1 for term in keys) or len(set(keys)) != len(keys)):
        return False
    return not re.search(r'(?:/[^+\-]*√|\*|\^)', expression)


def _operands(expression):
    """Identify the operations in the original presentation, outside radical arguments."""
    flat = re.sub(r'√(?:\([^()]*\)|[0-9]+)', 'R', expression)
    return tuple(mark for mark in ('+', '-', '*', '/') if mark in flat[1:])


def _main_operations(expression):
    expression = unwrap_parentheses(expression)
    return {expression[index] for index in top_level_separators(expression, '+-*/', balanced=True)
            if index and expression[index - 1] not in '+-*/'}


def _mixes_operations(key):
    if not key or key[0] in {'root', 'num', 'name'}:
        return False
    kind, *children = key
    if kind in {'add', 'Sub'}:
        return any(_has_radical_product(child) or _mixes_operations(child) for child in children)
    if kind in {'mul', 'Div'} and any(child[0] in {'add', 'Sub'} for child in children):
        return True
    return any(_mixes_operations(child) for child in children)


def _has_radical_product(key):
    kind, *children = key
    if kind == 'mul':
        return sum(child[0] != 'num' for child in children) > 1
    if kind == 'Div':
        return children[1][0] != 'num'
    return kind not in {'root', 'num', 'name'} and any(map(_has_radical_product, children))


def _one_sided_distribution(key):
    if not key:
        return False
    kind, *operands = key
    sum_kinds = {'add', 'Sub'}
    if kind == 'Div':
        return operands[0][0] in sum_kinds and operands[1][0] == 'root'
    return kind == 'mul' and sum(operand[0] in sum_kinds for operand in operands) == 1


def _arithmetic_type(expression, exact):
    operations = _operands(expression)
    if expression.count('√') < 2:
        if len(exact) <= 1:
            return PRINCIPAL if all(term == _REAL for term in exact) else REWRITE
    else:
        form = formula_key(expression)
        if _one_sided_distribution(form):
            return RADICAL_DISTRIBUTION
        if _SQUARED_RADICAL.search(expression) and {'+', '-'} & _main_operations(expression) and not exact.keys() - {_REAL}:
            return ROOTS_AND_SQUARES
        if any(mark in operations for mark in '+-'):
            return MIXED_RADICALS if _mixes_operations(form) else ADD
        if any(mark in operations for mark in '*/') or ')' in expression:
            return PRODUCT
    return None


def _read_arithmetic(prompt, spans):
    if _PRODUCT_GOAL.search(prompt):
        code = MULTIPLY_ROOTS
    elif _SIMPLIFY_SUM_GOAL.search(prompt):
        code = SIMPLIFY_THEN_ADD
    elif '유리화' in prompt:
        code = RATIONALIZE
    elif re.search(r'근호를(?:사용하지않고|없애)', prompt):
        code = PRINCIPAL
    elif re.search(r'a(?:√|루트)(?:b|\(b\))(?:의)?꼴|근호안을간단히', prompt, re.I):
        code = REWRITE
    else:
        code = None
    expand = '전개' in prompt
    if not code and not (expand or re.search(r'간단히|계산|값', prompt)):
        return None
    numeric_spans = tuple(span for span in spans if re.fullmatch(_EXPRESSION, span))
    expression = numeric_spans[0] if len(numeric_spans) == 1 else _after_task(prompt) if not spans else None
    if not expression:
        match = re.search(rf'(?P<expression>{_EXPRESSION})(?:의값|을간단히|를간단히|을계산|를계산|을근호|를근호)', prompt)
        expression = match['expression'] if match else None
    if not expression or '√' not in expression:
        return None
    exact = value(expression)
    if code == MULTIPLY_ROOTS:
        operations = _main_operations(expression)
        implicit_product = not operations and re.search(r'(?:\d|\))(?:√|\()', expression)
        if expression.count('√') < 2 or not (operations == {'*'} or implicit_product):
            return None
    if code == SIMPLIFY_THEN_ADD and (expression.count('√') < 2 or not {'+', '-'} & _main_operations(expression)):
        return None
    code = code or _arithmetic_type(expression, exact)
    if code is None or expand and code != RADICAL_DISTRIBUTION:
        return None
    if code == REWRITE and (len(exact) != 1 or next(iter(exact)) == _REAL):
        return None
    if code == PRINCIPAL and any(term != _REAL for term in exact):
        return None
    return code, expression, exact


def _signed_polynomial(text, signs):
    polynomial, excluded = _value(_parse(text))
    if excluded - signs.keys() or any(name not in signs for term in polynomial for name, _ in term):
        raise ValueError('A variable is missing a sign condition')
    return polynomial


def _nonnegative_monomial(text, signs, *, root=False):
    polynomial = _signed_polynomial(text, signs)
    if not polynomial:
        return '(0)'
    if len(polynomial) != 1:
        raise ValueError('Expected a signed monomial')
    ((term, coefficient),) = polynomial.items()
    if root:
        if coefficient < 0 or any(power % 2 for _, power in term):
            raise ValueError('Expected a monomial square')
        coefficient = rational_square_root(coefficient)
        if coefficient is None:
            raise ValueError('Expected a rational square coefficient')
        term = tuple((name, power // 2) for name, power in term)
    coefficient = abs(coefficient)
    if sum(power for name, power in term if signs[name] < 0) % 2:
        coefficient = -coefficient
    return '(' + _spelling({term: coefficient}) + ')'


def _radicands(text):
    start = 0
    while (marker := text.find('√', start)) != -1:
        first = marker + 1
        if text[first:first + 1] != '(':
            raise ValueError('Use parentheses around the radicand')
        depth, end = 1, first + 1
        while depth and end < len(text):
            depth += (text[end] == '(') - (text[end] == ')')
            end += 1
        if depth:
            raise ValueError('Unbalanced radical')
        yield marker, end, text[first + 1:end - 1]
        start = end


def _rewrite_signed(text, signs):
    for start, end, radicand in reversed(tuple(_radicands(text))):
        text = text[:start] + _nonnegative_monomial(radicand, signs, root=True) + text[end:]
    return re.sub(r'\|([^|]+)\|', lambda part: _nonnegative_monomial(part[1], signs), text)


@dataclass(frozen=True)
class SignedSquareRootPractice:
    source_text: str
    expression: str
    signs: tuple
    type_code = SIGNED_SQUARE_ROOTS
    unreadable_step = '문제에 나온 문자만 사용하고 근호 안의 식은 √( )로 묶어 주세요.'

    @property
    def key(self):
        return self.type_code, _same_presentation(self.expression), self.signs

    @property
    def instruction(self):
        return _RADICAL_RULES[self.type_code][1]

    def is_work(self, text):
        return bool(re.search(r'[a-z0-9√|]|\\sqrt', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = re.sub(r'^(?:정답|답|∴)(?:은)?[:：=]?', '', _normal(text)).lstrip('=')
        parts = work.split('=')
        if len(parts) > 8 or any(not part for part in parts):
            raise ValueError('Invalid radical calculation')
        signs = dict(self.signs)
        source_roots = {
            tuple(sorted(_signed_polynomial(radicand, signs).items())): self.expression[start:end]
            for start, end, radicand in _radicands(self.expression)
        }
        first, last = parts[0], parts[-1]
        focused = None
        first_form = _same_presentation(first)
        original_form = _same_presentation(self.expression)
        first_expression = unwrap_parentheses(first)
        first_radicals = tuple(_radicands(first_expression))
        if first_form != original_form and len(first_radicals) == 1:
            start, end, radicand = first_radicals[0]
            if (start, end) == (0, len(first_expression)):
                key = tuple(sorted(_signed_polynomial(radicand, signs).items()))
                if key in source_roots:
                    focused = key
        goal = source_roots[focused] if focused is not None else self.expression
        expected = _signed_polynomial(_rewrite_signed(goal, signs), signs)
        if any(_signed_polynomial(_rewrite_signed(part, signs), signs) != expected for part in parts):
            return False, False, 'radical_sign_condition', (
                '제곱근은 음이 아니에요. 절댓값을 없앨 때 문제에서 주어진 문자의 부호를 확인해 보세요.'
            )
        if focused is not None:
            if len(parts) > 1 and '√' not in last:
                resolved.add(('signed_root', focused))
            return True, False, 'radical_signed_term', '이 항의 부호가 맞아요. 같은 방법으로 나머지 항도 정리해 보세요.'
        if len(parts) > 1 and first_form == original_form and '√' not in last:
            resolved.add('signed_root_work')
        if '√' in last or '|' in last or not _algebra_simplified(_parse(last), SIGNED_SQUARE_ROOTS):
            return True, False, 'radical_not_simplified', self.instruction
        if require_reasoning and 'signed_root_work' not in resolved and not all(
            ('signed_root', key) in resolved for key in source_roots
        ):
            return True, False, 'radical_reasoning_required', '근호를 절댓값으로 바꾸거나 각 항에 부호 조건을 적용하는 식을 적어 주세요.'
        return True, True, 'radical_simplified', '주어진 부호 조건에 맞게 근호를 정리했어요.'

    def help(self, verification, action):
        if action == 'answer':
            signs = dict(self.signs)
            return _spelling(_signed_polynomial(_rewrite_signed(self.expression, signs), signs)) + '예요.'
        return self.instruction


@dataclass(frozen=True)
class RadicalPractice:
    source_text: str
    type_code: str
    expression: str
    operands: tuple[str, ...]
    exact: tuple

    @property
    def instruction(self):
        return _RADICAL_RULES[self.type_code][1]

    unreadable_step = '식을 한 줄씩 적어 주세요. 근호 안의 식은 √( )로 묶고, 제곱근이 둘이면 쉼표로 나눌 수 있어요.'

    @property
    def key(self):
        if self.type_code == ROOTS:
            return self.type_code, _key(value(self.expression)), self.exact
        if self.type_code in {COMPARE, CLASSIFY}:
            return self.type_code, self.expression, tuple(sorted(self.exact))
        kind = self.type_code
        if kind in {MULTIPLY_ROOTS, SIMPLIFY_THEN_ADD, MIXED_RADICALS}:
            kind = _arithmetic_type(self.expression, dict(self.exact)) or kind
        return kind, _same_presentation(self.expression)

    def is_work(self, text):
        return bool(re.search(r'√|\\sqrt|[0-9]|유리수|무리수', text))

    def _check_roots(self, text, resolved, require_reasoning):
        for label in ('제곱근=', 'x=', '두제곱근='):
            if text.startswith(label) and '^2' not in text:
                text = text.removeprefix(label)
        if text.startswith(('x^2=', 'y^2=')):
            pieces = text.split('=')
            correct = len(pieces) <= 6 and all(value(part) == value(self.expression) for part in pieces[1:])
            if correct:
                resolved.add('root_setup')
            return correct, False, 'radical_root_setup', '제곱한 값이 문제에 주어진 수와 같아야 해요.'
        if '=' in text:
            sides = text.split('=')
            given = value(self.expression)
            if len(sides) <= 6 and all(value(side) == given for side in sides) and '^2' in sides[0]:
                resolved.add('root_setup')
                return True, False, 'radical_root_setup', '제곱으로 제곱근을 확인했어요.'
            return False, False, 'radical_wrong_square', '제곱해서 주어진 수가 되는지 확인해 보세요.'
        listed = frozenset(map(_key, _number_list(text)))
        expected = frozenset(self.exact)
        if listed and listed < expected:
            return True, False, 'radical_both_signs', '제곱해서 같은 수가 되는 다른 부호도 확인해 보세요.'
        if listed != expected:
            return False, False, 'radical_wrong_root', '각 수를 제곱해 문제에 주어진 수가 되는지 확인해 보세요.'
        if require_reasoning and 'root_setup' not in resolved:
            return True, False, 'radical_reasoning_required', '답의 부호는 맞아요. 후보를 제곱하는 식을 적어 주세요.'
        return True, True, 'radical_root_set', '제곱근을 모두 찾았어요.'

    def _check_comparison(self, text, resolved, require_reasoning):
        parts = _parts(text)
        expected = tuple(self.exact)
        if self.expression in ('ascending', 'descending') and all(mark in (',', '') for _, mark in parts):
            actual = tuple(_key(item) for item in _number_list(text))
            ordered = tuple(sorted(expected, key=cmp_to_key(lambda left, right: _compare(dict(left), dict(right))),
                                   reverse=self.expression == 'descending'))
            if actual != ordered:
                return False, False, 'radical_wrong_order', '각 수의 부호를 확인하고, 같은 부호 안에서는 크기를 비교해 보세요.'
            if require_reasoning and 'radical_order_step' not in resolved:
                return True, False, 'radical_reasoning_required', '순서가 맞아요. 비교에 사용한 부등식을 하나 이상 적어 주세요.'
            return True, True, 'radical_order', '요구한 순서로 수를 나열했어요.'
        if len(parts) == 3 and len(expected) == 2:
            (left, low), (middle, high), (right, _) = parts
            first, middle_value, second = map(value, (left, middle, right))
            actual = _key(first), _key(second)
            if not middle_value and actual in (expected, expected[::-1]):
                if low == high and low in '<>' and _related(first, low, {}) and _related({}, high, second):
                    return True, True, 'radical_order', '0을 기준으로 두 수의 부호와 대소 관계를 확인했어요.'
                return False, False, 'radical_wrong_order', '0을 기준으로 수가 어느 쪽에 있는지 확인해 보세요.'
        if len(parts) != 2 or parts[0][1] not in _ORDERS:
            raise ValueError('Expected a comparison')
        left, mark = parts[0]
        right = parts[1][0]
        first, second = value(left), value(right)
        if not _related(first, mark, second):
            return False, False, 'radical_wrong_order', '수의 부호를 보고, 제곱으로 비교할 때 음수의 순서를 확인해 보세요.'
        actual = _key(first), _key(second)
        same_operands = actual in (expected, expected[::-1])
        if self.expression and all(item in expected for item in actual) and actual[0] != actual[1]:
            if any(any(term != _REAL for term, _ in item) for item in actual):
                resolved.add('radical_order_step')
            return True, False, 'radical_partial_order', '나열할 때 비교한 두 수의 크기를 확인했어요.'
        square_pair = tuple(_key(value(f'({operand})^2')) for operand in self.operands)
        if actual in (square_pair, square_pair[::-1]) and not same_operands:
            signs = {_compare(dict(item), {}) for item in expected}
            if signs == {-1, 1}:
                return False, False, 'radical_order_with_signs', '부호가 서로 다른 두 수는 0을 기준으로 비교해 보세요.'
            resolved.add('radical_order_step')
            return True, False, 'radical_squared_order', '주어진 수의 크기를 제곱으로 비교했어요.'
        sign_operands = ((actual[0] in expected and not second) or (actual[1] in expected and not first))
        if sign_operands and not same_operands:
            known = actual[0] if not second else actual[1]
            resolved.add(('radical_sign', known))
            signs = {_compare(dict(item), {}) for item in expected}
            if signs == {-1, 1} and all(('radical_sign', item) in resolved for item in expected):
                resolved.add('radical_order_step')
            return True, False, 'radical_sign', '0을 기준으로 주어진 수의 부호를 확인했어요.'
        if not same_operands:
            return False, False, 'radical_wrong_comparison', '문제의 두 수를 비교하는 부등호를 적어 주세요.'
        if mark not in '<>=' or _compare(first, second) == 0 and mark != '=':
            return True, False, 'radical_not_strict', '크기가 같은지, 어느 쪽이 더 큰지 정확한 기호로 나타내 주세요.'
        if require_reasoning and 'radical_order_step' not in resolved:
            return True, False, 'radical_reasoning_required', '제곱한 수의 비교 또는 0을 기준으로 한 부호 비교를 먼저 적어 주세요.'
        return True, True, 'radical_order', '두 값의 대소 관계를 확인했어요.'

    def _check_classification(self, text, resolved, require_reasoning):
        if self.expression == 'range':
            lo, hi = map(int, self.operands)
            squares = tuple(n * n for n in range(isqrt(lo - 1) + 1, isqrt(hi) + 1))
            total = hi - lo + 1
            if text.startswith(('제곱수:', '제곱수=')):
                listed = text[4:]
                if not re.fullmatch(r'\d+(?:,\d+)*', listed):
                    raise ValueError('Expected a comma-separated list of squares')
                actual = {int(item) for item in listed.split(',')}
                if actual != set(squares):
                    return False, False, 'radical_wrong_square_list', '범위 안의 완전제곱수를 빠짐없이 확인해 보세요.'
                resolved.add('제곱수')
                return True, False, 'radical_square_list', '범위 안의 완전제곱수를 확인했어요.'
            text = _UNITS.sub('', text)
            pieces = text.split('=')
            if any(value(piece) != value(str(total - len(squares))) for piece in pieces):
                return False, False, 'radical_wrong_count', '전체에서 제곱근이 유리수인 경우를 빼 보세요.'
            if pieces[0] == f'{total}-{len(squares)}':
                resolved.add('제곱수')
            if require_reasoning and '제곱수' not in resolved:
                return True, False, 'radical_reasoning_required', '어떤 완전제곱수를 제외했는지 적어 주세요.'
            return True, True, 'radical_classification', '범위에서 완전제곱수를 제외해 개수를 구했어요.'
        original = set(self.exact)
        irrational = {key for key in original if any(term != _REAL for term, _ in key)}
        rational = original - irrational
        goal = self.expression
        # 분류한 원소를 먼저 쓰고, 필요한 경우 다음 줄에서 개수를 적을 수 있다.
        labelled = re.findall(r'(무리수|유리수)(?:인것은|는|:|=)([^:]+?)(?=무리수|유리수|$)', text)
        if labelled:
            for label, values in labelled:
                intended = irrational if label == '무리수' else rational
                numbers = values.strip(',;')
                if numbers in ('없음', '없다'):
                    actual = set()
                elif numbers.endswith(('개', '가지')):
                    return self._check_classification(numbers, resolved, require_reasoning)
                else:
                    actual = {_key(item) for item in _number_list(numbers)}
                if not actual <= intended:
                    return False, False, 'radical_wrong_classification', '근호를 정리한 값이 정수의 비가 되는지 확인해 보세요.'
                if actual == intended:
                    resolved.add(label)
            if goal == 'groups' and {'유리수', '무리수'} <= resolved:
                return True, True, 'radical_classification', '유리수와 무리수를 구분했어요.'
            return True, False, 'radical_classified_values', '분류할 수를 빠짐없이 확인해 주세요.'
        if goal == 'groups':
            raise ValueError('Expected named groups')
        count = len(irrational if goal == 'irrational_count' else rational)
        if value(_UNITS.sub('', text)) != value(str(count)):
            return False, False, 'radical_wrong_count', '각 수를 정리한 뒤 해당되는 것만 세어 보세요.'
        required_label = '무리수' if goal == 'irrational_count' else '유리수'
        if require_reasoning and required_label not in resolved:
            return True, False, 'radical_reasoning_required', f'개수는 맞아요. 어떤 수를 {required_label}로 세었는지 적어 주세요.'
        return True, True, 'radical_classification', '분류한 수의 개수를 확인했어요.'

    def _check_arithmetic(self, text, resolved, require_reasoning):
        text = text.lstrip('=').removeprefix('값=')
        parts = text.split('=')
        if len(parts) > 8 or any(not part for part in parts):
            raise ValueError('Invalid radical calculation')
        if '±' in text:
            return False, False, 'radical_principal_sign', '근호가 나타내는 값과 앞에 적힌 부호를 확인하고 한 값으로 나타내세요.'
        computed = tuple(map(value, parts))
        first_form, last_form = _same_presentation(parts[0]), _same_presentation(parts[-1])
        original_form = _same_presentation(self.expression)
        starts_at_problem = first_form == original_form
        if self.type_code == ROOTS_AND_SQUARES:
            radicals = {_same_presentation(match[0]) for match in _NUMERIC_RADICAL.finditer(self.expression)}
            if len(parts) > 1 and first_form in radicals:
                if any(result != computed[0] for result in computed[1:]):
                    return False, False, 'radical_value_changed', '이 항의 근호 값이나 제곱을 다시 확인해 보세요.'
                if last_form == spelling(computed[0]):
                    resolved.add(('radical_term', first_form))
                return True, False, 'radical_term', '이 항을 확인했어요. 같은 방법으로 다른 항도 정리해 보세요.'

            def replace_proven_term(match):
                if ('radical_term', _same_presentation(match[0])) in resolved:
                    return f'({spelling(value(match[0]))})'
                return match[0]

            reduced = _NUMERIC_RADICAL.sub(replace_proven_term, self.expression)
            if reduced != self.expression and (reduced_form := formula_key(reduced)) is not None:
                starts_at_problem |= formula_key(parts[0]) == reduced_form

        exact = dict(self.exact)
        if any(result != exact for result in computed):
            return False, False, 'radical_value_changed', '이 줄에서 부호·근호·계산 순서를 확인해 보세요.'
        # Include a real change anchored in this problem before crediting an independent result.
        progress = first_form != last_form
        if self.type_code in {MIXED_RADICALS, ROOTS_AND_SQUARES, RADICAL_DISTRIBUTION}:
            first_key = formula_key(parts[0], identities=True)
            last_key = formula_key(parts[-1], identities=True)
            progress = first_key is not None and last_key is not None and first_key != last_key
        if ((len(parts) > 1 and progress and (starts_at_problem or first_form in resolved))
                or _reduced_terms(original_form, first_form)):
            resolved.add('radical_arithmetic')
        if starts_at_problem or 'radical_arithmetic' in resolved:
            resolved.add(last_form)
        final = parts[-1]
        if last_form == original_form or self.type_code == PRINCIPAL and '√' in final:
            return True, False, 'radical_not_simplified', '값은 맞아요. 요청한 형태까지 계산해 보세요.'
        if self.type_code == RATIONALIZE and re.search(r'/(?:\([^()]*√|[^+\-]*√)', final):
            return True, False, 'radical_denominator', '분모에 근호가 남아 있어요.'
        if not _simplified(final):
            return True, False, 'radical_not_simplified', '근호 안의 제곱인수와 남은 계산을 정리해 보세요.'
        if require_reasoning and 'radical_arithmetic' not in resolved:
            return True, False, 'radical_reasoning_required', '같은 값인 건 확인했어요. 문제의 식을 어떻게 바꿨는지 등식으로 적어 주세요.'
        return True, True, 'radical_simplified', '원래 식과 값이 같고 요청한 형태로 정리했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = re.sub(r'^(?:정답|답|∴)(?:은)?[:：=]?', '', _normal(text))
        if self.type_code == ROOTS:
            return self._check_roots(work, resolved, require_reasoning)
        if self.type_code == COMPARE:
            return self._check_comparison(work, resolved, require_reasoning)
        if self.type_code == CLASSIFY:
            return self._check_classification(work, resolved, require_reasoning)
        return self._check_arithmetic(work, resolved, require_reasoning)

    def _root_help(self, action):
        if not self.exact[0]:
            if action == 'scaffold':
                return '어떤 수를 두 번 곱해 0이 되려면 그 수가 어떤 값이어야 할까요?'
            return '0²=0이고, 0이 아닌 수를 제곱하면 항상 양수예요. 따라서 0의 제곱근은 0 하나예요.'

        ((radicand, _), coefficient), = self.exact[0]
        factor = abs(coefficient)
        given = str(factor**2 * radicand)
        magnitude = spelling({(radicand, 0): factor})
        both = len(self.exact) == 2
        sign = '음의' if coefficient < 0 else '양의'
        if action == 'scaffold':
            setup = f'제곱근을 x라고 하면 x²={given}입니다. '
            if factor.denominator == 1 and factor > 1 and radicand > 1:
                setup += f'{given}={factor**2}×{radicand}에서 제곱인수를 근호 밖으로 꺼내 보세요. '
            return setup + ('부호를 바꿔도 제곱한 값은 같을까요?' if both else f'{sign} 값만 골라 보세요.')

        if radicand == 1 or factor == 1:
            proof = f'({magnitude})²={given}입니다.'
        else:
            square = str(factor**2) if factor.denominator == 1 else f'({factor})²'
            proof = f'제곱인수를 분리하면 {given}={square}×{radicand}이므로 √({given})={magnitude}입니다.'
        if both:
            return f'{proof} 부호만 다른 두 수를 제곱하면 값이 같으므로 제곱근은 ±{magnitude}입니다.'
        return f'{proof} 문제에서 {sign} 값만 구하므로 {sign} 제곱근은 {spelling(dict(self.exact[0]))}입니다.'

    def help(self, verification, action):
        if self.type_code == ROOTS and action in {'answer', 'scaffold'}:
            return self._root_help(action)
        if action == 'answer':
            if self.type_code == COMPARE:
                if self.expression:
                    ordered = sorted(self.exact, key=cmp_to_key(lambda left, right: _compare(dict(left), dict(right))),
                                     reverse=self.expression == 'descending')
                    return ', '.join(spelling(dict(item)) for item in ordered) + ' 순서예요.'
                order = _compare(*map(dict, self.exact))
                return self.operands[0] + {-1: '<', 0: '=', 1: '>'}[order] + self.operands[1] + '예요.'
            if self.type_code == CLASSIFY:
                if self.expression == 'range':
                    lo, hi = map(int, self.operands)
                    return f'{hi - lo + 1 - isqrt(hi) + isqrt(lo - 1)}개예요.'
                groups = {'유리수': [], '무리수': []}
                for piece, exact in zip(self.operands, self.exact):
                    groups['무리수' if any(term != _REAL for term, _ in exact) else '유리수'].append(piece)
                return ' / '.join(label + ': ' + (', '.join(items) or '없음') for label, items in groups.items())
            return spelling(dict(self.exact)) + '예요.'
        return self.instruction


def read_radical_practice(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or not re.search(r'근호|제곱근|무리수|√|\\sqrt|루트|제곱하면', text):
        return None
    try:
        if has_numbered_practice_parts(text):
            return None
        spans = _arguments(text)
        prompt = _normal(text)
        if re.search(r'다음(?:그림|표)|수직선', prompt):
            return None
        if signed := _SIGNED_MONOMIAL_TASK.fullmatch(prompt):
            body = signed[2] or signed[3]
            signs = {condition[0]: -1 if condition[1] == '<' else 1 for condition in signed[1].split(',')}
            if '√(' in body and len(signs) == signed[1].count(',') + 1:
                _signed_polynomial(_rewrite_signed(body, signs), signs)
                return SignedSquareRootPractice(text, body, tuple(sorted(signs.items())))
        requested_root = _ROOT_TASK.fullmatch(prompt)
        root_header = _ROOT_HEADER.fullmatch(prompt)
        square = _SQUARE_TASK.fullmatch(prompt)
        if requested_root or root_header or square:
            if root_header:
                sign, number = root_header.groups()
            else:
                number = (requested_root or square)[1]
                sign = requested_root[2] if requested_root else None
            radicand = value(number)
            root = value(f'√({number})')
            if any(term != _REAL for term in radicand) or not root and sign:
                return None
            roots = set()
            if sign != '음의':
                roots.add(_key(root))
            if sign != '양의':
                roots.add(_key({term: -coefficient for term, coefficient in root.items()}))
            return RadicalPractice(text, ROOTS, number, (), tuple(sorted(roots)))
        ordering = ('ascending' if re.search(r'작은(?:수|것)부터', prompt) else
                    'descending' if re.search(r'큰(?:수|것)부터', prompt) else '')
        if (re.search(_SORT, prompt) or ordering and '나열' in prompt) and (operands := _series_operands(prompt, spans)):
            if (len(operands) == 2 or ordering and 3 <= len(operands) <= 10) and any('√' in operand for operand in operands):
                exact = tuple(_key(value(operand)) for operand in operands)
                if len(exact) == 2:
                    _compare(*map(dict, exact))
                return RadicalPractice(text, COMPARE, ordering, operands, exact)
        if re.fullmatch(rf'두자리의자연수([xn])에대하여[,]?√(?:\(\1\)|\1)가무리수가되는\1의개수를{_ASK}', prompt):
            return RadicalPractice(text, CLASSIFY, 'range', ('10', '99'), (10, 99))
        if range_request := re.fullmatch(
                r'두수(\d{1,2})(?:와|과)(\d{1,2})사이에있는수중(?:에서)?√(?:\([xn]\)|[xn])'
                r'의꼴로나타낼수있는무리수의개수를구(?:하여라|하라|하세요)(?:\.?\(단,?[xn]는자연수\))?', prompt):
            start, end = map(int, range_request.groups())
            if start >= 0 and end > start and start * start + 1 < end * end:
                lo, hi = start * start + 1, end * end - 1
                return RadicalPractice(text, CLASSIFY, 'range', (str(lo), str(hi)), (lo, hi))
        if ('무리수' in prompt and re.search(r'개수|몇개|구분|분류', prompt)
                and (operands := _series_operands(prompt, spans))):
            if 2 <= len(operands) <= 15:
                exact = tuple(_key(value(operand)) for operand in operands)
                goal = 'groups' if re.search(r'구분|분류', prompt) else 'irrational_count'
                if len(set(exact)) == len(exact):
                    return RadicalPractice(text, CLASSIFY, goal, operands, exact)
        if arithmetic := _read_arithmetic(prompt, spans):
            code, expression, exact = arithmetic
            return RadicalPractice(text, code, expression, (), _key(exact))
    except (ValueError, ArithmeticError, TypeError, SyntaxError):
        return None
    return None


def matches_radical_answer(problem, answer):
    candidates = [answer]
    if first := MATH_SPAN.match(answer.lstrip()):
        rest = answer.lstrip()[first.end():].lstrip()
        if not re.match(r'(?:또는|이거나|혹은|,)', rest):
            candidates.append(next(group for group in first.groups() if group is not None))
    for candidate in candidates:
        try:
            if problem.check_step(candidate, set())[:2] == (True, True):
                return True
        except (ValueError, ArithmeticError, TypeError):
            pass
    return False

"""Bounded exact arithmetic for geometry steps with radicals and π."""

import ast
from fractions import Fraction
from math import gcd, isqrt
import re

from .formula_text import split_top_level, unwrap_parentheses
from .step_verifier import MAX_TEXT, normalize_math_text


_ONE = (1, 0)
_UNIT = re.compile(r'(?:mm|cm|km|m|㎜|㎝|㎞|°|도)(?:\^?[23]|[²³])?(?=$|[=+*/^)<>;,.-])')
_NAME = re.compile(r'(?:sin|cos|tan)(?:[A-Z]|\d{1,3}°?)|∠(?:[A-Z]{1,3}|[xy])|호[A-Z]{2}|[A-Z]{2}|[xyπ]')
_TOKEN = re.compile(rf'(?:{_NAME.pattern}|\d{{1,9}}(?:\.\d{{1,9}})?|\.\d{{1,9}}|[√()*/+^-])')
_LENGTH_NAMES = {
    '㎜': 'mm', '㎝': 'cm', '㎞': 'km', '밀리미터': 'mm',
    '센티미터': 'cm', '미터': 'm', '킬로미터': 'km',
}
_WRITTEN_UNIT = re.compile(r'(?<=[\dπ)])(mm|cm|dm|km|m|㎜|㎝|㎞|°|도)(?:\^?([23]))?$')


def length_unit(unit):
    return _LENGTH_NAMES.get(unit, unit)


def written_unit(text):
    """Read the unit on a numeric result rather than a unit inside a formula."""
    suffix = _WRITTEN_UNIT.search(text)
    if suffix and re.fullmatch(r'[\d.+*/()\-√π^]+', text[:suffix.start()]):
        return ('angle', 1) if suffix[1] in {'°', '도'} else ('length', int(suffix[2] or '1'))
    return None


def _term_dimension(term):
    """Combine the powers of explicit factors. Never assume a missing length."""
    term = unwrap_parentheses(term)
    factors = re.split(r'([*/])', term)
    power = 0
    for index in range(0, len(factors), 2):
        value = unwrap_parentheses(factors[index])
        if re.fullmatch(r'[\d.π]+', value):
            continue
        factor = written_unit(value)
        if not factor or factor[0] != 'length':
            raise ValueError('Unsupported compound measurement')
        power += -factor[1] if index and factors[index - 1] == '/' else factor[1]
    if power <= 0:
        raise ValueError('Expected a length, area or volume')
    return power


def inconsistent_dimensions(parts, dimensions, *, expected=None):
    """Compare standalone quantities and scalar units in an equality chain.

    0 denotes an angle and 1–3 denote length, area and volume. The units
    inside products and ratios belong to their operands, not the result.
    """
    found = {dimensions[part] for part in parts if part in dimensions}
    if expected is not None:
        found.add(expected)
    for part in parts:
        part = unwrap_parentheses(part)
        if unit := written_unit(part):
            found.add(0 if unit[0] == 'angle' else unit[1])
        elif 'm' in part and _UNIT.search(part):
            # Check every explicit operand before units are stripped. In
            # particular an added zero cannot change an area into a volume.
            for term in split_top_level(part.lstrip('+-'), '+-'):
                if term != '0':
                    found.add(_term_dimension(term))
    return len(found) > 1


def compact(text):
    text = re.sub(r'\\(?:overline|overrightarrow|overleftrightarrow|widehat|mathrm|text)\s*\{([^{}]*)\}', r'\1', text)
    text = re.sub(r'\\sqrt\s*\{([^{}]+)\}', r'√(\1)', text)
    text = normalize_math_text(text).replace('\\sqrt', '√').replace('sqrt', '√')
    text = re.sub(r'\\(sin|cos|tan)(?![a-z])', r'\1', text)
    text = re.sub(r'루트\s*(?=[0-9(])', '√', text)
    for source, replacement in ((r'\angle', '∠'), (r'\triangle', '△'), (r'\degree', '°'),
                                (r'\circ', '°'), (r'\pi', 'π'), (r'\perp', '⊥')):
        text = text.replace(source, replacement)
    text = re.sub(r'\^\s*\{\s*([23]|°)\s*\}', r'^\1', text).replace('^°', '°')
    text = re.sub(r'(?<=\d)\s+(?=\d)', '?', text)
    return (re.sub(r'\s+', '', text).replace('{', '(').replace('}', ')')
            .replace('²', '^2').replace('³', '^3').replace('，', ',').replace('·', '*'))


def _fraction(value):
    return {_ONE: Fraction(value)} if value else {}


def _scalar(value):
    if value.keys() - {_ONE}:
        raise ValueError('Expected a rational value')
    return value.get(_ONE, Fraction())


def _bounded(result):
    if len(result) > 32 or any(
        radicand > 10 ** 10 or abs(power) > 12
        or coefficient.numerator.bit_length() > 256 or coefficient.denominator.bit_length() > 256
        for (radicand, power), coefficient in result.items()
    ):
        raise ValueError('Geometry expression outside bounds')
    return {key: value for key, value in result.items() if value}


def _times(left, right):
    result = {}
    for (a, i), x in left.items():
        for (b, j), y in right.items():
            common = gcd(a, b)
            key = a * b // common ** 2, i + j
            result[key] = result.get(key, 0) + x * y * common
    return _bounded(result)


def _plus(left, right, sign):
    result = dict(left)
    for key, value in right.items():
        result[key] = result.get(key, 0) + sign * value
    return _bounded(result)


def _divide(left, right, depth=0):
    if not right or depth > 5:
        raise ValueError('Unsupported divisor')
    if len(right) == 1:
        ((radicand, pi_power), value), = right.items()
        return _times(left, {(radicand, -pi_power): 1 / (value * radicand)})
    first = next((d for d, _ in right if d != 1), None)
    if first is None:
        raise ValueError('Unsupported π divisor')
    prime = next((i for i in range(2, isqrt(first) + 1) if first % i == 0), first)
    conjugate = {(d, p): -value if d % prime == 0 else value for (d, p), value in right.items()}
    return _divide(_times(left, conjugate), _times(right, conjugate), depth + 1)


def rational_square_root(number):
    root = Fraction(isqrt(number.numerator), isqrt(number.denominator))
    return root if root * root == number else None


def square_root(value):
    value = Fraction(value)
    if value <= 0 or value.numerator * value.denominator > 10 ** 8:
        raise ValueError('Unsupported square root')
    radicand = value.numerator * value.denominator
    outside = 1
    for factor in range(2, isqrt(radicand) + 1):
        while radicand % (factor * factor) == 0:
            outside *= factor
            radicand //= factor * factor
        if factor * factor > radicand:
            break
    return {(radicand, 0): Fraction(outside, value.denominator)}


def spelling(value):
    parts = []
    for (radicand, pi_power), coefficient in sorted(value.items()):
        marks = (f'√{radicand}' if radicand != 1 else '') + {0: '', 1: 'π', 2: 'π²'}.get(pi_power, f'π^{pi_power}')
        numerator, denominator = abs(coefficient.numerator), coefficient.denominator
        piece = (str(numerator) if numerator != 1 or not marks else '') + marks
        piece += f'/{denominator}' if denominator != 1 else ''
        parts.append(('-' if coefficient < 0 else '+' if parts else '') + piece)
    return ''.join(parts) or '0'


def expression(text, names=None):
    """Evaluate a small arithmetic grammar and return its exact value and used names."""
    if len(text) > MAX_TEXT:
        raise ValueError('Expression too long')
    text = _UNIT.sub('', text)
    text = re.sub(r'(sin|cos|tan)\^([23])([A-Z]|\d{1,3}°?)', r'\1\3^\2', text)
    tokens = _TOKEN.findall(text)
    if not tokens or len(tokens) > 90 or ''.join(tokens) != text:
        raise ValueError('Unsupported geometry expression')
    names = names or {}
    bindings = {}
    references = set()
    source = []
    previous = ''
    bare_root = False
    for token in tokens:
        named = bool(_NAME.fullmatch(token))
        if previous and (previous[-1].isdigit() or previous.endswith(')')) and (named or token in ('(', '√')):
            source.append('*')
        if token == '√':
            source.append('sqrt')
        elif named or token[0].isdigit() or token.startswith('.'):
            if token == 'π':
                value = {(1, 1): Fraction(1)}
            elif named:
                if token not in names:
                    raise ValueError('Unknown geometry label')
                references.add(token)
                value = names[token]
            else:
                value = _fraction(Fraction(token))
            key = f'v{len(bindings)}'
            bindings[key] = value
            source.append(f'({key})' if bare_root else key)
        else:
            source.append('**' if token == '^' else token)
        bare_root = token == '√'
        previous = token if not named else token + ')'
    # The original degree signs have been removed between tokens by _UNIT.
    try:
        tree = ast.parse(''.join(source), mode='eval').body
    except SyntaxError as error:
        raise ValueError('Unsupported geometry expression') from error

    def visit(node):
        if isinstance(node, ast.Name) and node.id in bindings:
            return bindings[node.id]
        if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            sign = -1 if isinstance(node.op, ast.USub) else 1
            return {key: sign * value for key, value in visit(node.operand).items()}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'sqrt' and len(node.args) == 1 and not node.keywords:
            radicand = _scalar(visit(node.args[0]))
            return square_root(radicand) if radicand != 0 else {}
        if not isinstance(node, ast.BinOp):
            raise ValueError('Unsupported geometry expression')
        left, right = visit(node.left), visit(node.right)
        op = type(node.op)
        if op in (ast.Add, ast.Sub):
            return _plus(left, right, 1 if op is ast.Add else -1)
        if op is ast.Div:
            return _divide(left, right)
        if op is ast.Mult:
            return _times(left, right)
        exponent = _scalar(right)
        if op is not ast.Pow or exponent not in (2, 3):
            raise ValueError('Unsupported geometry power')
        squared = _times(left, left)
        return _times(squared, left) if exponent == 3 else squared

    return visit(tree), references


def value(text, names=None):
    try:
        return expression(text, names)[0]
    except (SyntaxError, ValueError, ArithmeticError, OverflowError):
        raise ValueError('Unsupported geometry expression') from None


def rational(text):
    return _scalar(value(text))


def formula_key(text, names=(), *, identities=False, reduce_fractions=True):
    """Compare written formulas without replacing their mathematical operands."""
    pattern = '|'.join([*(re.escape(name) for name in sorted(set(names), key=lambda name: (-len(name), name))),
                        r'\d+(?:\.\d+)?', r'[A-Za-zπ√]', r'[+*/^().-]'])
    tokens = re.findall(pattern, text)
    if not tokens or ''.join(tokens) != text or len(tokens) > 80:
        return None
    aliases, parts = {}, []
    previous = ''
    for token in tokens:
        named = token != '√' and (token in names or token.isalpha())
        number = token[0].isdigit()
        if previous and (previous == ')' or previous[-1].isalnum()) and (named or number or token in ('(', '√')):
            parts.append('*')
        if named:
            label = f'v{len(aliases)}'
            aliases[label] = token
            parts.append(f'({label})' if previous == '√' else label)
        elif token == '√':
            parts.append('sqrt')
        else:
            parts.append('**' if token == '^' else f'({token})' if previous == '√' and number else token)
        previous = token
    try:
        tree = ast.parse(''.join(parts), mode='eval').body
    except SyntaxError:
        return None

    def canonical(node):
        if isinstance(node, ast.Name):
            return ('name', aliases[node.id])
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return ('num', str(Fraction(str(node.value))))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'sqrt' and len(node.args) == 1:
            return ('root', canonical(node.args[0]))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = canonical(node.operand)
            if operand[0] == 'num':
                return ('num', str((-1 if isinstance(node.op, ast.USub) else 1) * Fraction(operand[1])))
        if not isinstance(node, ast.BinOp):
            return ('unsupported',)
        left, right = canonical(node.left), canonical(node.right)
        if isinstance(node.op, ast.Pow) and right in (('num', '2'), ('num', '3')):
            return combine('mul', *([left] * int(right[1])))
        if isinstance(node.op, (ast.Mult, ast.Add)):
            return combine('mul' if isinstance(node.op, ast.Mult) else 'add', left, right)
        if reduce_fractions and isinstance(node.op, ast.Div) and left[0] == right[0] == 'num' and Fraction(right[1]):
            return ('num', str(Fraction(left[1]) / Fraction(right[1])))
        if identities and ((isinstance(node.op, ast.Sub) and right == ('num', '0'))
                           or (isinstance(node.op, ast.Div) and right == ('num', '1'))):
            return left
        return (type(node.op).__name__, left, right)

    def combine(operation, *operands):
        terms = sorted(term for operand in operands
                       for term in (operand[1:] if operand[0] == operation else (operand,)))
        if identities:
            identity = ('num', '1' if operation == 'mul' else '0')
            terms = [term for term in terms if term != identity]
            if not terms:
                return identity
            if len(terms) == 1:
                return terms[0]
        return (operation, *terms)

    return canonical(tree)


def work_text(text):
    text = compact(text)
    text = re.sub(r'^(?:답|해|∴)(?:은)?[:：]?', '', text)
    text = re.sub(r'(?:선분|변)([A-Z]{2})(?=[=+*/^)-]|$)', r'\1', text)
    text = re.sub(r'각([A-Z]{1,3}|x)(?=[=+*/^)-]|$)', r'∠\1', text)
    return text.strip('.。;')


def uses_given_number(formula, given_numbers):
    """Check that a calculation uses a known operand and more than one number."""
    key = formula_key(formula, identities=True, reduce_fractions=False)
    return (key is not None and key[0] not in {'num', 'name'}
            and len(re.findall(r'\d+', formula)) >= 2
            and any(re.search(rf'(?<![0-9.]){re.escape(spelling(number))}(?![0-9.])', formula)
                    for number in given_numbers))

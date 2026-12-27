# 근호와 π를 포함한 도형 풀이의 제한된 정확 연산

import ast
from fractions import Fraction
from itertools import product
from math import gcd, isqrt
import re

from .formula_text import unwrap_parentheses
from .measurement_units import canonical_measurements, normalize_measurements
from .step_verifier import MAX_TEXT, normalize_math_text


_ONE = (1, 0)
_UNIT = re.compile(r'(?:mm|cm|dm|km|m|㎜|㎝|㎞|°|도)(?:\^?[23]|[²³])?(?=$|[=+*/^)<>;,.-])')
_NAME = re.compile(r'(?:sin|cos|tan)(?:[A-Z]|\d{1,3}°?)|∠(?:[A-Z]{1,3}|[xy])|호[A-Z]{2}|[A-Z]{2}|[xyπ]')
_TOKEN = re.compile(rf'(?:{_NAME.pattern}|\d{{1,9}}(?:\.\d{{1,9}})?|\.\d{{1,9}}|[√()*/+^-])')
_LENGTH_NAMES = {
    '㎜': 'mm', '㎝': 'cm', '㎞': 'km', '밀리미터': 'mm',
    '센티미터': 'cm', '데시미터': 'dm', '미터': 'm', '킬로미터': 'km',
}
_WRITTEN_UNIT = re.compile(r'(?<=[\dπ)])(mm|cm|dm|km|m|㎜|㎝|㎞|°|도)(?:\^?([23]))?$')


def length_unit(unit):
    return _LENGTH_NAMES.get(unit, unit)


def written_unit(text):
    # 식 내부의 단위와 구분해 수치 결과에 붙은 단위 추출
    suffix = _WRITTEN_UNIT.search(text)
    if suffix and re.fullmatch(r'[\d.+*/()\-√π^]+', text[:suffix.start()]):
        return ('angle', 1) if suffix[1] in {'°', '도'} else ('length', int(suffix[2] or '1'))
    return None


_MEASURED_ATOM = re.compile(r'(\d+(?:\.\d+)?|π|\))(mm|cm|dm|km|m|㎜|㎝|㎞|°|˚|도)(?:\^?([23]))?(?![A-Za-z])')
_UNIT_NAMES = {'길이단위': 1, '넓이단위': 2, '부피단위': 3, '각도단위': 0}
RATIO = 'ratio'


def _convert_factors(side, target):
    # 모든 인수의 단위가 명시된 곱셈·나눗셈만 단위 변환
    factors = re.split(r'([*/])', side)
    if len(factors) == 1:
        return normalize_measurements(side, target)
    for i in range(0, len(factors), 2):
        atom = unwrap_parentheses(factors[i])
        if not _MEASURED_ATOM.fullmatch(atom) or not atom[0].isdigit():
            return normalize_measurements(side, target)
        converted = normalize_measurements(atom, target)
        # 분모의 환산 분수는 한 피연산자로 유지
        factors[i] = re.sub(r'^(\d+/\d+)(.+)$', r'((\1)\2)', converted)
    return ''.join(factors)


def geometry_measurements(text, target, resolved):
    # 정규화한 풀이와 길이 단위의 임시 근거 반환
    # 문제에 단위가 없으면 검증을 통과한 줄만 이후 단위 변환의 기준으로 채택
    evidence = set()
    text = canonical_measurements(text)
    if not target:
        target = next((entry[1] for entry in resolved
                       if isinstance(entry, tuple) and entry[0] == 'geometry_length_unit'), None)
        if not target:
            target = next((length_unit(m[2]) for m in _MEASURED_ATOM.finditer(text)
                           if m[2] not in {'°', '˚', '도'}), None)
            if target:
                evidence.add(('geometry_length_unit', target))
    try:
        return normalize_measurements(text, target), evidence
    except ValueError:
        # 혼합 단위의 합과 복합 인수는 기존대로 판정 보류
        return '='.join(_convert_factors(side, target) for side in text.split('=')), evidence


class _DimensionMismatch(ValueError):
    pass


def _mark_measurement(match):
    # AO/8cm가 (AO/8)*cm로 바뀌지 않도록 제수의 단위 유지
    unit = '각도단위' if match[2] in {'°', '˚', '도'} else {
        '2': '넓이단위', '3': '부피단위', None: '길이단위',
    }[match[3]]
    return ')*' + unit if match[1] == ')' else unit


def _dimension(power):
    # 기존 검증기의 각도 표시 0과 순수 비율 구분
    if power == RATIO:
        return (0, 0)
    return (0, 1) if power == 0 else (power, 0)


def _expression_dimension(text, dimensions, literals=None):
    # 수식 구문 트리에서 길이·각도의 지수 추적
    # 단위 없는 수는 계수나 생략된 값으로 취급해 다른 항의 차원 보존
    if not literals and (suffix := written_unit(text)) and suffix[0] == 'length':
        return _dimension(suffix[1])  # 예시 25π/3 cm²
    names = {**dimensions, **_UNIT_NAMES}
    text = re.sub(r'\((\d+(?:\.\d+)?)\)(?=(?:mm|cm|dm|km|m|°))', r'\1', text)
    parsed = _formula_tree(_MEASURED_ATOM.sub(_mark_measurement, text), names)
    if not parsed:
        raise ValueError('Unsupported measurement expression')
    tree, aliases = parsed

    def visit(node):
        if isinstance(node, ast.Name):
            name = aliases[node.id]
            return _dimension(names[name]) if name in names else None
        if isinstance(node, ast.Constant):
            return literals.get(Fraction(str(node.value))) if literals else None
        if isinstance(node, ast.UnaryOp):
            return visit(node.operand)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'sqrt' and len(node.args) == 1:
            measure = visit(node.args[0])
            return tuple(Fraction(power, 2) for power in measure) if measure else None
        if not isinstance(node, ast.BinOp):
            raise ValueError('Unsupported measurement operator')
        left, right = visit(node.left), visit(node.right)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            if left and right and left != right:
                raise _DimensionMismatch('Addition requires equal dimensions')
            return left or right
        if isinstance(node.op, ast.Pow):
            if not isinstance(node.right, ast.Constant) or node.right.value not in (2, 3):
                raise ValueError('Unsupported measurement exponent')
            return tuple(power * node.right.value for power in left) if left else None
        if not isinstance(node.op, (ast.Mult, ast.Div)):
            raise ValueError('Unsupported measurement operation')
        if not left and not right:
            return None
        divide = isinstance(node.op, ast.Div)
        # 중심각을 한 바퀴로 나눈 원의 비율
        if divide and left and left[1] and isinstance(node.right, ast.Constant) and node.right.value in (180, 360):
            right = (0, 1)
        return tuple(a + (-b if divide else b) for a, b in zip(left or (0, 0), right or (0, 0)))

    return visit(tree)


def _valid_substitution(part, dimensions, values, expected, measured):
    # 이미 일치한 문제 공식 내부에서만 생략된 단위 복원
    options = {}
    for label, value in values.items():
        if label in dimensions and re.fullmatch(r'\d+(?:/\d+|\.\d+)?', str(value)):
            options.setdefault(Fraction(value), set()).add(_dimension(dimensions[label]))
    if 't' in values:
        options.setdefault(360, set()).add(_dimension(0))
    for match in _MEASURED_ATOM.finditer(part):
        if not match[1][0].isdigit():
            continue
        known = options.get(Fraction(match[1]))
        power = 0 if match[2] in {'°', '˚', '도'} else int(match[3] or '1')
        if known and _dimension(power) not in known:
            return False
    if measured == _dimension(expected):
        return True
    # 같은 값이 서로 다른 측정량을 가리킬 수 있어 탐색 범위 제한
    if sum(len(powers) > 1 for powers in options.values()) > 3:
        raise ValueError('Ambiguous substituted measurements')
    for powers in product(*options.values()):
        try:
            if _expression_dimension(part, dimensions, dict(zip(options, powers))) == _dimension(expected):
                return True
        except _DimensionMismatch:
            continue
    return False


def inconsistent_dimensions(parts, dimensions, *, expected=None, implicit=(), values=None, allow_ratio=False):
    # 중간식을 포함해 등식의 모든 항 검사
    # 밑넓이 × 4처럼 일부 단위가 생략된 대입식은 정확히 일치할 때만 허용하고 명시된 단위는 항상 검증
    found = set()
    implicit = {unwrap_parentheses(part) for part in implicit}
    for part in parts:
        part = unwrap_parentheses(part)
        if part.endswith('개'):
            # 개수는 길이·각도 차원이 없으므로 문자 없는 수치 항에서도 개수 정보 유지
            found.add(_dimension(RATIO))
            part = unwrap_parentheses(part.removesuffix('개'))
        if not _MEASURED_ATOM.search(part) and (part in implicit or not any(name in part for name in dimensions)):
            continue
        try:
            if measure := _expression_dimension(part, dimensions):
                unmarked = _MEASURED_ATOM.sub(r'\1', part)
                if expected is not None and values and unmarked in implicit:
                    if measure == _dimension(expected) and written_unit(part) == ('length', expected):
                        continue
                    if _valid_substitution(part, dimensions, values, expected, measure):
                        continue
                    return True
                found.add(measure)
        except _DimensionMismatch:
            return True
    if allow_ratio and found == {(0, 0)}:
        return False
    if expected is not None:
        found.add(_dimension(expected))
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
    # 제한된 산술 문법에 따른 정확한 계산값과 사용한 기호 반환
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
    # 토큰 사이 각도 기호는 _UNIT에서 이미 제거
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


def _formula_tree(text, names):
    # 파이썬 코드 실행 없이 허용한 도형 수식 문법만 해석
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
    return tree, aliases


def formula_key(text, names=(), *, identities=False, reduce_fractions=True):
    # 수학적 피연산자 대체 없이 작성된 식 비교
    parsed = _formula_tree(text, names)
    if not parsed:
        return None
    tree, aliases = parsed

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
    # 알려진 피연산자와 둘 이상의 수를 사용한 계산인지 확인
    key = formula_key(formula, identities=True, reduce_fractions=False)
    return (key is not None and key[0] not in {'num', 'name'}
            and len(re.findall(r'\d+', formula)) >= 2
            and any(re.search(rf'(?<![0-9.]){re.escape(spelling(number))}(?![0-9.])', formula)
                    for number in given_numbers))

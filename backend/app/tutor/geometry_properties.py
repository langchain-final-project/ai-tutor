"""확인된 표시로 중2 삼각형과 평행사변형의 기본 성질을 검증한다."""

import ast
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import combinations
import re

from .formula_text import unwrap_parentheses
from .geometry_exact import formula_key, geometry_measurements, inconsistent_dimensions
from .geometry_triangles import _compact, _shape_angle, _side
from .step_verifier import MAX_NUMBER_DIGITS, MAX_TEXT, MAX_TOKENS, _ExpressionIssue


ISOSCELES_ANGLES = '8206001'
ISOSCELES_SIDES = '8206003'
CIRCUMCENTER = '8206015'
INCENTER = '8206026'
OPPOSITE_SIDES = '8206035'
PARALLELOGRAM_ANGLES = '8206036'
BISECTING_DIAGONALS = '8206038'
PARALLELOGRAM_CRITERIA = '8206041'

_ANGLE = r'∠(?:[A-Z]{3}|[A-Z]|[xyz])'
_SIDE = r'[A-Z]{2}'
_LABEL = rf'(?:{_ANGLE}|{_SIDE}|[xyz])'
_TOKEN = rf'(?:{_LABEL}|\d+(?:\.\d+)?)'
# No backtracking into long numeric tokens when malformed OCR adds a suffix.
_EXPRESSION = rf'(?:{_TOKEN}|[+*/()\-])++'
_UNITS = r'(?:cm|mm|㎝|m|°|˚)?'
_ATOM = re.compile(_LABEL)
_SYMBOLS = frozenset('xyz')
_EXPRESSION_TOKEN = re.compile(rf'{_TOKEN}|[+*/()\-]')
_GIVEN = re.compile(rf'(?<![A-Za-z∠])({_LABEL})=({_EXPRESSION})({_UNITS})(?=[,.\s가-힣]|$)')
_GOAL = re.compile(rf'({_LABEL}(?:[+\-]{_LABEL})*)(?:의)?(?:값|크기|길이)(?:를|을)구')
_TRIANGLE = r'(?:삼각형|△)([A-Z]{3})(?![A-Z])'
_QUADRILATERAL = r'(?:평행사변형|사각형|□)([A-Z]{4})(?![A-Z])'
_PERIMETER = rf'(?:{_QUADRILATERAL}|{_TRIANGLE})의둘레(?:의길이)?'
_POINT_ON_SIDE = rf'(?:점)?([A-Z])(?:는|가)변({_SIDE})위'
_ORDERED_POINTS = r'([A-Z](?:[-·][A-Z]){2,4})(?=,|는|은|가|각각|순서대로|한직선|일직선)'
_DIAGONALS = rf'두대각선(?:({_SIDE})(?:와|과)({_SIDE}))?(?:는|의교점은|의교점을)(?:점)?([A-Z])(?:에서만난|이라|라)'
_BISECTOR = rf'({_SIDE})(?:은|는|가)({_ANGLE})의이등분선'
_CENTER = rf'(?:점)?([A-Z])(?:는|가){_TRIANGLE}의(외심|내심)'
_PART_MARKER = re.compile(r'\(([가나다라마바사아자차])\)')
_RELATION_LABEL = rf'(?:{_ANGLE}|{_SIDE})'
_QUANTITY_NAME = rf'(?:(?:선분)?({_SIDE})(?:의길이)?|({_ANGLE})(?:의크기)?)'
_DEFINE = r'(?:이?라(?:고)?|으?로)(?:하자|한다|하면|할때|두자|두면|둔다|놓자|놓으면|놓는다)'
_LABEL_DEFINITION = re.compile(rf'{_QUANTITY_NAME}[을를]([xyz]){_DEFINE}')
_VARIABLE_DEFINITION = re.compile(rf'([xyz])[을를]{_QUANTITY_NAME}{_DEFINE}')
_RELATION_CHAIN = re.compile(
    rf'(?<![A-Za-z0-9∠=]){_RELATION_LABEL}(?:(?:=|//){_RELATION_LABEL})+(?![A-Za-z0-9∠=+*/-])')
_EQUAL_PREFIX = re.compile(rf'(?<![A-Za-z∠]){_RELATION_LABEL}(?:={_RELATION_LABEL})+(?==[0-9(])')

_REASONS = {
    'isosceles_angles': (r'이등변삼각형|밑각', '길이가 같은 두 변을 찾고, 각각의 맞은편 각을 확인해 보세요.'),
    'isosceles_sides': (r'이등변삼각형|밑각|같은(?:두)?각|두각의크기가같', '크기가 같은 두 각과 각각의 맞은편 변을 찾아보세요.'),
    'circumcenter': (r'외심|외접원|반지름|수직이등분선', '외심에서 각 꼭짓점까지의 거리가 어떤 관계인지 확인해 보세요.'),
    'incenter': (r'내심|이등분선', '내심과 꼭짓점을 이은 선이 어느 내각을 이등분하는지 확인해 보세요.'),
    'opposite_sides': (r'평행사변형|대변|마주보는(?:두)?변', '같은 길이인 평행사변형의 두 대변을 식으로 연결해 보세요.'),
    'parallelogram_angles': (r'평행사변형|대각|이웃한(?:두)?각|동측내각', '평행사변형에서 마주 보는 각과 이웃한 각의 관계를 확인해 보세요.'),
    'bisecting_diagonals': (r'평행사변형|대각선|이등분', '교점을 기준으로 같은 대각선에서 길이가 같은 선분을 짝지어 보세요.'),
    'triangle_sum': (r'삼각형|내각(?:의)?합', '삼각형의 세 내각의 합을 식으로 나타내 보세요.'),
    'straight': (r'일직선|한직선|평각', '한 직선 위에 놓인 두 각이 만드는 합을 확인해 보세요.'),
    'bisector': (r'이등분선|이등분', '이등분선 양쪽의 각을 짝지어 보세요.'),
    'length_sum': (r'둘레|선분의합', '같은 변이나 대각선 위에서 이어지는 선분의 길이를 더해 보세요.'),
}
_CORE = dict(zip(
    (ISOSCELES_ANGLES, ISOSCELES_SIDES, CIRCUMCENTER, INCENTER, OPPOSITE_SIDES, PARALLELOGRAM_ANGLES,
     BISECTING_DIAGONALS),
    ('isosceles_angles', 'isosceles_sides', 'circumcenter', 'incenter', 'opposite_sides', 'parallelogram_angles',
     'bisecting_diagonals'),
))


def _scale(expression, multiplier):
    return {term: value * multiplier for term, value in expression.items() if value * multiplier}


def _add(left, right, multiplier=1):
    result = left.copy()
    for term, value in right.items():
        value = result.get(term, 0) + value * multiplier
        if value:
            result[term] = value
        else:
            result.pop(term, None)
    return result


def _linear(text, part=lambda value: value):
    if not text or len(text) > MAX_TEXT or re.fullmatch(_EXPRESSION, text) is None:
        raise ValueError('Unsupported expression')
    labels = {}
    pieces = []
    tokens = _EXPRESSION_TOKEN.findall(text)
    if len(tokens) > MAX_TOKENS or any(token[0].isdigit() and len(token.replace('.', '')) > MAX_NUMBER_DIGITS
                                       for token in tokens):
        raise ValueError('Geometry expression exceeds the verification limit')
    for token in tokens:
        if _ATOM.fullmatch(token):
            symbol = f'q{len(labels)}'
            labels[symbol] = part(token)
            token = symbol
        if pieces and (
                pieces[-1][-1].isdigit() and (token.startswith('q') or token == '(')
                or pieces[-1] == ')' and (token[0].isalnum() or token == '(')):
            pieces.append('*')
        pieces.append(token)
    encoded = ' '.join(pieces)

    def evaluate(node):
        if isinstance(node, ast.Name):
            return {labels[node.id]: Fraction(1)}
        if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
            number = Fraction(ast.get_source_segment(encoded, node))
            return {'': number} if number else {}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return _scale(evaluate(node.operand), -1 if isinstance(node.op, ast.USub) else 1)
        if not isinstance(node, ast.BinOp):
            raise ValueError('Unsupported operation')
        left, right = evaluate(node.left), evaluate(node.right)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            return _add(left, right, -1 if isinstance(node.op, ast.Sub) else 1)
        if isinstance(node.op, ast.Mult) and (set(left) <= {''} or set(right) <= {''}):
            if set(left) <= {''}:
                return _scale(right, left.get('', 0))
            return _scale(left, right.get('', 0))
        if isinstance(node.op, ast.Div) and set(right) == {''}:
            return _scale(left, 1 / right[''])
        raise ValueError('Nonlinear expression')

    try:
        return evaluate(ast.parse(encoded, mode='eval').body)
    except (SyntaxError, RecursionError) as exc:
        raise ValueError('Unsupported expression') from exc


def _signature(expression):
    if not expression:
        return ()
    pivot = sorted(expression)[0]
    return tuple(sorted(_scale(expression, 1 / expression[pivot]).items()))


def _quantity_kinds(text, symbols):
    """Read labels before linear reduction. Even cancelled terms have a dimension."""
    kinds = set()
    for label in _ATOM.findall(text):
        if label.startswith('∠'):
            kinds.add('angle')
        elif label not in _SYMBOLS:
            kinds.add('length')
        if label[-1] in symbols:
            kinds.add(symbols[label[-1]])
    return kinds


def _given_symbols(equations):
    """Propagate confirmed length/angle types across at most three linked symbols."""
    symbols = {}
    for _ in range(len(_SYMBOLS) + 1):
        before = len(symbols)
        for left, right, unit in equations:
            relation = left + '=' + right
            kinds = _quantity_kinds(relation, symbols)
            if unit:
                kinds.add('angle' if unit == '°' else 'length')
            if len(kinds) > 1:
                raise ValueError('Geometry quantities disagree')
            if kinds:
                kind, = kinds
                symbols.update(dict.fromkeys(_SYMBOLS.intersection(relation), kind))
        if len(symbols) == before:
            break
    return symbols


@dataclass
class _Facts:
    points: set
    lines: tuple
    shape: str
    basis: dict = field(default_factory=dict)
    rules: dict = field(default_factory=dict)
    seen: set = field(default_factory=set)
    givens: dict = field(default_factory=dict)
    radii: frozenset = frozenset()
    symbol_kinds: dict = field(default_factory=dict)
    length_unit: str = ''

    def part(self, label):
        if label[-1] in 'xyz':
            return label[-1]
        points = label.lstrip('∠')
        if set(points) - self.points or len(set(points)) != len(points):
            raise ValueError('Unknown geometry label')
        if not label.startswith('∠'):
            return _side(*points)
        if len(points) == 1:
            if points not in self.shape:
                raise ValueError('Unknown vertex')
            points = _shape_angle(self.shape, points)[1:]
        a, vertex, b = points

        def arm(endpoint):
            for line in self.lines:
                if vertex in line and endpoint in line:
                    return line[0] if line.index(endpoint) < line.index(vertex) else line[-1]
            return endpoint

        a, b = arm(a), arm(b)
        if a == b or any({a, vertex, b} <= set(line) for line in self.lines):
            raise ValueError('The angle is collinear')
        return '∠' + min(a, b) + vertex + max(a, b)

    def linear(self, expression):
        return _linear(expression, self.part)

    def reduce(self, expression):
        for key, value in self.basis.items():
            if key in expression:
                expression = _add(expression, value, -expression[key])
        return expression

    def implies(self, expression):
        return not self.reduce(expression)

    def known_value(self, expression):
        reduced = self.reduce(expression)
        return reduced.get('', Fraction(0)) if set(reduced) <= {''} else None

    def equate(self, left, right, rule='given'):
        expression = _add(self.linear(left), self.linear(right), -1)
        if not expression:
            return
        identity = (rule, _signature(expression))
        if identity not in self.seen:
            self.seen.add(identity)
            self.rules.setdefault(rule, []).append((left, right))
        reduced = self.reduce(expression)
        if not reduced:
            return
        variables = set(reduced) - {''}
        if not variables:
            raise ValueError('Conflicting geometry givens')
        pivot = min(variables)
        self.basis[pivot] = _scale(reduced, 1 / reduced[pivot])

    def numeric_replacement(self, expression):
        def replace(match):
            label = self.part(match[0])
            value = self.givens.get(label)
            return f'({value})' if value else match[0]

        return _ATOM.sub(replace, expression)


def _clean(text):
    return _compact(text.replace('˚', '°').replace('∥', '//').replace('||', '//').replace('\\parallel', '//'))


def _line_data(text):
    lines = {tuple(re.split('[-·]', order)) for order in re.findall(_ORDERED_POINTS, text)}
    lines.update((edge[0], point, edge[1]) for point, edge in re.findall(_POINT_ON_SIDE, text))
    for point, edge in re.findall(rf'(?:점)?([A-Z])(?:는|가)변({_SIDE})의중점', text):
        lines.add((edge[0], point, edge[1]))
    # Two paths with identical points must agree on their order.
    canonical = {min(line, line[::-1]) for line in lines}
    if any(len(set(line)) != len(line) for line in canonical):
        raise ValueError('Invalid point order')
    if len(set(map(frozenset, canonical))) != len(canonical):
        raise ValueError('Conflicting point order')
    return tuple(sorted(canonical, key=lambda item: (-len(item), item)))


def _sides(shape):
    return tuple(_side(a, b) for a, b in zip(shape, shape[1:] + shape[:1]))


def _perimeter(shape):
    return '+'.join(_sides(shape))


def _goal(text, center):
    if found := _GOAL.search(text):
        return found[1]
    if found := re.search(rf'{_PERIMETER}(?:를|을)구', text):
        return _perimeter(found[1] or found[2])
    if center and center[3] == '외심' and '외접원의반지름' in text:
        return center[1] + center[2][0]
    return None


def _equations(text):
    equations = [(match[1], match[2], match[3]) for match in _GIVEN.finditer(text)]
    for match in _EQUAL_PREFIX.finditer(text):
        terms = match[0].split('=')
        equations.extend((left, right, '') for left, right in zip(terms, terms[1:]))
    return equations


def _bisect(facts, vertex, ray, arms, rule):
    a, b = arms
    a_half, b_half = f'∠{a}{vertex}{ray}', f'∠{ray}{vertex}{b}'
    whole = f'∠{a}{vertex}{b}'
    facts.equate(a_half, b_half, rule)
    facts.equate(a_half + '+' + b_half, whole, rule)


def _diag_center(text, quadrilateral):
    if not quadrilateral:
        return None
    if diagonal := re.search(_DIAGONALS, text):
        a, b, c, d = quadrilateral
        first, second, point = diagonal.groups()
        if point in quadrilateral or first and {_side(*first), _side(*second)} != {_side(a, c), _side(b, d)}:
            raise ValueError('Invalid diagonal labels')
        return point
    return None


def _apply_center(facts, center, marks):
    point, triangle, kind = center.groups()
    if point in triangle:
        raise ValueError('A center cannot be a triangle vertex')
    if kind == '내심':
        for vertex in triangle:
            arms = _shape_angle(triangle, vertex)[1::2]
            _bisect(facts, vertex, point, arms, 'incenter')
            facts.equate(f'∠{arms[0]}{point}{arms[1]}', '90+' + _shape_angle(triangle, vertex) + '/2', 'incenter')
        return
    radii = [point + vertex for vertex in triangle]
    facts.radii = frozenset(facts.part(side) for side in radii)
    for a, b in combinations(radii, 2):
        facts.equate(a, b, 'circumcenter')
    for a, b in re.findall(rf'({_SIDE})⊥({_SIDE})', marks):
        for radius, edge in ((a, b), (b, a)):
            if point not in radius or tuple(sorted(edge)) not in {tuple(side) for side in _sides(triangle)}:
                continue
            foot = radius.replace(point, '')
            if any(set(edge + foot) <= set(line) and foot not in (line[0], line[-1]) for line in facts.lines):
                facts.equate(edge[0] + foot, foot + edge[1], 'circumcenter')


def _split_geometry(facts, triangles, quadrilateral, bisectors, interior):
    for shape in (*triangles, *((quadrilateral,) if quadrilateral else ())):
        for vertex in shape:
            angle = _shape_angle(shape, vertex)
            a, b = angle[1::2]
            inside = set(interior.get(shape, ()))
            if len(shape) == 3:
                for line in facts.lines:
                    if {a, b} <= set(line):
                        first, last = sorted((line.index(a), line.index(b)))
                        inside.update(line[first + 1:last])
            for ray in inside:
                if ray not in shape:
                    facts.equate(f'∠{a}{vertex}{ray}+∠{ray}{vertex}{b}', angle, 'angle_split')
    for edge, angle in bisectors:
        angle = facts.part(angle)
        a, vertex, b = angle[1:]
        if vertex not in edge:
            raise ValueError('Angle bisector does not start at the vertex')
        _bisect(facts, vertex, edge.replace(vertex, ''), (a, b), 'bisector')


def _apply_lines(facts, edges):
    for line in facts.lines:
        for a, vertex, b in combinations(line, 3):
            facts.equate(a + vertex + '+' + vertex + b, a + b, 'length_sum')
            for p in facts.points - set(line):
                if _side(vertex, p) in edges:
                    facts.equate(f'∠{a}{vertex}{p}+∠{p}{vertex}{b}', '180', 'straight')


def _triangle_relations(facts, triangles):
    for a, b, c in triangles:
        facts.equate(f'∠{b}{a}{c}+∠{a}{b}{c}+∠{a}{c}{b}', '180', 'triangle_sum')
    for _ in range(len(triangles) * 3 + 1):
        before = len(facts.basis)
        for shape in triangles:
            for vertex in shape:
                a, b = (point for point in shape if point != vertex)
                legs = (vertex + a, vertex + b)
                angles = (f'∠{vertex}{a}{b}', f'∠{vertex}{b}{a}')
                if facts.implies(_add(*(facts.linear(leg) for leg in legs), -1)):
                    facts.equate(*angles, 'isosceles_angles')
                if facts.implies(_add(*(facts.linear(angle) for angle in angles), -1)):
                    facts.equate(*legs, 'isosceles_sides')
        if len(facts.basis) == before:
            return


def _source_shape(text):
    triangles = tuple(dict.fromkeys(re.findall(_TRIANGLE, text)))
    quadrilateral = re.search(_QUADRILATERAL, text)
    return triangles, quadrilateral[1] if quadrilateral else None


def _collect_edges(goal, equations, triangles, quad, lines, center, bisectors):
    edges = set()
    for label in _ATOM.findall(goal) + [term for left, right, _ in equations for term in _ATOM.findall(left + '+' + right)]:
        if re.fullmatch(_SIDE, label):
            edges.add(_side(*label))
        elif label.startswith('∠') and len(label) == 4:
            a, v, b = label[1:]
            edges.update((_side(a, v), _side(v, b)))
    for shape in (*triangles, *((quad,) if quad else ())):
        edges.update(_sides(shape))
    for line in lines:
        edges.update(_side(a, b) for a, b in combinations(line, 2))
    if center:
        edges.update(_side(center[1], vertex) for vertex in center[2])
    edges.update(_side(*edge) for edge, _ in bisectors)
    return edges


def _model(text, goal, triangles, quad, center, diagonal):
    equations = _equations(text)
    bisectors = re.findall(_BISECTOR, text)
    lines = list(_line_data(text))
    if diagonal:
        a, b, c, d = quad
        lines.extend(((a, diagonal, c), (b, diagonal, d)))
    lines = tuple(lines)
    edges = _collect_edges(goal, equations, triangles, quad, lines, center, bisectors)
    points = set(''.join(edges))
    if len(points) > 10:
        raise ValueError('Too many points')
    facts = _Facts(points, lines, quad or triangles[0], symbol_kinds=_given_symbols(equations))
    units = set()
    for left, right, unit in equations:
        if unit:
            if left.startswith('∠') != (unit == '°') and left not in 'xyz':
                raise ValueError('Conflicting geometry units')
            if unit != '°':
                units.add(unit.replace('㎝', 'cm'))
        facts.equate(left, right)
        if re.fullmatch(r'[xyz0-9.+*/()\-]+', right) and left not in 'xyz':
            facts.givens.setdefault(facts.part(left), right)
    for lhs, rhs, left, right in re.findall(rf'({_ANGLE}):({_ANGLE})=(\d{{1,4}}):(\d{{1,4}})', text):
        if not int(left) or not int(right):
            raise ValueError('Invalid angle ratio')
        facts.equate(f'{right}*{lhs}', f'{left}*{rhs}')
    perimeter_text = text.replace('평행사변형의둘레', f'평행사변형{quad}의둘레') if quad else text
    for perimeter in re.finditer(
            rf'{_PERIMETER}(?:는|가|이|=)(\d+(?:\.\d+)?)({_UNITS})(?=,|\.(?!\d)|[가-힣]|$)', perimeter_text):
        if perimeter[4]:
            if perimeter[4] in {'°', '˚'}:
                raise ValueError('A perimeter is a length')
            units.add(perimeter[4].replace('㎝', 'cm'))
        facts.equate(_perimeter(perimeter[1] or perimeter[2]), perimeter[3])
    if len(units) > 1:
        raise ValueError('Mixed length units')
    if quad:
        a, b, c, d = quad
        sides = _sides(quad)
        angles = [_shape_angle(quad, vertex) for vertex in quad]
        for i in range(2):
            facts.equate(sides[i], sides[i + 2], 'opposite_sides')
            facts.equate(angles[i], angles[i + 2], 'parallelogram_angles')
        for i in range(4):
            facts.equate(angles[i] + '+' + angles[(i + 1) % 4], '180', 'parallelogram_angles')
        if diagonal:
            facts.equate(a + diagonal, c + diagonal, 'bisecting_diagonals')
            facts.equate(b + diagonal, d + diagonal, 'bisecting_diagonals')
    interior = {}
    for point, triangle, rectangle in re.findall(
            rf'(?:점)?([A-Z])(?:는|가)(?:{_TRIANGLE}|{_QUADRILATERAL})의내부', text):
        interior.setdefault(triangle or rectangle, set()).add(point)
    if center:
        _apply_center(facts, center, text)
        if center[3] == '내심':
            interior.setdefault(center[2], set()).add(center[1])
    _split_geometry(facts, triangles, quad, bisectors, interior)
    _apply_lines(facts, edges)
    triples = [shape for shape in combinations(sorted(points), 3)
               if set(_side(a, b) for a, b in combinations(shape, 2)) <= edges
               and not any(set(shape) <= set(line) for line in lines)]
    _triangle_relations(facts, triples)
    quantities = {label for expression in facts.basis.values() for label in expression if label and label not in 'xyz'}
    for label in quantities:
        value = facts.known_value({label: Fraction(1)})
        if value is not None and (value <= 0 or label.startswith('∠') and value >= 180):
            raise ValueError('Impossible geometry fact')
    for triangle in triples:
        lengths = [facts.known_value(facts.linear(side)) for side in _sides(triangle)]
        if None not in lengths and max(lengths) * 2 >= sum(lengths):
            raise ValueError('Triangle side lengths fail the triangle inequality')
    facts.length_unit = next(iter(units), '')
    return facts


def _without_units(text):
    return re.sub(r'(?<=[\d)])(?:cm|mm|m|㎝)(?![A-Za-z])|[°˚]', '', text)


def _work(text):
    text = re.sub(r'^답(?:은|이)?[:=]?', '', text).strip('∴')
    text = re.sub(r'^(?:따라서|정리하면|그러므로|그러면)[:,]?', '', text)
    if definition := _LABEL_DEFINITION.fullmatch(text):
        text = f'{definition[1] or definition[2]}={definition[3]}'
    elif definition := _VARIABLE_DEFINITION.fullmatch(text):
        text = f'{definition[1]}={definition[2] or definition[3]}'
    reason_head = re.match(
        r'^(?P<reason>[가-힣A-Z0-9∠/+°]+?(?:으므로|이므로|라서|아서|어서|하므로|때문에))[:,]?', text)
    if reason_head:
        text = text[reason_head.end():]
    reason_tail = re.search(r'\(([가-힣][가-힣0-9°]+)\)$', text)
    if reason_tail:
        text = text[:reason_tail.start()]
    reasons = tuple(part for part in (reason_head['reason'] if reason_head else '', reason_tail[1] if reason_tail else '') if part)
    return text.strip(':,'), reasons


def _claims(phrases, available):
    choices = []
    for phrase in phrases:
        if re.search(r'아니|않|불가능|같지않|다르', phrase):
            return None
        matches = {rule for rule in available if rule in _REASONS and re.search(_REASONS[rule][0], phrase)}
        if '삼각형' in phrase and '이등변' in phrase and '내각' not in phrase:
            matches.discard('triangle_sum')
        if '대각선' in phrase:
            matches.discard('opposite_sides')
            matches.discard('parallelogram_angles')
        if '반지름' in phrase:
            matches.discard('isosceles_sides')
        if not matches:
            return None
        choices.append(matches)
    return choices


def _shape_signature(text, facts):
    normalized = re.sub(r'\((\d+(?:\.\d+)?|[xyz])\)', r'\1', _ATOM.sub(
        lambda match: facts.part(match[0]), text))
    return unwrap_parentheses(normalized)


def _opposite_pairs(shape):
    first, second, third, fourth = _sides(shape)
    return (frozenset((first, third)), frozenset((second, fourth)))


@dataclass
class PropertyProblem:
    type_code: str
    goal: str
    answer: Fraction
    facts: _Facts
    unit: str = ''

    instruction = '그림에서 적용한 성질과 그 성질로 연결되는 식을 한 줄씩 적어 주세요.'
    unreadable_step = '각이나 선분의 이름이 들어간 관계식과 계산을 한 줄씩 적어 주세요.'

    @property
    def key(self):
        return (self.type_code, self.facts.shape, self.facts.lines, tuple(sorted(self.facts.linear(self.goal).items())),
                tuple(sorted(signature for rule, signature in self.facts.seen if rule == 'given')))

    def is_work(self, text):
        if not isinstance(text, str) or not 0 < len(text) <= MAX_TEXT:
            return False
        compact = ''.join(text.split())
        return bool(re.search(r'=|＝|∠|\\angle|°|˚|\d|이등분|외심|내심|대변|대각선|∥|//', text)
                    or _LABEL_DEFINITION.fullmatch(compact) or _VARIABLE_DEFINITION.fullmatch(compact))

    def _proof(self, first, second, rule):
        facts = self.facts
        signature = _signature(_add(facts.linear(first), facts.linear(second), -1))
        if not signature:
            return False
        if (rule, signature) in facts.seen:
            return True
        terms = frozenset(_shape_signature(expr, facts) for expr in (first, second))
        for left, right in facts.rules.get(rule, ()):
            substituted = frozenset(_shape_signature(facts.numeric_replacement(expr), facts) for expr in (left, right))
            if terms == substituted:
                return True
        return False

    def _touches_goal(self, parts, goal):
        related = goal.keys() - {''}
        given = [self.facts.linear(left).keys() | self.facts.linear(right).keys()
                 for left, right in self.facts.rules.get('given', ())]
        previous = set()
        while related != previous:
            previous = related
            related = related | {name for claim in given if claim & related for name in claim if name}
        return any(self.facts.linear(part).keys() & related for part in parts)

    def _radius_perimeter(self):
        """두 반지름과 길이가 주어진 현으로 이루어진 삼각형의 둘레만 사용한다."""
        if self.type_code != CIRCUMCENTER or not re.fullmatch(_SIDE, self.goal):
            return None
        radii = self.facts.radii
        if self.facts.part(self.goal) not in radii:
            return None
        given = self.facts.rules.get('given', ())
        if any(re.search('[xyz]', left + right) for left, right in given):
            return None
        for formula, total in given:
            sides = set(formula.split('+'))
            if len(sides) == 3 and len(sides & radii) == 2:
                chord, = sides - radii
                length = self.facts.givens.get(chord, '')
                if re.fullmatch(r'\d+(?:\.\d+)?', length):
                    return formula, chord, Fraction(length), Fraction(total)
        return None

    def _substitution_patterns(self, values):
        """Record only visible equations with named quantities and a scalar side.

        Collapse labels via the geometry rule, never via equal numerical answers.
        The rule itself must also be demonstrated before a pattern can be used.
        """
        if not re.fullmatch(_RELATION_LABEL, self.goal):
            return
        goal = self.facts.part(self.goal)
        for left, right in zip(values, values[1:]):
            if not left.keys() - {''}:
                left, right = right, left
            if right.keys() - {''}:
                continue
            multiplier = Fraction()
            offset = left.get('', 0)
            for name, coefficient in left.items():
                if not name:
                    continue
                if name == goal or self._proof(name, goal, _CORE[self.type_code]):
                    multiplier += coefficient
                elif (given := self.facts.givens.get(name)) and re.fullmatch(r'\d+(?:\.\d+)?', given):
                    offset += coefficient * Fraction(given)
                else:
                    break
            else:
                if multiplier and (multiplier != 1 or offset):
                    yield ('geometry_substitution', multiplier, offset, right.get('', 0))

    def _implicit_target(self, resolved, parts, symbol):
        """Match structure before checking arithmetic, including an incorrect substitution."""
        if 'geometry_properties_justified' not in resolved or len(parts) != 2:
            return False
        left, right = map(self.facts.linear, parts)
        if (left.keys() | right.keys()) - {symbol, ''}:
            return False
        if symbol in right:
            left, right = right, left
        if symbol not in left or symbol in right:
            return False
        multiplier, offset = left[symbol], left.get('', 0)
        # An isolated x = answer never establishes what x stands for.
        if multiplier == 1 and not offset:
            return False
        for item in resolved:
            if not isinstance(item, tuple) or item[0] != 'geometry_substitution':
                continue
            _, coefficient, constant, total = item
            if (multiplier == coefficient or (offset and offset == constant)
                    or (offset and right.get('', 0) == total)):
                return True
        return False

    def _equal_angle_partition(self, parts, values, resolved):
        """Recognize division of a verified base-angle sum into its equal parts."""
        if self.type_code != ISOSCELES_ANGLES or not re.fullmatch(_ANGLE, self.goal):
            return False
        goal = self.facts.part(self.goal)
        for left, right in self.facts.rules.get('isosceles_angles', ()):
            pair = {self.facts.part(left), self.facts.part(right)}
            if goal not in pair:
                continue
            if dict.fromkeys(pair, 1) in values and any(not value.keys() - {''} for value in values):
                resolved.add('geometry_base_angle_sum')
            forms = []
            if 'geometry_base_angle_sum' in resolved:
                forms.append(f'({2 * self.answer})/2')
            for triangle, total in self.facts.rules.get('triangle_sum', ()):
                angles = {self.facts.part(name) for name in triangle.split('+')}
                if pair <= angles and len(angles) == 3:
                    vertex, = angles - pair
                    given = self.facts.givens.get(vertex, '')
                    if re.fullmatch(r'\d+(?:\.\d+)?', given):
                        forms.append(f'({total}-{given})/2')
            expected = {formula_key(form, reduce_fractions=False) for form in forms} - {None}
            if any(formula_key(part, reduce_fractions=False) in expected for part in parts):
                return True
        return False

    def _bind_symbols(self, parts, resolved):
        """Return provisional bindings. Commit them only after validating the entire row."""
        aliases = {item[1]: item[2] for item in resolved
                   if isinstance(item, tuple) and len(item) == 3 and item[0] == 'geometry_alias'}
        given = self.facts.symbol_kinds.keys() | _SYMBOLS.intersection(self.facts.basis)
        unknown = _SYMBOLS.intersection(''.join(parts)) - given - aliases.keys()
        if unknown:
            labels = [aliases.get(part, part) for part in parts
                      if (part in aliases or part in self.facts.symbol_kinds
                          or re.fullmatch(_RELATION_LABEL, part) and part[-1] not in _SYMBOLS)]
            if labels and unknown <= set(parts):
                goal = self.facts.part(self.goal) if re.fullmatch(_RELATION_LABEL, self.goal) else None
                referent = next((part for part in labels if self.facts.part(part) == goal), labels[0])
                aliases.update(dict.fromkeys(unknown, referent))
            elif len(unknown) == 1 and self._implicit_target(resolved, parts, symbol := next(iter(unknown))):
                aliases[symbol] = self.goal
            else:
                raise _ExpressionIssue('geometry_alias_unresolved', '식에 쓴 문자가 어떤 길이나 각을 나타내는지 알려 주세요.')
        return aliases

    def check_step(self, text, resolved, *, require_reasoning=False):
        normalized, unit_evidence = geometry_measurements(_clean(text), self.facts.length_unit, resolved)
        if re.search(r'(?<=[\d)])(?:(?:cm|mm|dm|km|m|㎝)(?:\^[23]|[²³])|mL|ml|L)', normalized):
            return False, False, 'geometry_properties_wrong_unit', '선분의 길이에는 길이 단위를 사용해 주세요.'
        written, phrases = _work(normalized)
        work = _without_units(written)
        if re.fullmatch(rf'{_SIDE}//{_SIDE}', work):
            pairs = _opposite_pairs(self.facts.shape) if len(self.facts.shape) == 4 else ()
            valid = frozenset(map(self.facts.part, work.split('//'))) in pairs
            if valid and all(re.search(r'평행사변형|대변', phrase) and not re.search(r'않|아니', phrase)
                             for phrase in phrases):
                return True, False, 'geometry_properties_step', '대변의 평행 관계를 확인했어요.'
            return False, False, 'geometry_properties_wrong_relation', '평행한 대변의 이름과 근거를 확인해 보세요.'
        parts = work.split('=')
        if any(not part for part in parts) or len(parts) > 6:
            raise ValueError('Unsupported geometry equation')
        aliases = self._bind_symbols(parts, resolved)
        symbols = dict(self.facts.symbol_kinds)
        symbols.update({name: symbols.get(label, 'angle' if label.startswith('∠') else 'length')
                        for name, label in aliases.items()})
        kinds = _quantity_kinds(work, symbols)
        if not kinds:
            kinds.add('angle' if self.unit == '°' else 'length')
        if '°' in normalized:
            kinds.add('angle')
        length_units = {match.replace('㎝', 'cm') for match in re.findall(r'(?<=[\d)])(?:cm|mm|dm|km|m|㎝)', normalized)}
        if length_units:
            kinds.add('length')
        dimension = 0 if 'angle' in kinds else 1
        dimensions = dict.fromkeys(_ATOM.findall(work), dimension)
        if (len(kinds) > 1 or len(length_units) > 1 or
                length_units and self.facts.length_unit and self.facts.length_unit not in length_units or
                inconsistent_dimensions(written.split('='), dimensions, expected=dimension,
                                        allow_ratio=len(parts) > 1)):
            return False, False, 'geometry_properties_wrong_unit', '각도와 선분의 길이에 알맞은 단위를 확인해 보세요.'
        declaration = len(parts) == 2 and any(part in _SYMBOLS for part in parts) and any(
            re.fullmatch(_RELATION_LABEL, part) for part in parts)
        parts = [_ATOM.sub(lambda m: aliases.get(m[0][-1], m[0]), part) for part in parts]
        values = tuple(map(self.facts.linear, parts))
        goal = self.facts.linear(self.goal)
        if any(not self.facts.implies(_add(a, b, -1)) for a, b in zip(values, values[1:])):
            if declaration:
                return False, False, 'geometry_alias_conflict', '앞에서 정한 문자가 어떤 길이나 각을 뜻하는지 확인해 주세요.'
            return False, False, 'geometry_properties_wrong_relation', '확인한 각이나 선분을 이 관계에 다시 짝지어 보세요.'
        evidence = {('geometry_alias', key, label) for key, label in aliases.items()}
        evidence.update(self._substitution_patterns(values))
        final = (len(parts) == 1 and set(values[0]) <= {''} or
                 len(parts) > 1 and goal in values and any(not set(value) - {''} for value in values))
        if len(parts) == 1 and self.facts.known_value(values[0]) != self.answer:
            return False, False, 'geometry_properties_wrong_value', '찾으려는 양과 계산한 값을 다시 비교해 보세요.'
        core = _CORE[self.type_code]
        options = _claims(phrases, self.facts.rules)
        if options is None or any(not any(
                self._proof(first, second, rule)
                for first, second in zip(parts, parts[1:]) for rule in choices) for choices in options):
            return False, False, 'geometry_properties_wrong_reason', '이 식에 쓴 성질이 그림에서 확인한 조건에 맞는지 살펴보세요.'
        resolved.update(evidence, unit_evidence)
        if self._equal_angle_partition(parts, values, resolved):
            resolved.add('geometry_properties_justified')
        relevant = self.type_code != OPPOSITE_SIDES or self._touches_goal(parts, goal)
        if relevant and (not final or options or any(re.search(r'∠[A-Z]|[A-Z]{2}', part) and
                                                       self.facts.linear(part) != goal for part in parts)) and any(
                self._proof(first, second, core) for first, second in zip(parts, parts[1:])):
            resolved.add('geometry_properties_justified')
        if final and require_reasoning and 'geometry_properties_justified' not in resolved:
            return True, False, 'geometry_properties_reasoning_required', '값이 맞아요. ' + _REASONS[core][1]
        if final:
            return True, True, 'geometry_properties_answer', '그림의 조건과 계산이 일치해요.'
        if declaration:
            return True, False, 'geometry_alias_definition', '문자가 나타내는 길이나 각을 확인했어요.'
        return True, False, 'geometry_properties_step', '이 관계를 확인했어요. 이어서 찾으려는 양을 계산해 보세요.'

    def help(self, verification, action):
        if action == 'answer':
            if perimeter := self._radius_perimeter():
                _, chord, length, total = perimeter
                return ('외심에서 세 꼭짓점까지의 거리는 모두 같아요. '
                        f'둘레에서 {chord}의 길이를 빼면 같은 길이인 두 반지름의 합이 남으므로 '
                        f'{self.goal}=({total}−{length})÷2={self.answer}{self.unit}입니다.')
            return f'확인한 도형 조건으로 구한 값은 {self.answer}{self.unit}예요.'
        return _REASONS[_CORE[self.type_code]][1]


def _criteria(quad, diagonal):
    a, b, c, d = quad
    first, second, third, fourth = _sides(quad)
    pair_a, pair_b = frozenset((first, third)), frozenset((second, fourth))
    side_a = tuple(sorted(pair_a))
    side_b = tuple(sorted(pair_b))
    angle_a, angle_b, angle_c, angle_d = (_shape_angle(quad, vertex) for vertex in quad)
    options = {
        'opposite_parallel': ((side_a, '//'), (side_b, '//')),
        'opposite_sides': ((side_a, '='), (side_b, '=')),
        'one_side_pair': ((side_a, '='), (side_a, '//')),
        'other_side_pair': ((side_b, '='), (side_b, '//')),
        'opposite_angles': (((angle_a, angle_c), '='), ((angle_b, angle_d), '=')),
    }
    if diagonal and diagonal not in quad:
        options['bisecting_diagonals'] = (
            ((_side(a, diagonal), _side(c, diagonal)), '='),
            ((_side(b, diagonal), _side(d, diagonal)), '='),
        )
    return options


def _relations(text, facts):
    relations = set()
    for match in _RELATION_CHAIN.finditer(text):
        terms = re.split(r'(=|//)', match[0])
        relations.update((frozenset((facts.part(a), facts.part(b))), op)
                         for a, op, b in zip(terms[::2], terms[1::2], terms[2::2]))
    return relations


def _criterion_goal(target, quad, facts):
    if '평행사변형' in target and re.search(r'설명|증명|판별|인지|인가|어떤사각형', target):
        return 'shape', frozenset(), None
    if goal := re.search(rf'({_SIDE})(?:와|과)({_SIDE})의(평행관계|관계기호)', target):
        return ('symbol' if goal[3] == '관계기호' else 'relation',
                frozenset((facts.part(goal[1]), facts.part(goal[2]))), None)
    if goal := re.search(rf'({_SIDE})(?:와|과)평행한변', target):
        side = facts.part(goal[1])
        sides = _sides(quad)
        if side not in sides:
            raise ValueError('Unknown quadrilateral side')
        other = sides[(sides.index(side) + 2) % 4]
        return 'side', frozenset((side, other)), other
    return None


_CRITERION_HINTS = {
    'opposite_parallel': ('두 쌍의 대변이 각각 평행', r'두쌍의대변.*평행'),
    'opposite_sides': ('두 쌍의 대변의 길이가 각각 같음', r'두쌍의대변.*길이.*같'),
    'one_side_pair': ('한 쌍의 대변이 평행하고 길이도 같음', r'한쌍의대변.*(?:평행.*길이.*같|길이.*같.*평행)'),
    'other_side_pair': ('한 쌍의 대변이 평행하고 길이도 같음', r'한쌍의대변.*(?:평행.*길이.*같|길이.*같.*평행)'),
    'opposite_angles': ('두 쌍의 대각의 크기가 각각 같음', r'두쌍의대각.*같'),
    'bisecting_diagonals': ('두 대각선이 서로를 이등분함', r'(?:두)?대각선.*서로.*이등분'),
}


@dataclass
class CriterionProblem:
    goal: tuple
    facts: _Facts
    given: set
    criterion: str
    support: frozenset
    type_code = PARALLELOGRAM_CRITERIA
    instruction = '사각형이 평행사변형이 되는 조건과 그림의 표시가 어떻게 연결되는지 적어 주세요.'
    unreadable_step = '그림에 표시된 각이나 변을 관계식으로 적어 주세요.'

    @property
    def key(self):
        kind, relation, other = self.goal
        return (self.type_code, (kind, tuple(sorted(relation)), other), self.criterion, tuple(sorted(
            (tuple(sorted(labels)), op) for labels, op in self.given)))

    def is_work(self, text):
        return isinstance(text, str) and 0 < len(text) <= MAX_TEXT and bool(
            re.search(r'[A-Z]{2}|평행|이등분|∥|//|SSS|SAS|대각', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work, phrases = _work(_clean(text))
        work = _without_units(work)
        kind, relation, other = self.goal
        target = (relation, '//')
        relations = _relations(work, self.facts)
        statements = (work, *phrases)
        explicit = any(re.search(_CRITERION_HINTS[self.criterion][1], phrase) for phrase in statements)
        if any(re.search(r'아니|않|불가능|다름|다르', phrase) for phrase in statements) or (
                phrases and not explicit):
            return False, False, 'geometry_properties_wrong_reason', self.instruction
        actual_parallel = {(pair, '//') for pair in _opposite_pairs(self.facts.shape)}
        rest = _RELATION_CHAIN.sub('', work)
        if relations - (self.given | actual_parallel) or rest not in {'', '//'} and re.search(r'=|//', rest):
            return False, False, 'geometry_properties_wrong_relation', '이 관계를 뒷받침하는 표시가 있는지 확인해 보세요.'
        resolved.update(relations & self.support)
        if explicit or self.support <= resolved:
            resolved.add('geometry_properties_justified')
        shape = re.fullmatch(r'(?:사각형([A-Z]{4})(?:는|이|은))?평행사변형(?:이다|입니다)?', work) if kind == 'shape' else None
        if shape and shape[1] and not any(shape[1] in polygon + polygon[:-1]
                                         for polygon in (self.facts.shape, self.facts.shape[::-1])):
            return False, False, 'geometry_properties_wrong_relation', '문제에서 주어진 사각형의 이름을 확인해 보세요.'
        final = (bool(shape)
                 or kind != 'shape' and target in relations
                 or kind == 'symbol' and work == '//'
                 or kind == 'side' and re.fullmatch(_SIDE, work) and self.facts.part(work) == other)
        if not final and not relations and not explicit:
            return False, False, 'geometry_properties_wrong_relation', self.instruction
        if final and require_reasoning and 'geometry_properties_justified' not in resolved:
            return True, False, 'geometry_properties_reasoning_required', self.instruction
        if final:
            return True, True, 'geometry_properties_answer', '그림의 조건으로 평행사변형이 되는 근거를 확인했어요.'
        return True, False, 'geometry_properties_step', '이 관계가 어떤 평행사변형 조건에 해당하는지 연결해 보세요.'

    def help(self, verification, action):
        if action == 'answer':
            kind, relation, other = self.goal
            result = {'shape': '평행사변형', 'side': other, 'symbol': '∥', 'relation': '∥'.join(sorted(relation))}[kind]
            return f'조건을 비교하면 답은 {result}이에요.'
        return '그림의 표시에서 ' + _CRITERION_HINTS[self.criterion][0] + '을 확인할 수 있는지 살펴보세요.'


def _prepare_criteria(target, text, quad, diagonal):
    points = set(quad)
    if diagonal:
        points.add(diagonal)
    facts = _Facts(points, (), quad)
    givens = _relations(text, facts)
    goal = _criterion_goal(target, quad, facts)
    if not goal:
        return None, None
    for left, right, _ in _equations(text):
        if re.fullmatch(_RELATION_LABEL, left) and _ATOM.fullmatch(right) and right[-1] not in 'xyz':
            givens.add((frozenset((facts.part(left), facts.part(right))), '='))
    for criterion, items in _criteria(quad, diagonal).items():
        support = frozenset((frozenset(pair), op) for pair, op in items)
        if support <= givens:
            return CriterionProblem(goal, facts, givens, criterion, support), None
    return None, '평행사변형이 되는 조건을 확인할 수 있도록 대변, 대각 또는 대각선에 표시된 관계를 알려 주세요.'


def _angle_goal(goal, equations):
    variables = set(re.findall(r'[xyz]', goal))
    return '∠' in goal or any(left.startswith('∠') and variables.intersection(re.findall(r'[xyz]', right))
                             for left, right, _ in equations)


def prepare_properties(target, notes=''):
    """은행 문항과 사진에서 확인한 점·각·길이를 같은 검증기로 처리한다."""
    if not isinstance(target, str) or not isinstance(notes, str) or len(target) + len(notes) > MAX_TEXT:
        return None, None
    try:
        body = _clean(re.sub(r'[\r\n]+', '.', target))
        text = body + '.' + _clean(re.sub(r'[\r\n]+', '.', notes))
        triangles, quad = _source_shape(text)
        center = re.search(_CENTER, text)
        diagonal = _diag_center(text, quad)
        para = bool(re.search(r'평행사변형[A-Z]{4}', text))
        if quad and not para and re.search(r'평행한변|관계기호|평행관계|평행사변형', body):
            return _prepare_criteria(body, text, quad, diagonal)
        goal = _goal(body, center)
        if not goal or not (triangles or para):
            if '외심' in text or '내심' in text or para:
                return None, '어느 도형의 점·각·변이 주어졌는지와 구할 값을 확인해 주세요.'
            return None, None
        equations = _equations(text)
        length_goal = not _angle_goal(goal, equations)
        if center:
            code = CIRCUMCENTER if center[3] == '외심' else INCENTER
        elif para:
            code = (BISECTING_DIAGONALS if diagonal else OPPOSITE_SIDES) if length_goal else PARALLELOGRAM_ANGLES
        elif not length_goal and any(re.fullmatch(_SIDE, a) and re.fullmatch(_SIDE, b) for a, b, _ in equations):
            code = ISOSCELES_ANGLES
        elif length_goal and any(left.startswith('∠') for left, _, _ in equations):
            code = ISOSCELES_SIDES
        else:
            return None, None
        facts = _model(text, goal, triangles, quad if para else None, center, diagonal)
        if facts.rules.get(_CORE[code]):
            answer = facts.known_value(facts.linear(goal))
            if answer is not None:
                return PropertyProblem(code, goal, answer, facts, facts.length_unit if length_goal else '°'), None
        return None, '같은 길이·각도 또는 도형에서 확인한 점의 위치를 더 알려 주세요.'
    except (ArithmeticError, ValueError, TypeError):
        return None, '각과 선분의 표기나 그림 조건이 서로 맞는지 확인해 주세요.'


def select_criterion_answer(answer, part):
    """은행에 저장된 순서대로 사각형 증명 빈칸 하나의 정답을 골라낸다."""
    if type(part) is not int or not 1 <= part <= 10:
        raise ValueError('Invalid proof blank')
    markers = list(_PART_MARKER.finditer(answer))
    if markers:
        if part > len(markers) or markers[part-1][1] != '가나다라마바사아자차'[part-1]:
            return None
        start = markers[part-1].end()
        end = markers[part].start() if part < len(markers) else len(answer)
        return answer[start:end].strip()
    values = answer.split(',')
    return values[part-1].strip() if part <= len(values) else None


def matches_catalog_answer(problem, answer):
    if not isinstance(answer, str):
        return False
    # Numbered bank answers sometimes include a worked solution after the first math span.
    found = re.match(r'^\s*\$([^$]+)\$', answer)
    if found:
        answer = found[1]
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError, TypeError):
        return False

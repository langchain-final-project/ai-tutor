"""검수된 길이·각과 대응 순서를 이용한 기본 합동·닮음 풀이 검증."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, permutations
import re

from .geometry_exact import formula_key, inconsistent_dimensions
from .measurement_units import normalize_measurements
from .step_verifier import MAX_TEXT, _ExpressionIssue, expression_value, normalize_math_text


CONGRUENT_PARTS = '7205071'
CONGRUENCE_CONDITION = '7205074'
SIMILAR_CORRESPONDENCE = '8207002'
SIMILAR_PARTS = '8207005'
SIMILARITY_CONDITION = '8207009'
SIMILAR_COMMON_ANGLE = '8207011'
SIMILAR_PARALLEL = '8207021'
TRIANGLE_MIDSEGMENT = '8207036'
MIDPOINT_PARALLEL = '8207037'
SIMILAR_LENGTH_TYPES = {
    SIMILAR_COMMON_ANGLE: ((2, 2, '07'), '공통각을 이용한 AA 닮음과 변의 길이',
                           '두 삼각형의 공통각과 크기가 같은 다른 각을 찾아 대응변을 짝지어요.'),
    SIMILAR_PARALLEL: ((2, 2, '07'), '삼각형에서 평행선과 선분의 길이의 비',
                       '평행한 선분이 만드는 두 삼각형에서 대응하는 변을 찾아 같은 순서로 비례식을 세워요.'),
    TRIANGLE_MIDSEGMENT: ((2, 2, '07'), '삼각형의 두 변의 중점을 연결한 선분',
                          '두 점이 각각 어느 변의 중점인지 찾고, 두 중점을 이은 선분과 나머지 변을 비교해요.'),
    MIDPOINT_PARALLEL: ((2, 2, '07'), '삼각형의 중점을 지나 다른 변에 평행한 선분',
                        '주어진 중점과 평행한 두 선분을 확인하고, 다른 변도 어떻게 나뉘는지 알아보세요.'),
}
_HALF_SCALE_TYPES = {TRIANGLE_MIDSEGMENT, MIDPOINT_PARALLEL}
TRIANGLE_TYPES = {
    CONGRUENT_PARTS: '합동인 도형의 성질',
    CONGRUENCE_CONDITION: '삼각형의 합동조건',
    SIMILAR_CORRESPONDENCE: '닮은 도형의 대응 관계',
    SIMILAR_PARTS: '평면도형에서 닮음의 성질',
    SIMILARITY_CONDITION: '삼각형의 닮음 조건의 활용',
}

_SHAPE = r'[A-Z]{3,5}'
_SIDE = r'[A-Z]{2}'
_ANGLE = r'∠(?:[A-Z]{3}|[A-Z])'
_PART = rf'(?:{_ANGLE}|{_SIDE})'
_NUMBER = r'(?:[0-9]{1,6}(?:\.[0-9]{1,6}|/[0-9]{1,6})?|\([0-9]{1,6}/[0-9]{1,6}\))'
_RATIO = re.compile(rf'({_NUMBER}):({_NUMBER})')
_LABELS = r'(?<![A-Za-z])(?:∠[A-Z]{3}|∠[A-Z]|[A-Z]{2})(?![A-Za-z])'
_CRITERION = r'(?<![A-Z])(?:SSS|SAS|ASA|AA)(?![A-Z])'
_SSA = re.compile(r'(?<![A-Z])SSA(?![A-Z])')
_NEGATED_CONDITION = re.compile(r'(?:은|는)?(?:합동|닮음)?(?:조건)?(?:이|가|은|는)?아니')
_PAIR = re.compile(rf'[△□]?({_SHAPE})([≡∼])[△□]?({_SHAPE})')
_TRIANGLE = re.compile(r'(?:△|삼각형)([A-Z]{3})(?![A-Z])')
_SIDE_RATIO = re.compile(rf'\(*({_SIDE})\)*[:/]\(*({_SIDE})\)*')
_SIDE_PRODUCT = re.compile(rf'\(*({_SIDE})\)*[*·]\(*({_SIDE})\)*')
_UNKNOWN = r'(?<![A-Za-z])x(?![A-Za-z])'


def _compact(text):
    if len(text) > MAX_TEXT:
        raise ValueError('Geometry text is too long')
    text = re.sub(r'\\(?:triangle|bigtriangleup)\b', '△', text)
    text = re.sub(r'\\square\b', '□', text)
    text = re.sub(r'\\(?:cong|equiv)\b', '≡', text)
    text = re.sub(r'\\(?:backsim|sim|propto)\b|[∽~∞]', '∼', text)
    text = re.sub(r'\\angle\b', '∠', text)
    text = re.sub(r'\\(?:degree|circ)\b', '°', text)
    text = re.sub(r'\\perp\b', '⊥', text)
    text = re.sub(r'\\parallel\b|[∥‖]|\|\|', '//', text)
    for _ in range(2):
        text = re.sub(r'\\(?:overline|mathrm|text|mathbf|boldsymbol)\s*\{([A-Za-z0-9∼\s]+)\}',
                      lambda match: match[1].replace('∼', ''), text)
    text = text.replace('^{°}', '°').replace('^°', '°').replace('°도', '°').replace('：', ':')
    text = re.sub(r'(?<=[A-Z])\s+(?=[A-Z])', '', text)
    text = re.sub(r'(?<![가-힣])각\s*(?=[A-Z])', '∠', text)
    text = re.sub(r'(?<=\d)\s*도(?!형)', '°', text)
    text = re.sub(r'(\b[A-Z]{2})\s*의\s*길이(?:가|는|이|은)\s*(?=[$\s]*(?:\d|\(|\\(?:dfrac|tfrac|frac)))', r'\1=', text)
    text = re.sub(r'(∠[A-Z]{1,3})(?:의\s*크기)?\s*(?:가|는|이|은)\s*(?=\d)', r'\1=', text)
    text = re.sub(r'(?<=\d)\s+(?=\d)', '?', normalize_math_text(text))
    return ''.join(text.split()).replace('–', '-').replace('—', '-').rstrip('.。\\')


def _number(text):
    try:
        return Fraction(text.strip('()'))
    except ZeroDivisionError as error:
        raise _ExpressionIssue('division_by_zero', '분모에는 0을 쓸 수 없어요.') from error


def _ratio_value(match):
    numerator, denominator = map(_number, match.groups())
    if denominator == 0:
        raise _ExpressionIssue('division_by_zero', '비의 뒤 항에는 0을 쓸 수 없어요.')
    return numerator / denominator


def _side(first, second):
    return ''.join(sorted((first, second)))


def _shape_angle(shape, vertex):
    index = shape.index(vertex)
    arms = sorted((shape[index - 1], shape[(index + 1) % len(shape)]))
    return '∠' + arms[0] + vertex + arms[1]


def _part(label, shapes):
    if not label.startswith('∠'):
        return _side(*label) if len(label) == 2 and label[0] != label[1] else None
    if len(label) == 4:
        first, vertex, second = label[1:]
        return '∠' + min(first, second) + vertex + max(first, second) if len(set(label[1:])) == 3 else None
    if len(label) == 2:
        matching = {_shape_angle(shape, label[1]) for shape in shapes if label[1] in shape}
        return next(iter(matching)) if len(matching) == 1 else None
    return None


def _described_pair(text):
    if relation := _PAIR.search(text):
        return relation[1], relation[3]
    pair = re.search(rf'(?:△|□|삼각형|사각형|도형)({_SHAPE})(?:와|과|,)(?:△|□|삼각형|사각형|도형)?({_SHAPE})', text)
    return pair.groups() if pair else None


def _angles_of(shape):
    return tuple(_shape_angle(shape, vertex) for vertex in shape)


def _rays_sign(line, pivot, first, second):
    if {pivot, first, second} <= set(line):
        pivot = line.index(pivot)
        return (line.index(first) > pivot) == (line.index(second) > pivot)
    return None


def _angle_rule(first, second, lines, *, common=False):
    if first[2] != second[2]:
        return False
    pivot = first[2]
    for pair in (second[1::2], second[1::2][::-1]):
        signs = [next((value for line in lines if (value := _rays_sign(line, pivot, a, b)) is not None),
                      True if a == b else None) for a, b in zip(first[1::2], pair)]
        if None not in signs and signs[0] == signs[1] and (not common or signs[0]):
            return True
    return False


def _on_line(edge, ray, lines):
    return set(ray) <= set(edge) or any(set(ray + edge) <= set(line) for line in lines)


def _midpoints(text):
    side = rf'(?:선분|변)?({_SIDE})'
    end = r'의?중점(?!(?:이|은|는)?아니|인지)'
    pairs = re.findall(rf'(?:점)?([A-Z])(?:는|가|은|이){side}{end}', text)
    pairs.extend((point, edge) for edge, point in re.findall(
        rf'{side}{end}(?:은|이|인)?(?:점)?([A-Z])(?![A-Z]|(?:이|가|은|는)?아니)', text))
    sep = r'[,，·와과]'
    names = rf'([A-Z](?:{sep}[A-Z]){{1,2}})'
    edges = rf'((?:(?:선분|변)?{_SIDE})(?:{sep}(?:선분|변)?{_SIDE}){{1,2}})'
    prefix = r'(?:(?:△|삼각형)[A-Z]{3}의)?(?:두|세)?(?:선분|변)?'
    groups = re.findall(rf'{names}(?:는|가|은|이)(?:각각)?{prefix}{edges}{end}', text)
    groups.extend((points, sides) for sides, points in re.findall(rf'{edges}{end}을?각각(?:점)?{names}', text))
    for points, sides in groups:
        points = re.findall(r'[A-Z]', points)
        sides = re.findall(_SIDE, sides)
        if len(points) == len(sides):
            pairs.extend(zip(points, sides))
    return {(point, _side(*edge)) for point, edge in pairs if len(set(point + edge)) == 3}


def _lines(text, midpoints):
    dashed = r'[A-Z](?:-[A-Z]){2,4}'
    ordered = rf'(?:{dashed}|[A-Z](?:[,·][A-Z]){{2,4}})'
    tail = (r'(?:는|가|은|이)?(?:각각)?(?:순서대로|순서로)?(?:일직선|한직선)'
            r'(?!(?:이|은|는)?아니|인지|여부|인것같|일수도|으로보|[?？]|(?:위)?에(?:있지않|없|놓이지않))')
    on_segment = r'(?:의)?위(?!가?아니|인지|에(?:있지않|없|있는지))'
    lines = [tuple(re.split(r'[-,·]', match[1])) for match in re.finditer(rf'({ordered}){tail}', text)]
    lines.extend(tuple(re.split(r'[-,·]', match[1]))
                 for match in re.finditer(rf'({ordered})(?:와|과){ordered}{tail}', text))
    lines.extend(tuple(line.split('-')) for pair in re.findall(rf'({dashed})[,，;]({dashed}){tail}', text) for line in pair)
    lines.extend((a, point, b) for point, a, b in re.findall(
        rf'(?:점)?([A-Z])(?:는|가|은|이|을|를)(?:선분|변)?([A-Z])([A-Z]){on_segment}', text))
    lines.extend((a, point, b) for a, b, point in re.findall(
        r'(?:선분|변)([A-Z])([A-Z])(?:의)?위(?:에있는|의|에)점([A-Z])', text))
    for p, q, ab, ac in re.findall(
            rf'(?:점)?([A-Z])[,，·]([A-Z])(?:는|가)(?:각각)?(?:선분|변)?([A-Z]{{2}})[,，·](?:선분|변)?([A-Z]{{2}}){on_segment}', text):
        lines.extend(((ab[0], p, ab[1]), (ac[0], q, ac[1])))
    lines.extend((edge[0], point, edge[1]) for point, edge in sorted(midpoints))
    lines.extend((edge[0], point, edge[1]) for point, _, _, edge in _parallel_intersections(text))
    return list(dict.fromkeys(line for line in lines if len(set(line)) == len(line)))


def _inner_points(first, last, lines):
    for line in lines:
        if {first, last} <= set(line):
            start, end = sorted((line.index(first), line.index(last)))
            yield from line[start + 1:end]


def _nested_mappings(shape, lines):
    for index, vertex in enumerate(shape):
        first, second = shape[index - 1], shape[(index + 1) % 3]
        for p in set(_inner_points(vertex, first, lines)) - set(shape):
            for q in set(_inner_points(vertex, second, lines)) - set(shape) - {p}:
                yield vertex + first + second, vertex + p + q


def _parallel_sides(text):
    pairs = re.findall(rf'({_SIDE})//({_SIDE})(?![A-Z0-9])', text)
    parallel = r'평행(?!하지않|(?:이|은|는)?아니|인지|여부|인것같|일수도|으로보|[?？])'
    pairs.extend(re.findall(rf'({_SIDE})(?:와|과)({_SIDE})(?:는|은)?{parallel}', text))
    pairs.extend(re.findall(rf'({_SIDE})(?:는|가)({_SIDE})(?:와|과|에){parallel}', text))
    pairs.extend((point + through, base) for point, through, base, _ in _parallel_intersections(text))
    return {frozenset((_side(*a), _side(*b))) for a, b in pairs}


def _parallel_intersections(text):
    return re.findall(rf'(?:점)?([A-Z])[은는이가](?:점)?([A-Z])[을를]지나(?:고|면서|는)?(?:변|선분)?({_SIDE})'
                      rf'(?:와|과|에)평행한(?:직선|선분)(?:와|과)(?:변|선분)?({_SIDE})(?:의|와의|과의)?교점'
                      r'(?!(?:이|은|는)?아니|인지|여부|인것같|일수도|으로보|[?？])', text)


def _bases(pair):
    return tuple(_side(*shape[1:]) for shape in pair)


def _parallel_bases(mapping, parallel, lines):
    outer, inner = _bases(mapping)
    for edges in parallel:
        if len(edges) == 2:
            a, b = edges
            if (_on_line(a, outer, lines) and _on_line(b, inner, lines)
                    or _on_line(b, outer, lines) and _on_line(a, inner, lines)):
                return True
    return False


def _midpoint_pair(pair):
    first, second = pair
    return ((p, _side(first[0], a)) for a, p in zip(first[1:], second[1:]))


class _Facts:
    def __init__(self, text, shapes, lines, parallel, midpoints):
        self.shapes = shapes
        self.values = {}
        self.groups = {}
        self.lines = lines
        self.parallel = parallel
        self.midpoints = midpoints
        if any(len(shape) == 3 and set(shape) <= set(line) for shape in shapes for line in self.lines):
            raise ValueError('A triangle cannot have three collinear vertices')
        for shape in shapes:
            for part in (*_angles_of(shape), *(_side(a, b) for a, b in combinations(shape, 2))):
                self.groups[part] = {part}
        for match in re.finditer(rf'({_PART})=({_PART})(?=$|[^A-Z])', text):
            if (first := _part(match[1], shapes)) and (second := _part(match[2], shapes)):
                self.link(first, second)
        units = set()
        for match in re.finditer(rf'({_PART})=({_NUMBER})(cm|㎝|mm|m|°)?(?![A-Za-z0-9√/±^]|\.(?=\d))', text):
            if part := _part(match[1], shapes):
                if match[3]:
                    if part.startswith('∠') != (match[3] == '°'):
                        raise ValueError('Inconsistent geometry unit')
                    if match[3] != '°':
                        units.add(match[3].replace('㎝', 'cm'))
                self.assign(part, _number(match[2]))
        if len(units) > 1:
            raise ValueError('Mixed triangle length units')
        self.length_unit = next(iter(units), None)
        if len({edge for _, edge in midpoints}) != len(midpoints):
            raise ValueError('A segment cannot have two distinct midpoints')
        for p, (first, second) in midpoints:
            if any({p, first, second} <= set(line) and
                   (line.index(first) < line.index(p)) == (line.index(second) < line.index(p)) for line in lines):
                raise ValueError('Midpoint outside its segment')
            self.link(_side(first, p), _side(second, p))
        angles = tuple(part for part in self.groups if part.startswith('∠'))
        for first, second in combinations(angles, 2):
            if _angle_rule(first, second, self.lines):
                self.link(first, second)
        for first, second in re.findall(r'([A-Z]{2})⊥([A-Z]{2})', text):
            for angle in angles:
                a, v, b = angle[1:]
                av, bv = a + v, b + v
                if (_on_line(first, av, self.lines) and _on_line(second, bv, self.lines)
                        or _on_line(second, av, self.lines) and _on_line(first, bv, self.lines)):
                    self.assign(angle, Fraction(90))
        self.complete()

    def group(self, part):
        return self.groups.setdefault(part, {part})

    def link(self, first, second):
        if first.startswith('∠') != second.startswith('∠'):
            raise ValueError('Mismatched geometry quantities')
        group = self.group(first) | self.group(second)
        known = {self.values[part] for part in group if part in self.values}
        if len(known) > 1:
            raise ValueError('Conflicting triangle facts')
        for part in group:
            self.groups[part] = group
        if known:
            self.assign(first, next(iter(known)))

    def assign(self, part, value):
        if value <= 0 or (part.startswith('∠') and value >= 180):
            raise ValueError('Impossible triangle fact')
        for related in self.group(part):
            if related in self.values and self.values[related] != value:
                raise ValueError('Conflicting triangle facts')
            self.values[related] = value

    def equal(self, first, second):
        return first == second or second in self.groups.get(first, ()) or (
            first in self.values and self.values[first] == self.values.get(second))

    def complete(self):
        while True:
            count = len(self.values)
            for shape in self.shapes:
                if len(shape) == 3:
                    self.complete_sum(_angles_of(shape), (1, 1, 1), 180)
                    lengths = [self.values.get(side) for side in _sides_of(shape)]
                    if all(lengths) and 2 * max(lengths) >= sum(lengths):
                        raise ValueError('Triangle side lengths fail the triangle inequality')
            for line in self.lines:
                for a, m, b in combinations(line, 3):
                    self.complete_sum((_side(a, m), _side(m, b), _side(a, b)), (1, 1, -1), 0)
            if len(self.values) == count:
                return

    def complete_sum(self, parts, signs, total):
        missing = [part for part in parts if part not in self.values]
        subtotal = sum(sign * self.values.get(part, 0) for part, sign in zip(parts, signs))
        if not missing and subtotal != total:
            raise ValueError('Conflicting angle or segment totals')
        if len(missing) == 1:
            self.assign(missing[0], Fraction(total - subtotal, signs[parts.index(missing[0])]))


def _sides_of(shape):
    return tuple(_side(shape[index - 1], vertex) for index, vertex in enumerate(shape))


def _opposite_sides(shape):
    return tuple(_side(shape[index - 1], shape[(index + 1) % len(shape)]) for index in range(len(shape)))


def _side_ratios(facts, first, second):
    return tuple(facts.values[a] / facts.values[b] if a in facts.values and b in facts.values else None
                 for a, b in zip(_sides_of(first), _sides_of(second)))


def _criteria(facts, first, second, similar):
    angle_matches = [facts.equal(a, b) for a, b in zip(_angles_of(first), _angles_of(second))]
    side_matches = [facts.equal(a, b) for a, b in zip(_sides_of(first), _sides_of(second))]
    ratios = _side_ratios(facts, first, second)
    return _criteria_for(angle_matches, side_matches, similar, lambda *indexes: (
        ratios[indexes[0]] is not None and all(ratios[i] == ratios[indexes[0]] for i in indexes)))


def _congruence_parts(angle_matches, side_matches):
    """Keep the actual side and angle indices used for each proof."""
    parts = {}
    if all(side_matches):
        parts['SSS'] = ((0, 1, 2), ())
    for i in range(3):
        if angle_matches[i] and side_matches[i] and side_matches[(i + 1) % 3]:
            parts['SAS'] = ((i, (i + 1) % 3), (i,))
        if side_matches[i] and angle_matches[i - 1] and angle_matches[i]:
            parts['ASA'] = ((i,), (i - 1, i))
    return parts


def _criteria_for(angle_matches, side_matches, similar, same_ratios):
    if not similar:
        return frozenset(_congruence_parts(angle_matches, side_matches))
    valid = set()
    if sum(angle_matches) >= 2:
        valid.add('AA')
    if same_ratios(0, 1, 2):
        valid.add('SSS')
    if any(angle_matches[i] and same_ratios(i, (i + 1) % 3) for i in range(3)):
        valid.add('SAS')
    return frozenset(valid)


def _paired_parts(first, second):
    yield from zip(_angles_of(first), _angles_of(second))
    yield from zip(_sides_of(first), _sides_of(second))
    yield from zip(_opposite_sides(first), _opposite_sides(second))
    yield from zip(first, second)


def _shape_scale(facts, first, second):
    ratios = {ratio for ratio in _side_ratios(facts, first, second) if ratio is not None}
    if len(ratios) > 1:
        raise ValueError('Conflicting corresponding sides')
    return next(iter(ratios), None)


def _same_angles(facts, first, second):
    return sum(facts.equal(a, b) for a, b in zip(_angles_of(first), _angles_of(second))) >= 2


def _given_relation(facts, first, second, similar, *, known_scale=None):
    for a, b in zip(_angles_of(first), _angles_of(second)):
        facts.link(a, b)
    if similar:
        measured_scale = _shape_scale(facts, first, second)
        if known_scale and measured_scale not in (None, known_scale):
            raise ValueError('Measured scale conflicts with the given geometry')
        if scale := known_scale or measured_scale:
            for a, b in zip(_sides_of(first), _sides_of(second)):
                if a in facts.values:
                    facts.assign(b, facts.values[a] / scale)
                if b in facts.values:
                    facts.assign(a, facts.values[b] * scale)
    else:
        for a, b in zip(_sides_of(first), _sides_of(second)):
            facts.link(a, b)
    facts.complete()


def _same_mapping(pair, first, second):
    if set(first) == set(pair[1]) and set(second) == set(pair[0]):
        first, second = second, first
    return len(first) == len(second) and set(zip(first, second)) == set(zip(*pair))


def _length_side_pairs(mapping, parallel=False):
    first, second = mapping
    yield tuple(zip(_sides_of(first), _sides_of(second)))
    if parallel:
        vertex = next(iter(set(first) & set(second)))
        segments = tuple((_side(vertex, a), _side(vertex, b), _side(a, b))
                         for a, b in zip(first, second) if a != vertex)
        yield tuple((whole, remainder) for whole, _, remainder in segments)
        yield tuple((inner, remainder) for _, inner, remainder in segments)


def _complete_parallel_segments(facts, mapping, *, known_scale=None):
    scale = known_scale or _shape_scale(facts, *mapping)
    if scale is None:
        return
    if scale <= 1:
        raise ValueError('Inner triangle is not smaller than the outer triangle')
    _, whole_to_remainder, inner_to_remainder = _length_side_pairs(mapping, parallel=True)
    for (whole, remainder), (inner, _) in zip(whole_to_remainder, inner_to_remainder):
        if remainder in facts.values:
            facts.assign(inner, facts.values[remainder] / (scale - 1))
            facts.assign(whole, facts.values[inner] * scale)
    _given_relation(facts, *mapping, True, known_scale=known_scale)


def _ratio_products(first, second):
    return frozenset((tuple(sorted((first[0], second[1]))), tuple(sorted((first[1], second[0])))))


def _midpoint_halves(mapping):
    return tuple((_side(edge[0], point), _side(edge[1], point)) for point, edge in _midpoint_pair(mapping))


@dataclass(frozen=True)
class TriangleProblem:
    source_text: str
    type_code: str
    pair: tuple[str, str]
    similar: bool
    facts: _Facts
    correspondence: tuple[str, str] | None
    valid_mappings: dict[tuple[str, str], frozenset[str]]
    goals: tuple[tuple[str, str], ...]
    expected: tuple[Fraction | str | None, ...]
    unknown_side: str | None = None

    unreadable_step = '대응하는 꼭짓점 순서나 길이·각의 등식을 한 줄씩 적어 주세요.'

    @property
    def key(self):
        known = sorted(self.facts.values.items())
        equalities = {tuple(sorted(group)) for group in self.facts.groups.values() if len(group) > 1}
        if self.type_code in SIMILAR_LENGTH_TYPES:
            first, second = self.correspondence
            mapping = min(tuple(sorted(zip(first, second))), tuple(sorted(zip(second, first))))
            return (self.type_code, mapping, tuple(known), tuple(sorted(equalities)), self.goals)
        return ('geometry_triangle', self.pair, self.similar, tuple(known), tuple(sorted(equalities)),
                self.goals, tuple(sorted(self.valid_mappings)))

    @property
    def instruction(self):
        if self.type_code in _HALF_SCALE_TYPES:
            return SIMILAR_LENGTH_TYPES[self.type_code][2] + ' 두 길이의 관계와 구한 값을 적어 보세요.'
        if self.type_code in SIMILAR_LENGTH_TYPES:
            return SIMILAR_LENGTH_TYPES[self.type_code][2] + ' 비례식과 구한 길이를 적어 보세요.'
        if any(kind == 'criterion' for kind, _ in self.goals):
            if not self.similar:
                return '두 삼각형에서 길이가 같은 변이나 크기가 같은 각을 찾아 짝지어 보세요.'
            return '대응하는 변과 각의 조건을 적고, 어떤 조건으로 두 삼각형이 합동 또는 닮음인지 설명해 보세요.'
        return '대응하는 꼭짓점의 순서와 이를 이용해 답을 구한 근거를 적어 보세요.'

    def is_work(self, text):
        return re.search(r'∠|△|≡|∼|∽|=|대응|\d|\b(?:SSS|SAS|ASA|AA|[A-Z]{1,3})\b', text) is not None

    def _mapping(self, resolved):
        return next((part[1] for part in resolved if isinstance(part, tuple) and part[0] == 'mapping'),
                    self.correspondence or (self.pair if self.pair in self.valid_mappings else
                                            next(iter(self.valid_mappings)) if len(self.valid_mappings) == 1 else None))

    def _criterion(self, text, mapping):
        if any(not _NEGATED_CONDITION.match(text, marker.end()) for marker in _SSA.finditer(text)):
            return False
        if criteria := set(re.findall(_CRITERION, text)):
            possible = self.valid_mappings.get(mapping, ()) if mapping else {
                condition for choices in self.valid_mappings.values() for condition in choices}
            if not criteria <= set(possible):
                return False
            if ('합동' in text and self.similar) or ('닮음' in text and not self.similar):
                return False
        return True

    def _relation_mapping(self, relation):
        if (relation[2] == '∼') != self.similar:
            return None
        if self.correspondence and _same_mapping(self.correspondence, relation[1], relation[3]):
            return self.correspondence
        return next((pair for pair in self.valid_mappings if _same_mapping(pair, relation[1], relation[3])), None)

    def _demonstrated(self, resolved, mapping=None):
        equal = {entry[1] for entry in resolved if isinstance(entry, tuple) and entry[0] == 'triangle_equal'}
        groups = [entry[1] for entry in resolved if isinstance(entry, tuple) and entry[0] == 'triangle_ratios']

        def stated(a, b):
            return a == b or frozenset((a, b)) in equal

        proved = set()
        for first, second in (mapping,) if mapping else self.valid_mappings:
            angles = [stated(a, b) for a, b in zip(_angles_of(first), _angles_of(second))]
            sides = list(zip(_sides_of(first), _sides_of(second)))

            def same_ratios(*indices):
                wanted = {sides[i] for i in indices}
                inverse = {(b, a) for a, b in wanted}
                return any(wanted <= group or inverse <= group for group in groups)

            proved.update(_criteria_for(angles, [stated(a, b) for a, b in sides], self.similar, same_ratios))
        return proved

    def _completed(self, resolved, require_reasoning):
        if all(('goal', index) in resolved for index in range(len(self.goals))):
            criteria = {entry[1] for entry in resolved if isinstance(entry, tuple) and entry[0] == 'triangle_criterion'}
            mapping = self._mapping(resolved)
            demonstrated = bool(criteria & self._demonstrated(resolved, mapping)) if criteria else 'triangle_reason' in resolved
            if self.type_code in SIMILAR_LENGTH_TYPES:
                demonstrated = 'triangle_length_reason' in resolved
            if require_reasoning and not demonstrated:
                return True, False, 'geometry_triangle_reasoning_required', '답을 구한 대응 관계나 조건을 한 줄 적어 주세요.'
            return True, True, 'geometry_triangle_verified', '대응 관계와 답을 확인했어요.'
        return True, False, 'geometry_triangle_partial', '확인한 조건을 이용해 구해야 할 답까지 적어 주세요.'

    def _goal_answer(self, index, text, resolved):
        kind, _ = self.goals[index]
        expected = self.expected[index]
        mapping = self._mapping(resolved)
        if kind == 'correspondence':
            label = text if len(text) == 1 else _part(text, self.pair) if re.fullmatch(_PART, text) else None
            return label == expected
        if kind == 'criterion':
            return re.fullmatch(rf'{_CRITERION}(?:삼각형의)?(?:합동|닮음)?(?:조건)?', text) is not None and self._criterion(text, mapping)
        if kind == 'ratio':
            match = _RATIO.fullmatch(text)
            if not match:
                return False
            value = _ratio_value(match)
            return mapping is not None and value == _shape_scale(self.facts, *mapping)
        if kind == 'value':
            target = self.goals[index][1]
            expected_dimension = 0 if target.startswith('∠') else 1
            if (inconsistent_dimensions([normalize_measurements(text, self.facts.length_unit)], {}, expected=expected_dimension)
                    or (self.type_code in SIMILAR_LENGTH_TYPES and '°' in text)):
                return False
            value, _ = _expression(text, self.facts)
            return value == expected
        return False

    def _length_evidence(self, parts, resolved):
        parts = [re.sub(_LABELS, lambda m: _part(m[0], self.pair) or m[0], part) for part in parts]
        if self.type_code in _HALF_SCALE_TYPES:
            if not self._midsegment_evidence(parts, resolved):
                return False
        groups = _length_side_pairs(self.correspondence, self.type_code in _HALF_SCALE_TYPES | {SIMILAR_PARALLEL})
        side_pairs = tuple(pair for group in groups for pair in combinations(group, 2))
        ratios = [m.groups() for part in parts if (m := _SIDE_RATIO.fullmatch(part))]
        products = [tuple(sorted(m.groups())) for part in parts if (m := _SIDE_PRODUCT.fullmatch(part))]
        paired = {_ratio_products(first, second) for first, second in side_pairs}
        if len(ratios) == len(parts):
            steps = [tuple(_side(*side) for side in ratio) for ratio in ratios]
            if not all(_ratio_products(first, second) in paired for first, second in zip(steps, steps[1:])):
                return False
            resolved.add('triangle_length_reason')
        elif len(products) == len(parts):
            if not all(frozenset(pair) in paired for pair in zip(products, products[1:])):
                return False
            resolved.add('triangle_length_reason')
        for first, second in side_pairs:
            for target, divisor, left, right in (
                (first[0], second[1], first[1], second[0]),
                (first[1], second[0], first[0], second[1]),
                (second[0], first[1], first[0], second[1]),
                (second[1], first[0], first[1], second[0]),
            ):
                if ('value', target) in self.goals and target in parts:
                    names = (target, divisor, left, right)
                    key = formula_key(f'{left}*{right}/{divisor}', names, identities=True)
                    if any(formula_key(part, names, identities=True) == key for part in parts):
                        resolved.add('triangle_length_reason')
        return True

    def _half_segments(self):
        corresponding, remainder, _ = _length_side_pairs(self.correspondence, parallel=True)
        return (*corresponding, *remainder)

    def _midsegment_evidence(self, parts, resolved):
        doubled = ('2*{}', '{}/(1/2)')
        halved = ('{}/2', '0.5*{}', '(1/2)*{}')
        names = set(re.findall(_SIDE, '='.join(parts))) | {side for pair in self._half_segments() for side in pair}

        def shape(text):
            return formula_key(text, names, identities=True, reduce_fractions=False)

        written = {shape(part) for part in parts}
        scaled_sides = {shape(template.format(side)) for template in (*doubled, *halved) for side in names}
        for kind, target in self.goals:
            if kind != 'value' or target not in parts:
                continue
            expected = set()
            for outer, half in self._half_segments():
                if target not in (outer, half):
                    continue
                other, formulas = (half, doubled) if target == outer else (outer, halved)
                operands = [other]
                if other in self.facts.values:
                    operands.append(f'({self.facts.values[other]})')
                expected.update(shape(template.format(operand)) for template in formulas for operand in operands)
            if (written & scaled_sides) - expected:
                return False
            if written & expected:
                resolved.add('triangle_length_reason')
        return True

    def _midsegment_ratios(self, parts, resolved):
        scales = dict.fromkeys(self._half_segments(), Fraction(2))
        scales.update({(b, a): Fraction(1, 2) for a, b in scales})
        stated, values = set(), set()
        for part in parts:
            if match := _SIDE_RATIO.fullmatch(part):
                pair = tuple(_side(*side) for side in match.groups())
                if pair not in scales:
                    return None
                stated.add(pair)
                values.add(scales[pair])
            elif match := _RATIO.fullmatch(part):
                values.add(_ratio_value(match))
            elif re.fullmatch(_NUMBER, part):
                values.add(_number(part))
            else:
                return None
        if not stated:
            return None
        if len(values) != 1:
            return False
        resolved.add(('triangle_ratios', frozenset(stated)))
        requested = {part for kind, part in self.goals if kind == 'value'}
        if any(requested.intersection(pair) for pair in stated):
            resolved.add('triangle_length_reason')
        return True

    def _claim(self, text, resolved):
        parts = text.split('=')
        if len(parts) < 2 or len(parts) > 5:
            return None
        if self.type_code in _HALF_SCALE_TYPES:
            ratio = self._midsegment_ratios(parts, resolved)
            if ratio is not None:
                return ratio
        facts = self.facts
        if all(re.fullmatch(_PART, part) for part in parts):
            first, *rest = [_part(part, self.pair) for part in parts]
            if not first or any(not part or first.startswith('∠') != part.startswith('∠')
                                or not facts.equal(first, part) for part in rest):
                return False
            for a, b in combinations([first, *rest], 2):
                if a != b:
                    resolved.add(('triangle_equal', frozenset((a, b))))
            mapping = self._mapping(resolved)
            if mapping:
                requested = {target for kind, target in self.goals if kind in {'value', 'correspondence'}}
                corresponding = {frozenset((a, b)) for a, b in _paired_parts(*mapping) if a != b
                                 and (not requested or requested & {a, b})}
                if any(frozenset((a, b)) in corresponding for a, b in combinations([first, *rest], 2)):
                    resolved.add('triangle_reason')
            return True
        labels = {_part(part, self.pair) for part in parts if re.fullmatch(_PART, part)}
        if (any(part and part.startswith('∠') for part in labels)
                and (any(part and not part.startswith('∠') for part in labels)
                     or any(re.search(r'\d(?:cm|mm|m|㎝)$', part) for part in parts))):
            return False
        if any(part and not part.startswith('∠') for part in labels) and any('°' in part for part in parts):
            return False
        evaluated = [_expression(part, facts) for part in parts]
        values = {value for value, _ in evaluated}
        if len(values) != 1:
            return False
        names = {m[0]: _part(m[0], self.pair) for part in parts for m in re.finditer(_LABELS, part)}
        simplified = {
            formula_key(re.sub(_LABELS, lambda m: names[m[0]] or m[0], part).replace('°', ''),
                        {name for name in names.values() if name}, identities=True)
            for part in parts
        }
        if len(simplified) == 1 and None not in simplified:
            return True
        if self.type_code in SIMILAR_LENGTH_TYPES and not self._length_evidence(parts, resolved):
            return False
        annotated = any(used for _, used in evaluated) and (
            sum(bool(re.search(_LABELS, part)) for part in parts) > 1
            or any(re.search(r'[+*/:−-]', part) for part in parts if not re.fullmatch(_PART, part)))
        if not annotated and (target := _part(parts[0], self.pair) if re.fullmatch(_PART, parts[0]) else None):
            mapping = self._mapping(resolved)
            formula = re.fullmatch(r'180°?-([0-9.]+)°?-([0-9.]+)°?', parts[1])
            alternate = dict(_paired_parts(*mapping)) if mapping else {}
            targets = (target, alternate.get(target), next((a for a, b in alternate.items() if b == target), None))
            if formula:
                given = sorted(_number(value) for value in formula.groups())
                annotated = any(len(shape) == 3 and part in _angles_of(shape) and given == sorted(
                    facts.values.get(angle, 0) for angle in _angles_of(shape) if angle != part)
                    for shape in self.pair for part in targets)
        if annotated:
            resolved.add('triangle_reason')
        ratios = [re.fullmatch(rf'({_SIDE})[:/]({_SIDE})', part) for part in parts]
        if all(ratios):
            resolved.add(('triangle_ratios', frozenset((_side(*m[1]), _side(*m[2])) for m in ratios)))
        for index, (kind, target) in enumerate(self.goals):
            if kind == 'value' and any(re.fullmatch(_PART, part) and _part(part, self.pair) == target for part in parts):
                resolved.add(('goal', index))
        return True

    def check_step(self, text, resolved, *, require_reasoning=False):
        line_evidence = set(resolved)
        checked = self._check_step(text, line_evidence, require_reasoning=require_reasoning)
        if checked[0]:
            resolved.update(line_evidence)
        return checked

    def _check_step(self, text, resolved, *, require_reasoning):
        text = re.sub(r'^(?:답|정답|닮음비)[:=]?', '', _compact(text))
        text = re.sub(r'(?:이다|입니다)$', '', text)
        if self.unknown_side:
            text = re.sub(_UNKNOWN, self.unknown_side, text)
        if self.type_code in _HALF_SCALE_TYPES:
            text = re.sub(r'^(?:중점연결정리(?:에따라|이므로|로)|두중점을(?:이은선분이므로|연결했으므로))[,，:]?', '', text)
            if '=' not in text and (points := _midpoints(text)):
                if not points <= self.facts.midpoints | set(_midpoint_pair(self.correspondence)):
                    return False, False, 'geometry_triangle_evidence', '각 점이 어느 변을 반으로 나누는지 확인해 보세요.'
                return self._completed(resolved, require_reasoning)
        if self.type_code in _HALF_SCALE_TYPES | {SIMILAR_PARALLEL} and re.fullmatch(rf'{_SIDE}//{_SIDE}', text):
            if not _parallel_sides(text) <= self.facts.parallel:
                return False, False, 'geometry_triangle_evidence', '평행한 두 선분의 끝점을 확인해 보세요.'
            return self._completed(resolved, require_reasoning)
        relations = tuple(_PAIR.finditer(text))
        if relations:
            mappings = [self._relation_mapping(relation) for relation in relations]
            if any(mapping is None for mapping in mappings):
                return False, False, 'geometry_triangle_order', '대응하는 꼭짓점을 같은 순서로 적었는지 확인해 보세요.'
            if any(not self._criterion(text, mapping) for mapping in mappings):
                return False, False, 'geometry_triangle_condition', '대응하는 변과 각이 그 합동·닮음 조건을 만족하는지 확인해 보세요.'
            # 관계식이 여러 개면 각 관계식 사이에 적은 근거도 확인한다.
            after = [0, *(relation.end() for relation in relations)]
            before = [*(relation.start() for relation in relations), len(text)]
            for start, end in zip(after, before):
                evidence = text[start:end]
                evidence = re.sub(r'(?:이므로|이어서|이기때문에|이고|따라서|그러므로)', ',', evidence).strip('(),，;')
                for part in self._answer_parts(evidence):
                    if '=' in part and self._claim(part, resolved) is False:
                        return False, False, 'geometry_triangle_evidence', '관계식에 덧붙인 변·각의 등식을 다시 확인해 보세요.'
            mapping = mappings[0]
            resolved.add(('mapping', mapping))
            for index, (kind, _) in enumerate(self.goals):
                if kind == 'pair' or kind == 'criterion' and re.search(_CRITERION, text):
                    resolved.add(('goal', index))
            for criterion in re.findall(_CRITERION, text):
                resolved.add(('triangle_criterion', criterion))
            if self.correspondence:
                resolved.add('triangle_reason')
            # 관계식 뒤에 붙인 조건·비를 같은 줄에서도 확인한다.
            tail = self._answer_parts(text[relations[-1].end():].strip('(),，;이고'))
            if tail and any(kind == 'ratio' for kind, _ in self.goals):
                for value in tail:
                    if ':' in value:
                        for index, (kind, _) in enumerate(self.goals):
                            if kind == 'ratio':
                                if not self._goal_answer(index, value, resolved):
                                    return False, False, 'geometry_triangle_ratio', '기호 순서대로 대응변의 길이의 비를 확인해 보세요.'
                                resolved.add(('goal', index))
            return self._completed(resolved, require_reasoning)
        if not self._criterion(text, self._mapping(resolved)):
            return False, False, 'geometry_triangle_condition', '대응하는 변과 각이 그 합동·닮음 조건을 만족하는지 확인해 보세요.'
        if self.type_code in SIMILAR_LENGTH_TYPES and re.fullmatch(rf'{_CRITERION}닮음(?:조건)?', text):
            return self._completed(resolved, require_reasoning)
        reasoning = re.findall(_CRITERION, text)
        original = text
        text = _reason_body(text)
        parts = self._answer_parts(text)
        indexes = [i for i in range(len(self.goals)) if self.goals[i][0] != 'pair' and ('goal', i) not in resolved]
        if not indexes:
            indexes = [i for i in range(len(self.goals)) if self.goals[i][0] != 'pair']
        if not parts:
            raise ValueError('Empty triangle work')
        for part in parts:
            if '=' in part:
                if not self._claim(part, resolved):
                    return False, False, 'geometry_triangle_evidence', '같다고 쓴 변·각이나 대응변의 비를 조건에서 다시 확인해 보세요.'
                continue
            if match := re.fullmatch(rf'({_PART}|[A-Z])(?:의|에)?대응(?:하는)?(?:변|각|점)(?:은|는|:)(.+)', part):
                target = _part(match[1], self.pair) if len(match[1]) > 1 else match[1]
                matching = [i for i in indexes if self.goals[i] == ('correspondence', target)]
                if not matching or not self._goal_answer(matching[0], match[2], resolved):
                    return False, False, 'geometry_triangle_order', '대응하는 꼭짓점의 순서를 다시 확인해 보세요.'
                resolved.add(('goal', matching[0]))
                resolved.add('triangle_reason')
                indexes.remove(matching[0])
                continue
            if not indexes:
                raise ValueError('Unexpected extra triangle answer')
            index = indexes.pop(0)
            if not self._goal_answer(index, part, resolved):
                return False, False, 'geometry_triangle_answer', '구하려는 변·각과 그에 대응하는 값을 다시 확인해 보세요.'
            resolved.add(('goal', index))
        if reasoning:
            mapping = self._mapping(resolved)
            if original != text and not set(reasoning) <= self._demonstrated(resolved, mapping):
                return False, False, 'geometry_triangle_condition', '적은 변과 각이 이 조건에 필요한 대응 관계인지 비교해 보세요.'
            for index, (kind, _) in enumerate(self.goals):
                if kind == 'criterion':
                    resolved.add(('goal', index))
            for criterion in reasoning:
                resolved.add(('triangle_criterion', criterion))
        return self._completed(resolved, require_reasoning)

    @staticmethod
    def _answer_parts(text):
        if not text:
            return []
        text = re.sub(r'(?:^|[,;])\([1-9]\)', ',', text)
        return [part for part in re.split(r'[,，;]|그리고', text) if part]

    def _congruence_help(self, condition, mapping, action):
        sides = tuple(zip(*map(_sides_of, mapping)))
        angles = tuple(zip(*map(_angles_of, mapping)))
        parts = _congruence_parts([self.facts.equal(*pair) for pair in angles],
                                  [self.facts.equal(*pair) for pair in sides])
        edges, vertices = parts[condition]
        first, second = sides[edges[0]]
        if action == 'scaffold':
            focus = {
                'SSS': '나머지 두 쌍의 변도 하나씩 짝지어 길이를 비교해 볼까요?',
                'SAS': '길이가 같은 다른 변도 찾아보세요. 두 변이 만나는 꼭짓점의 각도 서로 같나요?',
                'ASA': '각 변의 양 끝에 있는 두 각을 짝지어 크기를 비교해 볼까요?',
            }
            start = (f'두 삼각형은 변 {first}를 공유해요.' if first == second else
                     f'두 삼각형에서 {first}와 {second}의 길이가 같아요.')
            return start + ' ' + focus[condition]
        claims = ['='.join(sides[i]) for i in edges] + ['='.join(angles[i]) for i in vertices]
        rule = {
            'SSS': '세 쌍의 대응변의 길이가 각각 같으므로',
            'SAS': '두 변의 길이와 그 끼인각의 크기가 각각 같으므로',
            'ASA': '한 변의 길이와 그 양 끝 각의 크기가 각각 같으므로',
        }
        return ', '.join(claims) + f'입니다. {rule[condition]} {condition} 합동이에요.'

    def help(self, verification, action):
        congruence = not self.similar and ('criterion', '') in self.goals
        if congruence:
            condition, mapping = min((c, pair) for pair, criteria in self.valid_mappings.items() for c in criteria)
        if action == 'answer':
            values = []
            for (kind, target), expected in zip(self.goals, self.expected):
                if kind == 'criterion' and congruence:
                    continue
                if kind == 'criterion':
                    choices = sorted({c for conditions in self.valid_mappings.values() for c in conditions})
                    values.append(f'조건 {choices[0]}')
                elif kind == 'pair':
                    first, second = mapping if congruence else self.correspondence or next(iter(self.valid_mappings))
                    values.append(f'△{first}∼△{second}' if self.similar else f'△{first}≡△{second}')
                elif kind == 'ratio':
                    scale = _shape_scale(self.facts, *(self.correspondence or next(iter(self.valid_mappings))))
                    values.append(f'닮음비 {scale.numerator}:{scale.denominator}')
                elif kind == 'correspondence':
                    values.append(f'{target}에 대응하는 것은 {expected}')
                else:
                    unit = '°' if target.startswith('∠') else self.facts.length_unit or ''
                    values.append(f'{target}={expected}{unit}')
            answer = '대응 관계를 확인하면 ' + ', '.join(values) + '예요.' if values else ''
            if congruence:
                return (self._congruence_help(condition, mapping, action) + ' ' + answer).strip()
            return answer
        rows = verification.get('steps', [])
        first_error = verification.get('first_error_step_id')
        if row := next((row for row in rows if row['step_id'] == first_error), None):
            return row['reason']
        if congruence and action == 'scaffold':
            return self._congruence_help(condition, mapping, action)
        return self.instruction


def _reason_body(text):
    if reason := re.fullmatch(r'(.+?)(?:이므로|이어서|이기때문에)(?:SSS|SAS|ASA|AA)(?:합동|닮음)(?:이다)?', text):
        return reason[1]
    return text


def _expression(text, facts):
    text = normalize_measurements(text, facts.length_unit)
    if unit := re.search(r'(cm|mm|m|㎝)$', text):
        if facts.length_unit and facts.length_unit != unit[1].replace('㎝', 'cm'):
            raise ValueError('Different triangle length unit')
        text = text[:unit.start()]
    text = text.replace('°', '').replace(':', '/')
    used = set()

    def replace(match):
        part = _part(match[0], facts.shapes)
        if part not in facts.values:
            raise ValueError('Missing referenced triangle part')
        used.add(part)
        return f'({facts.values[part]})'

    text = re.sub(_LABELS, replace, text)
    return expression_value(text, '')[1], used


def _goals(question, pair):
    matches = re.findall(rf'({_PART})(?:의)?(?:길이|크기)(?=[와과을를은는,]|구|각각)', question)
    values = tuple(('value', _part(item, pair)) for item in dict.fromkeys(matches))
    if '대응하는' in question:
        matches = re.findall(rf'({_PART}|[A-Z])(?:에|의)?대응하는(?:변|각|점)', question)
        if matches:
            return tuple(('correspondence', _part(item, pair) if len(item) > 1 else item) for item in matches)
    goals = []
    if re.search(r'닮음관계를기호로|닮은삼각형을찾|닮음인도형을찾|합동인삼각형을찾', question):
        goals.append(('pair', ''))
    if re.search(r'합동조건|합동인(?:이유|근거)|닮음조건', question):
        goals.append(('criterion', ''))
    if '닮음비' in question:
        goals.append(('ratio', ''))
    return (*goals, *values)


def prepare_triangles(target, notes=''):
    """본문·학생 확인란에서 주어진 조건만 읽고, 관계가 부족하면 확인을 요청한다."""
    if not re.search(r'합동|닮|[≡∼∽△]|삼각형|\\(?:equiv|sim|triangle)', target + notes):
        return None, None
    try:
        question = _compact(target)
        confirmed = _compact(notes) if notes else ''
        text = question + '.' + confirmed
        mentions_relation = any(token in question for token in ('합동', '닮', '≡', '∼'))
        explicit = _PAIR.search(text)
        parallel = _parallel_sides(text)
        midpoints = _midpoints(text)
        lines = _lines(text, midpoints)
        asks_unknown = re.search(rf'{_UNKNOWN}(?:의)?값(?:을|은|이)', question)
        boundary = r'(?![A-Za-z0-9+*/^−-])'
        aliases = {_side(*(a or b)) for a, b in re.findall(
            rf'({_SIDE})=x(?:cm|mm|m)?{boundary}|{_UNKNOWN}=({_SIDE}){boundary}', text)} if asks_unknown else set()
        unmapped_goals = _goals(question, ())
        asks_length = asks_unknown or any(kind == 'value' and part and not part.startswith('∠')
                                          for kind, part in unmapped_goals)
        # 중점이 주어져도 넓이 같은 다른 목표에는 중점연결정리의 추가 조건을 요구하지 않는다.
        midpoint_question = None
        if '중점' in text and asks_length:
            midpoint_question = '두 점이 각각 어느 변의 중점인지 원본에서 확인해 주세요.'
        pair = _described_pair(question) or _described_pair(confirmed)
        if pair is None:
            names = tuple(dict.fromkeys(_TRIANGLE.findall(text)))
            if len(names) == 1:
                candidates = tuple(_nested_mappings(names[0], lines))
                requested = {part for kind, part in unmapped_goals if kind == 'value' and part} or aliases
                requested_candidates = tuple(p for p in candidates if requested and requested <= set(_bases(p)))
                midpoint_candidates = tuple(p for p in requested_candidates if set(_midpoint_pair(p)) <= midpoints)
                candidates = (midpoint_candidates or tuple(p for p in candidates if _parallel_bases(p, parallel, lines))
                              or requested_candidates or candidates)
                if len(candidates) == 1:
                    pair = candidates[0]
            elif len(names) == 2 and set(names[0]) & set(names[1]):
                pair = names
        if pair is None or len(pair[0]) != len(pair[1]) or any(len(set(shape)) != len(shape) for shape in pair):
            return None, midpoint_question or ('그림에서 비교할 두 도형의 꼭짓점 이름을 확인해 주세요.' if mentions_relation else None)
        goals = _goals(question, pair)
        unknown_side = None
        if not any(kind == 'value' for kind, _ in goals) and asks_unknown:
            if len(aliases) != 1 or (unknown_side := aliases.pop())[0] == unknown_side[1]:
                return None, 'x가 표시된 선분의 양 끝점을 확인해 주세요.'
            goals = (*goals, ('value', unknown_side))
        if not goals or any(part is None for _, part in goals):
            return None, ('구하려는 대응변·각 또는 합동·닮음 조건을 한 가지씩 적어 주세요.' if mentions_relation else None)
        condition_task = any(kind in {'criterion', 'pair', 'ratio'} for kind, _ in goals)
        shape_sets = {frozenset(shape) for shape in pair}
        length_goals = [part for kind, part in goals if kind == 'value']
        length_task = (explicit is None and '합동' not in question and len(pair[0]) == 3 and len(shape_sets) == 2
                       and bool(set(pair[0]) & set(pair[1]))
                       and all(kind in {'pair', 'value'} for kind, _ in goals) and bool(length_goals)
                       and all(not part.startswith('∠') for part in length_goals))
        if not (mentions_relation or length_task):
            return None, None
        similar = length_task or any(token in question for token in ('닮', '∼')) and '합동조건' not in question
        facts = _Facts(text, pair, lines, parallel, midpoints)
        nested = {mapping for shape in pair for mapping in _nested_mappings(shape, lines)
                  if {frozenset(shape) for shape in mapping} == shape_sets} if length_task else set()
        midpoint_counts = {mapping: sum(facts.equal(*parts) for parts in _midpoint_halves(mapping)) for mapping in nested}
        midsegment_mappings = {mapping for mapping in nested if set(length_goals) <= set(_bases(mapping))
                               and midpoint_counts[mapping] == 2}
        marked_parallel = {mapping for mapping in nested if _parallel_bases(mapping, parallel, lines)}
        midpoint_parallel = {mapping for mapping in marked_parallel if midpoint_counts[mapping] == 1
                             and any(b in facts.groups.get(a, ()) for a, b in _midpoint_halves(mapping))}
        supported_nested = midsegment_mappings or midpoint_parallel or marked_parallel
        if len(supported_nested) > 1:
            return None, '어느 두 선분이 평행한지와 각 점이 어느 변 위에 있는지 확인해 주세요.'
        parallel_mapping = next(iter(supported_nested), None)
        if parallel_mapping:
            facts.parallel.add(frozenset(_bases(parallel_mapping)))
            for a, b in zip(*map(_angles_of, parallel_mapping)):
                facts.link(a, b)
            facts.complete()
        if condition_task and len(pair[0]) != 3:
            return None, '합동·닮음 조건을 확인할 두 삼각형의 꼭짓점과 표시를 적어 주세요.'
        valid = {}
        if len(pair[0]) == 3:
            for perm in permutations(pair[1]):
                mapping = pair[0], ''.join(perm)
                if criteria := _criteria(facts, *mapping, similar):
                    valid[mapping] = criteria
        correspondence = None
        length_code = None
        if parallel_mapping:
            correspondence = parallel_mapping
            length_code = (TRIANGLE_MIDSEGMENT if midsegment_mappings else
                           MIDPOINT_PARALLEL if midpoint_parallel else SIMILAR_PARALLEL)
        elif length_task:
            common = {mapping for mapping, criteria in valid.items() if 'AA' in criteria and any(
                _angle_rule(a, b, lines, common=True) for a, b in zip(*map(_angles_of, mapping)))}
            if len(common) == 1:
                correspondence = common.pop()
                length_code = SIMILAR_COMMON_ANGLE
        if length_code:
            criteria = _criteria(facts, *correspondence, True)
            if midsegment_mappings:
                criteria |= {'SAS'}
                _given_relation(facts, *correspondence, True, known_scale=Fraction(2))
            elif midpoint_parallel:
                for halves in _midpoint_halves(correspondence):
                    facts.link(*halves)
                _complete_parallel_segments(facts, correspondence, known_scale=Fraction(2))
            elif parallel_mapping:
                _complete_parallel_segments(facts, parallel_mapping)
            else:
                _given_relation(facts, *correspondence, True)
            valid = {correspondence: criteria}
        elif not mentions_relation:
            if 1 in midpoint_counts.values():
                return None, '두 점이 각각 어느 변의 중점인지, 또는 중점을 지나는 선분과 평행한 다른 변을 원본에서 확인해 주세요.'
            return None, midpoint_question or '평행 표시가 있는 두 선분이나 공통각 외에 크기가 같은 각을 확인해 주세요.'
        elif not condition_task:
            ordered = re.search(rf'({_SHAPE})(?:와|과)(?:△|□|삼각형|사각형)?({_SHAPE})(?:의꼭짓점은)?(?:가|은|는)?(?:순서대로|각각)대응', question + confirmed)
            inferred = set(valid)
            if len(pair[0]) == 3:
                inferred.update((pair[0], ''.join(order)) for order in permutations(pair[1])
                                if _same_angles(facts, pair[0], ''.join(order)))
            correspondence = ((explicit[1], explicit[3]) if explicit else ordered.groups() if ordered else
                              next(iter(inferred)) if len(inferred) == 1 else None)
            if correspondence is None:
                return None, '두 도형에서 어느 꼭짓점끼리 대응하나요? 표시된 같은 각이나 대응 순서를 확인해 주세요.'
            _given_relation(facts, *correspondence, similar)
        elif not valid:
            return None, '두 삼각형에서 어떤 변의 길이가 같거나 비가 같은지, 어떤 각이 같은지 확인해 주세요.'
        if any(kind == 'ratio' for kind, _ in goals) and (
            not valid or any(_shape_scale(facts, *mapping) is None for mapping in valid)):
            return None, '닮음비를 정할 수 있도록 서로 대응하는 두 변의 길이를 확인해 주세요.'
        expected = []
        matching = dict((*_paired_parts(*correspondence), *((b, a) for a, b in _paired_parts(*correspondence)))) if correspondence else {}
        for kind, part in goals:
            value = matching.get(part) if kind == 'correspondence' else facts.values.get(part) if kind == 'value' else None
            if kind in {'value', 'correspondence'} and value is None:
                return None, '구하려는 변이나 각에 대응하는 부분과 그림에 적힌 수치를 확인해 주세요.'
            expected.append(value)
    except (ValueError, ArithmeticError):
        return None, '사진의 각도·길이 표시와 본문의 조건이 서로 맞는지 확인해 주세요.'
    code = length_code or ((SIMILARITY_CONDITION if similar else CONGRUENCE_CONDITION) if condition_task else
                           SIMILAR_CORRESPONDENCE if goals[0][0] == 'correspondence' and similar else
                           SIMILAR_PARTS if similar else CONGRUENT_PARTS)
    return TriangleProblem(target.strip(), code, pair, similar, facts, correspondence, valid, goals,
                           tuple(expected), unknown_side), None


def matches_catalog_answer(problem, answer):
    if not problem:
        return False
    try:
        answer = _compact(answer)
        answer = re.sub(r'^\(?(?:해답|헤딥)\)?', '', answer)
        answer = re.sub(r'\(([1-9])\)', ',', answer).strip(',')
        if (relation := _PAIR.search(answer)) and not any(kind == 'pair' for kind, _ in problem.goals):
            answer = answer[:relation.start()] + answer[relation.end():]
        elif not relation and any(kind == 'pair' for kind, _ in problem.goals):
            if single := re.search(rf'△({_SHAPE})', answer):
                operator = '∼' if problem.similar else '≡'
                answer = answer[:single.start()] + f'△{problem.pair[0]}{operator}' + answer[single.start():]
        if re.fullmatch(r'∠[A-Z]{1,3}', answer) and problem.goals[0][0] == 'correspondence':
            return problem._goal_answer(0, answer, set())
        resolved = set()
        matches, complete, _, _ = problem.check_step(answer, resolved)
        return matches and complete
    except (ValueError, ArithmeticError):
        return False

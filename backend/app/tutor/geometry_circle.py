"""Verify circle arguments using confirmed chord, tangent, diameter, and arc marks."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
import re

from .geometry_exact import (
    compact, expression, formula_key, spelling, square_root, uses_given_number, value, work_text, written_unit,
)
from .step_verifier import MAX_TEXT


CIRCLE_CHORD = '9206001'
CIRCLE_TANGENTS = '9206007'
CIRCLE_CENTRAL_ANGLE = '9206020'
CIRCLE_SAME_ARC = '9206022'
CIRCLE_DIAMETER = '9206023'

_ASK = re.compile(r'구하(?:여라|시오|세요|라)|구해(?:라|주세요|보세요)|얼마')
_ANGLE_ASK = re.compile(r'∠([A-Z]{1,3}|x)(?:의크기)?(?:를|을|는|이)?$')
_X_ASK = re.compile(r'(?<![A-Za-z0-9])x의값(?:을|은)?$')
_ANGLE = re.compile(r'(?:∠|각)([A-Z]{1,3}|x)(?:의크기)?(?:=|이|가|는|은)(\d{1,3})(?:°|도)?(?=[가-힣,.]|$)')
_ALIAS = re.compile(r'(?:∠|각)([A-Z]{1,3})=x(?:°)?(?=[가-힣,.]|$)')
_LENGTH = re.compile(r'([A-Z]{2})(?:=|의길이(?:는|가|이|은))(\d+(?:/\d+|\.\d+)?)(?:mm|cm|m)?(?=[가-힣,.]|$)')
_SIDE_ASK = re.compile(r'([A-Z]{2})의길이(?:를|을)?$')
_SIDE_ALIAS = re.compile(r'(?<![A-Z∠])([A-Z]{2})=x(?=[가-힣,.]|$)')
_CENTER = re.compile(r'원(?:의중심인점|의중심|에서)?([A-Z])(?![A-Z])')
_ARC_PLACEMENT = re.compile(r'([A-Z])(?:은|는|이|가)(큰|작은)호([A-Z]{2})(?:의)?위')
_POINT_ORDER = re.compile(r'원위(?:의)?점(?:의)?순서(?:는|=|[:：])([A-Z](?:[,→-][A-Z]){2,})(?![A-Z])')
_DIAMETER = re.compile(r'([A-Z]{2})(?:는|가)(?:원[A-Z]?(?:의)?)?(?:지름|중심을지나|중심을지날)')
_TANGENTS = re.compile(r'([A-Z]{2})[,와과]([A-Z]{2})(?:는|은|가|이)원([A-Z])의접선')
_CONTACTS = re.compile(r'접점(?:은|이|을)(?:각각)?([A-Z])[,와과]([A-Z])|(?:두점)?([A-Z])[,와과]([A-Z])(?:는|가|를)(?:각각)?(?:그)?접점')
_CHORD = re.compile(r'현([A-Z]{2})')
_PERP = re.compile(r'([A-Z]{2})⊥([A-Z]{2})')
_FOOT = re.compile(r'([A-Z])(?:는|은|가|이)현([A-Z]{2})(?:의)?위')

_HINTS = {
    CIRCLE_CHORD: '중심에서 현에 내린 수선이 현을 어디에서 나누는지 확인하고 길이 관계를 적어 보세요.',
    CIRCLE_TANGENTS: '접점에서 반지름과 접선이 이루는 각을 확인하고 사각형의 내각을 더해 보세요.',
    CIRCLE_CENTRAL_ANGLE: '원주각의 꼭짓점을 포함하지 않는 호를 찾아 그 호의 중심각과 비교해 보세요.',
    CIRCLE_SAME_ARC: '원주각 두 변의 끝점을 확인하고 서로 같은 호를 보는 각을 짝지어 보세요.',
    CIRCLE_DIAMETER: '지름을 바라보는 원주각을 찾아 그 각이 들어 있는 삼각형을 확인해 보세요.',
}
_CONFIRM = '원본에서 원 위에 놓인 점과 순서, 표시된 각의 크기, 구할 각이 어느 각인지 확인해 주세요.'
_CONFLICT = '원본에 표시된 각, 점의 위치 또는 길이가 서로 맞는지 확인해 주세요.'


def _key(label):
    return label[::-1] if label[::-1] < label else label


def _named(names, label, number):
    number = value(str(number)) if isinstance(number, (int, Fraction)) else number
    prefix = '∠' if label.startswith('∠') else ''
    names[label] = names[prefix + label[len(prefix):][::-1]] = number


@dataclass(frozen=True)
class CircleProblem:
    type_code: str
    target: str
    answer: dict
    names: dict
    facts_key: tuple
    given_names: frozenset
    arcs: tuple = ()
    central_relation: tuple = ()

    unreadable_step = '구하려는 각이나 변의 이름과 적용한 식을 확인해 주세요.'

    @property
    def key(self):
        return self.type_code, self.facts_key, spelling(self.answer)

    @property
    def instruction(self):
        return _HINTS[self.type_code]

    def is_work(self, text):
        return bool(re.search(r'∠|=|\d|√|π|원주각|중심각|접선|지름|현', text))

    def _central_evidence(self, pieces):
        center, inner, same_arc = self.central_relation
        labels = {center: 'c', inner: 'i', '∠' + center[1:][::-1]: 'c', '∠' + inner[1:][::-1]: 'i',
                  'x': 'c' if self.target == center else 'i'}
        labels['∠x'] = labels['x']
        notation = re.compile(r'∠(?:[A-Z]{3}|x)|x')

        def shape(text):
            return formula_key(text.replace('°', ''), identities=True, reduce_fractions=False)

        expected = ['2*i', 'c/2', '0.5*c'] if same_arc else [
            '360-2*i', '(360-c)/2', '0.5*(360-c)', 'c+2*i',
        ]
        # A calculated number may stand in for an original, labeled angle.
        expected += [formula.replace(labels[label], spelling(self.names[label]))
                     for formula in tuple(expected) for label in (center, inner) if label in self.given_names]
        keys = {shape(formula) for formula in expected}
        return any(shape(notation.sub(lambda match: labels.get(match[0], match[0]), part)) in keys
                   for part in pieces)

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        text = work_text(text)
        claims_same_arc = bool(re.match(r'^같은호(?:의|에대한)원주각', text))
        text = re.sub(r'^(?:같은호(?:의|에대한)원주각(?:이므로|의성질로)|반원의원주각(?:이므로)?|피타고라스정리(?:로|에따라)|접선과반지름은수직이므로)[,:]?', '', text)
        pieces = text.split('=')
        evaluated = [expression(part, self.names) for part in pieces]
        answers = [entry[0] for entry in evaluated]
        if len(pieces) == 1 and evaluated[0][1]:
            raise ValueError('Expected an equation or an answer')
        if any(result != answers[0] for result in answers[1:]):
            return False, False, 'circle_wrong_relation', self.instruction
        target_labels = {self.target, 'x', '∠x'}
        if self.target.startswith('∠'):
            target_labels.add('∠' + self.target[1:][::-1])
        else:
            target_labels.add(self.target[::-1])
        named_angles = {_key(part[1:]) for part in (self.target if item in target_labels else item for item in pieces)
                        if re.fullmatch(r'∠[A-Z]{3}', part)}
        arcs = dict(self.arcs)
        claimed_arcs = {arcs[label] for label in named_angles if label in arcs}
        if claims_same_arc and len(claimed_arcs) > 1:
            return False, False, 'circle_wrong_relation', self.instruction
        shapes = {formula_key(part.replace('°', ''), self.names, identities=True) for part in pieces}
        identity = shapes <= {('name', name) for name in target_labels}
        is_final = len(pieces) == 1 or (not identity and any(part in target_labels for part in pieces))
        units = {unit for part in pieces if (unit := written_unit(part))}
        if (self.type_code == CIRCLE_CHORD and (('angle', 1) in units or is_final and units - {('length', 1)})
                or self.type_code != CIRCLE_CHORD and units - {('angle', 1)}):
            return False, False, 'circle_wrong_unit', '길이와 각의 단위를 구분해 적어 주세요.'
        if is_final and answers[0] != self.answer:
            return False, False, 'circle_wrong_answer', self.instruction
        known_labels = set().union(*(references for _, references in evaluated))
        distinct_labels = {self.target if part in target_labels else _key(part.removeprefix('∠'))
                           for part in known_labels}
        label_evidence = bool(len(distinct_labels) >= 2 and known_labels - self.given_names)
        if self.type_code == CIRCLE_SAME_ARC and len(named_angles) >= 2:
            label_evidence &= len(claimed_arcs) == 1
        derived_right = (self.type_code in (CIRCLE_DIAMETER, CIRCLE_TANGENTS)
                         and len(pieces) > 1 and len(known_labels - self.given_names) == 1
                         and answers[0] == value('90') and bool(known_labels - target_labels))
        grounded_calculation = ((is_final or bool(known_labels - self.given_names))
                                and any(not refs and uses_given_number(
                                    part.replace('°', ''), (self.names[label] for label in self.given_names))
                                    for part, (_, refs) in zip(pieces, evaluated)))
        evidence = (self._central_evidence(pieces) if self.central_relation
                    else label_evidence or derived_right or grounded_calculation)
        if not identity and evidence:
            resolved.add('circle_evidence')
        if is_final and require_reasoning and 'circle_evidence' not in resolved:
            return True, False, 'circle_reasoning_required', self.instruction
        return True, is_final, 'circle_result' if is_final else 'circle_step', (
            '그림에 표시된 관계와 계산을 확인했어요.' if is_final else self.instruction
        )

    def help(self, verification, action):
        if action == 'answer':
            answer = spelling(self.answer) + ('°' if self.type_code != CIRCLE_CHORD else '')
            return f'{self.instruction} 식을 계산하면 {self.target}={answer}예요.'
        row = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        return row['reason'] if row else self.instruction


def _circle_problem(code, goal, names, facts, given, arcs=(), central_relation=()):
    if goal not in names:
        return None, _CONFIRM
    answer = names[goal]
    known = frozenset(given & names.keys())
    names = {**names, 'x': answer, '∠x': answer}
    return CircleProblem(code, goal, answer, names, facts, known, arcs, central_relation), None


def _chord(raw, center, goal):
    chords = {_key(match[1]) for match in _CHORD.finditer(raw)}
    if not chords:
        return None, None
    marks = {}
    for foot, chord in _FOOT.findall(raw):
        chord = _key(chord)
        if marks.get(chord, foot) != foot:
            return None, _CONFLICT
        marks[chord] = foot
    for chord in chords:
        a, b = chord
        for perpendicular in _PERP.findall(raw):
            pair = {_key(side) for side in perpendicular}
            if chord not in pair:
                continue
            radial, = pair - {chord}
            if center not in radial:
                continue
            foot, = set(radial) - {center}
            if marks.get(chord) != foot or foot in chord:
                continue
            labels = {chord: 'whole', _key(a + foot): 'half', _key(b + foot): 'half',
                      _key(center + a): 'radius', _key(center + b): 'radius', radial: 'distance'}
            known = {}
            for label, length in _LENGTH.findall(raw):
                if _key(label) not in labels:
                    continue
                kind = labels[_key(label)]
                magnitude = Fraction(length) ** 2
                if kind == 'whole':
                    kind, magnitude = 'half', magnitude / 4
                if not magnitude or known.get(kind, magnitude) != magnitude:
                    return None, _CONFLICT
                known[kind] = magnitude
            if 'radius' in known and 'distance' in known:
                half = known['radius'] - known['distance']
                if half <= 0 or known.get('half', half) != half:
                    return None, _CONFLICT
                known['half'] = half
            elif 'radius' in known and 'half' in known:
                distance = known['radius'] - known['half']
                if distance <= 0:
                    return None, _CONFLICT
                known['distance'] = distance
            elif 'half' in known and 'distance' in known:
                known['radius'] = known['half'] + known['distance']
            if 'half' in known:
                known['whole'] = 4 * known['half']
            names = {}
            for label, kind in labels.items():
                if kind in known:
                    _named(names, label, square_root(known[kind]))
            given = {side for label, _ in _LENGTH.findall(raw) for side in (label, label[::-1])}
            return _circle_problem(CIRCLE_CHORD, goal, names, tuple(sorted(known.items())), given)
    return None, '원의 중심에서 현에 내린 수선과 그 발, 길이가 표시된 선분을 확인해 주세요.'


def _given_angles(raw):
    angles = {}
    for name, text in _ANGLE.findall(raw):
        amount = int(text)
        name = _key(name)
        if not 0 < amount < 360 or angles.get(name, amount) != amount:
            raise ValueError('Conflicting circle angles')
        angles[name] = amount
    return angles


def _tangents(raw, center, goal, given):
    if not (tangents := _TANGENTS.search(raw)):
        return None, None
    contacts = _CONTACTS.findall(raw)
    common = set(tangents[1]) & set(tangents[2])
    if len(common) != 1:
        return None, _CONFLICT
    exterior, = common
    first, = set(tangents[1]) - common
    second, = set(tangents[2]) - common
    if contacts and any({a or c, b or d} != {first, second} for a, b, c, d in contacts):
        return None, _CONFLICT
    if not contacts or center in (exterior, first, second):
        return None, '원 밖의 점에서 원에 닿는 두 접선과 각각의 접점을 확인해 주세요.'
    central = _key(first + center + second)
    outer = _key(first + exterior + second)
    expanded = dict(given)
    if len(goal) == 1 and goal == exterior:
        goal = outer
    if outer not in given and central not in given:
        return None, _CONFIRM
    for a, b in ((central, outer), (outer, central)):
        if a in expanded:
            expected = 180 - expanded[a]
            if expected <= 0 or expanded.get(b, expected) != expected:
                return None, _CONFLICT
            expanded[b] = expected
    for contact in (first, second):
        right = _key(center + contact + exterior)
        if expanded.get(right, 90) != 90:
            return None, _CONFLICT
        expanded[right] = 90
    names = {}
    for label, number in expanded.items():
        _named(names, '∠' + label, number)
    _named(names, '∠' + exterior, expanded[outer])
    grounded = {'∠' + key for label in given for key in (label, label[::-1])}
    return _circle_problem(CIRCLE_TANGENTS, '∠' + goal, names, (expanded[central], expanded[outer]), grounded)


def _central(raw, center, goal, given):
    placements = _ARC_PLACEMENT.findall(raw)
    for vertex, place, endpoints in placements:
        a, b = endpoints
        if len({a, b, vertex, center}) != 4:
            return None, _CONFLICT
        central, inner = _key(a + center + b), _key(a + vertex + b)
        if goal not in (central, inner) or not ({central, inner} & given.keys()):
            continue
        if any(other_vertex == vertex and _key(other_arc) == _key(endpoints) and other_place != place
               for other_vertex, other_place, other_arc in placements):
            return None, _CONFLICT
        if central in given:
            shown = given[central]
            minor = min(shown, 360 - shown)
        else:
            intercepted = 2 * given[inner]
            minor = intercepted if place == '큰' else 360 - intercepted
            shown = 360 - minor if '큰중심각' in raw else minor
        if not 0 < minor < 180:
            return None, _CONFLICT
        intercepted = minor if place == '큰' else 360 - minor
        actual = Fraction(intercepted, 2)
        if given.get(inner, actual) != actual:
            return None, _CONFLICT
        names = {}
        _named(names, '∠' + central, shown)
        _named(names, '∠' + inner, actual)
        grounded = {'∠' + key for label in given for key in (label, label[::-1])}
        return _circle_problem(CIRCLE_CENTRAL_ANGLE, '∠' + goal, names, (minor, place, central == goal), grounded,
                               central_relation=('∠' + central, '∠' + inner, shown == intercepted))
    return None, '원주각의 꼭짓점이 두 끝점을 잇는 큰 호와 작은 호 중 어디에 있는지 확인해 주세요.'


def _arc_indexes(order, a, b):
    start, end = order.index(a), order.index(b)
    return tuple(range(start, end)) if start < end else tuple(range(start, len(order))) + tuple(range(end))


def _inscribed_arc(order, a, vertex, b):
    indexes = _arc_indexes(order, a, b)
    return _arc_indexes(order, b, a) if order.index(vertex) in indexes else indexes


def _coefficients(indexes, size):
    return [Fraction(index in indexes) for index in range(size)]


def _reduce(row, pivots):
    row = list(row)
    for index, pivot in sorted(pivots.items()):
        factor = row[index]
        row = [x - factor * y for x, y in zip(row, pivot)]
    return row


def _fit(rows):
    pivots = {}
    for row in rows:
        row = _reduce(row, pivots)
        location = next((index for index, coefficient in enumerate(row[:-1]) if coefficient), None)
        if location is None:
            if row[-1]:
                raise ValueError('Inconsistent circle angles')
        else:
            pivots[location] = [value / row[location] for value in row]
    return pivots


def _arc_angles(raw, goal, given):
    order_match = _POINT_ORDER.search(raw)
    if not order_match:
        return None, _CONFIRM
    order = tuple(re.split(r'[,→-]', order_match[1]))
    if len(order) not in range(3, 10) or len(set(order)) != len(order):
        return None, _CONFLICT
    if any(tuple(re.split(r'[,→-]', other)) != order for other in _POINT_ORDER.findall(raw)):
        return None, _CONFLICT
    count = len(order)
    rows = [[Fraction(1)] * count + [Fraction(360)]]
    diameters = {_key(label) for label in _DIAMETER.findall(raw)}
    for label in diameters:
        if len(set(label)) != 2 or not set(label) <= set(order):
            return None, _CONFLICT
        rows.append(_coefficients(_arc_indexes(order, *label), count) + [Fraction(180)])
    for name, number in given.items():
        if len(set(name)) != 3 or not set(name) <= set(order) or number >= 180:
            return None, _CONFIRM
        rows.append(_coefficients(_inscribed_arc(order, *name), count) + [Fraction(2 * number)])
    pivots = _fit(rows)
    names, arcs = {}, {}
    for vertex in order:
        for a, b in combinations((point for point in order if point != vertex), 2):
            span = _inscribed_arc(order, a, vertex, b)
            arcs[_key(a + vertex + b)] = span
            reduced = _reduce(_coefficients(span, count) + [Fraction()], pivots)
            if any(reduced[:-1]):
                continue
            angle = -reduced[-1] / 2
            if not 0 < angle < 180:
                return None, _CONFLICT
            _named(names, '∠' + a + vertex + b, angle)
    grounded = {'∠' + key for label in given for key in (label, label[::-1])}
    if '∠' + goal in grounded:
        return None, _CONFLICT
    return _circle_problem(CIRCLE_DIAMETER if diameters else CIRCLE_SAME_ARC, '∠' + goal, names,
                           (count, len(diameters), tuple(sorted(given.values()))), grounded, tuple(arcs.items()))


def prepare_circle(target, notes=''):
    if not any(term in (target + notes) for term in ('원', '반원', '호', '접선', '현')):
        return None, None
    try:
        body, confirmed = compact(target), compact(notes)
        raw = f'{body},{confirmed}'
        if not _ASK.search(body):
            return None, None
        prefix = _ASK.split(body, maxsplit=1)[0]
        center = _CENTER.search(raw)
        center = center[1] if center else 'O' if _DIAMETER.search(raw) else ''
        if length_ask := _SIDE_ASK.search(prefix):
            return _chord(raw, center, length_ask[1]) if center else (None, None)
        angle_request = _ANGLE_ASK.search(prefix)
        if not angle_request and not _X_ASK.search(prefix):
            return None, None
        goal = angle_request[1] if angle_request else 'x'
        if goal == 'x':
            aliases = {_key(label) for label in _ALIAS.findall(raw)}
            length_aliases = {_key(label) for label in _SIDE_ALIAS.findall(raw)}
            if not angle_request and not aliases and len(length_aliases) == 1 and center:
                side, = length_aliases
                return _chord(raw, center, side)
            if len(aliases) != 1:
                return None, _CONFIRM
            goal, = aliases
        else:
            goal = _key(goal)
        given = _given_angles(raw)
        if _TANGENTS.search(raw):
            return _tangents(raw, center, goal, given)
        if _POINT_ORDER.search(raw) or _DIAMETER.search(raw):
            return _arc_angles(raw, goal, given)
        if center and (_ARC_PLACEMENT.search(raw) or any(len(label) == 3 and label[1] == center for label in (*given, goal))):
            return _central(raw, center, goal, given)
        return None, _CONFIRM if center else None
    except (ValueError, ArithmeticError):
        return None, _CONFLICT


def matches_catalog_answer(problem, answer):
    try:
        answer = work_text(answer).replace('\\\\', '').replace('~', '')
        if '=' in answer:
            label, answer = answer.split('=', 1)
            if label not in problem.names or problem.names[label] != problem.answer:
                return False
        return value(answer) == problem.answer
    except (ValueError, ArithmeticError):
        return False

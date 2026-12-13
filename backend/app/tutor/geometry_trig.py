"""Check trigonometric ratios against the confirmed right triangle."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .geometry_exact import (
    RATIO,
    compact,
    expression,
    formula_key,
    geometry_measurements,
    inconsistent_dimensions,
    length_unit,
    rational,
    spelling,
    square_root,
    uses_given_number,
    value,
    work_text,
)
from .step_verifier import MAX_TEXT, expression_value

TRIG_RATIO = '9205001'
TRIG_GIVEN_RATIO = '9205003'
TRIG_FROM_RATIO = '9205004'
TRIG_SPECIAL_VALUES = '9205010'
TRIG_AXIS_VALUES = '9205016'
TRIG_SPECIAL_LENGTH = '9205012'
TRIG_APPLICATION = '9205025'

_RATIO = re.compile(r'(sin|cos|tan)([A-Z])')
_SPECIAL = re.compile(r'(sin|cos|tan)(?:\^[23])?(30|45|60)°')
_AXIS = re.compile(r'(sin|cos|tan)(?:\^[23])?(0|90)°')
_AXIS_ATOM = re.compile(r'(sin|cos|tan)(0|90)°?')
_AXIS_POINT = re.compile(r'(?:단위원의점|좌표|점)[:=]\(([+-]?\d),([+-]?\d)\)')
_UNDEFINED = re.compile(r'(?:(?:tan90°?)=)?(?:정의되지않(?:는다|음|아요)|값을정할수없(?:다|음|어요)|값이없(?:다|음|어요)|미정의)')
_EQUALITY = re.compile(
    r'(?P<label>[A-Z]{2}|(?:sin|cos|tan)[A-Z])(?:=|의길이(?:는|가|이|은))'
    r'(?P<entry>[xy]|[\d√()+*/^.-]+)(?P<unit>cm|km|mm|m)?(?=[가-힣,.]|$)'
)
_RATIO_FACT = re.compile(r'((?:sin|cos|tan)[A-Z])=([\d√()+*/^.-]+)(?=[가-힣,.;]|$)')
_RATIO_EQUATION = re.compile(
    r'(?<![\dA-Za-z=+*/^()-])(?<!\d\.)'
    r'([+-]?(?:[\d(][\d()+*/^.-]*)?((?:sin|cos|tan)[A-Z])[\d()+*/^.-]*)=0(?=[가-힣,.;]|$)'
)
_ACUTE_RANGE = re.compile(r'(?<![\d.+-])0°?<([A-Z])<90°?(?=[가-힣,.)]|$)'
                          r'|([A-Z])(?:는|은|가|이)예각(?=이다|이고|이며|일때|이므로|[.,;]|$)')
_UNCERTAIN_FACT = re.compile(r'(?:(?:은|는|이|가|을|를)?(?:아니|있는지|없는지)|인지|일수도|인가\?|'
                             r'라고가정|(?:로|라고)?추정|(?:인)?것같)')
_UNCERTAIN_NOTE = re.compile(r'추정|아마|미확정|확인필요|보인다|보여요|것같|인지확인')
_SIDE_RELATION = re.compile(r'[A-Z]{2}(?:=|≤|≥|<|>)[A-Z]{2}')
_SIDE_RATIO = re.compile(r'대변:(?:밑변|인접변):빗변=([^:]+):([^:]+):([^:]+)')
_SIDE_RATIO_UNIT = re.compile(r'(mm|cm|dm|km|m|㎜|㎝|㎞|°|도)(?:\^([23]))?$')
_RATIO_MARKS = str.maketrans('θ˚‒–—−', 'T°----')
_ANGLE = re.compile(r'(?:∠|각)([A-Z](?:[A-Z]{2})?)(?:의크기)?(?:=|이|가|는|은)(90|30|45|60|직각)(?:°|도)?(?=[가-힣,.]|$)')
_ANGLE_ANY = re.compile(r'(?:∠|각)([A-Z](?:[A-Z]{2})?)(?:의크기)?(?:=|이|가|는|은)(\d+)')
_RIGHT_MARK = re.compile(r'(?:점|꼭짓점)?([A-Z])(?:에직각표시|에서직각)')
_ASK = re.compile(r'구하(?:여라|시오|세요|라)|구해(?:라|주세요|보세요)|계산(?:하여라|하세요|하시오)|얼마')
_TARGET = re.compile(r'([A-Z]{2})의길이(?:를|을)|([\d°A-Za-z√+,()/^*-]+)의값(?:을|은)?(?:각각)?$')
_MISSING = '직각인 꼭짓점, 그림에 표시된 변의 길이와 미지수 위치를 확인해 주세요.'
_CONFLICT = '직각, 각의 크기 또는 변의 길이가 서로 맞지 않아요. 원본에 표시된 조건을 확인해 주세요.'
_TRIG_HINT = '기준각을 먼저 정하고 맞은편 변, 이웃 변과 빗변을 찾아 삼각비의 식을 적어 주세요.'
TRIG_FROM_RATIO_HINT = '주어진 삼각비에서 두 변의 비를 확인하고, 피타고라스 정리나 삼각비 사이의 관계로 필요한 값을 구해 보세요.'
_SPECIAL_HINT = '각각의 특수각 삼각비를 정확한 분수나 근호로 바꾼 뒤 계산해 보세요.'
AXIS_TRIG_HINT = '0°와 90°에서 단위원 위 점의 가로·세로 좌표로 삼각비를 확인해 보세요.'
TRIG_APPLICATION_HINT = '구하는 길이를 x로 두고, 기준각에서 그 길이와 주어진 길이가 어떤 변인지 확인해 보세요.'
_APPLICATION_LENGTH = r'(?P<length>[0-9√()+*/^.-]+)~?m'
_APPLICATION_ANGLE = r'(?P<angle>30|45|60)[°˚]'
_APPLICATION_CASES = (
    ('건물', 'tan', '*', re.compile(
        rf'건물에서{_APPLICATION_LENGTH}떨어진지점에서(?:건물)?꼭대기를올려다본각이{_APPLICATION_ANGLE}일때[,]?건물의높이를{_ASK.pattern}')),
    ('국기게양대', 'tan', '*', re.compile(
        rf'국기게양대아래에서{_APPLICATION_LENGTH}걸어가서게양대꼭대기를올려다본각이{_APPLICATION_ANGLE}일때[,]?국기게양대의높이를{_ASK.pattern}')),
    ('전신주', 'tan', '/', re.compile(
        rf'높이가{_APPLICATION_LENGTH}인전신주에햇빛이비치고있다\.지면과햇빛이이루는각의크기가{_APPLICATION_ANGLE}일때[,]?(?:이)?전신주의그림자의길이를{_ASK.pattern}')),
    ('벽', 'sin', '*', re.compile(
        rf'길이가{_APPLICATION_LENGTH}인사다리(?:를벽에걸쳐놓았다|가벽에걸쳐있다)\.사다리와지면이이루는각의크기가{_APPLICATION_ANGLE}일때[,]?지면에서사다리가벽에걸쳐진곳까지의높이를{_ASK.pattern}')),
    ('벽', 'cos', '*', re.compile(
        rf'길이가{_APPLICATION_LENGTH}인사다리가벽에걸쳐있다\.사다리와지면이이루는각의크기가{_APPLICATION_ANGLE}일때[,]?지면에서사다리의한끝과벽사이의거리를{_ASK.pattern}')),
    ('벽', 'sin', '*', re.compile(
        rf'길이가{_APPLICATION_LENGTH}인사다리를지면과이루는각의크기가{_APPLICATION_ANGLE}가되도록세워놓았을때[,]?사다리가걸쳐진곳까지의벽의높이를{_ASK.pattern}')),
)
_VALUE_TOKENS = re.compile(r'(?:sin|cos|tan)[A-Z0-9]|∠|[=√π0-9]')


def _side(label):
    return ''.join(sorted(label))


def _roles(vertex, right, points):
    other, = points - {vertex, right}
    return {'sin': (_side(other + right), _side(other + vertex)),
            'cos': (_side(vertex + right), _side(other + vertex)),
            'tan': (_side(other + right), _side(vertex + right))}


def _special_values():
    return {
        name: value(form) for angle, forms in (
            (0, ('0', '1', '0')),
            (30, ('1/2', '√3/2', '√3/3')),
            (45, ('√2/2', '√2/2', '1')),
            (60, ('√3/2', '1/2', '√3')),
            (90, ('1', '0', None)),
        ) for operation, form in zip(('sin', 'cos', 'tan'), forms)
        if form is not None
        for name in (f'{operation}{angle}', f'{operation}{angle}°')
    }


_SPECIAL_VALUES = _special_values()
_TRIG_TERM = re.compile(r'(?:sin|cos|tan)(?:\^[23])?(?:[A-Z]|\d{1,3}°?)')


def _wrong_dimensions(pieces, expected=None):
    # The degree sign in a function argument is not a unit on its value.
    forms = [_TRIG_TERM.sub('삼각비', piece) for piece in pieces]
    dimensions = {'삼각비': RATIO}
    for name in re.findall(r'∠[A-Z]{1,3}|[A-Z]{2}|[xy]', '='.join(forms)):
        dimensions[name] = 0 if name.startswith('∠') else 1
    return inconsistent_dimensions(forms, dimensions, expected=expected)


@dataclass(frozen=True)
class AxisTrig:
    target: str
    operation: str
    angle: int

    type_code = TRIG_AXIS_VALUES
    instruction = AXIS_TRIG_HINT
    unreadable_step = '단위원의 점=(1,0)처럼 점을 적고, 그 좌표를 이용해 삼각비를 확인해 주세요.'

    @property
    def key(self):
        return self.type_code, self.operation, self.angle

    @property
    def answer(self):
        return _SPECIAL_VALUES.get(self.target)

    def is_work(self, text):
        return bool(_VALUE_TOKENS.search(text) or re.search(r'없|정의|단위원|무한대', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = work_text(text)
        point = (1, 0) if self.angle == 0 else (0, 1)
        if coordinates := _AXIS_POINT.fullmatch(text):
            if tuple(map(int, coordinates.groups())) != point:
                return False, False, 'trig_axis_point_changed', '기준각이 양의 x축이나 양의 y축에서 가리키는 점을 확인해 보세요.'
            resolved.add('axis_point')
            return True, False, 'trig_axis_point', self.instruction
        if self.answer is None and text in {
            'cos90=0', 'cos90°=0', 'tan90=sin90/cos90', 'tan90°=sin90°/cos90°', 'tan90=1/0', 'tan90°=1/0',
        }:
            if text.startswith('cos') or text.endswith('1/0'):
                resolved.add('axis_point')
            return True, False, 'trig_axis_step', '탄젠트에서 분모가 0일 때 어떤지 확인해 보세요.'
        if self.answer is None:
            correct = bool(_UNDEFINED.fullmatch(text))
        else:
            parts = text.split('=')
            if parts[0] in {self.target, self.target.removesuffix('°')}:
                parts = parts[1:]
            if not _UNDEFINED.fullmatch(text) and _wrong_dimensions(parts, RATIO):
                return False, False, 'trig_wrong_unit', '삼각비는 단위가 없는 비로 적어 주세요.'
            correct = not _UNDEFINED.fullmatch(text) and bool(parts) and all(value(part) == self.answer for part in parts)
            x, y = point
            numerator, denominator = {'sin': (y, 1), 'cos': (x, 1), 'tan': (y, x)}[self.operation]
            if correct and any(formula_key(part) == formula_key(f'{numerator}/{denominator}') for part in parts):
                resolved.add('axis_point')
        if not correct:
            return False, False, 'trig_axis_answer_changed', '단위원에서 좌표와 삼각비의 분자·분모를 확인해 보세요.'
        if require_reasoning and 'axis_point' not in resolved:
            return True, False, 'trig_axis_reason_needed', self.unreadable_step
        return True, True, 'trig_axis_verified', '끝 각의 좌표를 이용해 삼각비를 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            return (f'{self.target}={spelling(self.answer)}예요.' if self.answer is not None
                    else 'cos90°=0이어서 tan90°는 정의되지 않아요.')
        row = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        return row['reason'] if row else self.instruction


def _squared_exact(number):
    return rational(f'({spelling(number)})^2')


def _sine_square(kind, square):
    if square <= 0 or kind in ('sin', 'cos') and square >= 1:
        raise ValueError('Invalid ratio for an acute angle')
    return {'sin': square, 'cos': 1 - square, 'tan': square / (1 + square)}[kind]


def _triangle_squares(sides, ratio_squares, hypotenuse, labels):
    if any(square <= 0 for square in sides.values()):
        raise ValueError('Nonpositive side')
    legs = sorted(labels - {hypotenuse})
    inferred = dict(sides)
    for _ in range(4):
        for numerator, denominator, ratio in ratio_squares:
            if ratio <= 0:
                raise ValueError('Nonpositive ratio')
            if numerator in inferred:
                candidate = inferred[numerator] / ratio
                if inferred.get(denominator, candidate) != candidate:
                    raise ValueError('Contradictory ratio')
                inferred[denominator] = candidate
            elif denominator in inferred:
                inferred[numerator] = inferred[denominator] * ratio
        if len(inferred) == 2:
            missing, = labels - inferred.keys()
            if missing == hypotenuse:
                inferred[missing] = sum(inferred.values())
            else:
                known_leg, = set(legs) - {missing}
                inferred[missing] = inferred[hypotenuse] - inferred[known_leg]
    if len(inferred) != 3:
        return None
    if any(square <= 0 for square in inferred.values()) or inferred[hypotenuse] != sum(inferred[s] for s in legs):
        raise ValueError('Contradictory lengths')
    return inferred


def _check_names(names, label, result):
    for key in (label, label[::-1]):
        names[key] = result


def _ratio_expression(text):
    text = text.translate(_RATIO_MARKS)
    text = re.sub(r'(sin|cos|tan)(\^[23])?x', lambda m: m[1] + (m[2] or '') + 'X', text)
    text = re.sub(r'(sin|cos|tan)(?:\^([23]))?\(([A-Zx])\)',
                  lambda m: m[1] + m[3].upper() + (f'^{m[2]}' if m[2] else ''), text)
    text = re.sub(r'(sin|cos|tan)\^([23])([A-Z])', r'\1\3^\2', text)
    return re.sub(r'(sin|cos|tan)\(90°?-([A-Zx])\)', lambda m: {
        'sin': f'cos{m[2].upper()}', 'cos': f'sin{m[2].upper()}', 'tan': f'(1/tan{m[2].upper()})',
    }[m[1]], text)


def _ratio_relations(vertices):
    for vertex in vertices:
        sine, cosine, tangent = (name + vertex for name in ('sin', 'cos', 'tan'))
        yield from (
            (f'{sine}^2+{cosine}^2', '1', (sine, cosine)),
            (f'{sine}^2', f'1-{cosine}^2', (sine, cosine)),
            (sine, f'√(1-{cosine}^2)', (sine, cosine)),
            (f'{cosine}^2', f'1-{sine}^2', (sine, cosine)),
            (cosine, f'√(1-{sine}^2)', (sine, cosine)),
            (tangent, f'{sine}/{cosine}', (sine, cosine, tangent)),
            (sine, f'{tangent}*{cosine}', (sine, cosine, tangent)),
            (cosine, f'{sine}/{tangent}', (sine, cosine, tangent)),
            (f'{cosine}^2', f'1/(1+{tangent}^2)', (cosine, tangent)),
            (cosine, f'1/√(1+{tangent}^2)', (cosine, tangent)),
            (f'{sine}^2', f'{tangent}^2/(1+{tangent}^2)', (sine, tangent)),
            (sine, f'{tangent}/√(1+{tangent}^2)', (sine, tangent)),
            (f'{tangent}^2', f'1/{cosine}^2-1', (cosine, tangent)),
            (tangent, f'√(1/{cosine}^2-1)', (cosine, tangent)),
        )
    if len(vertices) == 2:
        first, second = vertices
        for left, right in ((f'sin{first}', f'cos{second}'), (f'cos{first}', f'sin{second}')):
            yield left, right, (left, right)
        tangent1, tangent2 = (f'tan{vertex}' for vertex in vertices)
        yield tangent1, f'1/{tangent2}', (tangent1, tangent2)
        yield tangent2, f'1/{tangent1}', (tangent1, tangent2)


@dataclass(frozen=True)
class TrigProblem:
    type_code: str
    targets: tuple
    expected: tuple
    names: dict
    given_names: frozenset
    dimensions: tuple = ()
    roles: tuple = ()
    ratio_pairs: tuple = ()
    side_aliases: tuple = ()
    unit: str | None = None

    unreadable_step = '기준각의 삼각비, 변의 비 또는 계산식을 확인해 주세요. 근호는 √ 또는 sqrt로 적을 수 있어요.'

    @property
    def key(self):
        return self.type_code, self.dimensions, tuple(spelling(answer) for answer in self.expected), self.roles

    @property
    def instruction(self):
        if self.type_code == TRIG_AXIS_VALUES:
            return AXIS_TRIG_HINT
        if self.type_code == TRIG_FROM_RATIO:
            return TRIG_FROM_RATIO_HINT
        return _SPECIAL_HINT if self.type_code == TRIG_SPECIAL_VALUES else _TRIG_HINT

    def is_work(self, text):
        return bool(_VALUE_TOKENS.search(text))

    def _name(self, label):
        label = dict(self.side_aliases).get(label, label)
        return _side(label) if re.fullmatch(r'[A-Z]{2}', label) else label.removesuffix('°')

    def _formula_key(self, part):
        aliases = re.compile(r'(?:sin|cos|tan)(?:[A-Z]|[0-9]{1,2}°?)|[A-Z]{2}|[xy]')
        normalized = aliases.sub(lambda match: self._name(match[0]), part)
        return formula_key(normalized, self.names, identities=True, reduce_fractions=False)

    def _derive_ratios(self, pieces, equations, resolved):
        known = self.given_names | {name for name in self.names if f'trig_derived_{name}' in resolved}
        keys = [self._formula_key(part) for part in pieces]
        for left, right, related in equations:
            if len(set(related) - known) != 1:
                continue
            symbolic = {self._formula_key(left), self._formula_key(right)}
            numerical = set()
            if not (_RATIO.fullmatch(left) and _RATIO.fullmatch(right)):
                numerical = {self._formula_key(_RATIO.sub(
                    lambda m: f'({spelling(self.names[m[0]])})' if m[0] in known else m[0], term)) for term in (left, right)}
            if any({a, b} in (symbolic, numerical) for a, b in zip(keys, keys[1:])):
                known |= set(related)
        resolved.update(f'trig_derived_{name}' for name in known)
        return known

    def _ratio_goal_evidence(self, pieces, evaluated, dependencies, resolved):
        vertices = sorted({name[-1] for name in self.names if _RATIO.fullmatch(name)})
        equations = tuple(_ratio_relations(vertices))
        known = self._derive_ratios(pieces, equations, resolved)
        if len(pieces) > 1 and any(refs for _, refs in evaluated):
            for index, target in enumerate(self.targets):
                if target not in pieces:
                    continue
                # A definition can replace a product by its known ratio without finding the other two ratios.
                target_key = self._formula_key(target)
                for left, right, _ in equations:
                    pair = {self._formula_key(left), self._formula_key(right)}
                    if target_key in pair and any({target_key, self._formula_key(part)} == pair and refs and refs <= known
                                                  for part, (_, refs) in zip(pieces, evaluated)):
                        resolved.add(f'trig_evidence_{index}')
        resolved.update(f'trig_evidence_{index}' for index, names in enumerate(dependencies) if names and names <= known)

    def _check_side_ratio(self, triplet, resolved):
        parts = triplet.groups()
        units = [_SIDE_RATIO_UNIT.search(part) for part in parts]
        names = {length_unit(unit[1]) if unit else None for unit in units}
        if (len(names) > 1 and None in names or
                any(inconsistent_dimensions([part], {}, expected=1) for part in parts)):
            return False, False, 'trig_wrong_unit', '세 변의 길이를 같은 단위로 맞추고 그 비를 적어 주세요.'
        if len(names) > 1:
            base = length_unit(units[0][1])
            parts = [geometry_measurements(part, base, resolved)[0] for part in parts]
        numbers = tuple(value(part) for part in parts)
        opposite, adjacent, longest = map(_squared_exact, numbers)
        reference = next(iter(self.given_names))[-1]
        if (any(not number or spelling(number).startswith('-') for number in numbers)
                or opposite + adjacent != longest or opposite / longest != self.dimensions[0]):
            if len(names) > 1:
                return False, False, 'trig_wrong_unit', '같은 단위로 환산한 세 변의 비를 확인해 주세요.'
            return False, False, 'trig_wrong_ratio', self.instruction
        resolved.update(f'trig_derived_{mode}{reference}' for mode in ('sin', 'cos', 'tan'))
        return True, False, 'trig_step', self.instruction

    def _special_substitution(self, pieces):
        """Compare the full substituted expression before reducing the arithmetic."""
        if self.type_code != TRIG_SPECIAL_VALUES or len(_SPECIAL.findall(self.targets[0])) < 2:
            return False

        def exact(match):
            operation, angle = match.groups()
            number = spelling(_SPECIAL_VALUES[operation + angle])
            power = re.search(r'\^[23]', match[0])
            return f'({number})' + (power[0] if power else '')

        replaced = _SPECIAL.sub(exact, self.targets[0])
        expected = formula_key(replaced, reduce_fractions=False)
        return expected is not None and any(formula_key(part, reduce_fractions=False) == expected for part in pieces)

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        text = work_text(text)
        text = re.sub(r'^(?:피타고라스정리(?:로|에따라)|삼각비의정의(?:로|에따라|에의해)|특수각의삼각비를대입하면)[,:]?', '', text)
        ratio_only = self.type_code == TRIG_FROM_RATIO
        ratio_state = set(resolved) if ratio_only else None
        if ratio_only:
            text = _ratio_expression(text)
            if triplet := _SIDE_RATIO.fullmatch(text):
                return self._check_side_ratio(triplet, resolved)
        text, unit_evidence = geometry_measurements(text, self.unit, resolved)
        partial = set()
        evidence = set()
        axis_evidence = set()
        ratio_pairs = dict(self.ratio_pairs)
        dependencies = [set(map(self._name, expression(target, self.names)[1])) for target in self.targets]
        relationships = [symbols | {side for label in symbols for side in ratio_pairs.get(label, ())}
                         for symbols in dependencies]
        for item in text.split(','):
            pieces = item.split('=')
            evaluated = [expression(part, self.names) for part in pieces]
            results = [entry[0] for entry in evaluated]
            keys = {self._formula_key(part) for part in pieces}
            for part in pieces:
                if part not in ratio_pairs:
                    continue
                for key in keys - {None}:
                    if (key[0] == 'Div' and all(term[0] == 'name' and re.fullmatch(r'[A-Z]{2}', term[1])
                                                for term in key[1:])
                            and tuple(term[1] for term in key[1:]) != ratio_pairs[part]):
                        return False, False, 'trig_wrong_ratio', (
                            '기준각에 대한 맞은편 변, 이웃 변과 빗변을 다시 확인해 보세요.'
                        )
            if any(result != results[0] for result in results[1:]):
                ratio = any(_RATIO.search(part) for part in pieces)
                reason = '기준각에 대한 맞은편 변, 이웃 변과 빗변을 다시 확인해 보세요.' if ratio else '앞 줄의 값과 삼각비를 대입한 계산을 확인해 보세요.'
                return False, False, 'trig_wrong_ratio' if ratio else 'trig_wrong_calculation', reason
            matched_targets = {
                index for index, target in enumerate(self.targets)
                if len(pieces) > 1 and results[0] == self.expected[index]
                and (target in pieces or re.fullmatch(r'[A-Z]{2}', target) and target[::-1] in pieces
                     or ratio_only and self._formula_key(target) in keys)
                and keys != {self._formula_key(target)}
            }
            if len(pieces) == 1 and len(self.targets) == 1 and not evaluated[0][1]:
                if results[0] != self.expected[0]:
                    return False, False, 'trig_wrong_answer', '구한 삼각비와 변의 길이를 다시 계산해 보세요.'
                matched_targets = {0}
            expected = {1 if re.fullmatch(r'[A-Z]{2}|[xy]', self.targets[index]) else RATIO
                        for index in matched_targets}
            if len(expected) > 1 or _wrong_dimensions(pieces, next(iter(expected), None)):
                return False, False, 'trig_wrong_unit', '삼각비는 단위 없이, 변의 길이는 길이 단위로 적어 주세요.'
            partial.update(matched_targets)
            if self._special_substitution(pieces):
                evidence.add(0)
            if ratio_only:
                self._ratio_goal_evidence(pieces, evaluated, dependencies, ratio_state)
                continue
            if len(pieces) > 1:
                used = set().union(*(names for _, names in evaluated))
                normalized_used = set(map(self._name, used))
                intermediates = used - self.given_names - set(self.targets)
                names_in_formula = any(len(refs) >= 2 and re.search(r'[/^*+-]', part)
                                       and part not in self.targets and len(used) >= 2
                                       for part, (_, refs) in zip(pieces, evaluated))
                visible = self.given_names | {name for name in used if re.fullmatch(r'(?:sin|cos|tan)\d{2}°?', name)}
                substitution = any(
                    used and not refs and part not in self.targets
                    and uses_given_number(part, (self.names[name] for name in visible))
                    for part, (_, refs) in zip(pieces, evaluated)
                )
                ratio_assignment = any(
                    part in intermediates and (_RATIO.fullmatch(part) or _SPECIAL.fullmatch(part) or _AXIS_ATOM.fullmatch(part))
                    and any(not refs for _, refs in evaluated)
                    for part in pieces
                )
                if self.type_code == TRIG_AXIS_VALUES and any(not refs for _, refs in evaluated):
                    axis_evidence.update(self._name(part) for part in pieces if _AXIS_ATOM.fullmatch(part))
                for index, relevant in enumerate(relationships):
                    if len(keys) <= 1 or not (relevant & normalized_used):
                        continue
                    if names_in_formula or substitution or (ratio_assignment and dependencies[index] & normalized_used):
                        evidence.add(index)
        if ratio_state is not None:
            resolved.update(ratio_state)
        resolved.update(unit_evidence)
        resolved.update(f'trig_target_{index}' for index in partial)
        resolved.update(f'trig_evidence_{index}' for index in evidence)
        resolved.update(f'trig_axis_{name}' for name in axis_evidence)
        complete = all(f'trig_target_{index}' in resolved for index in range(len(self.targets)))
        if complete and require_reasoning and self.type_code == TRIG_AXIS_VALUES:
            required_axes = {f'trig_axis_{name}' for names in dependencies for name in names if _AXIS_ATOM.fullmatch(name)}
            if not required_axes <= resolved:
                return True, False, 'trig_axis_reason_needed', '식에서 쓰인 0°와 90°의 삼각비 값을 각각 적어 주세요.'
        if complete and require_reasoning and not all(f'trig_evidence_{index}' in resolved for index in range(len(self.targets))):
            return True, False, 'trig_reasoning_required', self.instruction
        return True, complete, 'trig_result' if complete else 'trig_step', (
            '삼각비를 적용한 계산을 확인했어요.' if complete else self.instruction
        )

    def help(self, verification, action):
        if action == 'answer':
            answers = ', '.join(f'{target}={spelling(answer)}' for target, answer in zip(self.targets, self.expected))
            return f'{self.instruction} 계산하면 {answers}예요.'
        row = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        return row['reason'] if row else self.instruction


def _request(body):
    if not _ASK.search(body):
        return ''
    prefix = _ASK.split(body, maxsplit=1)[0]
    matches = list(_TARGET.finditer(prefix))
    if matches:
        return matches[-1][1] or matches[-1][2].lstrip(",")
    # Stand-alone special-angle calculations can follow an imperative.
    expression_text = re.split(r'[가-힣。:,.]', body.rstrip('.。'))[-1]
    return expression_text if _SPECIAL.search(expression_text) or _AXIS.search(expression_text) else ''


def _from_ratio(body, notes, ask):
    if not _RATIO.search(ask) or re.search(r'(?<![a-z])\b[A-Z]{2}\b', ask):
        return None, None
    raw = f'{body},{notes}'
    if any(len(label) == 2 for label, _, _ in _EQUALITY.findall(raw)):
        return None, None
    direct = [(item[1], item[2], item.end()) for item in _RATIO_FACT.finditer(raw)]
    affine = []
    for item in _RATIO_EQUATION.finditer(raw):
        factor, constant = expression_value(item[1].replace(item[2], 'x'), 'x')
        if not factor:
            return None, _CONFLICT
        affine.append((item[2], str(-Fraction(constant) / factor), item.end()))
    if not direct and not affine:
        return None, None
    if _UNCERTAIN_NOTE.search(notes) or any(_UNCERTAIN_FACT.match(raw, end) for _, _, end in (*direct, *affine)):
        return None, '주어진 삼각비의 식과 값을 원본에서 확인해 주세요.'
    if _SIDE_RELATION.search(raw):
        return None, '삼각비와 함께 주어진 변의 길이 관계를 확인해 주세요.'
    ratios = {}
    for label, term, _ in (*direct, *affine):
        number = value(term.rstrip('.'))
        if spelling(number).startswith('-') or ratios.get(label, number) != number:
            return None, _CONFLICT
        ratios[label] = number
    given_vertices = {label[-1] for label in ratios}
    if len(given_vertices) != 1:
        return None, _CONFLICT
    vertex, = given_vertices
    triangles = {frozenset(m[1]) for m in re.finditer(r'(?:삼각형|△)([A-Z]{3})(?![A-Z])', raw)}
    if len(triangles) > 1:
        return None, _CONFLICT
    points = next(iter(triangles), frozenset())
    right = {m[1][len(m[1]) // 2] for m in _ANGLE.finditer(raw) if m[2] in ('90', '직각')
             and not _UNCERTAIN_FACT.match(raw, m.end())}
    right.update(m[1] for m in _RIGHT_MARK.finditer(raw) if not _UNCERTAIN_FACT.match(raw, m.end()))
    if (points and (len(points) != 3 or vertex not in points)
            or len(right) > 1 or vertex in right or right and points and not right <= points):
        return None, _CONFLICT
    raw = re.sub(r'(?<![a-z])x(?=[<은는이가])', 'X', raw)
    acute = {m[1] or m[2] for m in _ACUTE_RANGE.finditer(raw) if not _UNCERTAIN_FACT.match(raw, m.end())}
    angles = {}
    for m in _ANGLE_ANY.finditer(raw):
        label, number = m.groups()
        point, angle = label[len(label) // 2], int(number)
        tail = raw[m.end():].lstrip('°도')
        if _UNCERTAIN_FACT.match(tail):
            continue
        if re.match(r'\.\d', tail) or angles.get(point, angle) != angle:
            return None, _CONFLICT
        angles[point] = angle
    if right and any(angles.get(point, 90) != 90 for point in right) or angles.get(vertex, 0) >= 90:
        return None, _CONFLICT
    if vertex not in acute and not (right and vertex in points and len(points) == 3):
        return None, '기준각이 예각인지, 또는 직각삼각형의 어느 꼭짓점이 직각인지 원본에서 확인해 주세요.'
    squares = {_sine_square(label[:3], _squared_exact(number)) for label, number in ratios.items()}
    if len(squares) != 1:
        return None, _CONFLICT
    sine_square, = squares
    angle_squares = {vertex: sine_square}
    if right and len(points) == 3:
        angle_squares.update((point, 1 - sine_square) for point in points - right - {vertex})
    for point, expected_square in angle_squares.items():
        if point in angles and (angles[point] not in (30, 45, 60)
                                or _squared_exact(_SPECIAL_VALUES[f'sin{angles[point]}']) != expected_square):
            return None, _CONFLICT
    names = {kind + point: square_root(square) for point, sin_sq in angle_squares.items()
             for kind, square in (('sin', sin_sq), ('cos', 1 - sin_sq), ('tan', sin_sq / (1 - sin_sq)))}
    targets = tuple(ask.split(','))
    expected = tuple(value(form, names) for form in targets)
    roles = tuple(re.sub(r'(?<=sin|cos|tan)[A-Z]', lambda m: str(int(m[0] != vertex)), form) for form in targets)
    problem = TrigProblem(TRIG_FROM_RATIO, targets, expected, names, frozenset(ratios), (sine_square,), roles)
    return problem, None


@dataclass(frozen=True)
class TrigApplication:
    given: str
    ratio: str
    operator: str

    type_code = TRIG_APPLICATION
    instruction = TRIG_APPLICATION_HINT
    unreadable_step = '구하는 길이를 x로 적고, 사용한 삼각비와 길이를 식으로 연결해 주세요.'

    @property
    def calculation(self):
        return f'({self.given}){self.operator}{self.ratio}'

    @property
    def answer(self):
        return value(self.calculation, _SPECIAL_VALUES)

    @property
    def expected(self):
        return (self.answer,)

    @property
    def targets(self):
        return ('x',)

    @property
    def key(self):
        return self.type_code, self.given, self.ratio, self.operator

    def is_work(self, text):
        return bool(_VALUE_TOKENS.search(text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        text = work_text(text).translate(_RATIO_MARKS)
        text = re.sub(r'^(?:높이|수평거리|거리|그림자(?:의)?길이)=', 'x=', text)
        text = re.sub(r'^(?:답|정답)[:=]', '', text)
        text, _ = geometry_measurements(text, 'm', resolved)
        # A degree sign is valid in the function argument only. Unmarked
        # factors such as the given ladder length need no extra unit.
        measured = [part for part in text.split('=') if re.search(r'(?<=[\d)])m', part)]
        if '°' in _TRIG_TERM.sub('', text) or _wrong_dimensions(measured, 1):
            return False, False, 'trig_wrong_unit', '구하는 길이와 삼각비의 단위를 구분해 적어 주세요.'
        parts = text.replace('°', '').split('=')
        if not 1 <= len(parts) <= 5:
            raise ValueError('Expected a short equality chain')
        names = dict(_SPECIAL_VALUES, x=self.answer)

        def key(part):
            part = re.sub(r'(?<=[0-9)])m$', '', part)
            return formula_key(part, names, reduce_fractions=False)

        values = [value(part, names) for part in parts]
        keys = set(map(key, parts))
        definition = f'x/({self.given})' if self.operator == '*' else f'({self.given})/x'
        ratio_key = key(self.ratio)
        correct_ratio_setup = {ratio_key, key(definition)} <= keys
        used_calculation = key(self.calculation) in keys
        uses_trig = bool(re.search(r'(?:sin|cos|tan)', text))
        if any(result != values[0] for result in values[1:]):
            evaluates_ratio = ratio_key in keys and 'x' not in text
            if uses_trig and not (correct_ratio_setup or used_calculation or evaluates_ratio):
                return False, False, 'trig_wrong_ratio', self.instruction
            return False, False, 'trig_wrong_calculation', self.instruction
        if correct_ratio_setup:
            resolved.add('application_ratio')
            return True, False, 'trig_application_ratio_checked', '기준각에 맞는 변의 비를 확인했어요.'
        if values[0] == self.answer:
            if uses_trig and not used_calculation:
                return False, False, 'trig_wrong_ratio', self.instruction
            if not used_calculation and all('x' in part for part in parts):
                return True, False, 'trig_application_value_needed', '구한 길이를 수로 적어 주세요.'
            if require_reasoning and not used_calculation and 'application_ratio' not in resolved:
                return True, False, 'trig_application_reasoning_required', self.unreadable_step
            return True, True, 'trig_application_checked', '삼각비로 구한 길이를 확인했어요.'
        if ratio_key in keys and len(parts) > 1 and 'x' not in text:
            return True, False, 'trig_application_ratio_value', '삼각비의 값을 확인했어요. 구하는 길이와 연결해 보세요.'
        return False, False, 'trig_wrong_calculation', self.instruction

    def help(self, verification, action):
        if action == 'answer':
            return f'{self.instruction} x={self.calculation}={spelling(self.answer)}m예요.'
        return self.instruction


def prepare_trig_application(target, notes=''):
    if not re.search(r'사다리|올려다본|그림자의\s*길이', target):
        return None, None
    try:
        body = re.sub(r'^다음그림과같이', '', compact(target)).strip('.。')
        confirmed = compact(notes).strip('.。')
        for object_name, ratio, operator, pattern in _APPLICATION_CASES:
            if match := pattern.fullmatch(body):
                right_angle = rf'(?:{object_name}(?:과|와)지면|지면과{object_name})(?:은|는|이|가)(?:서로)?수직이다'
                if not re.fullmatch(rf'{right_angle}|{object_name}⊥지면|지면⊥{object_name}', confirmed):
                    return None, '높이를 재는 대상과 지면이 수직인지 원본에서 확인해 주세요.'
                given = value(match['length'])
                if not given or spelling(given).startswith('-'):
                    return None, _CONFLICT
                return TrigApplication(spelling(given), ratio + match['angle'], operator), None
    except (ArithmeticError, ValueError, SyntaxError):
        return None, _CONFLICT
    return None, None


def prepare_trig(target, notes=''):
    if not re.search(r'(?:sin|cos|tan)|삼각비|직각삼각형|^다음\s*그림', target + ' ' + notes):
        return None, None
    try:
        body, confirmed = compact(target), compact(notes)
        ratio_body, ratio_notes = _ratio_expression(body), _ratio_expression(confirmed)
        ask = _request(ratio_body)
        if not ask:
            return None, None
        problem, question = _from_ratio(ratio_body, ratio_notes, ask)
        if problem is not None or question:
            return problem, question
        ask = _request(body)
        if _AXIS.search(ask):
            if atom := _AXIS_ATOM.fullmatch(ask):
                return AxisTrig(ask, atom[1], int(atom[2])), None
            answer = value(ask, _SPECIAL_VALUES)
            return TrigProblem(TRIG_AXIS_VALUES, (ask,), (answer,), _SPECIAL_VALUES, frozenset(), roles=(ask,)), None
        if _SPECIAL.search(ask):
            answer = value(ask, _SPECIAL_VALUES)
            return TrigProblem(TRIG_SPECIAL_VALUES, (ask,), (answer,), _SPECIAL_VALUES, frozenset(), roles=(ask,)), None
        all_conditions = body + ',' + confirmed
        triangles = {frozenset(m[1]) for m in re.finditer(r'(?:삼각형|△)([A-Z]{3})(?![A-Z])', all_conditions)}
        angles = {}
        for label, number in _ANGLE.findall(all_conditions):
            vertex = label[len(label) // 2]
            angle = 90 if number == '직각' else int(number)
            if angles.get(vertex, angle) != angle:
                return None, _CONFLICT
            angles[vertex] = angle
        for vertex in _RIGHT_MARK.findall(all_conditions):
            if angles.get(vertex, 90) != 90:
                return None, _CONFLICT
            angles[vertex] = 90
        if any(int(number) != angles.get(label[len(label) // 2], int(number)) for label, number in _ANGLE_ANY.findall(all_conditions)):
            return None, _CONFLICT
        measures = _EQUALITY.findall(all_conditions)
        units = {unit for _, _, unit in measures if unit}
        if len(units) > 1 or any(unit and _RATIO.fullmatch(label) for label, _, unit in measures):
            return None, _CONFLICT
        facts = [(label, term) for label, term, _ in measures]
        given_ratio = any(_RATIO.fullmatch(label) for label, _ in facts)
        ratio_target = bool(_RATIO.search(ask))
        special_length = bool(set(angles.values()) & {30, 45, 60}) and not ratio_target and not given_ratio
        if not (ratio_target or given_ratio or special_length):
            if re.search(r'x,y|x\+y', ask) and '다음그림' in body:
                return None, _MISSING
            return None, None
        labels = {_side(label) for label, _ in facts if len(label) == 2}
        points = set().union(*(set(label) for label in labels), angles)
        if len(triangles) == 1:
            marked_points, = triangles
            points |= marked_points
        if len(triangles) > 1 or len(points) > 3:
            return None, _CONFLICT
        right = [point for point in angles if angles[point] == 90]
        if len(right) != 1 or len(points) != 3:
            return None, _MISSING if len(right) < 2 else _CONFLICT
        right, = right
        if sum(angles.values()) > 180 or (len(angles) == 3 and sum(angles.values()) != 180):
            return None, _CONFLICT
        acute = sorted(points - {right})
        hypotenuse = _side(''.join(acute))
        labels.update(_side(point + right) for point in acute)
        labels.add(hypotenuse)
        sides, ratios, aliases, given = {}, {}, {}, set()
        for label, term in facts:
            term = term.rstrip('.')
            label = _side(label) if len(label) == 2 else label
            if term in ('x', 'y'):
                if label not in labels or aliases.get(term, label) != label or (label in aliases.values() and aliases.get(term) != label):
                    return None, _CONFLICT
                aliases[term] = label
            elif label in labels:
                side_square = rational(f'({term})^2')
                if term.startswith('-') or sides.get(label, side_square) != side_square:
                    return None, _CONFLICT
                sides[label] = side_square
                given.update((label, label[::-1]))
            elif (ratio := _RATIO.fullmatch(label)) and ratio[2] in acute:
                ratio_square = rational(f'({term})^2')
                if term.startswith('-') or ratios.get(label, ratio_square) != ratio_square:
                    return None, _CONFLICT
                ratios[label] = ratio_square
                given.add(label)
            else:
                return None, _CONFLICT
        for vertex in acute:
            if angles.get(vertex) in (30, 45, 60):
                for name in ('sin', 'cos', 'tan'):
                    label = f'{name}{vertex}'
                    square = _squared_exact(_SPECIAL_VALUES[f'{name}{angles[vertex]}'])
                    if ratios.get(label, square) != square:
                        return None, _CONFLICT
                    ratios[label] = square
        ratio_squares = []
        for label, square in ratios.items():
            match = _RATIO.fullmatch(label)
            roles = _roles(match[2], right, points)
            sine_square = _sine_square(match[1], square)
            ratio_squares.extend(((*roles['sin'], sine_square), (*roles['cos'], 1 - sine_square)))
        squares = _triangle_squares(sides, ratio_squares, hypotenuse, labels)
        if squares is None:
            return None, _MISSING
        names = dict(_SPECIAL_VALUES)
        for label, square in squares.items():
            _check_names(names, label, square_root(square))
        ratio_pairs = {}
        for vertex in acute:
            for mode, (num, den) in _roles(vertex, right, points).items():
                names[mode + vertex] = square_root(squares[num] / squares[den])
                ratio_pairs[mode + vertex] = num, den
        for alias, label in aliases.items():
            names[alias] = names[label]
        for vertex, angle in angles.items():
            exact_angle = value(str(angle))
            names['∠' + vertex] = exact_angle
            first, second = sorted(points - {vertex})
            names['∠' + first + vertex + second] = names['∠' + second + vertex + first] = exact_angle
        targets = tuple(ask.split(','))
        expected = tuple(value(expression_text, names) for expression_text in targets)
        code = TRIG_GIVEN_RATIO if given_ratio else TRIG_RATIO if ratio_target else TRIG_SPECIAL_LENGTH
        roles = tuple(re.sub(r'(?<=sin|cos|tan)[A-Z]', lambda m: str(acute.index(m[0])), t) if ratio_target else len(targets)
                      for t in targets)
        return TrigProblem(code, targets, expected, names, frozenset(given),
                           (*sorted(squares[label] for label in labels - {hypotenuse}), squares[hypotenuse]), roles,
                           tuple(ratio_pairs.items()), tuple(aliases.items()), next(iter(units), None)), None
    except (ValueError, ArithmeticError, SyntaxError, KeyError):
        return None, _CONFLICT


def matches_catalog_answer(problem, answer):
    try:
        if isinstance(problem, AxisTrig):
            return problem.check_step(answer, set())[1]
        answer = work_text(answer).replace('\\\\', '').replace('~', '')
        parts = answer.split(',')
        if len(parts) != len(problem.expected):
            return False
        for target, expected, part in zip(problem.targets, problem.expected, parts):
            if '=' in part:
                label, part = part.split('=', 1)
                if label not in (target, target[::-1]):
                    return False
            if value(part) != expected:
                return False
        return True
    except (ValueError, ArithmeticError):
        return False

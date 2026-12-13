"""Verify circle arguments using confirmed chord, tangent, diameter, and arc marks."""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from itertools import combinations, product
import re

from .geometry_exact import (
    compact, expression, formula_key, geometry_measurements, inconsistent_dimensions, spelling,
    square_root, uses_given_number, value, work_text,
)
from .step_verifier import MAX_TEXT


CIRCLE_CHORD = '9206001'
CIRCLE_EQUAL_CHORDS = '9206004'
CIRCLE_TANGENTS = '9206007'
CIRCLE_CENTRAL_ANGLE = '9206020'
CIRCLE_SAME_ARC = '9206022'
CIRCLE_DIAMETER = '9206023'
CIRCLE_CYCLIC_QUADRILATERAL = '9206034'
CIRCLE_CYCLIC_EXTERIOR = '9206035'
CIRCLE_TANGENT_CHORD = '9206043'
CYCLIC_QUADRILATERAL_HINT = '원 위에 놓인 네 꼭짓점의 순서를 따라 서로 마주 보는 두 내각을 찾아 보세요.'
CYCLIC_EXTERIOR_HINT = '어느 변을 어느 꼭짓점 너머로 연장했는지 확인한 뒤 외각을 만든 꼭짓점의 맞은편 내각을 찾아 보세요.'
TANGENT_CHORD_HINT = '접점에서 표시된 접선 반직선과 현을 확인하고, 그 각 안쪽의 호를 보는 원주각을 찾아 보세요.'

_ASK = re.compile(r'구하(?:여라|시오|세요|라)|구해(?:라|주세요|보세요)|얼마|(?<=크기는)[?？]|(?<=값은)[?？]')
_ANGLE_ASK = re.compile(r'∠([A-Z]{1,3}|x)(?:의크기)?(?:를|을|는|이)?$')
_X_ASK = re.compile(r'(?<![A-Za-z0-9])x의값(?:을|은)?$')
_ANGLE = re.compile(r'(?:∠|각)([A-Z]{1,3}|x)(?:의크기)?(?:=|이|가|는|은)(\d{1,3}(?:\.\d{1,6})?)(?:°|도)?'
                    r'(?=[가-힣,]|\.(?!\d)|$)')
_UNCONFIRMED_ANGLE = re.compile(
    r'(?:[은는이가]?(?:아니|아닌|아닙|아님)|인지|일(?:수도|지도|까)|정도|쯤|또는|혹은|(?:로|으로)(?:추정|보임|보인다|예상))'
)
_ALIAS = re.compile(r'(?:∠|각)([A-Z]{1,3})=x(?:°)?(?=[가-힣,.]|$)')
_LENGTH = re.compile(r'([A-Z]{2})(?:=|의길이(?:는|가|이|은))(\d+(?:/\d+|\.\d+)?)(mm|cm|m)?(?=[가-힣,.]|$)')
_SAME_ARC_ANGLES = re.compile(
    r'(?:원(?P<center>[A-Z])?에서)?호(?P<arc>[A-Z]{2})에대한(?P<given>중심각|원주각)'
    r'(?:의크기)?[가는이은](?P<size>\d{1,3}(?:\.\d{1,6})?)(?:°|도)'
    r'(?:일때,?|이다[.。])(?:이와)?같은호(?P<second>[A-Z]{2})?에대한(?P<goal>원주각|중심각)'
    r'(?:의크기)?[을를]구하(?:여라|시오|세요|라)[.。]?'
)
_SIDE_ASK = re.compile(r'([A-Z]{2})의길이(?:를|을)?$')
_SIDE_ALIAS = re.compile(r'(?<![A-Z∠])([A-Z]{2})=x(?=[가-힣,.]|$)')
_CENTER = re.compile(r'원(?:의중심인점|의중심|에서)?([A-Z])(?![A-Z])')
_ARC_PLACEMENT = re.compile(r'([A-Z])(?:은|는|이|가)(큰|작은)호([A-Z]{2})(?:의)?위')
_POINT_ORDER = re.compile(r'원[A-Z]?위(?:의)?점(?:의)?순서(?:는|=|[:：])([A-Z](?:[,→-][A-Z]){2,})(?![A-Z])')
_DIAMETER = re.compile(r'([A-Z]{2})(?:는|가)(?:원[A-Z]?(?:의)?)?(?:지름|중심을지나|중심을지날)')
_TANGENTS = re.compile(r'([A-Z]{2})[,와과]([A-Z]{2})(?:는|은|가|이)원([A-Z])의접선')
_CONTACTS = re.compile(r'접점(?:은|이|을)(?:각각)?([A-Z])[,와과]([A-Z])|(?:두점)?([A-Z])[,와과]([A-Z])(?:는|가|를)(?:각각)?(?:그)?접점')
_CHORD = re.compile(r'현([A-Z]{2})')
_PERP = re.compile(r'([A-Z]{2})⊥([A-Z]{2})')
_FOOT = re.compile(r'([A-Z])(?:는|은|가|이)현([A-Z]{2})(?:의)?위')
_NAMED_FOOT = re.compile(r'([A-Z])[은는이가](?:각각)?수선의발(?=이(?:다|고|며)|[,.;]|$)')
_CHORD_PAIR = re.compile(r'현([A-Z]{2})(?:,|와|과)([A-Z]{2})(?![A-Z])')
_CHORD_EQUALITY = re.compile(r'(?<![A-Z])([A-Z]{2})=([A-Z]{2})(?=[=,.]|$|이(?:다|고|며|므로)|일때)')
_CHORD_VALUE = re.compile(
    r'(?<![A-Z∠])([A-Z]{2})(?:=|의길이[는가이은])'
    r'((?:\(\d+/\d+\)|\d{1,9}(?:/\d{1,9}|\.\d{1,9})?)?(?:√(?:\(\d{1,9}\)|\d{1,9}))?)(km|mm|cm|m)?'
    r'(?=\.(?!\d)|[,;]|$|이(?:다|고|며)|일때|일경우)'
)
_CHORD_UNCONFIRMED = re.compile(
    r'아니|아닌|아닙|아님|일(?:수도|지도|까)|일지|인지|인것같|미확인|불분명|추정|보인다|또는|혹은|'
    r'두원|서로다른원|동심원'
)
_CYCLIC = re.compile(
    r'(?:사각형|□|\\square)([A-Z]{4})[은는이가]?(?:원[A-Z]?에내접(?:한다|하고|하며|하는사각형|할때)|원[A-Z]?의내접사각형)'
    r'|원[A-Z]?에내접하는(?:사각형|□|\\square)([A-Z]{4})'
)
_CYCLIC_RATIO = re.compile(r'∠([A-Z]{1,3}):∠([A-Z]{1,3})=(\d{1,3}):(\d{1,3})(?=[가-힣,.]|$)')
_ORDERED_COLLINEAR = re.compile(r'(?<![A-Z])([A-Z])[-–—]([A-Z])[-–—]([A-Z])[은는이가]?(?:순서대로|순서로)?'
                                r'(?:한직선|일직선)(?!(?:이|은|는)?아니|인지|여부|인것같|일수도|[?？]'
                                r'|(?:위)?에(?:있지않|있는지|있는것같|없|놓이지않))')
_EXTENSION_BEYOND = re.compile(r'(?:점)?([A-Z])[은는이가](?:선분|변)?([A-Z]{2})[을를]([A-Z])'
                              r'(?:쪽으로|너머로)연장한(?:직선|선분|반직선|선)(?:의)?위에있(?:다|고|으며)')
_EXTENSION_THROUGH = re.compile(r'(?:점)?([A-Z])[은는이가](?:점)?([A-Z])에서(?:점)?([A-Z])[을를]지나는'
                               r'연장선(?:의)?위에있(?:다|고|으며)')
_EXTENSION_AT = re.compile(r'(?:선분|변)?([A-Z]{2})의(?:점)?([A-Z])(?:쪽|너머의)연장선(?:의)?위에(?:있는|점)(?:점)?([A-Z])'
                           r'(?!(?:이|은|는)?아니|인지|일수도|[?？])')
_TANGENT_RAY = re.compile(r'(?:반직선|직선|선분)?([A-Z]{2})[은는이가]?원[A-Z]?(?:의)?접선(?=이다|이고|이며|일때|이며|[,.;]|$)')
_TANGENT_AT = re.compile(r'(?:반직선|직선|선분)?([A-Z]{2})[은는이가]?원[A-Z]?(?:과|와|에)(?:점)?([A-Z])에서접(?:한다|하고|하며|할때)')
_ONE_CONTACT = re.compile(r'(?:점)?([A-Z])[은는이가]?(?:그)?접점(?:이다|이고|이며|일때|[,.;]|$)|접점[은이]([A-Z])(?:이다|이고|이며|일때|[,.;]|$)')
_CHORD_SIDE = re.compile(
    r'현([A-Z]{2})[을를]?기준으로(?:두)?(?:점)?([A-Z])(?:와|과|,)(?:점)?([A-Z])[은는이가]?'
    r'(같은|서로다른|다른|반대)쪽에(?:있다|있고|있으며|놓여있다|놓인다)'
)
_TANGENT_ARC = re.compile(r'∠([A-Z]{3})(?:의)?안쪽(?:에있는)?호[은는이가]?(작은|큰)호([A-Z]{2})(?:이다|이며|이고)')
_CIRCLE_REASON = re.compile(
    r'^(?P<reason>[가-힣A-Z0-9°/]+?)(?:의성질에의해|의성질로|이므로|으므로|하므로|이라서|이어서|으로|에따라)[:,]?'
)
_CIRCLE_REASON_NOTE = re.compile(r'\(([가-힣][가-힣A-Z0-9°/]*)\)$')
_PROOF_ANGLE = re.compile(r'∠(?:[A-Z]{1,3}|x)|(?<![A-Za-z])x')
_INSCRIBED_QUADRILATERAL = r'(?:내접사각형|원[A-Z]?에내접(?:(?:한|하는)사각형)?)'
_OPPOSITE_ANGLES = r'(?:(?:두)?대각|마주보는(?:두)?(?:내)?각)'
_OPPOSITE_SUM = rf'{_OPPOSITE_ANGLES}(?:의)?합(?:(?:은|이|는|가)?(?:항상|언제나)?180(?:°|도)?)?'
_CIRCLE_RULES = {
    'opposite': (rf'{_INSCRIBED_QUADRILATERAL}(?:의(?:성질|정리))?'
                 rf'|(?:{_INSCRIBED_QUADRILATERAL}의?)?(?:{_OPPOSITE_SUM}|{_OPPOSITE_ANGLES}[은는이가]?(?:서로)?보각)'),
    'tangent': (r'접현각(?:정리|의성질)?|접선과(?:그접점을지나는)?현'
                r'(?:의성질|이이루는각[은는이가]?(?:같은호(?:에대한|를보는))?원주각과(?:같|같다))?'),
    'exterior': (rf'(?:{_INSCRIBED_QUADRILATERAL}의?)?(?:외각(?:의성질|정리)?|외각(?:의크기)?[은는이가]?'
                 rf'(?:그외각의|그각의)?(?:맞은편내각|마주보는내각|대각)(?:의크기)?[와과](?:같|같다))'),
    'straight': r'(?:한직선|일직선|평각|이웃한(?:두)?각의합(?:은|이)?180(?:°|도)?)',
    'arc': (r'원주각의(?:크기|성질)|(?:원주각(?:의크기)?[은는이가]?)?(?:같은호에대한)?'
            r'(?:중심각|호)(?:의크기)?의(?:절반|반|1/2)'
            r'|중심각(?:의크기)?[은는이가]?(?:같은호에대한)?원주각(?:의크기)?의(?:두|2)배'),
    'radius': r'(?:접선과(?:접점을지나는)?반지름|반지름과접선)[은는이가]?(?:서로)?수직',
    'equal_chords': (r'(?:같은원에서)?(?:원의)?중심(?:으로부터|에서)(?:의)?(?:거리가같은|같은거리에있는)'
                     r'(?:두)?현(?:의길이는같(?:다)?)?|(?:길이가같은)(?:두)?현(?:의성질)?'),
    'bisect_chord': r'(?:원의)?중심에서현에내린수선(?:은현을이등분(?:한다)?|의성질)?',
    'pythagoras': r'피타고라스(?:정리)?',
}
_CHORD_CLAIMS = {'equal_chords', 'bisect_chord', 'pythagoras'}
_CHORD_PROOF_PREFIX = re.compile(
    '^(?:' + '|'.join(_CIRCLE_RULES[rule] for rule in sorted(_CHORD_CLAIMS)) + r')(?:이므로|으므로|로|에따라)[:,]?'
)

_HINTS = {
    CIRCLE_CHORD: '중심에서 현에 내린 수선이 현을 어디에서 나누는지 확인하고 길이 관계를 적어 보세요.',
    CIRCLE_EQUAL_CHORDS: '두 현에 내린 수선의 길이를 비교하고, 중심에서 같은 거리에 있는 현의 길이 관계를 적어 보세요.',
    CIRCLE_TANGENTS: '접점에서 반지름과 접선이 이루는 각을 확인하고 사각형의 내각을 더해 보세요.',
    CIRCLE_CENTRAL_ANGLE: '원주각의 꼭짓점을 포함하지 않는 호를 찾아 그 호의 중심각과 비교해 보세요.',
    CIRCLE_SAME_ARC: '원주각 두 변의 끝점을 확인하고 서로 같은 호를 보는 각을 짝지어 보세요.',
    CIRCLE_DIAMETER: '지름을 바라보는 원주각을 찾아 그 각이 들어 있는 삼각형을 확인해 보세요.',
    CIRCLE_CYCLIC_QUADRILATERAL: CYCLIC_QUADRILATERAL_HINT,
    CIRCLE_CYCLIC_EXTERIOR: CYCLIC_EXTERIOR_HINT,
    CIRCLE_TANGENT_CHORD: TANGENT_CHORD_HINT,
}
_CONFIRM = '원본에서 원 위에 놓인 점과 순서, 표시된 각의 크기, 구할 각이 어느 각인지 확인해 주세요.'
_CONFLICT = '원본에 표시된 각, 점의 위치 또는 길이가 서로 맞는지 확인해 주세요.'
_TANGENT_CONFIRM = '원본에서 접점, 현, 구하는 각을 이루는 접선의 방향과 현을 기준으로 원주각 꼭짓점이 어느 쪽인지 확인해 주세요.'
_EXTERIOR_CONFIRM = '원본에서 어느 꼭짓점을 지나 변을 연장했는지와, 외각 또는 그 맞은편 내각의 표시를 확인해 주세요.'
_EQUAL_CHORDS_CONFIRM = '같은 원의 두 현과 각각의 수선의 발, 두 거리 또는 두 현이 같다는 조건을 확인해 주세요.'
_CIRCLE_LENGTHS = {CIRCLE_CHORD, CIRCLE_EQUAL_CHORDS}


def _key(label):
    return label[::-1] if label[::-1] < label else label


def _named(names, label, number):
    number = value(str(number)) if isinstance(number, (int, Fraction)) else number
    prefix = '∠' if label.startswith('∠') else ''
    names[label] = names[prefix + label[len(prefix):][::-1]] = number


def _angle_literals(number):
    angle = Fraction(spelling(number))
    return {f'({angle})', format(Decimal(angle.numerator) / angle.denominator, 'f')}


def _circle_claims(text, allowed):
    claims = set()
    for pattern in (_CIRCLE_REASON, _CIRCLE_REASON_NOTE):
        if match := pattern.search(text):
            reason = re.sub(r'(?:이다|입니다)$', '', match[1])
            text = text[:match.start()] + text[match.end():]
            recognized = {rule for rule, word in _CIRCLE_RULES.items() if re.fullmatch(word, reason)}
            if not recognized or recognized - allowed:
                return text, None
            claims.update(recognized)
    return text, claims


@dataclass(frozen=True)
class CircleAngleRelation:
    kind: str
    other: str
    ratio: tuple = ()
    adjacent: str = ''

    def proves(self, problem, pieces, claims, resolved):
        def alias(label):
            return (label, '∠' + label[1:][::-1])

        labels = {label: token for role, token in ((problem.target, 'x'), (self.other, 'y')) for label in alias(role)}
        if problem.type_code == CIRCLE_CYCLIC_QUADRILATERAL:
            labels.update({'∠' + problem.target[2]: 'x', '∠' + self.other[2]: 'y'})
        elif self.adjacent:
            labels.update({label: 'z' for label in (*alias(self.adjacent), '∠' + self.adjacent[2])})
            far, role = ((self.other, 'y') if problem.target[2] == self.adjacent[2] else (problem.target, 'x'))
            labels['∠' + far[2]] = role
        labels.update({'x': 'x', '∠x': 'x'})

        def shape(formula):
            return formula_key(formula.replace('°', ''), identities=True, reduce_fractions=False)

        def pair_key(first, second):
            return frozenset((shape(first), shape(second)))

        written = [_PROOF_ANGLE.sub(lambda match: labels.get(match[0], match[0]), part) for part in pieces]
        keys = {pair_key(a, b) for a, b in zip(written, written[1:])}
        pairs = {
            'sum': (('x+y', '180'), ('x', '180-y'), ('y', '180-x'), ('x', '(360-2*y)/2')),
            'equal': (('x', 'y'),),
            'half': (('x', 'y/2'), ('2*x', 'y'), ('x', '0.5*y'), ('x', '90-(180-y)/2')),
            'major': (('x', '(360-y)/2'), ('2*x+y', '360'), ('x', '90+(180-y)/2')),
        }[self.kind]
        if self.ratio:
            a, b = self.ratio
            shares = ((f'{b}*x', f'{a}*y'), ('x/y', f'{a}/{b}'), (f'x/{a}', f'y/{b}'))
            if keys & {pair_key(*pair) for pair in (*shares, ('x', f'{a}/{b}*y'))}:
                resolved.add('circle_opposite_angle_ratio')
            if keys & {pair_key(*pair) for pair in pairs}:
                resolved.add('circle_opposite_angle_sum')
            division = (('x', f'180*{a}/({a}+{b})'), ('x', f'180*({a}/({a}+{b}))'), ('x', f'{a}*(180/({a}+{b}))'))
            return bool(keys & {pair_key(*pair) for pair in division}
                        or {'circle_opposite_angle_sum', 'circle_opposite_angle_ratio'} <= resolved)
        expected = {pair_key(*pair) for pair in pairs}
        if self.other in problem.given_names and (self.kind != 'equal' or {'tangent', 'exterior'} & claims):
            expected.update(pair_key(a.replace('y', known), b.replace('y', known)) for a, b in pairs
                            for known in _angle_literals(problem.names[self.other]))
        if self.adjacent:
            expected.update((pair_key('x', '180-z'), pair_key('x+z', '180')))
            if self.adjacent in problem.given_names:
                for known in _angle_literals(problem.names[self.adjacent]):
                    expected.update((pair_key('x', f'180-{known}'), pair_key(f'x+{known}', '180')))
        return bool(keys & expected)


_CHORD_FORMULAS = {
    'H': (('W', 'W/2'), ('RD', '√(R^2-D^2)')),
    'W': (('H', '2*H'), ('RD', '2*√(R^2-D^2)')),
    'R': (('HD', '√(H^2+D^2)'), ('WD', '√((W/2)^2+D^2)')),
    'D': (('RH', '√(R^2-H^2)'), ('RW', '√(R^2-(W/2)^2)')),
}


@dataclass(frozen=True)
class CircleChordRelation:
    roles: dict
    unit: str | None

    def proves(self, problem, pieces, is_final, resolved):
        labels = {part: _key(part) if part != 'x' else problem.target for part in pieces
                  if part == 'x' or _key(part) in self.roles}
        known = {self.roles[_key(label)] for label in problem.given_names}
        known.update(role for role in _CHORD_FORMULAS if ('circle_chord_proved', role) in resolved)
        values = {role: spelling(problem.names[label]) for label, role in self.roles.items() if label in problem.names}
        targets = {self.roles[label] for label in labels.values()}
        if is_final:
            targets.add(self.roles[problem.target])
        notation = re.compile(r'[A-Z]{2}|x')
        shapes = {formula_key(notation.sub(
            lambda match: self.roles.get(problem.target if match[0] == 'x' else _key(match[0]), match[0]),
            part), identities=True) for part in pieces}
        squared_targets = {role for role in ('H', 'R', 'D') if formula_key(f'{role}^2') in shapes}
        targets.update(squared_targets)

        for role in targets:
            same_kind = {label for label in labels.values() if self.roles[label] == role}
            if len(same_kind) >= 2 and role in known:
                resolved.add(('circle_chord_proved', role))
                continue
            for inputs, formula in _CHORD_FORMULAS[role]:
                if not set(inputs) <= known:
                    continue
                substitutions = product(*[(label, f'({values[label]})') for label in inputs])
                if role in squared_targets and formula.startswith('√('):
                    formula = formula[2:-1]
                if any(
                    formula_key(re.sub('[HWRD]', lambda match: operands[inputs.index(match[0])], formula),
                                identities=True) in shapes
                    for operands in substitutions
                ):
                    resolved.add(('circle_chord_proved', role))
                    break
        return ('circle_chord_proved', self.roles[problem.target]) in resolved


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
    angle_relation: CircleAngleRelation | None = None
    chord_relation: CircleChordRelation | None = None
    length_unit: str | None = None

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
        notation = re.compile(r'∠(?:[A-Z]{3}|[xy])|x')

        def shape(text):
            return formula_key(text.replace('°', ''), identities=True, reduce_fractions=False)

        expected = ['2*i', 'c/2', '0.5*c'] if same_arc else [
            '360-2*i', '(360-c)/2', '0.5*(360-c)', 'c+2*i',
        ]
        # A calculated number may stand in for an original, labeled angle.
        expected += [formula.replace(labels[label], known)
                     for formula in tuple(expected) for label in (center, inner) if label in self.given_names
                     for known in _angle_literals(self.names[label])]
        keys = {shape(formula) for formula in expected}
        return any(shape(notation.sub(lambda match: labels.get(match[0], match[0]), part)) in keys
                   for part in pieces)

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        text = work_text(text)
        if self.central_relation:
            central, inner, _ = self.central_relation
            text = re.sub(r'(?<![가-힣])(중심각|원주각)(?![가-힣])',
                          lambda m: central if m[0] == '중심각' else inner, text)
        claims = set()
        if self.angle_relation:
            main = {CIRCLE_CYCLIC_QUADRILATERAL: 'opposite', CIRCLE_CYCLIC_EXTERIOR: 'exterior',
                    CIRCLE_TANGENT_CHORD: 'tangent'}[self.type_code]
            allowed = {main, 'arc'}
            if self.angle_relation.adjacent:
                allowed.update(('opposite', 'straight'))
            if self.angle_relation.kind in ('half', 'major'):
                allowed.add('radius')
            text, claims = _circle_claims(text, allowed)
            if claims is None:
                return False, False, 'circle_wrong_relation', self.instruction
        elif self.chord_relation:
            text, claims = _circle_claims(_CHORD_PROOF_PREFIX.sub('', text), _CHORD_CLAIMS)
            if claims is None or '∠' in text:
                return False, False, 'circle_wrong_relation', self.instruction
        claims_same_arc = bool(re.match(r'^같은호(?:의|에대한)원주각', text))
        text = re.sub(r'^(?:같은호(?:의|에대한)원주각(?:이므로|의성질로)|반원의원주각(?:이므로)?|피타고라스정리(?:로|에따라)|접선과반지름은수직이므로)[,:]?', '', text)
        is_length = self.type_code in _CIRCLE_LENGTHS
        unit = self.chord_relation.unit if self.chord_relation else self.length_unit
        text, unit_evidence = geometry_measurements(text, unit, resolved)
        pieces = text.split('=')
        dimension = 1 if is_length else 0
        dimensions = dict.fromkeys(self.names, dimension)
        if ((is_length and ('°' in text or '∠' in text))
                or inconsistent_dimensions(pieces, dimensions, expected=dimension if not is_length or len(pieces) == 1 else None)):
            return False, False, 'circle_wrong_unit', '길이와 각의 단위를 구분해 적어 주세요.'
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
        if (self.type_code == CIRCLE_CYCLIC_QUADRILATERAL or self.angle_relation and self.angle_relation.adjacent
                and self.target[2] != self.angle_relation.adjacent[2]):
            target_labels.add('∠' + self.target[2])
        named_angles = {_key(part[1:]) for part in (self.target if item in target_labels else item for item in pieces)
                        if re.fullmatch(r'∠[A-Z]{3}', part)}
        arcs = dict(self.arcs)
        claimed_arcs = {arcs[label] for label in named_angles if label in arcs}
        if claims_same_arc and len(claimed_arcs) > 1:
            return False, False, 'circle_wrong_relation', self.instruction
        shapes = {formula_key(part.replace('°', ''), self.names, identities=True) for part in pieces}
        identity = shapes <= {('name', name) for name in target_labels}
        is_final = len(pieces) == 1 or (not identity and any(part in target_labels for part in pieces))
        if is_final and answers[0] != self.answer:
            return False, False, 'circle_wrong_answer', self.instruction
        if self.chord_relation:
            roles = self.chord_relation.roles
            if len({roles[label] for part in pieces if (label := self.target if part == 'x' else _key(part)) in roles}) > 1:
                return False, False, 'circle_wrong_relation', self.instruction
            evidence = self.chord_relation.proves(self, pieces, is_final, resolved)
            resolved.update(unit_evidence)
            if is_final and require_reasoning and not evidence:
                return True, False, 'circle_reasoning_required', self.instruction
            return True, is_final, 'circle_result' if is_final else 'circle_step', (
                '그림에 표시된 관계와 계산을 확인했어요.' if is_final else self.instruction
            )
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
        if self.angle_relation:
            evidence = self.angle_relation.proves(self, pieces, claims, resolved)
            if (self.type_code == CIRCLE_CYCLIC_EXTERIOR and is_final and not evidence
                    and any(_PROOF_ANGLE.fullmatch(part) and part not in target_labels for part in pieces)):
                return False, False, 'circle_wrong_relation', self.instruction
        else:
            evidence = (self._central_evidence(pieces) if self.central_relation
                        else label_evidence or derived_right or grounded_calculation)
        resolved.update(unit_evidence)
        if not identity and evidence:
            resolved.add('circle_evidence')
        if is_final and require_reasoning and 'circle_evidence' not in resolved:
            return True, False, 'circle_reasoning_required', self.instruction
        return True, is_final, 'circle_result' if is_final else 'circle_step', (
            '그림에 표시된 관계와 계산을 확인했어요.' if is_final else self.instruction
        )

    def help(self, verification, action):
        if action == 'answer':
            answer = spelling(self.answer) + ('°' if self.type_code not in _CIRCLE_LENGTHS else '')
            if self.central_relation and '∠y' in self.given_names:
                target = '중심각' if self.target == self.central_relation[0] else '원주각'
                return f'같은 호에 대한 중심각은 원주각의 두 배예요. 따라서 {target}의 크기는 {answer}예요.'
            return f'{self.instruction} 식을 계산하면 {self.target}={answer}예요.'
        row = next((row for row in verification['steps'] if row['step_id'] == verification['first_error_step_id']), None)
        return row['reason'] if row else self.instruction


def _circle_problem(code, goal, names, facts, given, arcs=(), central_relation=(), *,
                    angle_relation=None, chord_relation=None, length_unit=None):
    if goal not in names:
        return None, _CONFIRM
    answer = names[goal]
    known = frozenset(given & names.keys())
    names = {**names, 'x': answer, '∠x': answer}
    return CircleProblem(code, goal, answer, names, facts, known, arcs, central_relation,
                         angle_relation, chord_relation, length_unit), None


def _chord_labels(chord, center, perpendiculars, marks, named_feet=()):
    a, b = chord
    for pair in perpendiculars:
        if chord not in pair or len(pair) != 2:
            continue
        radial, = pair - {chord}
        if center not in radial or len(set(radial)) != 2:
            continue
        foot, = set(radial) - {center}
        if foot in chord or (marks.get(chord) != foot and (chord in marks or foot not in named_feet)):
            continue
        yield {chord: 'W', _key(a + foot): 'H', _key(b + foot): 'H',
               _key(center + a): 'R', _key(center + b): 'R', radial: 'D'}


def _record_chord_square(known, kind, square):
    if kind == 'W':
        kind, square = 'H', square / 4
    if square <= 0 or known.get(kind, square) != square:
        raise ValueError('Conflicting chord measures')
    known[kind] = square


def _complete_chord_squares(known):
    if 'R' in known and 'D' in known:
        _record_chord_square(known, 'H', known['R'] - known['D'])
    elif 'R' in known and 'H' in known:
        _record_chord_square(known, 'D', known['R'] - known['H'])
    elif 'H' in known and 'D' in known:
        known['R'] = known['H'] + known['D']
    if 'H' in known:
        known['W'] = 4 * known['H']


def _chord_names(labels, known):
    names = {}
    for label, kind in labels.items():
        if kind in known:
            _named(names, label, square_root(known[kind]))
    return names


def _equal_chords(raw, center, goal, chords, perpendiculars, marks):
    if len(chords) != 2 or set(_CENTER.findall(raw)) != {center} or _CHORD_UNCONFIRMED.search(raw):
        return None, _EQUAL_CHORDS_CONFIRM
    endpoints = set(''.join(chords))
    if center in endpoints or any(chord[0] == chord[1] for chord in chords):
        return None, _CONFLICT
    roles = {}
    distance_labels = set()
    named_feet = set(_NAMED_FOOT.findall(raw))
    for chord in sorted(chords):
        choices = list(_chord_labels(chord, center, perpendiculars, marks, named_feet))
        if len(choices) != 1:
            return None, _EQUAL_CHORDS_CONFIRM
        labels, = choices
        radial, = (label for label, role in labels.items() if role == 'D')
        foot, = set(radial) - {center}
        if radial in distance_labels or foot in endpoints or any(roles.get(label, role) != role for label, role in labels.items()):
            return None, _CONFLICT
        roles.update(labels)
        distance_labels.add(radial)
    if goal not in roles:
        return None, _EQUAL_CHORDS_CONFIRM
    if re.search(r'\d(?:mm|cm|km|m)\^[23]', raw):
        return None, _CONFLICT
    lengths = {}
    units = set()
    for label, amount, unit in _CHORD_VALUE.findall(raw):
        label = _key(label)
        if label not in roles or not amount:
            continue
        exact = value(amount)
        if len(exact) != 1 or next(iter(exact.values())) <= 0:
            return None, _CONFLICT
        if lengths.get(label, exact) != exact:
            return None, _CONFLICT
        lengths[label] = exact
        if unit:
            units.add(unit)
    if len(units) > 1 or goal in lengths:
        return None, _CONFLICT
    equalities = {frozenset((_key(first), _key(second))) for first, second in _CHORD_EQUALITY.findall(raw)}
    if any(len(pair) == 2 and pair <= roles.keys() and len({roles[label] for label in pair}) != 1
           for pair in equalities):
        return None, _CONFLICT

    def equal(pair):
        return pair in equalities or (pair <= lengths.keys() and len({spelling(lengths[label]) for label in pair}) == 1)

    if not (equal(distance_labels) or equal(chords)):
        return None, _EQUAL_CHORDS_CONFIRM
    known = {}
    for label, length in lengths.items():
        ((radicand, pi_power), coefficient), = length.items()
        if pi_power:
            return None, _CONFLICT
        _record_chord_square(known, roles[label], coefficient ** 2 * radicand)
    _complete_chord_squares(known)
    names = _chord_names(roles, known)
    given = {side for label in lengths for side in (label, label[::-1])}
    relation = CircleChordRelation(roles, next(iter(units), None))
    return _circle_problem(CIRCLE_EQUAL_CHORDS, goal, names,
                           (roles[goal], tuple(sorted(known.items()))), given, chord_relation=relation)


def _chord(raw, center, goal):
    chords = {_key(match[1]) for match in _CHORD.finditer(raw)}
    for first, second in _CHORD_PAIR.findall(raw):
        chords.update((_key(first), _key(second)))
    if not chords:
        return None, None
    goal = _key(goal)
    marks = {}
    for foot, chord in _FOOT.findall(raw):
        chord = _key(chord)
        if marks.get(chord, foot) != foot:
            return None, _CONFLICT
        marks[chord] = foot
    perpendiculars = {frozenset(_key(side) for side in pair) for pair in _PERP.findall(raw)}
    if len(chords) > 1:
        return _equal_chords(raw, center, goal, chords, perpendiculars, marks)
    chord, = chords
    for labels in _chord_labels(chord, center, perpendiculars, marks):
        given = set()
        known = {}
        units = set()
        for label, length, unit in _LENGTH.findall(raw):
            if _key(label) in labels:
                _record_chord_square(known, labels[_key(label)], Fraction(length) ** 2)
                if unit:
                    units.add(unit)
            given.update((label, label[::-1]))
        if len(units) > 1:
            return None, _CONFIRM
        _complete_chord_squares(known)
        names = _chord_names(labels, known)
        named = {'W': 'whole', 'H': 'half', 'R': 'radius', 'D': 'distance'}
        key = tuple(sorted((named[role], amount) for role, amount in known.items()))
        return _circle_problem(CIRCLE_CHORD, goal, names, key, given, length_unit=next(iter(units), None))
    return None, '원의 중심에서 현에 내린 수선과 그 발, 길이가 표시된 선분을 확인해 주세요.'


def _given_angles(raw):
    angles = {}
    for match in _ANGLE.finditer(raw):
        if _UNCONFIRMED_ANGLE.match(raw, match.end()):
            raise ValueError('Unconfirmed angle')
        amount = Fraction(match[2])
        name = _key(match[1])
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


def _cycle(points):
    return min(order[i:] + order[:i] for order in (points, points[::-1]) for i in range(len(points)))


def _confirmed_order(raw):
    found = [tuple(re.split(r'[,→-]', match)) for match in _POINT_ORDER.findall(raw)]
    if not found:
        return ()
    if any(len(order) not in range(3, 10) or len(set(order)) != len(order) for order in found):
        raise ValueError('Invalid circle order')
    orders = {_cycle(order) for order in found}
    if len(orders) != 1:
        raise ValueError('Conflicting circle order')
    return orders.pop()


def _cyclic_facts(raw, given):
    cycles = {_cycle(a or b) for a, b in _CYCLIC.findall(raw)}
    if len(cycles) != 1:
        raise ValueError('Unresolved cyclic order')
    cycle, = cycles
    order = _confirmed_order(raw)
    if len(set(cycle)) != 4 or order and (
        not set(cycle) <= set(order) or _cycle(''.join(point for point in order if point in cycle)) != cycle
    ):
        raise ValueError('Conflicting cyclic order')
    interiors = {vertex: _key(cycle[i - 1] + vertex + cycle[(i + 1) % 4]) for i, vertex in enumerate(cycle)}
    angles = {}
    for label, number in given.items():
        key = interiors.get(label, label)
        if key in interiors.values():
            if number >= 180 or angles.get(key, number) != number:
                raise ValueError('Conflicting cyclic angles')
            angles[key] = number
    for i in (0, 1):
        first, second = interiors[cycle[i]], interiors[cycle[i + 2]]
        if first in angles and second in angles and angles[first] + angles[second] != 180:
            raise ValueError('Opposite cyclic angles must be supplementary')
    return cycle, order, interiors, angles


def _cyclic_quadrilateral(raw, goal, given):
    cycle, _, interiors, angles = _cyclic_facts(raw, given)
    goal = interiors.get(goal, goal)
    if goal not in interiors.values():
        return None, _CONFIRM
    opposite = interiors[cycle[(cycle.index(goal[1]) + 2) % 4]]
    if goal in angles:
        return None, _CONFLICT
    ratios = set()
    for first, second, left, right in _CYCLIC_RATIO.findall(raw):
        labels = tuple(interiors.get(name, _key(name)) for name in (first, second))
        if set(labels) != {goal, opposite}:
            continue
        left, right = int(left), int(right)
        if not left or not right:
            return None, _CONFLICT
        ratios.add(Fraction(left, right) if labels[0] == goal else Fraction(right, left))
    if len(ratios) > 1:
        return None, _CONFLICT
    known = {f'∠{alias}' for label in angles for alias in (label, label[::-1], label[1])}
    ratio = ()
    if ratios:
        share, = ratios
        ratio = (share.numerator, share.denominator)
        expected = Fraction(180, sum(ratio)) * ratio[1]
        if opposite in angles and angles[opposite] != expected:
            return None, _CONFLICT
        angles[opposite] = expected
    if opposite not in angles:
        return None, '원본에서 구하는 내각과 마주 보는 내각의 크기나 두 각의 비를 확인해 주세요.'
    angles[goal] = 180 - angles[opposite]
    names = {}
    for label, amount in angles.items():
        _named(names, '∠' + label, amount)
        _named(names, '∠' + label[1], amount)
    relation = CircleAngleRelation('sum', '∠' + opposite, ratio)
    return _circle_problem(CIRCLE_CYCLIC_QUADRILATERAL, '∠' + goal, names, (angles[opposite], ratio),
                           known, angle_relation=relation)


def _side_extensions(raw, cycle, order):
    triples = list(_ORDERED_COLLINEAR.findall(raw))
    triples.extend((a, b, outside) for outside, a, b in _EXTENSION_THROUGH.findall(raw))
    directed = [(edge, pivot, outside) for outside, edge, pivot in _EXTENSION_BEYOND.findall(raw)]
    directed.extend(_EXTENSION_AT.findall(raw))
    for edge, pivot, outside in directed:
        if pivot not in edge:
            raise ValueError('Extension direction is away from the side')
        from_point = edge[1] if edge[0] == pivot else edge[0]
        triples.append((from_point, pivot, outside))
    stations = set(cycle)
    center_match = _CENTER.search(raw)
    center = center_match[1] if center_match else None
    sides = {_key(cycle[i - 1] + vertex) for i, vertex in enumerate(cycle)}
    extensions = set()
    for a, pivot, b in triples:
        if b in stations and a not in stations:
            a, b = b, a
        if pivot in stations and _key(a + pivot) in sides:
            if b in stations or b in order or b == center or len({a, pivot, b}) != 3:
                raise ValueError('An extension point must lie beyond the circle')
            if (pivot, a, b) in extensions:
                raise ValueError('Conflicting extension directions')
            extensions.add((a, pivot, b))
    return extensions


def _cyclic_exterior(raw, goal, given):
    cycle, order, interiors, angles = _cyclic_facts(raw, given)
    goal = interiors.get(goal, goal)
    extensions = _side_extensions(raw, cycle, order)
    choices = []
    for from_point, pivot, outside in sorted(extensions):
        neighbor, = set(interiors[pivot][::2]) - {from_point}
        exterior = _key(neighbor + pivot + outside)
        adjacent = interiors[pivot]
        opposite = interiors[cycle[(cycle.index(pivot) + 2) % 4]]
        if exterior in given and not 0 < given[exterior] < 180:
            raise ValueError('Invalid exterior angle')
        values = {value for value in (given.get(exterior), angles.get(opposite),
                                      180 - angles[adjacent] if adjacent in angles else None) if value is not None}
        if len(values) > 1:
            raise ValueError('Conflicting cyclic exterior angle')
        if values and (goal == exterior or goal == opposite and exterior in given):
            choices.append((exterior, opposite, adjacent, values.pop()))
    if not choices:
        outside_goal = (len(goal) == 3 and goal[1] in interiors and len(set(goal) - set(cycle)) == 1)
        return None, _EXTERIOR_CONFIRM if extensions or outside_goal else None
    if goal in given or goal in angles:
        return None, _CONFLICT
    if len({result for _, _, _, result in choices}) != 1:
        return None, _CONFLICT
    exterior, opposite, adjacent, result = choices[0]
    names = {}
    known_angles = {**angles, exterior: result, opposite: result, adjacent: 180 - result}
    for label, amount in known_angles.items():
        _named(names, '∠' + label, amount)
        if label != exterior:
            _named(names, '∠' + label[1], amount)
    known = {f'∠{alias}' for label in angles for alias in (label, label[::-1], label[1])}
    if exterior in given:
        known.update(('∠' + exterior, '∠' + exterior[::-1]))
    other = exterior if goal == opposite else opposite
    relation = CircleAngleRelation('equal', '∠' + other, adjacent='∠' + adjacent)
    return _circle_problem(CIRCLE_CYCLIC_EXTERIOR, '∠' + goal, names,
                           (goal == exterior, result, tuple(sorted(known))), known, angle_relation=relation)


def _tangent_chord(raw, center, goal, given):
    tangencies = _TANGENT_AT.findall(raw)
    rays = {_key(line) for line in _TANGENT_RAY.findall(raw)} | {_key(line) for line, _ in tangencies}
    contacts = {a or b for a, b in _ONE_CONTACT.findall(raw)} | {at for _, at in tangencies}
    if len(rays) == 1 and len(contacts) > 1:
        return None, _CONFLICT
    if len(rays) != 1 or len(contacts) != 1:
        return None, _TANGENT_CONFIRM
    ray, = rays
    contact, = contacts
    if contact not in ray or len(set(ray)) != 2 or goal in given:
        return None, _CONFLICT
    exterior, = set(ray) - {contact}
    order = _confirmed_order(raw)
    if exterior == center or exterior in order:
        return None, _CONFLICT
    choices = {}

    def record(other, kind, result):
        if not (0 < given[other] <= 180 and 0 < result < 180):
            raise ValueError('Conflicting tangent-chord angle')
        choices[(other, kind)] = result

    for chord, first, second, side in _CHORD_SIDE.findall(raw):
        pair = {first, second}
        if exterior not in pair or len(pair) != 2:
            continue
        vertex, = pair - {exterior}
        if contact not in chord or len(set(chord + vertex)) != 3 or not set(chord + vertex) <= set(order):
            continue
        other_end, = set(chord) - {contact}
        tangent = _key(other_end + contact + exterior)
        inscribed = _key(contact + vertex + other_end)
        if goal not in (tangent, inscribed):
            continue
        other = inscribed if goal == tangent else tangent
        if other in given:
            same_side = side == '같은'
            record(other, 'sum' if same_side else 'equal', 180 - given[other] if same_side else given[other])

    for angle, size, chord in _TANGENT_ARC.findall(raw):
        if (_key(angle) != goal or angle[1] != contact or exterior not in (angle[0], angle[2])
                or len(set(angle)) != 3 or set(chord) != set(angle) - {exterior} or not center):
            continue
        a, b = chord
        central = _key(a + center + b)
        if central in given:
            kind = 'half' if size == '작은' else 'major'
            record(central, kind, Fraction(given[central] if kind == 'half' else 360 - given[central], 2))
    if not choices:
        return None, _TANGENT_CONFIRM
    if len(set(choices.values())) != 1 or len({other for other, _ in choices}) != len(choices):
        return None, _CONFLICT
    (other, kind), answer = next(iter(choices.items()))
    names = {}
    _named(names, '∠' + goal, answer)
    _named(names, '∠' + other, given[other])
    relation = CircleAngleRelation(kind, '∠' + other)
    return _circle_problem(CIRCLE_TANGENT_CHORD, '∠' + goal, names, (kind, given[other]),
                           {'∠' + other, '∠' + other[::-1]}, angle_relation=relation)


def prepare_circle(target, notes=''):
    if not any(term in (target + notes) for term in ('원', '반원', '호', '접선', '현')):
        return None, None
    try:
        body, confirmed = compact(target), compact(notes)
        if not confirmed and (match := _SAME_ARC_ANGLES.fullmatch(body)):
            arc = set(match['arc'])
            if (len(arc) != 2 or match['center'] in arc or match['given'] == match['goal']
                    or match['second'] and set(match['second']) != arc):
                return None, _CONFLICT
            seek_center = match['goal'] == '중심각'
            central, inner = ('∠x', '∠y') if seek_center else ('∠y', '∠x')
            size = Fraction(match['size']) * (2 if seek_center else 1)
            if not 0 < size < 360:
                return None, _CONFLICT
            names = {central: value(str(size)), inner: value(str(size / 2))}
            return _circle_problem(CIRCLE_CENTRAL_ANGLE, '∠x', names, (size, 'same_arc', seek_center),
                                   {'∠y'}, central_relation=(central, inner, True))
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
        clarification = None
        if _TANGENT_RAY.search(raw) or _TANGENT_AT.search(raw):
            problem, question = _tangent_chord(raw, center, goal, given)
            if problem is not None or question == _CONFLICT:
                return problem, question
            clarification = question
        if _CYCLIC.search(raw):
            problem, question = _cyclic_exterior(raw, goal, given)
            if problem is not None or question == _CONFLICT:
                return problem, question
            clarification = clarification or question
            problem, question = _cyclic_quadrilateral(raw, goal, given)
            if problem is not None or question == _CONFLICT:
                return problem, question
            clarification = clarification or question
        if _POINT_ORDER.search(raw) or _DIAMETER.search(raw):
            problem, question = _arc_angles(raw, goal, given)
        elif center and (_ARC_PLACEMENT.search(raw) or any(len(label) == 3 and label[1] == center for label in (*given, goal))):
            problem, question = _central(raw, center, goal, given)
        else:
            problem, question = None, _CONFIRM if center else None
        if problem is not None or question == _CONFLICT:
            return problem, question
        return None, clarification or question
    except (ValueError, ArithmeticError):
        return None, _CONFLICT


def matches_catalog_answer(problem, answer):
    try:
        answer = work_text(answer).replace('\\\\', '').replace('~', '')
        if problem.angle_relation:
            if selected := re.fullmatch(r'(∠x=\d{1,3}°),∠y=\d{1,3}°', answer):
                answer = selected[1]
            elif leading := re.match(r'^(\d{1,3}°)(?=[가-힣])', answer):
                conclusion = re.search(r'=(\d{1,3}°)$', answer)
                if conclusion and conclusion[1] == leading[1] and '아니' not in answer:
                    answer = leading[1]
        if '=' in answer:
            label, answer = answer.split('=', 1)
            if label not in problem.names or problem.names[label] != problem.answer:
                return False
        return value(answer) == problem.answer
    except (ValueError, ArithmeticError):
        return False

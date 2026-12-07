"""Use confirmed medians and the centroid's 2:1 division of each median."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
import re

from .geometry_exact import formula_key
from .geometry_triangles import _Facts, _compact, _expression, _lines, _midpoints, _side
from .step_verifier import _ExpressionIssue


TRIANGLE_CENTROID = '8207043'
TRIANGLE_CENTROID_HINT = '꼭짓점에서 맞은편 변의 중점으로 그은 중선을 찾아, 무게중심이 나눈 두 부분의 길이를 비교해 보세요.'
_CONFIRM = '원본에서 무게중심의 이름, 중선이 닿는 변의 중점, 표시된 길이와 구할 선분을 확인해 주세요.'
_TRIANGLE = r'(?:직각)?(?:△|삼각형)([A-Z]{3})(?![A-Z])'
_CENTER = re.compile(rf'(?:점)?([A-Z])[은는이가]{_TRIANGLE}의무게중심|{_TRIANGLE}의무게중심(?:인)?(?:점)?([A-Z])(?![A-Z])')
_GOAL = re.compile(r'(?<![A-Z])([A-Z]{2})의길이(?:를|을)?(?:구하|구해|얼마)')
_ALIASES = re.compile(r'(?<![A-Za-z])(?:([A-Z]{2})=([xy])|([xy])=([A-Z]{2}))(?![A-Za-z0-9])')
_ALIAS_ASK = re.compile(r'(?<![A-Za-z])([xy])(?:[,와과]([xy]))?의값(?:을|을각각|은)?(?:구하|구해|얼마)')
_SIDE = re.compile(r'(?<![A-Z∠])([A-Z]{2})(?![A-Z])')
_UNKNOWN = re.compile(r'(?<![A-Za-z])([xy])(?![A-Za-z])')
_HYPOTENUSE = re.compile(r'빗변(?:인선분|인변|인)?([A-Z]{2})(?![A-Z])')
_RULE_START = re.compile(r'^(?:(?:삼각형의)?무게중심의성질|직각삼각형의빗변의중점(?:성질)?)(?:에따라|로|이므로)[:,]?')
_UNCERTAIN = re.compile(r'아니|아닌|아닙|아님|인지는|인지확인|일(?:수도|지도|까)|인것같|추정|보인다|또는|혹은')


def _median_relations(triangle, centroid, midpoints, lines):
    relations = []
    edges = {_side(*side) for side in combinations(triangle, 2)}
    if any(centroid in line and any(set(edge) <= set(line) for edge in edges) for line in lines):
        raise ValueError('The centroid cannot lie on a side')
    for midpoint, base in sorted(midpoints):
        if base not in edges:
            continue
        if midpoint in triangle + centroid:
            raise ValueError('The side midpoint cannot coincide with a vertex or the centroid')
        vertex, = set(triangle) - set(base)
        median = (vertex, centroid, midpoint)
        if any(set(median) <= set(line) and tuple(p for p in line if p in median) not in (median, median[::-1])
               or midpoint in line and any(set(edge) <= set(line) for edge in edges - {base}) for line in lines):
            raise ValueError('Centroid placement contradicts a confirmed line')
        relations.append((_side(vertex, centroid), _side(centroid, midpoint), _side(vertex, midpoint), vertex, base))
    return relations


def _complete(facts, relations, hypotenuses):
    while True:
        count = len(facts.values)
        for median, hypotenuse in hypotenuses:
            if hypotenuse in facts.values:
                facts.assign(median, facts.values[hypotenuse] / 2)
            if median in facts.values:
                facts.assign(hypotenuse, 2 * facts.values[median])
        for group in relations:
            for label, weight in group:
                if label in facts.values:
                    scale = facts.values[label] / weight
                    for other, factor in group:
                        facts.assign(other, scale * factor)
                    break
        facts.complete()
        if len(facts.values) == count:
            return


@dataclass
class CentroidProblem:
    facts: _Facts
    goals: tuple
    aliases: dict
    relations: tuple
    hypotenuses: tuple
    given: frozenset

    type_code = TRIANGLE_CENTROID
    instruction = TRIANGLE_CENTROID_HINT
    unreadable_step = '중선 위 두 선분의 길이의 비 또는 그 관계를 이용한 계산식을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.goals, tuple(sorted((name, self.facts.values[name]) for name in self.given))

    def is_work(self, text):
        return bool(re.search(r'\d|=|비|무게중심', text))

    def _proof(self, parts, resolved):
        names = self.facts.values

        def key(formula, *, numeric=False):
            return formula_key(formula.replace(':', '/'), names, identities=True, reduce_fractions=numeric)

        written = {key(part) for part in parts}
        ratio_parts = {key(part, numeric=True) for part in parts}
        known = self.given | {label for kind, label in resolved if kind == 'centroid_proved'}

        def proves(first, second, ratio):
            if first not in parts or second not in known:
                return False
            forms = (second, f'({names[second]})')
            return any(written & {key(f'{label}*{ratio.numerator}/{ratio.denominator}'),
                                  key(f'{label}*({ratio})')} for label in forms)

        for median, hypotenuse in self.hypotenuses:
            if proves(median, hypotenuse, Fraction(1, 2)):
                resolved.add(('centroid_proved', median))
                known |= {median}
            for group in self.relations:
                if any(label == median for label, _ in group):
                    for label, weight in group:
                        if proves(label, hypotenuse, Fraction(weight, 6)):
                            resolved.add(('centroid_proved', label))
        for group in self.relations:
            for (a, x), (b, y) in combinations(group, 2):
                for first, second, ratio in ((a, b, Fraction(x, y)), (b, a, Fraction(y, x))):
                    if {key(f'{first}/{second}', numeric=True), key(str(ratio), numeric=True)} <= ratio_parts:
                        resolved.add(('centroid_ratio', first))
                        resolved.add(('centroid_ratio', second))
                    if proves(first, second, ratio):
                        resolved.add(('centroid_proved', first))
        if len(parts) >= 2:
            for goal in self.goals:
                if goal in parts and ('centroid_ratio', goal) in resolved:
                    resolved.add(('centroid_proved', goal))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _RULE_START.sub('', re.sub(r'^(?:정답|답|따라서|∴)[:=]?', '', _compact(text)))
        work = re.sub(r'(?:이다|입니다)$', '', work)
        if '°' in work or re.search(r'(?:mm|cm|km|m)\^[23]', work):
            return False, False, 'centroid_length_unit', '각도가 아니라 선분의 길이를 계산해 보세요.'
        work = _UNKNOWN.sub(lambda m: self.aliases.get(m[1], m[1]), work)
        work = _SIDE.sub(lambda m: _side(*m[1]), work)
        steps = re.split(r'[,;]', work)
        evidence = set(resolved)
        for line in steps:
            parts = line.split('=')
            if not 1 <= len(parts) <= 6 or (len(parts) == 1 and _SIDE.fullmatch(parts[0])):
                raise ValueError('Expected a centroid length equation')
            evaluated = [_expression(part, self.facts)[0] for part in parts]
            if any(value != evaluated[0] for value in evaluated[1:]):
                return False, False, 'centroid_wrong_relation', self.instruction
            self._proof(parts, evidence)
            goals = [goal for goal in self.goals if goal in parts]
            if len(parts) == 1:
                if len(self.goals) != 1:
                    raise ValueError('Expected labeled centroid lengths')
                goals = list(self.goals)
            for goal in goals:
                if evaluated[0] != self.facts.values[goal]:
                    return False, False, 'centroid_wrong_length', self.instruction
                evidence.add(('centroid_answer', goal))
        resolved.update(evidence)
        if not all(('centroid_answer', goal) in resolved for goal in self.goals):
            return True, False, 'centroid_length_step', '확인한 중선의 관계를 구하려는 길이로 이어 보세요.'
        if require_reasoning and not all(('centroid_proved', goal) in resolved for goal in self.goals):
            return True, False, 'centroid_reasoning_required', self.unreadable_step
        return True, True, 'centroid_complete', '무게중심이 중선을 나누는 길이 관계와 계산이 맞아요.'

    def help(self, verification, action):
        if action == 'answer':
            return ', '.join(f'{goal}={self.facts.values[goal]}' for goal in self.goals)
        return self.instruction


def prepare_centroid(body, notes=''):
    if '무게중심' not in body + notes or len(body) + len(notes) > 1500:
        return None, None
    try:
        question, notes = _compact(body), _compact(notes)
        raw = f'{question}.{notes}'
        if _UNCERTAIN.search(raw) or re.search(r'(?:mm|cm|km|m)\^[23]', raw):
            return None, _CONFIRM
        centers = {(center or reverse_center, shape or reverse_shape)
                   for center, shape, reverse_shape, reverse_center in _CENTER.findall(raw)}
        if len(centers) != 1:
            return None, _CONFIRM
        centroid, triangle = centers.pop()
        if centroid in triangle or len(set(triangle)) != 3:
            return None, _CONFIRM
        aliases = {}
        for side, alias, reverse_alias, reverse_side in _ALIASES.findall(raw):
            key, label = alias or reverse_alias, _side(*(side or reverse_side))
            if aliases.get(key, label) != label:
                return None, _CONFIRM
            aliases[key] = label
        if match := _ALIAS_ASK.search(question):
            goals = tuple(aliases[key] for key in match.groups() if key in aliases)
            if len(goals) != sum(bool(key) for key in match.groups()):
                return None, _CONFIRM
        else:
            goals = tuple(dict.fromkeys(_side(*label) for label in _GOAL.findall(question)))
        if not 1 <= len(goals) <= 2 or len(set(goals)) != len(goals):
            return None, _CONFIRM
        midpoints = _midpoints(raw)
        lines = _lines(raw, midpoints)
        medians = _median_relations(triangle, centroid, midpoints, lines)
        relations = tuple(((near, 2), (far, 1), (whole, 3)) for near, far, whole, _, _ in medians)
        if set(goals) - {label for group in relations for label, _ in group}:
            return None, _CONFIRM
        facts = _Facts(raw, (triangle,), lines, set(), midpoints)
        if set(goals) & facts.values.keys():
            return None, _CONFIRM
        given = frozenset(label for label in facts.values if not label.startswith('∠'))
        named_hypotenuse = {_side(*side) for side in _HYPOTENUSE.findall(raw)}
        if len(named_hypotenuse) > 1 or any(not set(side) < set(triangle) for side in named_hypotenuse):
            return None, _CONFIRM
        if named_hypotenuse:
            side, = named_hypotenuse
            right, = set(triangle) - set(side)
            facts.assign(f'∠{side[0]}{right}{side[1]}', Fraction(90))
            facts.complete()
        hypotenuses = tuple((whole, base) for _, _, whole, vertex, base in medians
                            if facts.values.get(f'∠{base[0]}{vertex}{base[1]}') == 90)
        _complete(facts, relations, hypotenuses)
        if set(goals) <= facts.values.keys():
            return CentroidProblem(facts, goals, aliases, relations, hypotenuses, given), None
    except (ArithmeticError, ValueError, _ExpressionIssue):
        pass
    return None, _CONFIRM


def matches_catalog_answer(problem, answer):
    try:
        if len(problem.goals) == 1 and (first := re.match(r'^\s*\$([^$]+)\$', answer)):
            answer = first[1]
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError, _ExpressionIssue):
        return False

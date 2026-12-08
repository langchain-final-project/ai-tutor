"""Verify common vertices and edges using named boundaries or a confirmed solid."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .geometry_exact import compact, formula_key, rational
from .geometry_solids import _polyhedron_formulas, _side_number

INTERSECTIONS = '7205002'
INTERSECTIONS_HINT = '두 선분이나 두 면에서 공통인 부분을 찾아보세요. 개수를 물으면 꼭짓점과 모서리를 각각 세어 보세요.'
_CONFIRM = '원본에서 두 면의 경계나 두 선분의 끝점 이름을 확인해 적어 주세요. 개수 문제라면 입체도형의 이름을 확인해 주세요.'
_UNCERTAIN = re.compile(r'아니|모르|추정|것같|인지|또는|혹은|안보')
_COMPOSITE = re.compile(r'구멍|잘라|뚫|조립|붙인|자석')
_OBJECT = r'(?:면?[A-Z]{3,8}|(?:선분|모서리)?[A-Z]{2})'
_ASK = r'(?:구하여라|구하시오|구하세요|구해보세요|말하여라|말하시오)'
_CONTACT = re.compile(rf'({_OBJECT})(?:와|과|,)(?:모서리인)?({_OBJECT})(?:이|가)?'
                      rf'(?:의|만나서생기는|만나는|만날때생기는)?(교점|교선)(?:(?:을|를)?{_ASK}|은(?:무엇인가|어디인가)?)?$')
_COUNTS = {'교점': 'P', '교선': 'E', '꼭짓점': 'P', '모서리': 'E'}
_COUNT = r'(교점|교선|꼭짓점|모서리)'
_COUNT_ASK = re.compile(rf'{_COUNT}(?:의개수)?(?:[,와과]{_COUNT}(?:의개수)?)?(?:를|을)?(?:각각)?{_ASK}$')
_COUNT_SLOTS = re.compile(r'\.(?:교점|교선)[:：].*$')
_NAMED_SOLID = re.compile(r'(직육면체|정육면체|사면체|([삼사오육칠팔구십]|1[0-9]|20|[3-9])각(기둥|뿔)(?!대))')
_OBSERVED_OBJECT = re.compile(r'면[A-Z]{3,8}|(?:선분|모서리)[A-Z]{2}|(?<![A-Z])[A-Z]{2}(?![A-Z])')
_ANSWER_PREFIX = re.compile(r'^(?:(?:정답|답|따라서|∴)(?:은|는)?[:=：]?)+')
_COUNT_CLAIM = re.compile(r'(교점|교선|꼭짓점|모서리)(?:의개수)?(?:은|는|이|가|[:=：])?')
_EDGE_WORDS = r'(?:교선|공통(?:인)?(?:모서리|선분|변))'
_POINT_WORDS = r'(?:교점|공통(?:인)?(?:끝점|점))'


def _clean(text):
    return compact(text).strip('.。?!\\')


def _boundary(name):
    return name.removeprefix('면').removeprefix('모서리').removeprefix('선분')


def _edges(name):
    return frozenset(''.join(sorted(pair)) for pair in zip(name, name[1:] + name[:1]))


def _object_key(name):
    boundary = _boundary(name)
    if len(set(boundary)) != len(boundary):
        raise ValueError('Distinct labels required')
    return _edges(boundary)


def _solid(text):
    solids = set()
    for match in _NAMED_SOLID.finditer(text):
        name, sides, kind = match.groups()
        solids.add((kind, _side_number(sides)) if kind else ('뿔', 3) if name == '사면체' else ('기둥', 4))
    if len(solids) > 1:
        raise ValueError('Conflicting solid names')
    return next(iter(solids), None)


@dataclass(frozen=True)
class Intersections:
    goals: tuple
    answer: tuple
    entities: tuple = ()
    solid: tuple = ()

    type_code = INTERSECTIONS
    instruction = INTERSECTIONS_HINT
    unreadable_step = '공통인 꼭짓점이나 모서리의 이름을 적거나, 교점·교선을 센 계산을 적어 주세요.'

    @property
    def key(self):
        boundaries = tuple(sorted(tuple(sorted(_object_key(name))) for name in self.entities))
        return self.type_code, tuple(sorted(self.goals)), self.solid or boundaries

    def is_work(self, text):
        return bool(re.search(r'[A-Z0-9]|교점|교선', text))

    def _named_step(self, work, resolved, require_reasoning):
        expected, = self.answer
        label = r'(?:점|선분|모서리)?([A-Z]{1,2})'
        words = _EDGE_WORDS if len(expected) == 2 else _POINT_WORDS
        if claim := re.fullmatch(rf'(?:{words}(?:은|는|이|가|[:=：])?)?{label}', work):
            actual = ''.join(sorted(claim[1]))
        else:
            stated = re.fullmatch(rf'(?:두)?({_OBJECT})(?:와|과)({_OBJECT})의{words}(?:은|는|[:=：]){label}', work)
            if not stated:
                raise ValueError('Expected a common endpoint or edge')
            named = {_object_key(name) for name in stated.group(1, 2)}
            actual = ''.join(sorted(stated[3]))
            if named != {_object_key(name) for name in self.entities}:
                return False, False, 'intersection_entities', '문제에서 묻는 두 면이나 두 선분의 이름부터 다시 확인해 보세요.'
            if actual == expected:
                resolved.add('intersection_boundary')
        if actual != expected:
            return False, False, 'intersection_wrong', '두 도형의 경계에 모두 들어가는 꼭짓점 또는 모서리인지 확인해 보세요.'
        if require_reasoning and 'intersection_boundary' not in resolved:
            return True, False, 'intersection_reasoning_required', '어떤 두 면이나 선분에 공통인 부분인지 함께 적어 주세요.'
        return True, True, 'intersection_named', '두 도형에 공통인 부분을 확인했어요.'

    def _count_formula(self, goal):
        kind, sides = self.solid
        coefficient, constant = _polyhedron_formulas(kind)[goal]
        return f'{sides}*{coefficient}' if coefficient > 1 else f'{sides}+{constant}'

    def _count_formulas(self, goal):
        kind, sides = self.solid
        coefficient, constant = _polyhedron_formulas(kind)[goal]
        terms = [str(sides)] * coefficient + ([str(constant)] if constant else [])
        return {formula_key(formula, identities=True) for formula in (self._count_formula(goal), '+'.join(terms))}

    def _count_step(self, work, resolved, require_reasoning):
        values = dict(zip(self.goals, self.answer))
        for index, line in enumerate(re.split(r'[,;]', work)):
            claim = _COUNT_CLAIM.match(line)
            if claim:
                goal = _COUNTS[claim[1]]
                line = line[claim.end():]
            elif index < len(self.goals) and (len(self.goals) == 1 or re.fullmatch(r'\d+개?(?:,\d+개?)?', work)):
                goal = self.goals[index]
            else:
                raise ValueError('Name the quantity')
            parts = [piece.removesuffix('개') for piece in line.strip('=').split('=')]
            evaluated = [rational(piece) for piece in parts]
            if goal not in values or any(number != values[goal] for number in evaluated):
                return False, False, 'intersection_count_wrong', '교점은 꼭짓점, 교선은 모서리예요. 지금 세는 대상을 구분해 보세요.'
            resolved.add(('intersection_count', goal))
            if {formula_key(piece, identities=True) for piece in parts} & self._count_formulas(goal):
                resolved.add(('intersection_count_proof', goal))
        if any(('intersection_count', goal) not in resolved for goal in self.goals):
            return True, False, 'intersection_count_partial', '나머지 개수도 교점과 교선을 구분해서 적어 주세요.'
        if require_reasoning and any(('intersection_count_proof', goal) not in resolved for goal in self.goals):
            return True, False, 'intersection_reasoning_required', '밑면의 꼭짓점 수를 이용해 각 개수를 센 계산도 적어 주세요.'
        return True, True, 'intersection_count', '입체도형의 개수를 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _ANSWER_PREFIX.sub('', _clean(text)).removesuffix('입니다').removesuffix('이다')
        if self.entities:
            return self._named_step(work, resolved, require_reasoning)
        return self._count_step(work, resolved, require_reasoning)

    def help(self, verification, action):
        if action == 'answer':
            if self.entities:
                title = '교점' if len(self.answer[0]) == 1 else '교선'
                return f'두 도형에 공통인 부분은 {self.answer[0]}이므로 {title}이에요.'
            labels = {'P': '교점', 'E': '교선'}
            parts = [f'{labels[goal]}: {self._count_formula(goal)}={answer}개'
                     for goal, answer in zip(self.goals, self.answer)]
            return ', '.join(parts) + '예요.'
        return next((row['reason'] for row in verification['steps']
                     if row['step_id'] == verification['first_error_step_id']), self.instruction)


def prepare_intersections(body, notes=''):
    question, confirmed = _clean(body), _clean(notes)
    if not re.search(r'교점|교선', question) or not re.search(r'입체도형|직육면체|정육면체|사면체|각기둥|각뿔|면[A-Z]{3}|선분[A-Z]{2}', question):
        return None, None
    if _UNCERTAIN.search(confirmed):
        return None, _CONFIRM
    if contact := _CONTACT.search(question):
        first, second, goal = contact.groups()
        boundaries = _boundary(first), _boundary(second)
        if any(len(set(boundary)) != len(boundary) for boundary in boundaries):
            return None, _CONFIRM
        first_edges, second_edges = _object_key(first), _object_key(second)
        if '그림' in question:
            observed = {_object_key(match[0]) for match in _OBSERVED_OBJECT.finditer(confirmed)
                        if len(set(_boundary(match[0]))) == len(_boundary(match[0]))}
            if not {first_edges, second_edges} <= observed:
                return None, _CONFIRM
        common = ''.join(sorted(set(boundaries[0]) & set(boundaries[1])))
        if goal == '교선':
            valid = min(map(len, boundaries)) >= 3 and common in first_edges & second_edges
        else:
            valid = len(common) == 1 and min(map(len, boundaries)) == 2
        if valid and first_edges != second_edges:
            return Intersections((goal,), (common,), (first, second)), None
        return None, _CONFIRM
    if '개수' not in question or _COMPOSITE.search(question + confirmed):
        return None, None
    count = _COUNT_ASK.search(_COUNT_SLOTS.sub('', question))
    if count is None:
        return None, None
    goals = tuple(dict.fromkeys(_COUNTS[label] for label in count.groups() if label))
    try:
        stated, observed = _solid(question), _solid(confirmed)
    except ValueError:
        return None, _CONFIRM
    if not goals or stated and observed and stated != observed or not (solid := stated or observed):
        return None, _CONFIRM
    kind, sides = solid
    formulas = _polyhedron_formulas(kind)
    return Intersections(goals, tuple(Fraction(formulas[goal][0] * sides + formulas[goal][1]) for goal in goals),
                         solid=solid), None


def matches_catalog_answer(problem, answer):
    if not isinstance(problem, Intersections):
        return False
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except ValueError:
        return False

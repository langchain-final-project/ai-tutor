"""Verify lengths from two tangents to a circle and their common external point."""

import re
from dataclasses import dataclass
from itertools import product

from .geometry_circle import _CENTER, _CHORD_VALUE, _CONTACTS
from .geometry_exact import (
    compact,
    expression,
    formula_key,
    spelling,
    square_root,
    value,
    work_text,
    written_unit,
)
from .measurement_units import normalize_measurements

TANGENT_LENGTHS = '9206010'
TANGENT_LENGTHS_HINT = '접점의 반지름과 접선으로 직각삼각형을 만들고, 같은 점에서 그은 두 접선의 길이를 비교해 보세요.'
_CONFIRM = '원의 중심과 두 접점, 길이가 적힌 선분을 확인해 주세요. 중심까지 잰 길이인지 원까지 잰 길이인지 구분해 주세요.'
_TWO_TANGENTS = re.compile(r'([A-Z]{2})(?:,|와|과)([A-Z]{2})(?:는|은|가|이)(?:[^.;]{0,40}?)원([A-Z])의접선')
_EXTERNAL_PAIRS = re.compile(r'([A-Z]{2})(?:,|와|과)([A-Z]{2})(?:는|은|가|이)(?:[^.;]{0,55}?)접선')
_ASK_END = r'(?:구하(?:여라|시오|세요|라)|구해(?:라|주세요|보세요))'
_GOALS = re.compile(rf'([A-Z]{{2}}(?:\+[A-Z]{{2}})*)의길이(?:를|을)?{_ASK_END}')
_VARIABLES = re.compile(rf'(?<![A-Za-z])([xy](?:[와과,][xy])?)(?:의)?값(?:을|은)?(?:각각)?{_ASK_END}')
_ALIAS = re.compile(r'(?<![A-Za-z])(?:([xy])=([A-Z]{2})|([A-Z]{2})=([xy]))(?![A-Za-z0-9])')
_BETWEEN = re.compile(r'([A-Z])-([A-Z])-([A-Z])(?:은|는|이|가)?(?:순서대로)?(?:일직선|한직선)'
                      r'|점([A-Z])(?:은|는|이|가)([A-Z]{2})(?:의)?(?:선분)?위')
_ON_CIRCLE = re.compile(r'(?:점)?([A-Z])(?:은|는|이|가)원([A-Z])(?:의)?위(?:의점|에있|이다)')
_PLAIN_RADIUS = re.compile(r'반지름(?:의)?길이(?:가|는|=)(\d+(?:/\d+|\.\d+)?)(cm|mm|km|m)?')
_UNCERTAIN = re.compile(r'아니|인지|있는지|모르|모른|여부|것같|일수도|추정|안보|둘중|두원|동심원')
_SEGMENT = re.compile(r'(?<![A-Za-z∠])([A-Z]{2})(?![A-Z])')
_ANGLE = re.compile(r'∠([A-Z])([A-Z])([A-Z])')


def _segment(name):
    return ''.join(sorted(name))


def _sum(name):
    return '+'.join(sorted(map(_segment, name.split('+'))))


def _clean_units(text):
    return re.sub(r'~(?=km|cm|mm|m\b)', '', text)


def _safe_key(text, names=()):
    return formula_key(text, names, identities=True, reduce_fractions=False)


def _read_lengths(text, names, radii):
    known = {}
    units = set()
    for match in _CHORD_VALUE.finditer(text):
        name, number, unit = _segment(match[1]), match[2], match[3]
        if name in names and number:
            number = value(number)
            if known.setdefault(name, number) != number:
                raise ValueError('Conflicting lengths')
            if unit:
                units.add(unit)
    for number, unit in _PLAIN_RADIUS.findall(text):
        number = value(number)
        for radius in radii:
            if known.setdefault(radius, number) != number:
                raise ValueError('Conflicting radii')
        if unit:
            units.add(unit)
    if len(units) > 1:
        raise ValueError('Mixed length units')
    return known, next(iter(units), None)


def _squared(number):
    result, used = expression(f'({spelling(number)})^2')
    if used or set(result) != {(1, 0)} or result[(1, 0)] <= 0 or spelling(number).startswith('-'):
        raise ValueError('Expected a positive length')
    return result[(1, 0)]


@dataclass(frozen=True)
class TangentLengths:
    center: str
    external: str
    contacts: tuple
    gap: str | None
    bindings: dict
    given: frozenset
    goals: tuple
    unit: str | None

    type_code = TANGENT_LENGTHS
    instruction = TANGENT_LENGTHS_HINT
    unreadable_step = '선분의 이름을 붙여 접선의 길이 관계 또는 피타고라스 식을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, tuple(self.goals), tuple(sorted((name, spelling(self.bindings[name])) for name in self.given))

    @property
    def tangents(self):
        return tuple(_segment(self.external + label) for label in self.contacts)

    @property
    def radii(self):
        return tuple(_segment(self.center + label) for label in self.contacts)

    @property
    def hypotenuse(self):
        return _segment(self.center + self.external)

    def is_work(self, text):
        return bool(re.search(r'[=∠⊥0-9]|피타고라스|접선|RHS', text))

    def _arithmetic(self, text):
        return value(text, self.bindings)

    def _proof(self, pieces):
        keys = {_safe_key(piece, self.bindings) for piece in pieces}
        labels = set(pieces)
        statuses = set()
        requested = {part for _, goal in self.goals for part in goal.split('+')}
        if set(self.tangents) <= labels:
            statuses.add('tangent_equal')
        hyp = self.hypotenuse
        hyp_forms = [hyp, f'({spelling(self.bindings[hyp])})']
        sums = []
        if self.gap:
            pc, oc = (_segment(point + self.gap) for point in (self.external, self.center))
            sums = [f'{left}+{right}' for left, right in product((pc, spelling(self.bindings[pc])),
                                                               (oc, spelling(self.bindings[oc])))]
            if hyp in labels and any(_safe_key(item, self.bindings) in keys for item in sums):
                statuses.add('center_split')
            hyp_forms.extend(f'({item})' for item in sums)
        gap_forms = {f'({item})' for item in sums}
        for a, b in product(self.radii, self.tangents):
            for h, r, t in product(hyp_forms, *[(name, f'({spelling(self.bindings[name])})') for name in (a, b)]):
                left, right = _safe_key(f'{r}^2+{t}^2', self.bindings), _safe_key(f'{h}^2', self.bindings)
                if left != right and {left, right} <= keys:
                    statuses.update(('tangent_pythagoras', 'center_pythagoras'))
                for name, formula, status in ((hyp, f'√({r}^2+{t}^2)', 'center_pythagoras'),
                                               (b, f'√({h}^2-{r}^2)', 'tangent_pythagoras')):
                    key = _safe_key(formula, self.bindings)
                    role = {hyp} if name == hyp else set(self.tangents)
                    if (labels | requested) & role and key in keys:
                        statuses.add(status)
                        if h in gap_forms:
                            statuses.add('center_split')
                if {_safe_key(f'{t}^2', self.bindings), _safe_key(f'{h}^2-{r}^2', self.bindings)} <= keys:
                    statuses.add('tangent_pythagoras')
        return statuses

    def _finish(self, resolved, require_reasoning):
        if not all(('tangent_goal', goal) in resolved for _, goal in self.goals):
            return True, False, 'tangent_lengths_partial', '확인한 관계를 이용해 구해야 할 길이까지 적어 주세요.'
        needed = set()
        for _, goal in self.goals:
            for label in goal.split('+'):
                if label not in self.given:
                    if label == self.hypotenuse:
                        needed.add('center_pythagoras' if not self.gap else 'center_split')
                    elif set(self.tangents) & self.given:
                        needed.add('tangent_equal')
                    else:
                        needed.add('tangent_pythagoras')
                        if self.gap and self.hypotenuse not in self.given:
                            needed.add('center_split')
        if require_reasoning and not needed <= resolved:
            return True, False, 'tangent_lengths_reasoning_required', self.instruction
        return True, True, 'tangent_lengths_verified', '두 접선과 직각삼각형의 길이 관계를 확인했어요.'

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = normalize_measurements(_clean_units(work_text(text)), self.unit)
        work = re.sub(r'^(?:따라서|그러므로|피타고라스정리(?:에따라|에서|로|를이용하면)?|'
                      r'(?:같은점에서그은)?두접선(?:의길이)?가같으므로)[,:]?', '', work)
        arm, other = sorted((self.center, self.external))
        right = {arm + contact + other for contact in self.contacts}
        if angles := list(_ANGLE.finditer(work)):
            if any(min(match[1], match[3]) + match[2] + max(match[1], match[3]) not in right for match in angles):
                return False, False, 'tangent_lengths_wrong_angle', '직각은 반지름이 접선과 만나는 접점에 있어요.'
            if re.search(r'=90°?$', work) and all(piece.startswith('∠') for piece in work.split('=')[:-1]):
                return self._finish(resolved, require_reasoning)
            return False, False, 'tangent_lengths_wrong_angle', '접점의 각은 90°예요.'
        if '⊥' in work:
            pairs = {frozenset((a, b)) for a, b in zip(self.radii, self.tangents)}
            if frozenset(map(_segment, work.split('⊥'))) in pairs:
                return self._finish(resolved, require_reasoning)
            return False, False, 'tangent_lengths_wrong_angle', '같은 접점에서 만나는 반지름과 접선을 짝지어 보세요.'
        if re.fullmatch(r'같은점(?:에서|으로부터)그은(?:두)?접선의길이는같다', work):
            return self._finish(resolved, require_reasoning)
        aliases = {alias: goal for alias, goal in self.goals if alias}
        work = re.sub(r'(?<![A-Za-z])([xy])(?![A-Za-z])', lambda m: aliases.get(m[1], m[1]), work)
        work = _SEGMENT.sub(lambda match: _segment(match[1]), work)
        parts = re.split(r'[,;]', work)
        if any(unit and unit != ('length', 1) for part in parts for unit in [written_unit(part.split('=')[-1])]):
            return False, False, 'tangent_lengths_wrong_unit', '길이의 단위를 써 주세요.'
        if self.unit and any(unit != self.unit for unit in re.findall(r'(?<=\d)(km|mm|cm|m)\b', work)):
            return False, False, 'tangent_lengths_wrong_unit', '원본의 길이 단위를 확인해 주세요.'
        found = set()
        goals = {goal for _, goal in self.goals}
        for index, part in enumerate(parts):
            pieces = part.split('=')
            if not 1 <= len(pieces) <= 6 or any(not piece for piece in pieces):
                raise ValueError('Unrecognized tangent equation')
            values = [self._arithmetic(piece) for piece in pieces]
            if any(amount != values[0] for amount in values[1:]):
                return False, False, 'tangent_lengths_wrong_equation', self.instruction
            found.update(self._proof(pieces))
            if len(pieces) == 1 and not any(name in pieces[0] for name in self.bindings):
                if len(self.goals) == 1 or len(parts) == len(self.goals):
                    goal = self.goals[index][1]
                    if values[0] != self._arithmetic(goal):
                        return False, False, 'tangent_lengths_wrong_answer', self.instruction
                    found.add(('tangent_goal', goal))
            elif any(re.search(r'\d', piece) for piece in pieces):
                found.update(('tangent_goal', _sum(piece)) for piece in pieces if re.fullmatch(r'[A-Z]{2}(?:\+[A-Z]{2})*', piece)
                             and _sum(piece) in goals and len(pieces) >= 2)
        resolved.update(found)
        return self._finish(resolved, require_reasoning)

    def help(self, verification, action):
        if action != 'answer':
            return next((step['reason'] for step in verification['steps']
                         if step['step_id'] == verification['first_error_step_id']), self.instruction)
        return ', '.join(f'{alias or goal}={spelling(self._arithmetic(goal))}' for alias, goal in self.goals) + '예요.'


def prepare_tangent_lengths(target, notes=''):
    if '접선' not in target:
        return None, None
    question, confirmed = _clean_units(compact(target)), _clean_units(compact(notes))
    raw = f'{question}.{confirmed}'
    goal = _GOALS.search(question)
    variables = _VARIABLES.search(question)
    pair = _TWO_TANGENTS.search(raw) or _EXTERNAL_PAIRS.search(raw)
    if not pair or not (goal or variables) or '넓이' in question:
        return None, None
    try:
        centers = set(_CENTER.findall(raw))
        external = set(pair[1]) & set(pair[2])
        if len(centers) != 1 or len(external) != 1 or _UNCERTAIN.search(confirmed):
            return None, _CONFIRM
        center, = centers
        external, = external
        contacts = tuple(sorted(set(pair[1] + pair[2]) - {external}))
        if len(contacts) != 2 or center in (*contacts, external):
            return None, _CONFIRM
        if any(set((first or third, second or fourth)) != set(contacts)
               for first, second, third, fourth in _CONTACTS.findall(raw)):
            return None, _CONFIRM
        tangents = tuple(_segment(external + point) for point in contacts)
        radii = tuple(_segment(center + point) for point in contacts)
        hyp = _segment(center + external)
        candidates = {b if a else d for a, b, c, d, e in _BETWEEN.findall(raw)
                      if (a and {a, c} == {external, center}) or (d and set(e) == {external, center})}
        gaps = {point for point, name in _ON_CIRCLE.findall(raw) if name == center and point in candidates}
        if len(gaps) > 1:
            return None, _CONFIRM
        gap = next(iter(gaps), None)
        extra = tuple(_segment(label + gap) for label in (external, center)) if gap else ()
        names = set((*tangents, *radii, hyp, *extra))
        known, unit = _read_lengths(raw, names, radii)
        given = frozenset(known)
        if goal:
            goals = ((None, _sum(goal[1])),)
        else:
            alias_pairs = [(a or d, _segment(b or c)) for a, b, c, d in _ALIAS.findall(confirmed)]
            aliases = dict(alias_pairs)
            requested = re.findall('[xy]', variables[1])
            missing = [alias for alias in requested if alias not in aliases]
            if len(aliases) != len(set(alias_pairs)) or missing:
                labels = ', '.join(missing or requested)
                return None, f'그림에서 {labels}가 표시된 선분의 이름을 확인해 주세요.'
            goals = tuple((alias, aliases[alias]) for alias in requested)
        if any(not set(name.split('+')) <= names or (len(name.split('+')) == 1 and name in given) for _, name in goals):
            return None, _CONFIRM
        for matching in (radii, tangents):
            same = [known[name] for name in matching if name in known]
            if same and any(known.setdefault(name, same[0]) != same[0] for name in matching):
                return None, _CONFIRM
        if gap and extra[0] in known and radii[0] in known:
            expected_hyp = value(f'{spelling(known[extra[0]])}+{spelling(known[radii[0]])}')
            if known.setdefault(hyp, expected_hyp) != expected_hyp:
                return None, _CONFIRM
        roles = (hyp, radii[0], tangents[0])
        missing = [name for name in roles if name not in known]
        signs = dict(zip(roles, (1, -1, -1), strict=True))
        if len(missing) != 0 and len(missing) != 1:
            return None, _CONFIRM
        squared = sum(signs[name] * _squared(known[name]) for name in roles if name in known)
        if missing:
            label, = missing
            known[label] = square_root(-squared * signs[label])
        elif squared:
            return None, _CONFIRM
        known[radii[1]] = known[radii[0]]
        known[tangents[1]] = known[tangents[0]]
        if gap:
            known[extra[1]] = known[radii[0]]
            if extra[0] not in known:
                known[extra[0]] = value(f'{spelling(known[hyp])}-{spelling(known[radii[0]])}')
        return TangentLengths(center, external, contacts, gap, known, given, goals, unit), None
    except (ValueError, ArithmeticError):
        return None, _CONFIRM


def matches_catalog_answer(problem, answer):
    try:
        return problem.check_step(answer.strip().strip('\\'), set())[:2] == (True, True)
    except (ValueError, ArithmeticError):
        return False

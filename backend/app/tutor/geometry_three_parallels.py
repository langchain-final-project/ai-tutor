"""Verify corresponding lengths across three confirmed parallel lines."""

from dataclasses import dataclass
from itertools import combinations, product
import re

from .geometry_exact import formula_key
from .geometry_triangles import _Facts, _compact, _expression, _ratio_products, _side
from .step_verifier import _ExpressionIssue


THREE_PARALLELS = '8207027'
THREE_PARALLELS_HINT = '세 평행선이 두 직선을 어디에서 자르는지 확인하고, 같은 두 평행선 사이의 선분끼리 비를 세워 보세요.'
_CONFIRM = '평행한 세 직선의 순서, 각 직선과 만나는 점의 순서, 그리고 길이가 표시된 선분을 확인해 주세요.'
_PARALLELS = re.compile(r'(?<![A-Za-z0-9/])([A-Za-z])//([A-Za-z])//([A-Za-z])(?![A-Za-z0-9/])')
_TRIPLE = r'[A-Z](?:[-,][A-Z]){2}'
_POINTS = re.compile(rf'(?:세)?(?:평행선|직선)([A-Za-z]),([A-Za-z]),([A-Za-z])'
                     rf'과두직선의교점은각각({_TRIPLE})(?:와|과)({_TRIPLE})(?:이다|이고|이며|[.;]|$)')
_ASK = r'구하(?:여라|시오|세요|라)|구해(?:줘|주세요|보세요)'
_GOAL = re.compile(rf'([A-Z]{{2}})의길이(?:를|을)?(?:{_ASK})')
_UNKNOWN = re.compile(r'(?<![A-Za-z])x(?![A-Za-z])')
_ALIAS = re.compile(r'(?<![A-Z])([A-Z]{2})=x(?![A-Za-z0-9])')
_SIDE_RATIO = re.compile(r'([A-Z]{2})[:/]([A-Z]{2})')
_UNCONFIRMED = re.compile(r'평행하지않|아니|아닌|아닙|아님|인지는|인지확인|일(?:수도|지도|까)|인것같|추정|보인다|또는|혹은')


def _corresponding_sets(lines):
    return tuple(tuple(_side(line[a], line[b]) for line in lines) for a, b in ((0, 1), (1, 2), (0, 2)))


def _complete_lengths(facts, corresponding):
    values = facts.values
    ratios = {values[a] / values[b] for a, b in corresponding if a in values and b in values}
    if len(ratios) != 1:
        raise ValueError('Missing or conflicting scale across parallel lines')
    scale, = ratios
    for left, right in corresponding:
        if left in values:
            facts.assign(right, values[left] / scale)
        if right in values:
            facts.assign(left, values[right] * scale)
    facts.complete()


@dataclass
class ThreeParallelsProblem:
    facts: _Facts
    goal: str
    corresponding: tuple
    given: frozenset

    type_code = THREE_PARALLELS
    instruction = THREE_PARALLELS_HINT
    unreadable_step = '대응하는 두 선분의 길이의 비나 구하려는 선분의 계산식을 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.goal, tuple(sorted(self.facts.values.items())), self.given

    def is_work(self, text):
        return bool(re.search(r'=|\d|비례|평행선', text))

    def _remaining_span_proportion(self, written, shape):
        first, second, totals = self.corresponding
        own = totals.index(self.goal)
        other = 1 - own
        shown, remaining = (first, second) if first[own] in self.given else (second, first)
        if shown[own] not in self.given or remaining[own] in self.given:
            return False

        def forms(segment):
            return (segment, f'({self.facts.values[segment]})') if segment in self.given else (segment,)

        def opposite_forms(segment, rest):
            options = forms(segment)
            if {totals[other], rest} <= self.given:
                options += tuple(f'({whole}-{part})' for whole, part in product(forms(totals[other]), forms(rest)))
            return options

        # The unknown whole can appear as “whole − given part” in the adjacent-span ratio.
        own_shown = forms(shown[own])
        own_remaining = tuple(f'({self.goal}-{part})' for part in own_shown)
        other_shown = opposite_forms(shown[other], remaining[other])
        other_remaining = opposite_forms(remaining[other], shown[other])
        return any(
            any(shape(f'{a}/{b}') in written for a, b in product(*first_ratio))
            and any(shape(f'{a}/{b}') in written for a, b in product(*second_ratio))
            for first_ratio, second_ratio in (
                ((own_shown, own_remaining), (other_shown, other_remaining)),
                ((own_remaining, own_shown), (other_remaining, other_shown)),
                ((own_shown, other_shown), (own_remaining, other_remaining)),
                ((other_shown, own_shown), (other_remaining, own_remaining)),
            )
        )

    def _relations(self, pieces):
        names = {label for pair in self.corresponding for label in pair}

        def shape(piece):
            return formula_key(piece.replace(':', '/'), names, identities=True)

        written = {shape(piece) for piece in pieces}
        ratios = [_SIDE_RATIO.fullmatch(piece) for piece in pieces]
        if len(pieces) >= 2 and all(ratios):
            valid = {_ratio_products(a, b) for a, b in combinations(self.corresponding, 2)}
            paired = [tuple(match.groups()) for match in ratios]
            if any(_ratio_products(a, b) not in valid for a, b in zip(paired, paired[1:])):
                return False, False
        if (self.goal in self.corresponding[-1] and len(pieces) == 2
                and all(':' in piece or '/' in piece for piece in pieces)
                and sum(f'{self.goal}-' in piece for piece in pieces) == 1):
            if self._remaining_span_proportion(written, shape):
                return True, True
            if (names - {self.goal}) & set(re.findall(r'[A-Z]{2}', '='.join(pieces))):
                return False, False
        for (a, c), (b, d) in combinations(self.corresponding, 2):
            if self.goal not in (a, b, c, d) or not all(label in self.facts.values for label in (a, b, c, d)):
                continue
            for item in product(*[(label, f'({self.facts.values[label]})') if label != self.goal else (label,)
                                  for label in (a, b, c, d)]):
                p, q, r, s = item
                formula_pairs = ((f'{p}/{q}', f'{r}/{s}'), (f'{q}/{p}', f'{s}/{r}'),
                                 (f'{p}/{r}', f'{q}/{s}'), (f'{r}/{p}', f'{s}/{q}'), (f'{p}*{s}', f'{q}*{r}'))
                if any({shape(left), shape(right)} <= written and shape(left) != shape(right)
                       for left, right in formula_pairs):
                    return True, True
                divisor, numerator_one, numerator_two = {
                    a: (s, q, r), b: (r, p, s), c: (q, p, s), d: (p, q, r),
                }[self.goal]
                if shape(f'{numerator_one}*{numerator_two}/{divisor}') in written:
                    return True, True
        return True, False

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = re.sub(r'^(?:정답|답|따라서|∴)[:=]?', '', _compact(text))
        work = re.sub(r'^평행선(?:사이의)?선분의비(?:의성질)?(?:에따라|로|이므로)[:,]?', '', work)
        work = _UNKNOWN.sub(self.goal, work)
        work = re.sub(r'(?<![A-Z])([A-Z]{2})(?![A-Z])', lambda match: _side(*match[1]), work)
        if '°' in work or re.search(r'(?:mm|cm|m)\^[23]', work):
            return False, False, 'parallel_length_unit', '각의 단위 대신 길이의 단위를 써 주세요.'
        pieces = work.split('=')
        if not 1 <= len(pieces) <= 6:
            raise ValueError('Unsupported parallel lines work')
        if len(pieces) == 1 and pieces[0] == self.goal:
            raise ValueError('Missing parallel lines equation')
        amounts = [_expression(piece, self.facts)[0] for piece in pieces]
        if any(amount != amounts[0] for amount in amounts[1:]) or not (relations := self._relations(pieces))[0]:
            return False, False, 'parallel_wrong_proportion', self.instruction
        if relations[1]:
            resolved.add('parallel_proportion')
        final = len(pieces) == 1 or self.goal in pieces and any(piece != self.goal for piece in pieces)
        if not final:
            return True, False, 'parallel_length_step', '대응하는 선분의 길이 관계를 확인했어요.'
        if amounts[0] != self.facts.values[self.goal]:
            return False, False, 'parallel_wrong_length', self.instruction
        if require_reasoning and 'parallel_proportion' not in resolved:
            return True, False, 'parallel_reasoning_required', self.instruction
        return True, True, 'parallel_length_complete', '대응하는 선분의 길이와 계산이 맞아요.'

    def help(self, verification, action):
        if action == 'answer':
            return f'확인한 선분의 길이를 비례식으로 계산하면 {self.goal}={self.facts.values[self.goal]}예요.'
        return self.instruction


def prepare_three_parallels(body, notes=''):
    if len(body) + len(notes) > 1500 or not re.search(r'//|∥|‖|\\parallel|평행', body + notes):
        return None, None
    try:
        body, notes = _compact(body), _compact(notes)
        raw = f'{body}.{notes}'
        parallels = set(_PARALLELS.findall(raw))
        points = set(_POINTS.findall(raw))
        if not parallels and not points:
            return None, None
        if len(parallels) != 1 or len(points) != 1 or _UNCONFIRMED.search(raw) or re.search(r'(?:mm|cm|m)\^[23]', raw):
            return None, _CONFIRM
        order, = parallels
        a, b, c, first, second = points.pop()
        if (a, b, c) != order or len(set(order)) != 3:
            return None, _CONFIRM
        lines = tuple(tuple(re.split('[-,]', line)) for line in (first, second))
        shared = set(lines[0]) & set(lines[1])
        if any(len(set(line)) != 3 for line in lines) or len(shared) > 1 or any(
                lines[0].index(point) != lines[1].index(point) for point in shared):
            return None, _CONFIRM
        if goal_match := _GOAL.search(body):
            goal = _side(*goal_match[1])
        elif re.search(rf'x의값(?:은|을)?(?:{_ASK})', body) and len(matches := set(_ALIAS.findall(raw))) == 1:
            goal = _side(*matches.pop())
        else:
            return None, _CONFIRM
        corresponding = _corresponding_sets(lines)
        sides = {side for pair in corresponding for side in pair}
        if goal not in sides:
            return None, _CONFIRM
        facts = _Facts(raw, (), lines, set(), set())
        if goal in facts.values or facts.values.keys() - sides:
            return None, _CONFIRM
        given = frozenset(facts.values)
        _complete_lengths(facts, corresponding)
        if goal in facts.values:
            return ThreeParallelsProblem(facts, goal, corresponding, given), None
    except (ArithmeticError, ValueError, _ExpressionIssue):
        pass
    return None, _CONFIRM


def matches_catalog_answer(problem, answer):
    try:
        return problem.check_step(_compact(answer), set())[:2] == (True, True)
    except (ArithmeticError, ValueError, _ExpressionIssue):
        return False

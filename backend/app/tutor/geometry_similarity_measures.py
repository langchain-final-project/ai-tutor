"""Verify area and volume ratios derived from confirmed similar shapes."""

import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import permutations

from .geometry_exact import compact, formula_key, rational
from .measurement_units import normalize_measurements
from .geometry_triangles import (
    _criteria,
    _described_pair,
    _Facts,
    _inner_points,
    _lines,
    _midpoints,
    _number,
    _same_mapping,
    _shape_scale,
)

SIMILAR_AREA = '8207052'
SIMILAR_CONE_VOLUME = '8207057'
SIMILAR_AREA_HINT = '대응하는 변의 길이비를 구하고, 넓이비는 길이비의 제곱이라는 관계를 써 보세요.'
SIMILAR_CONE_HINT = '꼭짓점부터 잰 높이비를 확인하고, 부피비는 높이비의 세제곱이라는 관계를 써 보세요.'
_AREA_CONFIRM = '원본에서 대응하는 두 변의 길이, 같은 각과 점이 어느 변 위에 있는지 확인해 주세요.'
_CONE_CONFIRM = '꼭짓점에서부터 물이 차는지 또는 평행하게 자른 위치와 각 부분의 이름을 원본에서 확인해 주세요.'
_UNCERTAIN = re.compile(r'아니|인지|있는지|모르|모른|여부|것같|일수도|추정|안보|둘중')
_TRIANGLE = r'(?:△|삼각형)([A-Z]{3})(?![A-Z])'
_REGION = r'(?:△|□|삼각형|사각형)([A-Z]{3,4})(?![A-Z])'
_RELATION = re.compile(rf'{_TRIANGLE}(?:∼|∽|~|\\sim){_TRIANGLE}')
_NUMBER = r'(?:\d+(?:\.\d+|/\d+)?|\(\d+/\d+\))'
_AREA_STATED = re.compile(rf'{_REGION}(?:의넓이)?(?:=|가|는|이|은)({_NUMBER})(cm|mm|m)?(?:\^2)?(?=[,.;가-힣]|$)')
_ASK = r'(?:구하(?:여라|시오|세요|라)|구해(?:라|주세요|보세요))'
_AREA_TARGET = re.compile(rf'{_REGION}(?:의)?넓이(?:를|는)?{_ASK}')
_AREA_RATIO = re.compile(rf'{_REGION}(?:와|과|,|:){_REGION}(?:의)?넓이(?:의)?비(?:를|는)?{_ASK}')
_HEIGHT_FRACTION = re.compile(rf'(?:높이|깊이)(?:의|가전체의|가)(?:(?P<fraction>{_NUMBER})|(?P<half>반|절반))(?:까지|만큼|가되)')
_HEIGHT_FULL = re.compile(rf'(?:높이|깊이)(?:가|는|=)({_NUMBER})(cm|mm|m)')
_HEIGHT_FILLED = re.compile(rf'({_NUMBER})(cm|mm|m)까지(?:찼|채워|물)')
_LIQUID = r'(?:ml|mL|L|cm\^3|mm\^3|m\^3)'
_VOLUME_GIVEN = re.compile(rf'(?:물(?:의부피)?(?:는|은|가|이|=)|부피(?:는|가|이|=))({_NUMBER})({_LIQUID})|({_NUMBER})({_LIQUID})(?:의)?물')
_AT_APEX = re.compile(r'(?:물(?:이|은)?.{0,10})?(?:원뿔의)?꼭짓점(?:에서)?(?:부터|을포함한)')
_CONE_ORDER = re.compile(r'꼭짓점(?:에서|부터)(?:밑면(?:으로|까지))?([A-Z]),([A-Z]),([A-Z])순서')
_CONE_PLAIN = re.compile(r'원뿔(?:모양(?:의)?)?(?:용기|그릇)')
_SYMBOLS = re.compile(r'(?<![A-Za-z])(?:[A-Z]{1,4}|x)(?![A-Za-z])')
_WRITTEN_UNIT = re.compile(r'(?<=[\d)])(?:mL|ml|L|cm\^3|mm\^3|m\^3|cm\^2|mm\^2|m\^2|cm|mm|m|분|배)(?=$|[=)/+*\-,])')


def _region(name):
    return ''.join(sorted(name))


def _measure_text(text):
    return re.sub(r'~(?=cm|mm|mL|L|m\b)', '', compact(text).replace(r'\square', '□').replace(r'\backsim', '∼'))


def _ratios(parts):
    values = tuple(rational(part) for part in parts)
    if min(values) <= 0:
        raise ValueError('Expected a positive ratio')
    return tuple(value / values[0] for value in values)


@dataclass(frozen=True)
class SimilarMeasure:
    type_code: str
    length_ratio: tuple
    labels: dict
    weights: dict
    goals: tuple
    known: str | None = None
    amount: Fraction | None = None
    unit: str | None = None
    mapping: tuple = ()
    criteria: frozenset = frozenset()
    segments: tuple = ()

    unreadable_step = '대응하는 길이비, 넓이·부피의 비 또는 구하는 양의 계산식을 적어 주세요.'

    @property
    def instruction(self):
        return SIMILAR_AREA_HINT if self.type_code == SIMILAR_AREA else SIMILAR_CONE_HINT

    @property
    def power(self):
        return 2 if self.type_code == SIMILAR_AREA else 3

    @property
    def measure_ratio(self):
        return tuple(length ** self.power for length in self.length_ratio)

    @property
    def key(self):
        return self.type_code, self.length_ratio, self.known, self.amount, self.goals, tuple(self.weights.values())

    def answer(self):
        if len(self.goals) == 2:
            return Fraction(self.weights[self.goals[0]], self.weights[self.goals[1]])
        return self.amount * self.weights[self.goals[0]] / self.weights[self.known]

    def is_work(self, text):
        return bool(re.search(r'\d|=|닮음|넓이|부피|∼|비', text))

    def _aliases(self, text):
        text = re.sub(rf'{_REGION}(?:의)?(?:넓이)?', lambda match: _region(match[1]), text)
        text = re.sub(r'(?:원뿔대?|부분)([A-Z])(?:의부피)?|([A-Z])(?:의부피)', lambda m: m[1] or m[2], text)
        for alias, key in sorted(self.labels.items(), key=lambda item: -len(item[0])):
            if alias != key:
                text = text.replace(alias, key)
        if len(self.goals) == 1:
            text = re.sub(r'(?<![A-Za-z])x(?![A-Za-z])', self.goals[0], text)
        return text

    def _numeric_text(self, text):
        segments = dict(self.segments)

        def amount(match):
            name = match[0]
            if name in self.weights:
                if self.known is None:
                    return f'({self.weights[name]})'
                return f'({self.amount * self.weights[name] / self.weights[self.known]})'
            rep = _region(name)
            return f'({segments[rep]})' if rep in segments else name

        return _SYMBOLS.sub(amount, _WRITTEN_UNIT.sub('', text))

    def _value(self, text):
        return rational(self._numeric_text(text))

    def _measure_evidence(self, pieces):
        if self.known is None:
            return False
        expected, initial = self.weights[self.goals[0]], self.weights[self.known]
        measures = list(self.measure_ratio)
        powers = [f'{n}^{self.power}' for n in self.length_ratio]
        amounts = {n: {str(n), power} for n, power in zip(measures, powers, strict=True)}
        for a, b in zip(range(len(measures) - 1), range(1, len(measures)), strict=True):
            difference = abs(measures[b] - measures[a])
            if measures[b] > measures[a]:
                amounts.setdefault(difference, {str(difference)}).add(f'{powers[b]}-{powers[a]}')
            else:
                amounts.setdefault(difference, {str(difference)}).add(f'{powers[a]}-{powers[b]}')
        keys = {formula_key(item, identities=True, reduce_fractions=False)
                for a in amounts[expected] for b in amounts[initial]
                for item in (f'({self.amount})*({a})/({b})', f'({self.amount})*(({a})/({b}))', f'({self.amount})/({b})*({a})')}
        for index, upper in enumerate(measures):
            for lower_index, lower in enumerate(measures[:index]):
                if expected != abs(upper - lower) or initial not in (upper, lower):
                    continue
                low, high = self.length_ratio[lower_index], self.length_ratio[index]
                for inner in (f'(({high}/{low})^{self.power})', f'({upper}/{lower})') if initial == lower else (
                        f'(({low}/{high})^{self.power})', f'({lower}/{upper})'):
                    adjustment = f'{inner}-1' if initial == lower else f'1-{inner}'
                    keys.add(formula_key(f'({self.amount})*({adjustment})', identities=True, reduce_fractions=False))
        return any(key in keys and key[0] not in {'num', 'name'} for piece in pieces
                   if (key := formula_key(piece, identities=True, reduce_fractions=False)) is not None)

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = re.sub(r'^(?:정답|답|따라서|그러므로|∴)(?:은|는)?[:=]?', '', _measure_text(text)).rstrip('.。\\')
        work = normalize_measurements(work, self.unit)
        if similarity := _RELATION.search(work):
            if not self.mapping or not _same_mapping(self.mapping, *similarity.groups()):
                return False, False, 'similar_measure_wrong_correspondence', '두 삼각형의 대응 꼭짓점 순서를 다시 확인해 보세요.'
            if set(re.findall(r'AA|SAS|SSS', work)) - self.criteria:
                return False, False, 'similar_measure_wrong_similarity', '확인한 각과 변이 그 닮음 조건을 만족하는지 확인해 보세요.'
            return self._finish(False, resolved, require_reasoning)
        if '°' in work or self.type_code == SIMILAR_AREA and re.search(r'(?:cm|mm|m)\^3', work) or (
                self.type_code == SIMILAR_CONE_VOLUME and re.search(r'(?:cm|mm|m)\^2', work) and '^3' not in work):
            return False, False, 'similar_measure_wrong_unit', '길이·넓이·부피의 단위를 확인해 보세요.'
        expected_unit = _measure_text(self.unit).lower() if self.unit else None
        if expected_unit and (written := _WRITTEN_UNIT.search(work.rsplit('=', 1)[-1])) and (
                written[0].lower() != expected_unit and (len(work.split('=')) == 1 or self._aliases(work).startswith(self.goals[0] + '='))):
            return False, False, 'similar_measure_wrong_unit', '구하는 양에 맞춰 원본의 단위를 확인해 보세요.'
        kind = None
        if match := re.match(r'^(닮음비|길이비|높이비|넓이(?:의)?비|부피(?:의)?비)(?:는|가|=|:)', work):
            kind = 'length' if match[1] in {'닮음비', '길이비', '높이비'} else 'measure'
            work = work[match.end():]
        work = self._aliases(work)
        pieces = work.split('=')
        if not 1 <= len(pieces) <= 6 or any(not part for part in pieces):
            raise ValueError('Unexpected ratio or measure')
        if all(':' in piece for piece in pieces):
            return self._check_ratio(pieces, kind, resolved, require_reasoning)
        if ':' in work:
            raise ValueError('Expected complete ratio equation')
        values = [self._value(piece) for piece in pieces]
        if any(value != values[0] for value in values[1:]):
            return False, False, 'similar_measure_wrong_calculation', self.instruction
        final = (len(self.goals) == 1 and (self.goals[0] in pieces and len(pieces) > 1
                 or len(pieces) == 1 and not _SYMBOLS.search(_WRITTEN_UNIT.sub('', pieces[0]))))
        if final and values[0] != self.answer():
            return False, False, 'similar_measure_wrong_result', '전체와 구하는 부분을 구분하여 계산해 보세요.'
        if final and self._measure_evidence(pieces):
            resolved.add('similar_measure_ratio')
        return self._finish(final, resolved, require_reasoning)

    def _check_ratio(self, pieces, kind, resolved, require_reasoning):
        ratios = [_ratios(self._numeric_text(part) for part in piece.split(':')) for piece in pieces]
        if any(ratio != ratios[0] for ratio in ratios[1:]):
            return False, False, 'similar_measure_wrong_ratio', self.instruction
        ratio = ratios[0]
        direct = _ratios(map(str, self.measure_ratio))
        inverse = _ratios(map(str, self.measure_ratio[::-1]))
        first_parts = pieces[0].split(':')
        named_measures = all(part in self.weights for part in first_parts)
        goal_ratio = len(self.goals) == 2 and ((kind is None and len(pieces) == 1 and not _SYMBOLS.search(pieces[0]))
                                              or tuple(first_parts) == self.goals)
        final = goal_ratio and ratio == (1, 1 / self.answer())
        if goal_ratio and not final:
            return False, False, 'similar_measure_wrong_result', '문제에서 묻는 두 부분과 비의 순서를 다시 확인해 보세요.'
        if kind == 'measure' and ratio not in (direct, inverse):
            return False, False, 'similar_measure_wrong_power', self.instruction
        if kind == 'length' and ratio not in (_ratios(map(str, self.length_ratio)), _ratios(map(str, self.length_ratio[::-1]))):
            return False, False, 'similar_measure_wrong_ratio', '대응하는 길이의 비를 다시 확인해 보세요.'
        if not goal_ratio and ratio in (direct, inverse) and (kind == 'measure' or named_measures):
            resolved.add('similar_measure_ratio')
        return self._finish(final, resolved, require_reasoning)

    def _finish(self, final, resolved, require_reasoning):
        if final:
            resolved.add('similar_measure_answer')
        if 'similar_measure_answer' not in resolved:
            return True, False, 'similar_measure_partial', '확인한 비를 사용해 구하는 부분까지 계산해 보세요.'
        if require_reasoning and 'similar_measure_ratio' not in resolved:
            return True, False, 'similar_measure_reasoning_required', self.instruction
        return True, True, 'similar_measure_verified', '닮음비를 이용해 구한 값과 비를 확인했어요.'

    def help(self, verification, action):
        if action != 'answer':
            return next((step['reason'] for step in verification['steps']
                         if step['step_id'] == verification['first_error_step_id']), self.instruction)
        ratio = ':'.join(map(str, self.measure_ratio))
        answer = self.answer()
        return f'같은 순서의 넓이·부피의 비는 {ratio}이고 답은 ' + (
            f'{answer.numerator}:{answer.denominator}예요.' if len(self.goals) == 2 else f'{answer}{self.unit or ""}예요.')


def _outside_region(outer, inner, lines):
    """Return the unsplit region when inner uses two rays from an outer vertex."""
    for pivot in set(outer) & set(inner):
        endpoints = [v for v in outer if v != pivot]
        for first, second in permutations(v for v in inner if v != pivot):
            pairs = tuple(zip((first, second), endpoints, strict=True))
            if all(a == b or a in set(_inner_points(pivot, b, lines)) for a, b in pairs):
                region = _region(''.join(sorted(set(first + second + ''.join(endpoints)))))
                if len(region) in (3, 4):
                    return region
    return None


def prepare_similar_areas(target, notes=''):
    if not re.search(r'삼각형|△|\\triangle', target) or '넓이' not in target:
        return None, None
    question, confirmed = _measure_text(target), _measure_text(notes)
    raw = f'{question}.{confirmed}'
    ratio = _AREA_RATIO.search(question)
    request = _AREA_TARGET.search(question)
    given = _AREA_STATED.search(question)
    if not ratio and not (request and given):
        return None, None
    if not re.search(r'닮음|대응|∠', raw) and '중점' not in raw:
        return None, None
    try:
        if _UNCERTAIN.search(confirmed):
            return None, _AREA_CONFIRM
        goals = tuple(map(_region, ratio.groups() if ratio else request.groups()))
        area = _region(given[1]) if given else None
        mids = _midpoints(raw)
        lines = _lines(raw, mids)
        shapes = {_region(shape): shape for shape in re.findall(_TRIANGLE, raw)}
        explicit = _RELATION.search(raw)
        pair = _described_pair(question)
        if pair and (len(pair[0]) != 3 or len(pair[1]) != 3 or '닮음' not in question):
            pair = None
        if explicit:
            pair = explicit.groups()
        elif not pair and request and area and all(len(shape) == 3 for shape in (area, goals[0])):
            pair = tuple(shapes.get(shape, shape) for shape in (area, goals[0])) if '닮음' in question else None
        candidates = []
        for first, second in [pair] if pair else permutations(shapes.values(), 2):
            outer, inner = _region(first), _region(second)
            if outer == inner:
                continue
            remainder = _outside_region(first, second, lines)
            if not set((*goals, *((area,) if area else ()))) <= {outer, inner, remainder}:
                continue
            if pair and not explicit and '닮음' in question and not remainder:
                orders = [second]
            elif explicit:
                orders = [second]
            else:
                orders = map(''.join, permutations(second))
            facts = _Facts(raw, (first, second), lines, set(), mids)
            for order in orders:
                criteria = _criteria(facts, first, order, True)
                if not criteria and not explicit and (not pair or '닮음' not in question):
                    continue
                length = _shape_scale(facts, first, order)
                if length is None or (remainder and length <= 1):
                    continue
                candidates.append(((first, order), criteria, length, remainder, tuple(facts.values.items())))
        if len(candidates) != 1:
            return None, _AREA_CONFIRM
        mapping, criteria, length, remainder, segments = candidates[0]
        scale = length.numerator, length.denominator
        weights = {_region(mapping[0]): scale[0] ** 2, _region(mapping[1]): scale[1] ** 2}
        if remainder:
            weights[remainder] = scale[0] ** 2 - scale[1] ** 2
        return SimilarMeasure(SIMILAR_AREA, scale, {}, weights, goals, area,
                              _number(given[2]) if given else None, f'{given[3]}²' if given and given[3] else None,
                              mapping, criteria, segments), None
    except (ValueError, ArithmeticError):
        return None, _AREA_CONFIRM


def prepare_similar_cones(target, notes=''):
    if '원뿔' not in target or not re.search(r'가득|등분|더\s*넣|더\s*부|더\s*필요', target):
        return None, None
    question, confirmed = _measure_text(target), _measure_text(notes)
    raw = f'{question}.{confirmed}'
    if _UNCERTAIN.search(confirmed):
        return None, _CONE_CONFIRM
    if ('삼등분' in question or '3등분' in question) and (given := _VOLUME_GIVEN.search(question)):
        if not (order := _CONE_ORDER.search(confirmed)) or '평행' not in raw or len(set(order.groups())) != 3:
            return None, _CONE_CONFIRM
        asked = re.search(r'([A-Z])(?:원뿔대|부분)의부피', question)
        if not asked or asked[1] not in order.groups() or not re.search(r'원래|전체', question):
            return None, _CONE_CONFIRM
        weights = dict(zip(order.groups(), (1, 7, 19), strict=True)) | {'W': 27}
        return SimilarMeasure(SIMILAR_CONE_VOLUME, (1, 2, 3), {'전체부피': 'W', '전체': 'W', '원래원뿔': 'W'},
                              weights, (asked[1],), 'W', _number(given[1] or given[3]), (given[2] or given[4]).replace('^3', '³')), None
    if not _CONE_PLAIN.search(question) or '물' not in question or not re.search(r'더(?:넣|부|필요|걸|채)', question):
        return None, None
    if not _AT_APEX.search(raw):
        return None, _CONE_CONFIRM
    fraction = _HEIGHT_FRACTION.search(raw)
    full, filled = _HEIGHT_FULL.search(raw), _HEIGHT_FILLED.search(raw)
    try:
        length = _number(fraction[1]) if fraction and fraction[1] else Fraction(1, 2) if fraction else None
        if full and filled and full[2] == filled[2]:
            measured = _number(filled[1]) / _number(full[1])
            if length is not None and measured != length:
                return None, _CONE_CONFIRM
            length = measured
        if length is None or not 0 < length < 1:
            return None, _CONE_CONFIRM
        scale = length.numerator, length.denominator
        weights = {'S': scale[0] ** 3, 'W': scale[1] ** 3, 'B': scale[1] ** 3 - scale[0] ** 3}
        aliases = {'물의부피': 'S', '현재물': 'S', '찬부분': 'S', '전체용량': 'W', '전체부피': 'W', '그릇의부피': 'W',
                   '전체': 'W', '빈부분': 'B', '남은부분': 'B', '추가량': 'B', '더넣을물': 'B', '추가시간': 'B'}
        if '몇배' in question:
            amount, unit = Fraction(1), '배'
        elif '일정한속도' in question and (time := re.search(rf'({_NUMBER})분', question)):
            amount, unit = _number(time[1]), '분'
        elif given := _VOLUME_GIVEN.search(question):
            amount, unit = _number(given[1] or given[3]), (given[2] or given[4]).replace('^3', '³')
        else:
            return None, _CONE_CONFIRM
        if amount <= 0:
            return None, _CONE_CONFIRM
        return SimilarMeasure(SIMILAR_CONE_VOLUME, scale, aliases, weights, ('B',), 'S', amount, unit), None
    except (ValueError, ArithmeticError):
        return None, _CONE_CONFIRM


def matches_catalog_answer(problem, answer):
    answer = re.sub(r'^\s*\(해답\)\s*', '', answer).strip()
    if formula := re.match(r'\$([^$]+)\$', answer):
        answer = formula[1]
    answer = answer.removeprefix(r'\[').removesuffix(r'\]').strip().rstrip(' \\')
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ValueError, ArithmeticError):
        return False

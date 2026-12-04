"""Check trigonometric ratios against the confirmed right triangle."""

import re
from dataclasses import dataclass

from .geometry_exact import (
    compact,
    expression,
    formula_key,
    rational,
    spelling,
    square_root,
    uses_given_number,
    value,
    work_text,
    written_unit,
)
from .step_verifier import MAX_TEXT

TRIG_RATIO = '9205001'
TRIG_GIVEN_RATIO = '9205003'
TRIG_SPECIAL_VALUES = '9205010'
TRIG_AXIS_VALUES = '9205016'
TRIG_SPECIAL_LENGTH = '9205012'

_RATIO = re.compile(r'(sin|cos|tan)([A-Z])')
_SPECIAL = re.compile(r'(sin|cos|tan)(?:\^[23])?(30|45|60)°')
_AXIS = re.compile(r'(sin|cos|tan)(?:\^[23])?(0|90)°')
_AXIS_ATOM = re.compile(r'(sin|cos|tan)(0|90)°?')
_AXIS_POINT = re.compile(r'(?:단위원의점|좌표|점)[:=]\(([+-]?\d),([+-]?\d)\)')
_UNDEFINED = re.compile(r'(?:(?:tan90°?)=)?(?:정의되지않(?:는다|음|아요)|값을정할수없(?:다|음|어요)|값이없(?:다|음|어요)|미정의)')
_EQUALITY = re.compile(
    r'(?P<label>[A-Z]{2}|(?:sin|cos|tan)[A-Z])(?:=|의길이(?:는|가|이|은))'
    r'(?P<entry>[xy]|[\d√()+*/^.-]+)(?:cm|km|mm|m)?(?=[가-힣,.]|$)'
)
_ANGLE = re.compile(r'(?:∠|각)([A-Z](?:[A-Z]{2})?)(?:의크기)?(?:=|이|가|는|은)(90|30|45|60|직각)(?:°|도)?(?=[가-힣,.]|$)')
_ANGLE_ANY = re.compile(r'(?:∠|각)([A-Z](?:[A-Z]{2})?)(?:의크기)?(?:=|이|가|는|은)(\d+)')
_RIGHT_MARK = re.compile(r'(?:점|꼭짓점)?([A-Z])(?:에직각표시|에서직각)')
_ASK = re.compile(r'구하(?:여라|시오|세요|라)|구해(?:라|주세요|보세요)|계산(?:하여라|하세요|하시오)|얼마')
_TARGET = re.compile(r'([A-Z]{2})의길이(?:를|을)|([\d°A-Za-z√+,()/^*-]+)의값(?:을|은)?(?:각각)?$')
_MISSING = '직각인 꼭짓점, 그림에 표시된 변의 길이와 미지수 위치를 확인해 주세요.'
_CONFLICT = '직각, 각의 크기 또는 변의 길이가 서로 맞지 않아요. 원본에 표시된 조건을 확인해 주세요.'
_TRIG_HINT = '기준각을 먼저 정하고 맞은편 변, 이웃 변과 빗변을 찾아 삼각비의 식을 적어 주세요.'
_SPECIAL_HINT = '각각의 특수각 삼각비를 정확한 분수나 근호로 바꾼 뒤 계산해 보세요.'
AXIS_TRIG_HINT = '0°와 90°에서 단위원 위 점의 가로·세로 좌표로 삼각비를 확인해 보세요.'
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

    unreadable_step = '기준각의 삼각비, 변의 비 또는 계산식을 확인해 주세요. 근호는 √ 또는 sqrt로 적을 수 있어요.'

    @property
    def key(self):
        return self.type_code, self.dimensions, tuple(spelling(answer) for answer in self.expected), self.roles

    @property
    def instruction(self):
        if self.type_code == TRIG_AXIS_VALUES:
            return AXIS_TRIG_HINT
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

    def check_step(self, text, resolved, *, require_reasoning=False):
        if len(text) > MAX_TEXT:
            raise ValueError('The step is too long')
        text = work_text(text)
        text = re.sub(r'^(?:피타고라스정리(?:로|에따라)|삼각비의정의(?:로|에따라|에의해)|특수각의삼각비를대입하면)[,:]?', '', text)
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
                and (target in pieces or re.fullmatch(r'[A-Z]{2}', target) and target[::-1] in pieces)
                and keys != {self._formula_key(target)}
            }
            if len(pieces) == 1 and len(self.targets) == 1 and not evaluated[0][1]:
                if results[0] != self.expected[0]:
                    return False, False, 'trig_wrong_answer', '구한 삼각비와 변의 길이를 다시 계산해 보세요.'
                matched_targets = {0}
            units = {unit for part in pieces if (unit := written_unit(part))}
            result_units = [{('length', 1)} if re.fullmatch(r'[A-Z]{2}|[xy]', self.targets[index]) else set()
                            for index in matched_targets]
            if units and any(units - allowed for allowed in result_units):
                return False, False, 'trig_wrong_unit', '삼각비는 단위 없이, 변의 길이는 길이 단위로 적어 주세요.'
            partial.update(matched_targets)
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


def prepare_trig(target, notes=''):
    if not re.search(r'(?:sin|cos|tan)|삼각비|직각삼각형|^다음\s*그림', target + ' ' + notes):
        return None, None
    try:
        body, confirmed = compact(target), compact(notes)
        ask = _request(body)
        if not ask:
            return None, None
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
        facts = _EQUALITY.findall(all_conditions)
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
            if match[1] in ('sin', 'cos') and not 0 < square < 1:
                return None, _CONFLICT
            sine_square = {'sin': square, 'cos': 1 - square, 'tan': square / (1 + square)}[match[1]]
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
                           tuple(ratio_pairs.items()), tuple(aliases.items())), None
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

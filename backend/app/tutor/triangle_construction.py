"""Replay ruler-and-compass actions for SSS, SAS, and ASA triangle constructions."""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import gcd

from .geometry_exact import compact
from .graph_drawing import _DRAWN, DrawingProblem, matches_graph_drawing_answer
from .step_verifier import MAX_TEXT

TRIANGLE_CONSTRUCTION = '7205055'
SAS_CONSTRUCTION = '7205090'
ASA_CONSTRUCTION = '7205091'
CONSTRUCTION_TYPES = {
    TRIANGLE_CONSTRUCTION: ((1, 2, '05'), '세 변으로 삼각형 작도하기',
                            '주어진 길이를 옮기고 두 원의 교점을 이용해 삼각형을 작도해 보세요.'),
    SAS_CONSTRUCTION: ((1, 2, '05'), '두 변과 끼인각으로 삼각형 작도',
                       '한 변을 옮기고 끼인각을 복사한 뒤, 남은 변의 길이로 꼭짓점을 정해 보세요.'),
    ASA_CONSTRUCTION: ((1, 2, '05'), '한 변과 양 끝각으로 삼각형 작도',
                       '주어진 변의 양 끝에 각을 옮긴 뒤, 두 변이 만나는 점을 찾아 보세요.'),
}

_BASE_VERTICES = {'a': ('B', 'C'), 'b': ('A', 'C'), 'c': ('A', 'B')}
_OPPOSITE = {'A': 'a', 'B': 'b', 'C': 'c'}
_SIDE = r'(?:선분)?(AB|BA|BC|CB|AC|CA|[abc])=(\d{1,2})(cm)?'
_STATEMENT = re.compile(r'(?:다음)?세변(?:의길이)?(?:가|는)?(.+?)(?:인|일때,?)'
                        r'(?:삼각형|△)ABC를(?:(?:눈금없는)?자와컴퍼스로)?'
                        r'작도(?:하여라|하라|하시오|하세요|해보세요|해라|해줘|해주세요)')
_ACTION_FIELDS = {
    'base': {'kind', 'length'},
    'arc': {'kind', 'center', 'length'},
    'intersection': {'kind', 'side'},
    'join': {'kind', 'from'},
    'ray': {'kind', 'from', 'angle', 'side'},
}
_SAS = re.compile(r'(?:다음)?두변(?:의길이)?(?:가|는)(.+?)(?:이?고|이며),?(?:그)?끼인각(?:이|은|의크기가)?'
                  r'(?:∠([ABC])=)?([0-9]{1,3})(?:°|도)')
_ASA = re.compile(r'(?:다음)?한변(?:의길이)?(?:가|는)?(.+?)(?:이?고|이며),?(?:양끝각(?:이|은))?'
                  r'∠([ABC])=([0-9]{1,3})(?:°|도)(?:,|와|과|및)∠([ABC])=([0-9]{1,3})(?:°|도)')
_SINGLE_SIDE = re.compile(r'(?:선분)?([ABC]{2})(?:의길이)?(?:가|는)([0-9]{1,2})(cm)?')
_TASK_END = re.compile(r'(?:인|일때,?)(?:삼각형|△)ABC를(?:(?:눈금없는)?자와컴퍼스로)?'
                       r'작도(?:하여라|하라|하시오|하세요|해보세요|해라|해줘|해주세요)')
_REASON_ASK = re.compile(r'[.。]?(?:작도순서를써라|작도(?:과정|방법)(?:을|도)(?:설명하여라|설명하라|설명하시오|설명하세요))$')
_PHOTO_TASK = re.compile(r'(?:다음조건을만족하는|다음조건이주어졌을때,?|주어진조건으로|(?:다음)?그림의조건으로|다음)?'
                         r'((?:삼각형|△)ABC를(?:(?:눈금없는)?자와컴퍼스로)?'
                         r'작도(?:하여라|하라|하시오|하세요|해보세요|해라|해줘|해주세요))')
_PHOTO_CONFIRM = '삼각형 ABC를 작도하는 데 주어진 변의 길이와 각의 크기 및 위치를 원본에서 확인해 주세요.'
_PHOTO_ANGLE = re.compile(r'∠[ABC]=[0-9]{1,3}(?:°|도)')
_REASON_SOURCES = {TRIANGLE_CONSTRUCTION: ('원', '원'), SAS_CONSTRUCTION: ('반직선', '원'),
                   ASA_CONSTRUCTION: ('반직선', '반직선')}
_SOURCE_LABELS = {'원': r'(?:원|호)', '반직선': r'(?:반직선|각을옮긴선)'}


def _side_name(label):
    return label if len(label) == 1 else _OPPOSITE[next(point for point in 'ABC' if point not in label)]


def _wrong(index, reason, message):
    return False, False, f'construction_{reason}', f'{index}번째 조작을 확인해 보세요. {message}'


def _check_reason(text, code):
    sources = _REASON_SOURCES[code]
    separator = r'(?:과|와|및|,|의)'
    alternatives = [separator.join(_SOURCE_LABELS[item] for item in pair) for pair in {sources, sources[::-1]}]
    if sources[0] == sources[1]:
        alternatives.append(r'두' + _SOURCE_LABELS[sources[0]])
    reason = compact(text).rstrip('.。?!')
    return bool(re.fullmatch(
        r'(?:새꼭짓점(?:은|이)|꼭짓점[ABC]는|교점(?:은|[:=]))?(?:' + '|'.join(alternatives) +
        r')(?:(?:이|가)만나는점|(?:의)?교점)?(?:이다|입니다)?', reason,
    ))


def _finish_drawing(payload, code, explanation):
    if not explanation:
        return _DRAWN
    reason = payload.get('reason', '')
    if not reason.strip():
        return True, False, 'construction_reason_needed', '새 꼭짓점을 정한 두 대상이 무엇인지 적어 주세요.'
    if not _check_reason(reason, code):
        return False, False, 'construction_reason', '새 꼭짓점이 실제로 어떤 두 대상의 교점인지 확인해 주세요.'
    return _DRAWN


def _construction_actions(payload, explanation):
    actions = payload.get('actions')
    keys = {'actions', 'reason'} if explanation else {'actions'}
    if (not set(payload) <= keys or not isinstance(actions, list) or len(actions) > 12
            or not isinstance(payload.get('reason', ''), str)):
        raise ValueError('Expected bounded construction actions')
    for action in actions:
        if (not isinstance(action, dict) or not isinstance(kind := action.get('kind'), str)
                or (fields := _ACTION_FIELDS.get(kind)) is None or set(action) != fields
                or any(not isinstance(action[name], str) for name in fields)):
            raise ValueError('Unexpected construction action fields')
    return actions


@dataclass(frozen=True)
class TriangleConstruction(DrawingProblem):
    given: tuple[int, int, int]
    explanation: bool = False

    unreadable_step = '작도판에서 선분·원·교점을 직접 표시해 주세요.'

    @property
    def instruction(self):
        return CONSTRUCTION_TYPES[self.type_code][2]

    @property
    def lengths(self):
        return dict(zip('abc', self.given, strict=True))

    @property
    def key(self):
        scale = gcd(*self.given)
        return self.type_code, tuple(value // scale for value in sorted(self.given))

    @property
    def drawing(self):
        options = {'lengths': self.lengths}
        if self.explanation:
            options['explanation'] = True
        return {'kind': 'construction', 'x_min': 0, 'x_max': 1, 'construction': options}

    def check_drawing(self, payload):
        actions = _construction_actions(payload, self.explanation)
        lengths = self.lengths
        base = None
        endpoints = ()
        circles = {}
        intersection = False
        edges = set()
        for index, action in enumerate(actions, 1):
            kind = action['kind']
            if kind == 'base':
                base_side = action['length']
                if base is not None or base_side not in lengths:
                    return _wrong(index, 'base', '주어진 세 길이 중 하나를 골라 기준 선분 하나를 그려 보세요.')
                base, endpoints = lengths[base_side], _BASE_VERTICES[base_side]
            elif base is None:
                return _wrong(index, 'base_required', '길이를 옮겨 기준 선분을 먼저 그려 보세요.')
            elif kind == 'arc':
                center, radius = action['center'], action['length']
                if center not in endpoints or center in circles or radius not in lengths:
                    return _wrong(index, 'center', '기준 선분의 양 끝점을 각각 한 원의 중심으로 삼아 보세요.')
                other = next(point for point in endpoints if point != center)
                if lengths[radius] != lengths[_OPPOSITE[other]]:
                    return _wrong(index, 'radius', f'{center}에서 새 꼭짓점까지 이어질 변의 길이를 반지름으로 사용해 보세요.')
                circles[center] = lengths[radius]
            elif kind == 'intersection':
                if intersection or len(circles) != 2 or action['side'] not in {'upper', 'lower'}:
                    return _wrong(index, 'intersection', '두 원을 모두 그린 뒤 실제로 만나는 점 하나를 골라 보세요.')
                left, right = map(circles.__getitem__, endpoints)
                x = Fraction(base * base + left * left - right * right, 2 * base)
                if left * left - x * x <= 0:
                    return _wrong(index, 'intersection', '선분 밖에서 두 원이 만나도록 길이를 확인해 보세요.')
                intersection = True
            elif kind == 'join':
                point = action['from']
                if not intersection or point not in endpoints or point in edges:
                    return _wrong(index, 'join', '고른 교점을 기준 선분의 서로 다른 두 끝점과 각각 이어 보세요.')
                edges.add(point)
            else:
                return _wrong(index, 'tool', '세 변의 길이로 새 꼭짓점을 정할 수 있는 도구를 골라 보세요.')
        if len(edges) == 2:
            return _finish_drawing(payload, self.type_code, self.explanation)
        next_action = ('기준 선분을 그려 보세요.' if base is None else
                       '기준 선분을 이용해 나머지 원을 그려 보세요.' if len(circles) < 2 else
                       '두 원이 만나는 점 하나를 선택해 보세요.' if not intersection else
                       '선택한 점을 기준 선분의 두 끝점과 각각 이어 보세요.')
        return True, False, 'drawing_partial', next_action

    def check_work(self, text, resolved):
        if match := re.fullmatch(_SIDE, text):
            label, number, _ = match.groups()
            if int(number) == self.lengths[_side_name(label)]:
                return True, False, 'drawing_input_needed', '길이를 확인했어요. 작도판에서 도형을 만들어 보세요.'
            return False, False, 'construction_length', '문제에 주어진 해당 변의 길이를 다시 확인해 보세요.'
        raise ValueError('Use the construction board')

    def matches_stored(self, answer):
        return False

    def answer_help(self):
        return ('예를 들어 길이 c를 옮겨 선분 AB를 그려요. A를 중심으로 반지름 b인 원을, '
                'B를 중심으로 반지름 a인 원을 그려요. 두 원의 교점 하나를 C로 잡고 A, B와 각각 이어요.')

    def help(self, verification, action):
        if action != 'answer' and not verification.get('first_error_step_id') and verification['steps']:
            last = verification['steps'][-1]
            if last['reason_code'] == 'drawing_partial':
                return last['reason']
        return super().help(verification, action)


@dataclass(frozen=True)
class AngleConstruction(DrawingProblem):
    given_sides: tuple
    given_angles: tuple

    unreadable_step = '작도판에서 길이와 각을 옮겨 꼭짓점을 정하고, 교점의 근거를 적어 주세요.'

    @property
    def instruction(self):
        return CONSTRUCTION_TYPES[self.type_code][2]

    @property
    def key(self):
        angles = [value for _, value in self.given_angles]
        if self.type_code == ASA_CONSTRUCTION:
            return self.type_code, tuple(sorted((*angles, 180 - sum(angles))))
        sides = [value for _, value in self.given_sides]
        return self.type_code, tuple(value // gcd(*sides) for value in sorted(sides)), angles[0]

    @property
    def drawing(self):
        options = {'lengths': dict(self.given_sides), 'angles': dict(self.given_angles), 'explanation': True}
        return {'kind': 'construction', 'x_min': 0, 'x_max': 1, 'construction': options}

    def check_drawing(self, payload):
        actions = _construction_actions(payload, True)
        lengths, angles = dict(self.given_sides), dict(self.given_angles)
        base, endpoints, expected_arc, arc_side, selected = '', (), '', '', False
        rays, joins = {}, set()
        for index, action in enumerate(actions, 1):
            kind = action['kind']
            if kind == 'base':
                if base or action['length'] not in lengths:
                    return _wrong(index, 'base', '문제에 주어진 변의 길이로 기준 선분 하나를 그려 보세요.')
                base = action['length']
                endpoints = _BASE_VERTICES[base]
                expected_arc = next((side for side in lengths if side != base), '')
            elif not base:
                return _wrong(index, 'base_required', '먼저 기준 선분을 그려 보세요.')
            elif kind == 'ray':
                point, angle, side = action['from'], action['angle'], action['side']
                if (selected or point not in endpoints or point not in angles or point in rays
                        or angle not in angles or angles[angle] != angles[point]):
                    return _wrong(index, 'angle', '문제에 주어진 각을 기준 선분의 같은 꼭짓점에 옮겨 보세요.')
                if side not in {'upper', 'lower'} or rays and side not in rays.values():
                    return _wrong(index, 'ray_side', '두 각의 반직선을 기준 선분의 같은 쪽에 그려 보세요.')
                rays[point] = side
            elif kind == 'arc':
                if (selected or arc_side or not expected_arc or action['center'] not in angles
                        or action['length'] not in lengths or lengths[action['length']] != lengths[expected_arc]):
                    return _wrong(index, 'radius', '끼인각 꼭짓점을 중심으로 남은 변의 길이를 반지름으로 사용해 보세요.')
                arc_side = expected_arc
            elif kind == 'intersection':
                rays_ready = len(rays) == len(angles)
                if (selected or not rays_ready or bool(expected_arc) != bool(arc_side)
                        or action['side'] not in rays.values()):
                    return _wrong(index, 'intersection', '옮긴 각의 반직선과 필요한 작도선이 만나는 점을 골라 보세요.')
                selected = True
            elif kind == 'join':
                point = action['from']
                if not selected or point not in endpoints or point in joins:
                    return _wrong(index, 'join', '고른 교점을 기준 선분의 두 끝점과 각각 이어 보세요.')
                joins.add(point)
        if len(joins) == 2:
            return _finish_drawing(payload, self.type_code, True)
        return True, False, 'drawing_partial', self.instruction

    def answer_help(self):
        if self.type_code == SAS_CONSTRUCTION:
            return '기준 선분을 그리고 끼인각을 옮겨요. 같은 꼭짓점에서 남은 변의 길이로 원을 그려요. 반직선과 원의 교점을 두 끝점과 이어요.'
        return '주어진 변을 그리고 양 끝에 각을 같은 쪽으로 옮겨요. 두 반직선의 교점을 새 꼭짓점으로 잡고 기준 선분의 두 끝점과 이어요.'

    def matches_stored(self, answer):
        return False


def _read_sides(raw):
    lengths = {}
    units = set()
    for side in re.split(r',|과|와|및', raw):
        parts = re.fullmatch(_SIDE, side) or _SINGLE_SIDE.fullmatch(side)
        if parts is None:
            return None
        label, number, unit = parts.groups()
        if len(label) == 2 and len(set(label)) != 2:
            return None
        name = _side_name(label)
        if name in lengths or not 1 <= (value := int(number)) <= 50:
            return None
        lengths[name] = value
        units.add(unit)
    return lengths if len(units) == 1 else None


def _read_given_angle(statement, text):
    ending = _TASK_END.search(statement)
    if ending is None or ending.end() != len(statement):
        return None
    givens = statement[:ending.start()]
    if match := _SAS.fullmatch(givens):
        lengths = _read_sides(match[1])
        if lengths and len(lengths) == 2:
            common, = set.intersection(*(set(_BASE_VERTICES[side]) for side in lengths))
            degrees = int(match[3])
            if match[2] in (None, common) and 0 < degrees < 180:
                return AngleConstruction(text, SAS_CONSTRUCTION, tuple(sorted(lengths.items())), ((common, degrees),))
    elif match := _ASA.fullmatch(givens):
        lengths = _read_sides(match[1])
        angles = {match[2]: int(match[3]), match[4]: int(match[5])}
        if (lengths and len(lengths) == 1 and set(angles) == set(_BASE_VERTICES[next(iter(lengths))])
                and min(angles.values()) > 0 and sum(angles.values()) < 180):
            return AngleConstruction(text, ASA_CONSTRUCTION, tuple(lengths.items()), tuple(sorted(angles.items())))
    return None


def read_triangle_construction(text):
    if not isinstance(text, str) or len(text) > MAX_TEXT or '작도' not in text:
        return None
    statement = compact(text).replace('$', '').strip('.。?!')
    statement, explanations = _REASON_ASK.subn('', statement)
    match = _STATEMENT.fullmatch(statement)
    if match is None:
        return _read_given_angle(statement, text)
    lengths = _read_sides(match[1])
    if not lengths or len(lengths) != 3:
        return None
    shortest, middle, longest = sorted(lengths.values())
    if shortest + middle <= longest:
        return None
    return TriangleConstruction(text, TRIANGLE_CONSTRUCTION, tuple(lengths[name] for name in 'abc'), bool(explanations))


def _photo_givens(conditions):
    sides, angles = [], []
    for condition in conditions:
        if re.fullmatch(_SIDE, condition):
            sides.append(condition)
        elif _PHOTO_ANGLE.fullmatch(condition):
            angles.append(condition)
        else:
            return None
    lengths = ','.join(sides)
    if len(sides) == 3 and not angles:
        return f'세 변의 길이가 {lengths}'
    if len(sides) == 2 and len(angles) == 1:
        return f'두 변의 길이가 {lengths}이고 끼인각 {angles[0]}'
    if len(sides) == 1 and len(angles) == 2:
        return f'한 변의 길이가 {lengths}이고 {angles[0]}, {angles[1]}'
    return None


def prepare_triangle_construction_photo(body, confirmed_notes):
    """Use confirmed photo givens to complete a separate construction prompt."""
    if '작도' not in body:
        return None, None
    direct = read_triangle_construction(body)
    statement = compact(body).replace('$', '').strip('.。?!')
    statement, explanations = _REASON_ASK.subn('', statement)
    task = _PHOTO_TASK.fullmatch(statement)
    if not task and not direct:
        return None, None
    forms, values = [], []
    for line in confirmed_notes.splitlines():
        conditions = re.sub(r'^작도조건[:=]', '', compact(line).replace('$', '').strip('.。?!'))
        if conditions.startswith(('세변', '두변', '한변')):
            forms.append(conditions)
        elif re.match(r'(?:[ABC]{2}|[abc]|∠[ABC])=', conditions):
            values.extend(conditions.split(','))
    if values:
        if (givens := _photo_givens(values)) is None:
            return None, _PHOTO_CONFIRM
        forms.append(givens)
    evidence = None
    for form in forms:
        target = f'{form}인 삼각형 ABC를 자와 컴퍼스로 작도하여라.'
        if explanations or isinstance(direct, TriangleConstruction) and direct.explanation:
            target += ' 작도 과정을 설명하여라.'
        checked = read_triangle_construction(target)
        if checked is None or evidence and checked.drawing != evidence.drawing:
            return None, _PHOTO_CONFIRM
        evidence = checked
    if direct and evidence and (direct.type_code != evidence.type_code or direct.drawing != evidence.drawing):
        return None, _PHOTO_CONFIRM
    if prepared := direct or evidence:
        return prepared, None
    return None, _PHOTO_CONFIRM


def matches_triangle_construction_answer(problem, answer):
    return isinstance(problem, (TriangleConstruction, AngleConstruction)) and matches_graph_drawing_answer(problem, answer)

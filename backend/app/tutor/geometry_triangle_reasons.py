"""Check short geometry proofs about an isosceles bisector and right triangles."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .geometry_exact import compact, expression, value, work_text

ISOSCELES_BISECTOR = '8206002'
RIGHT_TRIANGLE_CONGRUENCE = '8206009'
ISOSCELES_HINT = '꼭지각의 이등분선 양쪽 삼각형에서 같은 두 변과 끼인각을 확인해 보세요.'
RIGHT_CONGRUENCE_HINT = '두 직각의 맞은편에서 빗변을 찾고, 같다고 확인된 직각변이나 예각을 짝지어 보세요.'
_ANSWER = re.compile(r'^(?:(?:정답|답|따라서|그러므로|∴)(?:은|는)?[:=：]?)+')
_ANGLE = re.compile(r'∠([A-Z](?:[A-Z]{2})?)')
_SEGMENT = re.compile(r'[A-Z]{2}')
_PAIR = re.compile(r'△([A-Z]{3})(?:와|과|,|≡|=)△([A-Z]{3})')
_CONFIRM_ISOSCELES = '원본에서 이등분선이 밑변과 어디서 만나는지와 표시된 변·각을 확인해 주세요.'
_CONFIRM_RIGHT = '원본에서 두 직각의 위치와 같은 빗변·변·예각의 표시를 확인해 주세요.'
_UNSURE = re.compile(r'모르|추정|않|아니|불확실|또는|혹은|인지')
_NUM = r'\d{1,4}(?:\.\d{1,3})?'


def _segment(text):
    return ''.join(sorted(text))


def _angle(text):
    return text if len(text) != 3 else min(text, text[::-1])


def _read(text):
    return (compact(text).replace('\\equiv', '≡').replace('\\cong', '≡').replace('\\bot', '⊥')
            .replace('\\perp', '⊥').rstrip('.。?!\\'))


def _finish(text):
    return _ANSWER.sub('', work_text(text)).removesuffix('입니다').removesuffix('이다')


def _equivalent_pair(found, expected, normalize=lambda item: item):
    return {normalize(item) for item in found} == {normalize(item) for item in expected}


def _help(verification, fallback):
    return next((step['reason'] for step in verification['steps']
                 if step['step_id'] == verification['first_error_step_id']), fallback)


def _number_at(text, label):
    clues = set(re.findall(rf'{re.escape(label)}=({_NUM})(?:cm|㎝|°)?(?![0-9.^*/+-])', text))
    if len(clues) > 1:
        raise ValueError('Conflicting verified measurements')
    return Fraction(next(iter(clues))) if clues else None


@dataclass(frozen=True)
class IsoscelesBisector:
    labels: tuple
    goal: str
    given: tuple = ()

    type_code = ISOSCELES_BISECTOR
    instruction = ISOSCELES_HINT
    unreadable_step = '그림에서 같은 변·각이나 합동인 두 삼각형을 적고, 물음에 맞는 관계를 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.goal, self.given

    @property
    def result(self):
        values = dict(self.given)
        if self.goal == 'half':
            return values['half']
        if self.goal == 'base_angle':
            return 90 - values['angle']
        if self.goal == 'height':
            return 4 * values['area'] / values['base']
        return Fraction(90) if self.goal == 'right' else None

    def is_work(self, text):
        return bool(re.search(r'[A-Z0-9]|수직|이등분|공통|합동', text))

    def _target_labels(self):
        a, b, c, d = self.labels
        return {'half': (b + d, d + b), 'base_angle': ('∠' + _angle(a + c + b), '∠' + c),
                'height': (a + d, d + a), 'right': ('∠' + _angle(a + d + b), '∠' + _angle(a + d + c))}.get(self.goal, ())

    def _facts(self, left, right, resolved):
        a, b, c, d = self.labels
        if _SEGMENT.fullmatch(left) and _SEGMENT.fullmatch(right):
            if _equivalent_pair((left, right), (a + b, a + c), _segment):
                return True
            if _equivalent_pair((left, right), (b + d, c + d), _segment):
                resolved.add('bisector_midpoint')
                return True
            return _segment(left) == _segment(right) == _segment(a + d)
        if left.startswith('∠') and right.startswith('∠'):
            if _equivalent_pair((left[1:], right[1:]), (b + a + d, c + a + d), _angle):
                return True
            if _equivalent_pair((left[1:], right[1:]), (a + d + b, a + d + c), _angle):
                resolved.add('bisector_equal_angles')
                return True
        return False

    def _proof(self, work, resolved):
        a, b, c, d = self.labels
        tris = (a + b + d, a + c + d)
        if (match := _PAIR.fullmatch(work.removesuffix('(SAS합동)').removesuffix('(SAS)').removesuffix('SAS합동'))):
            if not _matching_triangles(match.groups(), tris):
                return False
            resolved.add('bisector_congruence')
            return True
        if work in (f'{a+d}는공통', f'{a+d}가공통', f'{a+d}는공통변', f'{a+d}는공통변이다'):
            return True
        if work in (f'{a+d}는{b+c}를수직이등분한다', f'{a+d}가{b+c}를수직이등분한다',
                    f'{a+d}는밑변{b+c}를수직이등분한다', f'{a+d}는{b+c}의수직이등분선'):
            resolved.update(('bisector_midpoint', 'bisector_perpendicular'))
            return True
        if '⊥' in work:
            if not _equivalent_pair(work.split('⊥'), (a + d, b + c), _segment):
                return False
            resolved.add('bisector_perpendicular')
            return True
        if '=' not in work:
            return None
        sides = work.split('=')
        if all(_ANGLE.fullmatch(side) or _SEGMENT.fullmatch(side) for side in sides):
            return all(self._facts(left, right, resolved) for left, right in zip(sides, sides[1:]))
        angles = ('∠' + _angle(a + d + b), '∠' + _angle(a + d + c))
        if len(sides) == 2 and (frozenset(sides[0].split('+')) == frozenset(angles) or
                               frozenset(sides[1].split('+')) == frozenset(angles)):
            return any(side.removesuffix('°') == '180' for side in sides)
        return None

    def _numeric(self, work, resolved):
        a, b, c, d = self.labels
        parts = work.split('=')
        target = self.result
        directions = self._target_labels()
        values = dict(self.given)
        symbols = {}
        if 'angle' in values:
            symbols.update({f'∠{_angle(b+a+d)}': value(str(values['angle'])), f'∠{_angle(c+a+d)}': value(str(values['angle'])),
                            f'∠{_angle(a+d+c)}': value('90'), f'∠{_angle(a+d+b)}': value('90')})
        if 'half' in values:
            symbols[c + d] = value(str(values['half']))
        if 'base' in values:
            symbols.update({b + c: value(str(values['base'])), b + d: value(str(values['base'] / 2)),
                            c + d: value(str(values['base'] / 2))})
        if 'base' in values and len(parts) >= 2 and parts[0] in (b + d, c + d):
            if all(expression(part, symbols)[0] == symbols[b + d] for part in parts[1:]):
                resolved.add('bisector_midpoint')
                return True, False
            return False, False
        if self.goal == 'height' and '=' in work and any(a + d in part and part != a + d for part in parts):
            symbols[a + d] = value(str(target))
            checked = [expression(part, symbols)[0] for part in parts]
            if all(number == value(str(values['area'])) for number in checked):
                resolved.add('bisector_area_equation')
                return True, False
            return False, False
        claims = [part for part in parts if part not in directions]
        if not claims:
            return None
        if target is None or any(part.startswith(('△', '∠')) and part not in symbols for part in claims):
            return None
        expected = value(str(target))
        if self.goal in {'half', 'height'} and any(re.search(r'(?:°|도|mm|mm\^2|cm\^2|m\^2|(?<!c)m)(?:$|[=+*/)])', part) for part in claims):
            return False, False
        if self.goal in {'right', 'base_angle'} and any(re.search(r'(?:cm|mm|m)(?:$|[=+*/])', part) for part in claims):
            return False, False
        checks = [expression(part, symbols) for part in claims]
        if any(number != expected for number, _ in checks):
            return False, False
        if any(references for _, references in checks):
            resolved.add('bisector_calculation')
        return True, True

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = re.sub(r'∠([A-Z]{3})', lambda match: '∠' + _angle(match[1]), _finish(text))
        # Right angle and length submissions also share the exact arithmetic path.
        proof = self._proof(work, resolved)
        if proof is False:
            return False, False, 'isosceles_relation_wrong', '꼭지각의 이등분선 양쪽에서 실제로 대응하는 변이나 각을 확인해 보세요.'
        if proof is True:
            complete = self.goal == 'proof' and {'bisector_congruence', 'bisector_midpoint', 'bisector_perpendicular'} <= resolved
            return True, complete, 'isosceles_reason', '합동과 대응 관계를 연결했어요.'
        if (outcome := self._numeric(work, resolved)) is None:
            raise ValueError('Expected an isosceles bisector proof')
        correct, complete = outcome
        if not correct:
            return False, False, 'isosceles_value_wrong', '수직이등분선이 만드는 두 각과 밑변의 절반을 다시 확인해 보세요.'
        evidence = {'right': {'bisector_congruence', 'bisector_equal_angles', 'bisector_perpendicular'},
                    'half': {'bisector_congruence', 'bisector_midpoint', 'bisector_calculation'},
                    'base_angle': {'bisector_congruence', 'bisector_perpendicular', 'bisector_calculation'},
                    'height': {'bisector_congruence', 'bisector_midpoint', 'bisector_area_equation'}}
        if require_reasoning and not (resolved & evidence[self.goal]):
            return True, False, 'isosceles_reasoning_required', '꼭지각의 이등분선이 밑변을 어떻게 나누는지 설명을 한 줄 적어 주세요.'
        return True, complete, 'isosceles_complete' if complete else 'isosceles_reason', '근거와 결과를 확인했어요.'

    def help(self, verification, action):
        if action == 'answer':
            base = '두 삼각형은 SAS 합동이에요. 밑변의 두 부분이 같고 이등분선은 밑변과 수직이에요.'
            return base if self.result is None else f'{base} 따라서 결과는 {self.result}예요.'
        return _help(verification, ISOSCELES_HINT)


def prepare_isosceles(target, notes=''):
    body, observed = _read(target), _read(notes)
    if not (shape := re.search(r'(?:이등변삼각형|△)([A-Z]{3})', body)):
        return None, None
    a, b, c = shape[1]
    if len(set(shape[1])) != 3 or _UNSURE.search(observed):
        return None, None
    claim = body + ',' + observed
    if not re.search(rf'{a+b}={a+c}|{a+c}={a+b}', claim):
        return None, None
    try:
        equal_side_measures = _number_at(claim, a + b), _number_at(claim, a + c)
    except ValueError:
        return None, _CONFIRM_ISOSCELES
    if None not in equal_side_measures and equal_side_measures[0] != equal_side_measures[1]:
        return None, _CONFIRM_ISOSCELES
    bisector = re.search(rf'{a}([A-Z])(?:는|가)(?:꼭지각)?(?:∠|각)?{a}의이등분선', claim)
    if not bisector:
        bisector = re.search(rf'∠{b+a}([A-Z])=∠{c+a}\1', claim)
    if not bisector or bisector[1] in shape[1]:
        return None, None
    d = bisector[1]
    if not re.search(rf'(?:점)?{d}(?:가|는)(?:변|밑변)?{b+c}위에있|이등분선{a+d}이(?:변|밑변)?{b+c}와만나는점', claim):
        return None, _CONFIRM_ISOSCELES
    goals = [goal for goal, pattern in (
        ('proof', rf'{a+d}가{b+c}를수직이등분'),
        ('right', rf'∠{a+d+b}의크기'),
        ('half', rf'{b+d}의길이'),
        ('base_angle', rf'∠{a+c+b}의크기'),
        ('height', rf'{a+d}의길이'),
    ) if re.search(pattern, body)]
    if len(goals) != 1:
        return None, None
    goal = goals[0]
    measures = {'half': (('half', c + d),), 'base_angle': (('angle', f'∠{b+a+d}'),),
                'height': (('base', b + c), ('area', f'△{a+b+d}의넓이'))}
    try:
        data = tuple((name, _number_at(claim, label)) for name, label in measures.get(goal, ()))
    except ValueError:
        return None, _CONFIRM_ISOSCELES
    if any(number is None or number <= 0 or label == 'angle' and number >= 90 for label, number in data):
        return None, _CONFIRM_ISOSCELES
    return IsoscelesBisector((a, b, c, d), goal, data), None


def _matching_triangles(pair, expected):
    first, second = pair
    left, right = expected
    if set(first) == set(right):
        first, second = second, first
    return len(set(first)) == len(set(second)) == 3 and set(zip(first, second)) == set(zip(left, right))


@dataclass(frozen=True)
class RightCongruence:
    shapes: tuple
    right: tuple
    equal_hypotenuse: tuple
    given: tuple
    criterion: str
    derived_angles: tuple = ()
    given_angle_size: Fraction | None = None

    type_code = RIGHT_TRIANGLE_CONGRUENCE
    instruction = RIGHT_CONGRUENCE_HINT
    unreadable_step = '직각의 위치와 서로 같은 변·각을 적고 사용할 합동 조건을 알려 주세요.'

    @property
    def key(self):
        return self.type_code, self.criterion, self.criterion in {'ASA', 'SAS'}

    def is_work(self, text):
        return bool(re.search(r'[A-Z0-9]|합동|빗변|예각|직각|이등변|각', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _finish(text)
        label = work.upper().removesuffix('합동')
        if self.criterion == 'none':
            return self._check_insufficient(work, resolved, require_reasoning)
        if pair := _PAIR.match(work):
            if not _matching_triangles(pair.groups(), self.shapes):
                return self._wrong()
            label = work[pair.end():].strip('()').upper().removesuffix('합동')
            if not label:
                return True, False, 'right_congruence_order', '두 삼각형의 대응 순서를 확인했어요. 어떤 합동 조건인지 적어 주세요.'
        if label in {'RHS', 'RHA', 'ASA', 'SAS', 'SSS', 'AAS', 'AAA'}:
            if label != self.criterion:
                return self._wrong()
            evidence = (('right_derived',) if self.criterion in {'ASA', 'SAS'} else ()) + ('right_hypotenuse', 'right_given')
            if require_reasoning and not set(evidence) <= resolved:
                return True, False, 'right_congruence_reasoning_required', '같은 빗변과 변·각을 각각 적어 이유를 보여 주세요.'
            return True, True, 'right_congruence_complete', '대응하는 조건과 합동 기준을 확인했어요.'
        if self.criterion == 'SAS' and work in ('포갠삼각형은이등변삼각형', '포갠삼각형은이등변삼각형이다', '△ABE는이등변삼각형'):
            resolved.add('right_isosceles')
            return True, False, 'right_congruence_reason', '포개어 만든 이등변삼각형을 확인했어요.'
        terms = work.split('=')
        if len(terms) < 2:
            raise ValueError('Expected angle or side equality')
        segment_terms = tuple(part for part in terms if _SEGMENT.fullmatch(part))
        angle_terms = tuple(_angle(part[1:]) for part in terms if _ANGLE.fullmatch(part))
        other_terms = [part for part in terms if not _ANGLE.fullmatch(part)]
        if len(segment_terms) == len(terms) and _equivalent_pair(segment_terms, self.equal_hypotenuse, _segment):
            resolved.add('right_hypotenuse')
        elif ((len(segment_terms) == len(terms) and _equivalent_pair(segment_terms, self.given, _segment))
              or (set(angle_terms) == set(self.given) and self._valid_angle_sizes(other_terms, self.given_angle_size))):
            resolved.add('right_given')
        elif (self.derived_angles and set(angle_terms) == set(self.derived_angles)
              and self._valid_angle_sizes(other_terms, 90 - self.given_angle_size if self.given_angle_size is not None else None)):
            if self.criterion == 'SAS' and 'right_isosceles' not in resolved:
                return True, False, 'right_congruence_reasoning_required', '빗변을 이용해 포갠 삼각형에서 어떤 성질이 성립하는지 먼저 적어 주세요.'
            resolved.add('right_derived')
        elif len(angle_terms) >= 1 and set(angle_terms) <= set(self.right) and '90' in [p.removesuffix('°') for p in terms]:
            if any(part.removesuffix('°') != '90' for part in terms if not part.startswith('∠')):
                return self._wrong()
        else:
            return self._wrong()
        return True, False, 'right_congruence_reason', '그림에서 같은 대응 조건을 확인했어요.'

    @staticmethod
    def _valid_angle_sizes(terms, expected):
        return not terms or (expected is not None and all(re.fullmatch(_NUM, term.removesuffix('°'))
                                                         and Fraction(term.removesuffix('°')) == expected for term in terms))

    @staticmethod
    def _wrong():
        return False, False, 'right_congruence_wrong', '두 직각의 맞은편 변을 찾아 같은 빗변과 다른 조건을 구분해 보세요.'

    def _check_insufficient(self, work, resolved, require_reasoning):
        if re.search(r'(?:변|빗변)의?길이는?(?:서로|각각)?다를수있|크기가다른닮은삼각형', work):
            resolved.add('right_sizes_differ')
            return True, False, 'right_congruence_reason', '각만 같아도 크기는 달라질 수 있어요.'
        if work in ('합동이아니다', '합동이아님', '합동이라고할수없다', '합동인지알수없다', '합동을보장하지않는다'):
            if require_reasoning and 'right_sizes_differ' not in resolved:
                return True, False, 'right_congruence_reasoning_required', '각이 같은 경우에도 변의 길이가 어떤지 설명해 주세요.'
            return True, True, 'right_congruence_complete', '각만 같은 경우의 합동 여부를 확인했어요.'
        return self._wrong()

    def help(self, verification, action):
        if action == 'answer':
            if self.criterion == 'none':
                return '예각의 크기가 같아도 대응하는 변의 길이는 다를 수 있으므로 합동을 보장하지 않아요.'
            return f'두 직각삼각형의 대응 관계를 확인하면 {self.criterion} 합동이에요.'
        return _help(verification, RIGHT_CONGRUENCE_HINT)


def prepare_right_congruence(target, notes=''):
    body, observed = _read(target), _read(notes)
    right_prompt = ('직각삼각형' in body or '90°' in body or '직각삼각형' in observed)
    if not right_prompt or '합동' not in body or '아닌것은' in body:
        return None, None
    if re.search(r'두예각의크기가각각같은두직각삼각형', body) and ('합동인지판단' in body or '합동이되는지' in body):
        return RightCongruence((), (), (), (), 'none'), None
    criterion_words = ('직각삼각형의합동조건', '사용된합동조건', 'ASA합동으로', 'SAS합동으로', '직각삼각형은합동')
    if not any(cue in body for cue in criterion_words):
        return None, None
    if len(shapes := tuple(dict.fromkeys(re.findall(r'△([A-Z]{3})', body)))) != 2:
        return None, None
    if _UNSURE.search(observed):
        return None, _CONFIRM_RIGHT
    left, right = shapes
    if len(set(left + right)) != 6:
        return None, None
    claim = body + ',' + observed
    right_angles = set(re.findall(r'(?<=∠)[A-Z](?==90°|=∠[A-Z]=90°)', claim))
    if len(right_angles) != 2 or not any(first in right_angles and second in right_angles for first, second in zip(left, right)):
        return None, _CONFIRM_RIGHT
    acute = tuple((first, second) for first, second in zip(left, right) if first not in right_angles)
    hyp = ''.join(a for a, _ in acute), ''.join(b for _, b in acute)
    equals = [{_segment(a), _segment(b)} for a, b in re.findall(r'([A-Z]{2})=([A-Z]{2})', claim)]
    angle_equals = [{a, b} for a, b in re.findall(r'∠([A-Z])=∠([A-Z])', claim)]
    if set(map(_segment, hyp)) not in equals:
        return None, _CONFIRM_RIGHT
    try:
        hypotenuse_lengths = tuple(_number_at(claim, name) for name in hyp)
    except ValueError:
        return None, _CONFIRM_RIGHT
    if None not in hypotenuse_lengths and hypotenuse_lengths[0] != hypotenuse_lengths[1]:
        return None, _CONFIRM_RIGHT
    legs = ((_segment(left.replace(first, '')), _segment(right.replace(second, ''))) for first, second in acute)
    leg = next((pair for pair in legs if set(pair) in equals), None)
    angles = next((pair for pair in acute if set(pair) in angle_equals), None)
    size = (next((Fraction(number) for first, second, number in re.findall(rf'∠([A-Z])=∠([A-Z])=({_NUM})°', claim)
                  if {first, second} == set(angles)), None) if angles else None)
    if size is not None and not 0 < size < 90:
        return None, _CONFIRM_RIGHT
    if 'ASA합동으로' in body and angles:
        derived = next(pair for pair in acute if pair != angles)
        result = RightCongruence(shapes, tuple(sorted(right_angles)), hyp, angles, 'ASA', derived, size)
    elif 'SAS합동으로' in body and leg and '포개' in body:
        derived = next(pair for pair in acute if pair[0] in leg[0])
        result = RightCongruence(shapes, tuple(sorted(right_angles)), hyp, leg, 'SAS', derived)
    elif leg and not angles:
        result = RightCongruence(shapes, tuple(sorted(right_angles)), hyp, leg, 'RHS')
    elif angles and not leg:
        result = RightCongruence(shapes, tuple(sorted(right_angles)), hyp, angles, 'RHA', given_angle_size=size)
    else:
        return None, _CONFIRM_RIGHT
    return result, None

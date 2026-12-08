"""Verify a solid of revolution from its confirmed profile and axis."""

from dataclasses import dataclass
import re

from .geometry_triangles import _compact, _side
from .step_verifier import _ExpressionIssue


ROTATION_SOLID = '7207020'
ROTATION_SOLID_HINT = '평면도형의 모양과 회전축이 어느 변이나 지름과 겹치는지 확인해 보세요.'
_CONFIRM = '원본에서 평면도형의 모양, 회전축이 겹치는 변이나 지름, 직각 표시를 확인해 주세요.'
_ROTATION = re.compile(r'회전축|[1한]회전|한바퀴(?:돌|회전)')
_NAME_REQUEST = re.compile(r'(?:생기는|만들어지는)(?:입체도형|회전체)(?:의이름)?(?:이|은|는|을|를)?'
                           r'(?:무엇|어떤|구하|써|말하)')
_AXIS_REQUEST = re.compile(r'회전축(?:으로|으로해야할|으로할|으로삼을)(?:해야할|할)?변(?:을|은|이)?(?:구하|써|말하|무엇)')
_PROFILE = re.compile(r'(직각삼각형|직사각형|정사각형|직각사다리꼴|사다리꼴|반원)([A-Z]{3,4})?')
_SOLID = re.compile(r'원뿔대|원기둥|원뿔|반구')
_SPHERE = re.compile(r'(?:^|[:=,]|돌리면|회전하면|시키면|돌려|회전체는|입체도형은)구(?=$|이다|입니다|가|이|[.,])')
_RIGHT = re.compile(r'∠([A-Z])(?:의크기)?(?:=|가|는|은|이)90(?:°|도)(?![0-9])')
_EDGE_AXIS = re.compile(
    r'회전축(?:인)?(?:직선)?[a-z]?(?:은|는|이|가|=)(?:평면도형의)?(?:변|선분)?([A-Z]{2})(?![A-Z])'
    r'|(?:변|선분)([A-Z]{2})(?![A-Z])(?:을|를)(?:회전축|축)(?:으로|삼아)'
)
_DIAMETER_AXIS = re.compile(r'회전축(?:인)?(?:직선)?[a-z]?(?:은|는|이|가|=)지름([A-Z]{2})(?![A-Z])'
                            r'|(?<!반)지름([A-Z]{2})(?![A-Z])(?:을|를)(?:회전축|축)(?:으로|삼아)')
_ROLE_AXIS = {
    'side': r'(?:한)?변(?:의연장선)?(?:을|이|과|와)?(?:회전축|축)'
            r'|(?:회전축|축)(?:은|이|이되는)?(?:직사각형의|정사각형의)?(?:한)?변',
    'leg': r'(?:직각변|직각을(?:이루는|끼는|낀)(?:두변중)?(?:한)?변)(?:을|이|과|와)?(?:회전축|축)'
           r'|(?:회전축|축)(?:은|이|이되는)?직각변',
    'diameter': r'(?<!반)지름(?:[A-Z]{2})?(?:을|이|과|와)?(?:회전축|축)|(?:회전축|축)(?:은|이|이되는)?(?:반원의)?지름',
    'perpendicular': r'(?:두)?밑변(?:에|과)수직(?:인|으로만나는)변(?:을|이|과|와)?(?:회전축|축)'
                     r'|(?:회전축|축)(?:은|이|이되는)?(?:두)?밑변에수직인변',
}
_UNCERTAIN = re.compile(r'아니|아닌|아닙|아님|인지는|인지확인|일(?:수도|지도|까)|인것같|추정|보인다|또는|혹은')
_UNSUPPORTED_AXIS = re.compile(r'빗변|대각선|중선|바깥|떨어진|모서리|두바퀴|반바퀴|180°|축을바꾸'
                               r'|반지름(?:[A-Z]{2})?(?:을|를|이|과|와)?(?:회전축|축)')
_RULES = {
    '직사각형': ('원기둥', 'side', '한 변'),
    '반원': ('구', 'diameter', '지름'),
    '직각삼각형': ('원뿔', 'leg', '직각을 이루는 변'),
    '사다리꼴': ('원뿔대', 'perpendicular', '두 밑변에 수직인 변'),
}


def _profile_name(profile):
    return {'정사각형': '직사각형', '직각사다리꼴': '사다리꼴'}.get(profile, profile)


def _solid_names(text):
    names = set(_SOLID.findall(text))
    if _SPHERE.search(text):
        names.add('구')
    return names


def _axes_on_profile(profile, vertices, rights):
    if not vertices or len(set(vertices)) != len(vertices):
        return None
    edges = {_side(vertices[i - 1], vertex) for i, vertex in enumerate(vertices)}
    if profile == '직사각형' and len(vertices) == 4:
        return edges
    if profile == '직각삼각형' and len(vertices) == 3 and len(rights) == 1 and rights <= set(vertices):
        return {edge for edge in edges if rights.intersection(edge)}
    if profile == '사다리꼴' and len(vertices) == 4 and len(rights) == 2:
        edge = _side(*sorted(rights))
        if edge in edges:
            return {edge}
    return None


@dataclass(frozen=True)
class RotationProblem:
    profile: str
    solid: str
    role: str
    axis: str
    asks_axis: bool

    type_code = ROTATION_SOLID
    instruction = ROTATION_SOLID_HINT
    unreadable_step = '회전축이 되는 변이나 지름과 생기는 입체도형을 연결해 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.profile, self.role, self.asks_axis

    @property
    def answer(self):
        return self.axis if self.asks_axis else self.solid

    def is_work(self, text):
        return bool(_solid_names(_compact(text)) or re.search(r'축|직각|지름|[A-Z]{2}', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = re.sub(r'^(?:정답|답|따라서|∴)[:=]?', '', _compact(text)).rstrip('?。')
        work = re.sub(r'(?:이다|입니다|이된다|가된다|이다고쓴다|가생긴다|이생긴다|를만든다|을만든다)$', '', work)
        if _UNCERTAIN.search(work) or _UNSUPPORTED_AXIS.search(work):
            return False, False, 'rotation_wrong_axis', self.instruction
        if {_profile_name(shape) for shape, _ in _PROFILE.findall(work)} - {self.profile}:
            return False, False, 'rotation_wrong_profile', self.instruction
        solid_names = _solid_names(work)
        if solid_names - {self.solid}:
            return False, False, 'rotation_wrong_shape', self.instruction
        named_axes = {_side(*(a or b)) for pattern in (_EDGE_AXIS, _DIAMETER_AXIS) for a, b in pattern.findall(work)}
        if named_axes and (not self.axis or named_axes != {self.axis}):
            return False, False, 'rotation_wrong_axis', self.instruction
        roles = {role for role, pattern in _ROLE_AXIS.items() if re.search(pattern, work)}
        if self.role in {'leg', 'perpendicular'} and (self.role in roles or named_axes):
            roles.discard('side')
        if roles - {self.role}:
            return False, False, 'rotation_wrong_axis', self.instruction
        if (solid_names == {self.solid} and (self.role in roles or named_axes)):
            resolved.add('rotation_evidence')
        if self.asks_axis:
            bare_axis = re.fullmatch(r'(?:변|선분|직선)?([A-Z]{2})', work)
            if bare_axis and _side(*bare_axis[1]) != self.axis:
                return False, False, 'rotation_wrong_axis', self.instruction
            final = bool(bare_axis) or self.axis in named_axes
        else:
            final = self.solid in solid_names
        if not final:
            if not (roles or named_axes):
                return False, False, 'rotation_wrong_shape', self.instruction
            return True, False, 'rotation_axis_step', self.instruction
        if require_reasoning and 'rotation_evidence' not in resolved:
            return True, False, 'rotation_reasoning_required', self.unreadable_step
        return True, True, 'rotation_complete', '회전축과 만들어지는 도형의 관계가 맞아요.'

    def help(self, verification, action):
        label = _RULES[self.profile][2]
        if action == 'answer':
            return f'{self.profile}의 {label}을 축으로 돌리면 {self.solid}이 생겨요. 답은 {self.answer}예요.'
        return self.instruction


def prepare_rotation(body, notes=''):
    if not any(word in body for word in ('회전', '돌리', '한 바퀴')):
        return None, None
    try:
        question, confirmed = _compact(body), _compact(notes)
        if not _ROTATION.search(question):
            return None, None
        asks_axis = bool(_AXIS_REQUEST.search(question))
        if not asks_axis and not _NAME_REQUEST.search(question):
            return None, None
        raw = f'{question}.{confirmed}'
        if _UNCERTAIN.search(raw) or _UNSUPPORTED_AXIS.search(raw):
            return None, _CONFIRM
        profiles = {(_profile_name(shape), vertices) for shape, vertices in _PROFILE.findall(raw)}
        if len({shape for shape, _ in profiles}) != 1:
            return None, _CONFIRM
        profile = next(iter(profiles))[0]
        names = {vertices for _, vertices in profiles if vertices}
        rights = set(_RIGHT.findall(raw))
        axes = {_side(*(a or b)) for a, b in _EDGE_AXIS.findall(raw)}
        diameter_axes = {_side(*(a or b)) for a, b in _DIAMETER_AXIS.findall(raw)}
        if len(axes | diameter_axes) > 1 or len(names) > 1 or diameter_axes and profile != '반원':
            return None, _CONFIRM
        solid, role, _ = _RULES[profile]
        vertices = next(iter(names), '')
        options = _axes_on_profile(profile, vertices, rights)
        if asks_axis:
            if profile != '사다리꼴' or _solid_names(question) != {solid} or not options:
                return None, _CONFIRM
            axis, = options
            if axes and axes != {axis}:
                return None, _CONFIRM
        elif diameter_axes:
            axis, = diameter_axes
            if vertices and not set(axis) <= set(vertices):
                return None, _CONFIRM
        elif axes:
            axis, = axes
            if not options or axis not in options:
                return None, _CONFIRM
        elif re.search(_ROLE_AXIS[role], raw):
            axis = ''
        else:
            return None, _CONFIRM
        return RotationProblem(profile, solid, role, axis, asks_axis), None
    except (ValueError, _ExpressionIssue):
        return None, _CONFIRM


def matches_catalog_answer(problem, answer):
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ValueError, _ExpressionIssue):
        return False

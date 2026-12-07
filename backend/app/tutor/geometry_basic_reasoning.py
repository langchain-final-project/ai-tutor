"""Check foundational geometry conclusions with the reasons that support them."""

from dataclasses import dataclass
import re

from .geometry_exact import compact


REVOLUTION_SECTION = '7207022'
CIRCUMCENTER_LOCATION = '8206014'
INCENTER_DISTANCE = '8206022'
SECTION_HINT = '자르는 평면이 회전축에 수직인지, 회전축을 포함하는지부터 확인해 보세요.'
CIRCUMCENTER_HINT = '가장 큰 내각으로 삼각형의 종류를 판별하고 외심의 위치를 연결해 보세요.'
INCENTER_HINT = '내심이 어떤 선들의 교점인지, 그 선 위의 점에서 각의 두 변까지 거리가 어떤지 확인해 보세요.'
_INCENTER_CONFIRMATION = '문제에서 묻는 점이 어느 삼각형의 내심인지, 어떤 거리가 주어졌는지 원문에서 확인해 주세요.'
_UNCERTAIN = re.compile(r'인지확인|일수도|인것같|추정|아니라|아닌|않다면|모르')
_FINISH = r'(?:입니다|이다|이된다|가된다|에있다|에있어요|이다고쓴다|이같다|가같다|같다|같아요)?'
_INTRO = r'^(?:(?:정답|답|근거)(?:은|는)?[:=]?)'
_SECTION_SOLID = re.compile(r'원기둥|원뿔대|원뿔|(?<![도])구(?=[를의가,.]|는|$)|구모양')
_CUTS = {
    'normal': r'(?:회전)?축(?:과|에)(?:수직|직각)(?:인|인평면|인방향)?',
    'axial': r'(?:회전)?축(?:을|이)(?:포함|지나)(?:하는|는|하는평면|는평면)?',
}
_CUT_NEGATION = re.compile(
    r'(?:회전)?축(?:과|에|을|이)(?:(?:수직|직각|포함|지나)[^.,。?!]{0,18}(?:아니|아닌|아님|아닙|않|못)'
    r'|(?:안|못)(?:포함|지나|지난|만나|만난))'
)
_UNSUPPORTED_CUT = re.compile(r'꼭짓점만|꼭짓점을(?:지나|포함)|접(?:하는|하도록|한다)|비스듬히|축에서떨어져|회전축(?:과|에)평행')
_SECTION_SHAPES = {
    '원기둥': '직사각형', '원뿔': '이등변삼각형', '원뿔대': '등변사다리꼴', '구': '원',
}
_SECTION_DETAILS = {
    '원기둥': r'(?:두)?밑면의지름(?:과|및)두모선(?:이만난다|이경계를이룬다)?',
    '원뿔': r'밑면의지름(?:과|및)길이가같은두모선(?:이만난다|이경계를이룬다)?',
    '원뿔대': r'(?:두)?밑면의지름(?:과|및)길이가같은두모선(?:이만난다|이경계를이룬다)?',
    '구': r'(?:구의)?중심을지나는평면(?:으로자른다)?',
}
_CENTER_LOCATIONS = {
    '예각': ('삼각형의 내부', r'(?:삼각형(?:의)?)?(?:내부|안쪽|안)'),
    '직각': ('빗변의 중점', r'(?:빗변(?:의)?(?:중점|한가운데)|90°에마주보는변의중점)'),
    '둔각': ('삼각형의 외부', r'(?:삼각형(?:의)?)?(?:외부|바깥쪽|바깥|밖)'),
}
_TRIANGLE_LABELS = re.compile(r'(?:삼각형|△)([A-Z]{3})(?![A-Z])')
_TYPED_TRIANGLE = re.compile(r'(예각|직각|둔각)(?:삼각형|△)([A-Z]{3})?(?![A-Z])')
_ANGLES = re.compile(r'∠([A-Z]{3}|[A-Z])(?:=|의크기는)([1-9][0-9]{0,2})(?:°|도)(?![0-9])')
_BISECTOR_LAW = (r'(?:각의)?(?:이등분선|각이등분선)(?:위(?:의)?점|위에있는점)(?:은|에서|의)'
                 r'(?:(?:그)?각(?:을이루는|의))?(?:두변|양변)(?:(?:까지|에이르는)(?:의)?(?:수직)?거리'
                 r'|에내린수선(?:의길이)?)(?:가|는)?(?:서로)?같(?:다|아요)')
_IN_EQUIDISTANT = r'(?:내심(?:에서|은))?(?:삼각형의)?세변(?:까지|에이르는)(?:의)?(?:수직)?거리(?:가|는|는서로)?(?:서로)?같'
_CENTER_STATEMENT = re.compile(r'(?<![A-Z])(?:점)?([A-Z])(?:는|가|은|이)(?:(?:삼각형|△)([A-Z]{3})의)?(내심|외심|방심)')
_ASSERTION_END = r'(?=[.,;!。]|$)'
_CENTER_AFFIRMATION = re.compile(rf'(?:이다|입니다)?{_ASSERTION_END}|이고|이며|일때|일경우|이라면')
_INCENTER_UNCERTAIN = re.compile(r'내심(?:은|이)?(?:아니|아닌|아닐|아님|아닙|인지|일수도|인것같|인듯|로추정)')
_DISTANCE_FROM_POINT = re.compile(r'(?<![A-Z])(?:점)?([A-Z])(?:에서|가|은|는|와)(?:(?:삼각형|△)?([A-Z]{3})의)?세변')
_INCENTER_MEASUREMENT = re.compile(r'세변(?:중)?(?:다른)?(?:어느|한)변까지의거리가([1-9][0-9]?(?:\.[0-9])?)cm')
_MEASUREMENT_AFFIRMATION = re.compile(rf'(?:이다|입니다)?{_ASSERTION_END}|일때|인경우|이고|이며|이므로')


@dataclass(frozen=True)
class GeometryConceptReasoning:
    type_code: str
    givens: tuple
    instruction: str
    explanation: str
    evidence: tuple
    answer: str
    answer_pattern: str

    @property
    def key(self):
        return self.type_code, self.givens

    @property
    def unreadable_step(self):
        return '먼저 사용한 성질을 풀이 줄에 적고, 그 성질로 확인한 답을 적어 주세요.'

    def is_work(self, text):
        return bool(text.strip())

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = compact(text).replace('$', '').strip('.。?!')
        clues = []
        for part in re.split(r'(?<![0-9])\.|\.(?![0-9])|。|→|따라서|그러므로|이므로|으로자르면|∴', work):
            part = re.sub(_INTRO, '', part)
            if not part:
                continue
            if re.fullmatch(self.answer_pattern + _FINISH, part):
                clues.append('answer')
            elif match := next((name for name, pattern in self.evidence if re.fullmatch(pattern, part)), None):
                clues.append(match)
            else:
                return False, False, 'geometry_basic_wrong_reason', self.instruction
        if not clues:
            return False, False, 'geometry_basic_missing_step', self.unreadable_step
        resolved.update(clues)
        if 'answer' in resolved and all(name in resolved for name, _ in self.evidence):
            return True, True, 'geometry_basic_complete', '답과 사용한 도형의 성질을 모두 확인했어요.'
        message = self.instruction if 'answer' in resolved else self.unreadable_step
        return True, False, 'geometry_basic_reason_needed', message

    def help(self, verification, action):
        if action == 'answer':
            return f'{self.explanation} 답은 {self.answer}예요.'
        return self.instruction


def prepare_revolution_section(body, notes=''):
    text = compact(body)
    observed = text + '.' + compact(notes)
    if ('회전축' not in observed or not re.search(r'단면(?:의)?모양|단면(?:은|이)(?:무슨|무엇|어떤)', text)
            or re.search(r'단면(?:의)?(?:둘레|넓이|반지름|개수)|옆면|전개도|옳지않|틀린것', text)):
        return None, None
    solids = {solid.removesuffix('모양') for solid in _SECTION_SOLID.findall(observed)}
    cuts = {name for name, pattern in _CUTS.items() if re.search(pattern, observed)}
    if (len(solids) != 1 or len(cuts) != 1 or _UNCERTAIN.search(observed)
            or _CUT_NEGATION.search(observed) or _UNSUPPORTED_CUT.search(observed)):
        return None, SECTION_HINT
    solid, = solids
    cut, = cuts
    answer = '원' if cut == 'normal' else _SECTION_SHAPES[solid]
    description = '회전축에 수직인 평면' if cut == 'normal' else '회전축을 포함하는 평면'
    clue = rf'(?:자르는평면[:=])?(?:{_CUTS[cut]})(?:으로자른다|이다|이다고쓴다)?'
    if cut == 'axial':
        clue += rf'|{_SECTION_DETAILS[solid]}'
    variants = {'원': r'원(?:모양)?', '직사각형': r'직사각형', '이등변삼각형': r'이등변삼각형',
                '등변사다리꼴': r'(?:등변|이등변)사다리꼴'}
    return GeometryConceptReasoning(
        REVOLUTION_SECTION, (solid, cut), SECTION_HINT, f'{solid}을 {description}으로 잘라요.',
        (('cut', clue),), answer, rf'(?:단면(?:의모양)?(?::|=|은|이))?{variants[answer]}',
    ), None


def _circumcenter_angles(text, confirmed):
    observed = text + '.' + confirmed
    angles = [(label, int(value)) for label, value in _ANGLES.findall(observed)]
    candidates = {frozenset(label) for label in _TRIANGLE_LABELS.findall(text)}
    if not candidates:
        candidates = {frozenset(label) for label in _TRIANGLE_LABELS.findall(confirmed)}
    if not candidates:
        candidates = {frozenset(label) for label, _ in angles if len(label) == 3}
    if len(candidates) > 1 or any(len(vertices) != 3 for vertices in candidates):
        raise ValueError('Ambiguous triangle labels')
    vertices = next(iter(candidates), frozenset())
    numeric, accepted_labels = {}, {}
    for label, value in angles:
        vertex = label[len(label) // 2]
        if vertices and (vertex not in vertices or len(label) == 3 and set(label) != vertices):
            continue
        if vertex in numeric and numeric[vertex] != value:
            raise ValueError('Conflicting interior angles')
        numeric[vertex] = value
        accepted_labels.setdefault(vertex, {vertex}).add(label)
        if len(label) == 3:
            accepted_labels[vertex].add(label[::-1])
    if angles and (len(numeric) != 3 or sum(numeric.values()) != 180):
        raise ValueError('Need the three interior angles of the target triangle')
    shapes = {kind for kind, label in _TYPED_TRIANGLE.findall(observed)
              if not label or not vertices or set(label) == vertices}
    return numeric, accepted_labels, shapes


def prepare_circumcenter_location(body, notes=''):
    text = compact(body)
    if ('외심' not in text or not re.search(r'외심의위치|(?:외심|점[A-Z])(?:은|는|이)?(?:어디|어느위치|삼각형의내부)'
                                            r'|내부[,·/]?변위[,·/]?외부|안쪽인지바깥쪽인지', text)):
        return None, None
    confirmed = compact(notes)
    try:
        numeric, labels, shape_marks = _circumcenter_angles(text, confirmed)
    except ValueError:
        return None, CIRCUMCENTER_HINT
    if _UNCERTAIN.search(text + '.' + confirmed) or len(shape_marks) > 1:
        return None, CIRCUMCENTER_HINT
    if numeric:
        greatest = max(numeric.values())
        kind = '예각' if greatest < 90 else '직각' if greatest == 90 else '둔각'
        if shape_marks and shape_marks != {kind}:
            return None, CIRCUMCENTER_HINT
        maximum = '|'.join(label for vertex, value in numeric.items() if value == greatest
                           for label in sorted(labels[vertex]))
        clue = (rf'{kind}삼각형(?:이다)?|(?:가장큰(?:내)?각(?:은|이|[:=])|∠(?:{maximum})=)'
                rf'{greatest}(?:°|도)(?:이다)?')
    elif shape_marks:
        kind, = shape_marks
        clue = rf'{kind}삼각형(?:이다)?'
    else:
        return None, CIRCUMCENTER_HINT
    answer, pattern = _CENTER_LOCATIONS[kind]
    return GeometryConceptReasoning(
        CIRCUMCENTER_LOCATION, (kind, tuple(sorted(numeric.values()))), CIRCUMCENTER_HINT,
        f'{kind}삼각형의 외심은 {answer}에 있어요.', (('kind', clue),),
        answer, rf'(?:(?:외심|점[A-Z])(?:의위치)?(?:[:=]|은|는|이))?{pattern}',
    ), None


def prepare_incenter_distance(body, notes=''):
    text = compact(body.replace('\n', '.'))
    if not re.search(r'세변(?:까지|에이르는)|내접원의반지름.*(?:구하|쓰|말하)', text):
        return None, None
    observed = text + '.' + compact(notes.replace('\n', '.'))
    statements = list(_CENTER_STATEMENT.finditer(observed))
    centers = {(match[1], frozenset(match[2])) for match in statements if match[2] and match[3] == '내심'}
    if not centers:
        return None, None
    if len(centers) != 1 or _INCENTER_UNCERTAIN.search(observed):
        return None, _INCENTER_CONFIRMATION
    (point, triangle), = centers
    if point in triangle or len(triangle) != 3:
        return None, _INCENTER_CONFIRMATION
    if any(match[1] == point and (match[3] != '내심' or not _CENTER_AFFIRMATION.match(observed, match.end()))
           for match in statements):
        return None, _INCENTER_CONFIRMATION
    if any(asked != point or labels and frozenset(labels) != triangle
           for asked, labels in _DISTANCE_FROM_POINT.findall(text)):
        return None, _INCENTER_CONFIRMATION

    distances = list(_INCENTER_MEASUREMENT.finditer(observed))
    given = [match[1] for match in distances if match.end() <= len(text)]
    asks_radius = '내접원의반지름' in text
    if len(given) > 1 or asks_radius != bool(given):
        return None, _INCENTER_CONFIRMATION
    definition = rf'(?:내심|점{point})(?:은|는|이)(?:세)?각(?:의)?이등분선(?:들)?의교점(?:이다|입니다)?'
    if asks_radius:
        number, = given
        if any(match[1] != number or not _MEASUREMENT_AFFIRMATION.match(observed, match.end()) for match in distances):
            return None, _INCENTER_CONFIRMATION
        answer, result = f'{number}cm', rf'(?:내접원의반지름(?:은|[:=]))?{re.escape(number)}(?:cm)?'
    else:
        answer, result = '세 변까지의 거리가 같다', _IN_EQUIDISTANT + r'(?:다|아요|습니다)'
    return GeometryConceptReasoning(
        INCENTER_DISTANCE, tuple(given) if given else ('proof',), INCENTER_HINT,
        '내심은 세 각의 이등분선의 교점이에요. 각의 이등분선 위의 점은 각을 이루는 두 변까지의 수직거리가 같아요.',
        (('bisectors', definition), ('distance_law', _BISECTOR_LAW)), answer, result,
    ), None

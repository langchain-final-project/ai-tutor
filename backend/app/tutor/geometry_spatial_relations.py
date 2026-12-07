"""Verify spatial line and plane relationships from explicitly identified geometry."""

import re
from dataclasses import dataclass
from itertools import pairwise

from .geometry_exact import compact, work_text

SPATIAL_RELATIONS = '7205032'
SPATIAL_HINT = '두 직선이 한 평면에 놓이는지, 면과 만나거나 수직인지 표시된 조건부터 확인해 보세요.'
_CONFIRM = '원본에서 면과 모서리의 이름, 밑면의 대응 꼭짓점, 표시된 수직·평행 조건을 확인해 주세요.'
_UNCERTAIN = re.compile(r'않|모르|추정|같아요|같다[.。]?$|또는|인지|보이지')
_PREFIX = re.compile(r'^(?:(?:정답|답|따라서|그러므로|∴)(?:은|는)?[:=：]?)+')
_OPTION_MARKS = 'ㄱㄴㄷㄹㅁㅂ㉠㉡㉢㉣㉤㉥①②③④⑤⑥'
_OPTION_TRANSLATION = str.maketrans(_OPTION_MARKS, 'ㄱㄴㄷㄹㅁㅂ' * 3)
_OPTIONS = re.compile(r'([ㄱㄴㄷㄹㅁㅂ])[.)]?([^ㄱㄴㄷㄹㅁㅂ]+)')


def _cross(first, second):
    a, b, c = first
    d, e, f = second
    return b * f - c * e, c * d - a * f, a * e - b * d


def _difference(first, second):
    return tuple(a - b for a, b in zip(first, second))


def _prism_edges(top, bottom):
    # An affine image of the regular base preserves parallelism and skewness.
    base = ((0, 0), (2, 0), (0, 1)) if len(top) == 3 else ((2, 0), (1, 1), (-1, 1), (-2, 0), (-1, -1), (1, -1))
    points = {name: (*base[index], z) for z, face in enumerate((top, bottom)) for index, name in enumerate(face)}
    edges = {*pairwise(top + top[:1]), *pairwise(bottom + bottom[:1]), *zip(top, bottom)}
    return tuple(sorted(''.join(sorted(edge)) for edge in edges)), points


def _skew(first, second, points):
    first_vector = _difference(points[first[1]], points[first[0]])
    second_vector = _difference(points[second[1]], points[second[0]])
    displacement = _difference(points[second[0]], points[first[0]])
    return sum(a * b for a, b in zip(_cross(first_vector, second_vector), displacement)) != 0


def _listed(text, *, uppercase):
    body = re.sub(r'모서리|선분|직선|은|는|이다|입니다', '', text)
    body = re.sub(r'과|와|및', ',', body)
    body = body.strip(' :=')
    pattern = r'[A-Z]{2}' if uppercase else r'[a-z]'
    if re.fullmatch(rf'{pattern}(?:[,·]{pattern})*', body):
        return frozenset(''.join(sorted(item)) for item in re.split('[,·]', body))
    return None


@dataclass(frozen=True)
class SpatialProblem:
    mode: str
    items: frozenset
    configuration: tuple
    reasons: tuple = ()

    type_code = SPATIAL_RELATIONS
    instruction = SPATIAL_HINT
    unreadable_step = '판단한 보기를 적거나 조건을 만족하는 직선·모서리의 이름을 쉼표로 나누어 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.mode, self.configuration

    def is_work(self, text):
        return bool(re.search(rf'[A-Za-z0-9{_OPTION_MARKS}]|평행|수직|꼬인', text))

    def _direct(self, text):
        if self.mode == 'statements':
            text = text.translate(_OPTION_TRANSLATION)
            if re.fullmatch(r'[ㄱㄴㄷㄹㅁㅂ](?:[,]?[ㄱㄴㄷㄹㅁㅂ])*', text):
                return frozenset(text.replace(',', '')) == self.items
        elif self.mode == 'skew' and re.fullmatch(r'\d+(?:개)?', text):
            return int(text.removesuffix('개')) == len(self.items)
        elif (items := _listed(text, uppercase=self.mode != 'parallel')) is not None:
            return items == self.items
        return None

    def check_step(self, text, resolved, *, require_reasoning=False):
        work = _PREFIX.sub('', work_text(text)).replace('*', ',')
        if self.mode == 'statements':
            normalized = work.translate(_OPTION_TRANSLATION)
            if statement := re.fullmatch(r'([ㄱㄴㄷㄹㅁㅂ])(?:은|는)?[:=：](.+)', normalized):
                known = dict(self.reasons)
                if statement[1] in known and known[statement[1]] in statement[2] and not re.search(r'않|아니|없', statement[2]):
                    resolved.add(statement[1])
                    return True, False, 'spatial_relation_reason', '해당 보기의 위치 관계를 확인했어요.'
                return False, False, 'spatial_relation_wrong', '그 보기에서 직선이나 면이 놓이는 조건을 다시 확인해 보세요.'
        elif not re.search(r'않|아니|없', work):
            if self.mode == 'parallel' and work in self.reasons:
                resolved.add('reason')
                return True, False, 'spatial_relation_reason', '평행한 면에 들어 있는 직선을 확인했어요.'
            if self.mode == 'perpendicular' and work in self.reasons:
                resolved.add('reason')
                return True, False, 'spatial_relation_reason', '옆모서리와 밑면의 수직 관계를 확인했어요.'
            if self.mode == 'skew' and _listed(work, uppercase=True) == self.items:
                resolved.add('reason')
                return True, False, 'spatial_relation_reason', '꼬인 위치에 있는 모서리를 모두 확인했어요. 이제 개수를 적어 주세요.'
        match = self._direct(work)
        if match is None:
            raise ValueError('Expected a spatial relationship')
        if not match:
            return False, False, 'spatial_relation_wrong', '만나는 경우, 평행한 경우, 꼬인 위치를 구분해 보세요.'
        if require_reasoning and not (self.items <= resolved if self.mode == 'statements' else 'reason' in resolved):
            return True, False, 'spatial_relation_reasoning_required', self._reason_prompt()
        return True, True, 'spatial_relation_complete', '공간에서의 위치 관계를 확인했어요.'

    def _reason_prompt(self):
        return {
            'statements': '고른 보기마다 ‘ㄱ: 이유’처럼 성립하는 관계를 설명해 주세요.',
            'skew': '개수를 세기 전에 꼬인 위치에 있는 모서리를 모두 써 보세요.',
            'parallel': '고른 직선이 어느 평행한 면에 포함되는지 먼저 적어 주세요.',
            'perpendicular': '밑면과 옆모서리가 어떤 관계인지 먼저 적어 주세요.',
        }[self.mode]

    def help(self, verification, action):
        if action == 'answer':
            labels = ', '.join(sorted(self.items))
            return f'모서리는 {labels}로 모두 {len(self.items)}개예요.' if self.mode == 'skew' else f'{labels}에 해당해요.'
        return next((step['reason'] for step in verification['steps']
                     if step['step_id'] == verification['first_error_step_id']), self._reason_prompt())


def _statements(body):
    choices = tuple(_OPTIONS.findall(body.partition('<보기>')[2].translate(_OPTION_TRANSLATION)))
    if not choices:
        return None
    # The two exercises use fixed proposition forms. The labels may be reordered.
    if '평행한것을모두' in body:
        true = {'한직선에평행한두직선': '같은직선에평행', '한평면에수직인두직선': '같은평면에수직'}
        false = {'한직선에수직인두직선', '한평면에평행한두직선'}
    elif '설명으로옳은것을모두' in body:
        true = {'l∥m이고l⊥P이면m⊥P이다': '평행한직선에도수직',
                'l⊥P이고P∥Q이면l⊥Q이다': '평행한평면에도수직'}
        false = {'l⊥m이고l∥P이면m⊥P이다', 'l∥P이고m∥P이면l⊥m이다'}
    else:
        return None
    propositions = tuple((mark, statement.rstrip('.。')) for mark, statement in choices)
    if len(propositions) != len(true) + len(false) or {item for _, item in propositions} != true.keys() | false:
        return None
    reasons = tuple((mark, true[item]) for mark, item in propositions if item in true)
    return SpatialProblem('statements', frozenset(mark for mark, _ in reasons), tuple(sorted(true.keys() | false)), reasons)


def prepare_spatial(target, notes=''):
    body = compact(target).replace('//', '∥').replace('\\parallel', '∥')
    observed = compact(notes).replace('//', '∥').replace('\\parallel', '∥')
    if ('공간' in body or '직선에대하여' in body) and (statements := _statements(body)):
        return statements, None
    if '평행한직선' in body and (planes := re.search(r'평면([A-Z]),?([A-Z])가평행하고다른평면([A-Z])와만날', body)):
        if _UNCERTAIN.search(observed):
            return None, _CONFIRM
        first, second, _ = planes.groups()
        shown = re.search(rf'평면{second}에포함된직선은(?:직선)?([a-z])(?:과|와|,)(?:직선)?([a-z])', observed)
        if shown and re.search(rf'평면{first}(?:와|과|은|는)?평행한직선', body) and shown[1] != shown[2]:
            return SpatialProblem('parallel', frozenset(shown.groups()), (first, second, tuple(sorted(shown.groups()))),
                                  (f'평면{second}에포함된직선은{shown[1]}과{shown[2]}',
                                   f'{shown[1]}과{shown[2]}는평면{second}에포함된다')), None
        return None, _CONFIRM
    if ('삼각기둥' in body or '육각기둥' in body) and ('꼬인위치' in body or '수직인모서리' in body):
        bases = re.search(r'윗면(?:은|이)(?:정육각형|삼각형)?([A-Z]{3,6})[,이고]+아랫면(?:은|이)(?:정육각형|삼각형)?([A-Z]{3,6})', observed)
        if (not bases or _UNCERTAIN.search(observed) or '옆모서리는밑면에수직' not in observed):
            return None, _CONFIRM
        top, bottom = bases.groups()
        size = 3 if '삼각기둥' in body else 6
        if len(top) != size or len(bottom) != size or len(set(top + bottom)) != 2 * size:
            return None, _CONFIRM
        edges, points = _prism_edges(top, bottom)
        if query := re.search(r'모서리([A-Z]{2})(?:와|과)꼬인위치에있는모서리의개수', body):
            edge = ''.join(sorted(query[1]))
            if edge in edges:
                answer = frozenset(other for other in edges if _skew(edge, other, points))
                return SpatialProblem('skew', answer, (top, bottom, edge)), None
        elif (query := re.search(r'면([A-Z]{3,6})(?:와|과)수직인모서리', body)) and query[1] in {top, bottom}:
            answer = frozenset(''.join(sorted(pair)) for pair in zip(top, bottom))
            return SpatialProblem('perpendicular', answer, (top, bottom, query[1]),
                                  ('옆모서리는밑면에수직이다', '옆모서리는밑면에수직', f'옆모서리는{query[1]}에수직이다')), None
        return None, _CONFIRM
    return None, None


def matches_catalog_answer(problem, answer):
    if not isinstance(problem, SpatialProblem):
        return False
    return problem._direct(_PREFIX.sub('', work_text(answer))) is True

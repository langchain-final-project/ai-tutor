"""Exact checks for self-contained review exercises in three uncovered bank types.

These readers accept complete authored conditions, not inferred photo geometry.
The existing solid/trigonometry checkers retain step and unit validation.
"""
from dataclasses import dataclass
from math import isqrt
import re

from .geometry_exact import compact, expression, geometry_measurements, value, work_text, written_unit
from .geometry_solids import CUT_PRISM, SOLID_TYPES, SolidMeasurement, matches_catalog_answer as solid_answer
from .geometry_trig import TrigProblem, matches_catalog_answer as trig_answer
from .step_verifier import MAX_TEXT

ANGLE_COPY = '7205049'
SPATIAL_TRIG = '9205008'
REVIEW_TYPES = {
    ANGLE_COPY: ((1, 2, '05'), '크기가 같은 각의 작도', '같은 반지름으로 그린 두 원에서 대응하는 현의 길이를 같게 옮겨요.'),
    CUT_PRISM: SOLID_TYPES[CUT_PRISM],
    SPATIAL_TRIG: ((3, 2, '05'), '입체도형에서 삼각비의 값 구하기', '밑면의 대각선을 구한 뒤 공간의 대각선과 이루는 직각삼각형에서 삼각비를 구해요.'),
}
_N = r'([1-9][0-9]?)'
_COPY = re.compile(
    rf'∠AOB와크기가같은∠XPY를작도한다\.OA=OB=PX=PY={_N}cm이고AB={_N}cm이다\.'
    r'두각의크기가같아지도록하는XY의길이를구하여라\.')
_CUT = re.compile(
    rf'밑면의반지름이{_N}cm이고높이가{_N}cm인원기둥을축을포함하는평면으로잘라'
    r'같은크기의반원기둥두개로나누었다\.그중한반원기둥의겉넓이를구하여라\.'
    r'\(원주율은π로나타낸다\.\)')
_SPACE = re.compile(
    rf'밑면이직사각형ABCD인직육면체ABCD-EFGH에서AB={_N}cm,BC={_N}cm,CG={_N}cm이다\.'
    r'꼭짓점E,F,G,H는각각A,B,C,D의바로위에있다\.'
    r'대각선AG와밑면의대각선AC가이루는예각을T라하자\.tanT의값을구하여라\.')


@dataclass(frozen=True)
class AngleCopy:
    radius: int
    chord: int
    type_code = ANGLE_COPY
    instruction = REVIEW_TYPES[ANGLE_COPY][2]
    unreadable_step = '대응하는 두 현 AB와 XY를 등호로 연결하고 길이를 적어 주세요.'

    @property
    def key(self):
        return self.type_code, self.radius, self.chord

    def is_work(self, text):
        return bool(re.search(r'[0-9=]|XY|AB', text))

    def check_step(self, text, resolved, *, require_reasoning=False):
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError('Angle copy step too long')
        work, unit_evidence = geometry_measurements(work_text(text), 'cm', resolved)
        parts = work.split('=')
        if not 1 <= len(parts) <= 6 or any(not part for part in parts):
            raise ValueError('Unsupported construction step')
        names = {name: value(str(self.radius)) for name in ('OA', 'OB', 'PX', 'PY')}
        names.update(AB=value(str(self.chord)), XY=value(str(self.chord)), x=value(str(self.chord)))
        evaluations = [expression(part, names) for part in parts]
        if any(amount != evaluations[0][0] for amount, _ in evaluations[1:]):
            return False, False, 'copy_chord_mismatch', self.instruction
        if any(written_unit(part) not in (None, ('length', 1)) for part in parts):
            return False, False, 'copy_chord_unit', '현의 길이는 길이 단위로 적어 주세요.'
        referenced = set().union(*(used for _, used in evaluations))
        explained_value = not referenced or 'AB' in referenced or any(re.search(r'\d', part) for part in parts)
        final = (explained_value and evaluations[0][0] == names['XY']
                 and (not referenced or bool(referenced & {'XY', 'x'})))
        line_evidence = set(resolved)
        if len(parts) > 1 and {'XY', 'AB'} <= referenced:
            line_evidence.add('copy_chord_equal')
        if final:
            line_evidence.add('copy_chord_answer')
        if not final and not referenced:
            return False, False, 'copy_chord_wrong_length', self.instruction
        line_evidence.update(unit_evidence)
        resolved.update(line_evidence)
        complete = 'copy_chord_answer' in resolved
        if complete and require_reasoning and 'copy_chord_equal' not in resolved:
            return True, False, 'copy_chord_reason_needed', self.unreadable_step
        return True, complete, 'copy_chord_complete' if complete else 'copy_chord_step', '대응하는 현의 길이를 확인했어요.'

    def help(self, verification, action):
        return f'{self.instruction} XY=AB={self.chord}cm예요.' if action == 'answer' else self.instruction


@dataclass(frozen=True)
class SpatialTrig(TrigProblem):
    @property
    def instruction(self):
        return REVIEW_TYPES[SPATIAL_TRIG][2]

    def check_step(self, text, resolved, *, require_reasoning=False):
        return super().check_step(text.replace('θ', 'T').replace(r'\theta', 'T'), resolved,
                                  require_reasoning=require_reasoning)

    def help(self, verification, action):
        return super().help(verification, action).replace('tanT', 'tanθ')


def prepare_review_exercise(body, notes=''):
    if notes.strip() or len(body) > 1200:
        return None, None
    text = compact(body).replace('θ', 'T').replace(r'\theta', 'T')
    if found := _COPY.fullmatch(text):
        radius, chord = map(int, found.groups())
        return (AngleCopy(radius, chord), None) if chord < 2 * radius else (None, '반지름과 현의 길이를 확인해 주세요.')
    if found := _CUT.fullmatch(text):
        r, h = map(int, found.groups())
        facts = {'r': value(str(r)), 'h': value(str(h))}
        bindings = {**facts, 'B': value(f'π*{r}^2/2'), 'L': value(f'π*{r}*{h}+2*{r}*{h}'),
                    'S': value(f'π*{r}^2+π*{r}*{h}+2*{r}*{h}')}
        formulas = {'B': ('π*r^2/2',), 'L': ('π*r*h+2*r*h',),
                    'S': ('2*B+L', 'π*r^2+π*r*h+2*r*h')}
        return SolidMeasurement(CUT_PRISM, '반원기둥', facts, bindings, ('S',), formulas, 'cm'), None
    if found := _SPACE.fullmatch(text):
        a, b, h = map(int, found.groups())
        diagonal = isqrt(a * a + b * b)
        if diagonal * diagonal != a * a + b * b:
            return None, '밑면의 대각선을 정확히 확인할 수 있는 조건이 필요해요.'
        names = {name: value(str(number)) for name, number in [('AB', a), ('BC', b), ('CG', h), ('AC', diagonal)]}
        names['AG'] = value(f'√({a*a+b*b+h*h})')
        pairs = {'tanT': ('CG', 'AC'), 'sinT': ('CG', 'AG'), 'cosT': ('AC', 'AG')}
        names.update({ratio: value('/'.join(sides), names) for ratio, sides in pairs.items()})
        return SpatialTrig(SPATIAL_TRIG, ('tanT',), (names['tanT'],), names,
                           frozenset({'AB', 'BC', 'CG'}), (a*a, b*b, h*h), ('box_diagonal_tan',),
                           tuple(pairs.items()), (), 'cm'), None
    return None, None


def matches_review_answer(problem, answer):
    try:
        if isinstance(problem, AngleCopy):
            return problem.check_step(answer, set())[:2] == (True, True)
        if isinstance(problem, SolidMeasurement):
            return solid_answer(problem, answer)
        if isinstance(problem, SpatialTrig):
            return trig_answer(problem, answer)
    except (ArithmeticError, ValueError, KeyError):
        pass
    return False

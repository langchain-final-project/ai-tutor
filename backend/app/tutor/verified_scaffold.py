"""검증기가 해석한 조건으로 첫 힌트보다 구체적인 빈칸이나 소단계를 만든다.

답이나 해설을 잘라서 힌트로 쓰지 않는다. 이미 풀이가 있으면 해당 검증기의
줄별 피드백을 사용하고, 다음 방법이 불확실하면 공통 정책에 맡긴다.
"""

from functools import singledispatch

from .core_m2 import DecimalClassification
from .geometry_circle import CircleProblem, CIRCLE_TANGENTS
from .geometry_plane import PlaneProblem
from .geometry_properties import PropertyProblem, CIRCUMCENTER
from .geometry_pythagorean import PythagoreanProblem, PYTHAGOREAN_SIDE
from .geometry_solids import SolidMeasurement
from .geometry_trig import TrigProblem
from .linear_function import GraphProblem, SLOPE_POINT_TYPE, PARALLEL_POINT_TYPE
from .m1_coordinates import CoordinateTask
from .probability import ProbabilityProblem
from .quadratic import QuadraticProblem
from .statistics_practice import StatisticsProblem, MEAN


@singledispatch
def next_setup(task):
    return None


@next_setup.register
def _(task: CoordinateTask):
    if task.proof and task.proof[0].startswith('변화량='):
        return '수직선에서 오른쪽은 양수, 왼쪽은 음수로 표시해요. 기준점의 좌표에 부호를 붙인 변화량을 더하는 식을 써 볼까요?'


@next_setup.register
def _(task: PlaneProblem):
    if task.goal == 'i' and 'n' in dict(task.facts):
        return '한 꼭짓점에서 대각선을 그으면 볼록한 n각형은 삼각형 n−2개로 나뉘어요. 180°를 몇 번 더할까요?'


@next_setup.register
def _(task: SolidMeasurement):
    if task.goals == ('V',) and 'B*h' in task.formulas.get('V', ()):
        base = '밑면의 반지름을 r로 놓으면 밑넓이는 πr²이에요.' if task.shape == 'cylinder' else '밑면의 넓이를 먼저 구해 보세요.'
        return base + ' 밑넓이 × □ 에서 빈칸에 들어갈 높이를 찾아볼까요?'


@next_setup.register
def _(task: DecimalClassification):
    if not task.show_expansion:
        return '약분한 분모를 2와 5로 더 이상 나누어지지 않을 때까지 나눠 보세요. 마지막에 1만 남나요?'


@next_setup.register
def _(task: GraphProblem):
    if task.point and task.type_code in (SLOPE_POINT_TYPE, PARALLEL_POINT_TYPE):
        x, y = task.point
        return f'y=ax+b에 주어진 점을 대입하면 {y}=a×({x})+b예요. 기울기를 어느 문자 자리에 넣어야 할까요?'


@next_setup.register
def _(task: PropertyProblem):
    if task.type_code == CIRCUMCENTER:
        if task._radius_perimeter():
            return '외심에서 두 꼭짓점까지의 거리를 각각 r이라고 써 보세요. 둘레에서 나머지 한 변의 길이를 빼면 r이 몇 개 남나요?'
        return '외심을 중심으로 세 꼭짓점을 지나는 원을 그려 보세요. 그림에서 반지름인 선분을 모두 표시할 수 있나요?'


@next_setup.register
def _(task: PythagoreanProblem):
    if task.type_code == PYTHAGOREAN_SIDE:
        return '직각과 마주 보는 빗변을 c, 다른 두 변을 a, b라 두세요. a²+b²=c²에서 길이를 아는 곳 두 군데부터 채워 볼까요?'


@next_setup.register
def _(task: ProbabilityProblem):
    if len(task.devices) == 2:
        return '첫 번째 결과를 표의 행에, 두 번째 결과를 열에 적어 보세요. 모든 칸 중 주어진 조건을 만족하는 칸만 표시해 볼까요?'


@next_setup.register
def _(task: QuadraticProblem):
    c, b, a = task.original.coefficients
    if task.source_zero_form and not task.original.factored and a == 1 and c and task.roots:
        return (f'({task.variable}+p)({task.variable}+q)를 전개하면 pq가 상수항이에요. '
                f'곱이 {c}이고 합이 {b}인 두 수를 찾아볼까요?')


@next_setup.register
def _(task: TrigProblem):
    if any(name.startswith('tan') for name in task.given_names):
        return '탄젠트는 맞은편 변을 이웃한 직각변으로 나눈 값이에요. 두 길이를 그 비에 맞게 놓고 빗변의 길이를 구해 볼까요?'


@next_setup.register
def _(task: CircleProblem):
    if task.type_code == CIRCLE_TANGENTS:
        return '두 접점에서 반지름과 접선이 만드는 각은 각각 90°예요. 사각형의 내각의 합 360°에서 두 직각을 빼면 두 각의 합은 얼마일까요?'


@next_setup.register
def _(task: StatisticsProblem):
    if task.type_code == MEAN and task.data and task.missing_index is None and not task.intervals and not task.given_deviations:
        return f'평균을 □라 두면 □ × {len(task.data)} = 자료의 합이에요. 오른쪽에 모든 변량을 더한 식을 넣어 보세요.'

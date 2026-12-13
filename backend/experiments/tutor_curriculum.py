"""Independent, parameterized examples. Expected work never enters the tutor as an answer key."""

from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path

from app.tutor.level_test import MAJOR_UNITS


@dataclass(frozen=True)
class Example:
    unit: str
    question: str
    work: tuple[str, ...]
    wrong: str
    conditions: str = ''


def examples(n):
    """Vary the givens, computing the reference directly, without calling a tutor parser."""
    a = n + 2
    yield Example('m1-s1-numbers', f'({a}-7)×3+5',
                  (f'({a-7})×3+5', str(3*a-16)), str(3*a-15))
    yield Example('m1-s1-expressions', f'2(x+{a})={4*a}',
                  (f'2x={2*a}', f'x={a}'), f'x={a+1}')
    yield Example('m1-s1-coordinates',
                  f'수직선에서 기준점의 좌표는 {a}이고 한 칸의 간격은 3이다. 기준점에서 오른쪽으로 4칸 이동한 점의 좌표를 구하여라.',
                  ('변화량=1*3*4', f'{a}+(12)={a+12}', str(a+12)), str(a+9))
    yield Example('m1-s2-geometry',
                  f'두 삼각형 △ABC와 △DEF의 합동 조건을 말하여라. AB={a}, BC=4, DE={a}, EF=4, ∠B=50°, ∠E=50°.',
                  ('AB=DE', 'BC=EF', '∠B=∠E', 'SAS 합동'), 'ASA 합동')
    sides = n+5
    yield Example('m1-s2-plane', f'{sides}각형의 내각의 크기의 합을 구하여라.',
                  (f'({sides}-2)*180={(sides-2)*180}',), f'내각의 합=({sides}-1)*180={(sides-1)*180}')
    yield Example('m1-s2-solid', '다음 그림과 같은 원기둥의 부피를 구하여라.',
                  (f'부피=π*{a}^2*7={7*a*a}π',), f'부피={7*a*a+1}π',
                  f'밑면의 반지름은 {a}cm이고 원기둥의 높이는 7cm이다.')
    yield Example('m1-s2-statistics',
                  '100 m 달리기 기록을 조사하여 나타낸 도수분포표에서 16초 이상 18초 미만인 계급에 속하는 학생이 전체의 40%일 때, 전체 학생은 몇 명인지 구하시오.',
                  ('전체를 x로 두면', f'0.4x={2*a}', f'x={5*a}', f'{5*a}명'), f'{5*a+1}명',
                  f'16초 이상 18초 미만인 계급의 도수는 {2*a}명')
    yield Example('m2-s1-numbers', f'다음 분수 {2*a+1}/16이 유한소수인지 순환소수인지 판별하여라.',
                  ('분모=2^4', '유한소수'), '무한소수')
    yield Example('m2-s1-equations', f'-2x+3≤{2*a+3}',
                  (f'-2x≤{2*a}', f'x≥-{a}'), f'x≤-{a}')
    yield Example('m2-s1-functions', f'기울기가 2이고 점 (1,{a+2})를 지나는 일차함수의 식을 구하여라.',
                  (f'b={a}', f'y=2x+{a}'), f'y=2x+{a+1}')
    yield Example('m2-s2-shapes', f'점 O는 삼각형 ABC의 외심이다. AC={a+1}cm이고 삼각형 AOC의 둘레는 {3*a+1}cm일 때 OB의 길이를 구하여라.',
                  ('AO=BO=CO', f'AO+CO+AC={3*a+1}', f'x+x+{a+1}={3*a+1}', f'x={a}', f'OB={a}cm'),
                  f'OB={a+1}cm')
    yield Example('m2-s2-similarity', f'△ABC에서 ∠C=90°이고 AB={5*a}cm, AC={3*a}cm일 때, BC의 길이를 구하여라.',
                  (f'BC²={25*a*a}-{9*a*a}={16*a*a}', f'BC={4*a}cm'), f'BC={4*a+1}cm')
    threshold = n
    yield Example('m2-s2-probability',
                  f'공정한 주사위 한 개와 동전 한 개를 던질 때, 동전은 뒷면이 나오고 주사위에서 {threshold} 이상의 눈이 나올 확률을 구하여라.',
                  ('전체 경우의 수=6*2', f'조건에 맞는 경우의 수={7-threshold}', str(Fraction(7-threshold, 12))),
                  str(Fraction(7-threshold, 6)))
    yield Example('m3-s1-real', f'{2*a*a}의 제곱근을 모두 구하여라.',
                  (f'x^2={2*a*a}', f'x=±{a}√2'), f'x=±{a+1}√2')
    yield Example('m3-s1-equations', f'다음 이차방정식을 풀어라. x^2-{a+1}x+{a}=0',
                  (f'(x-1)(x-{a})=0', f'x=1 또는 x={a}'), f'x=1 또는 x={a+1}')
    yield Example('m3-s1-functions', f'이차함수 y={a}x^2에서 x의 값이 2에서 4로 증가할 때, y의 값의 증가량을 구하여라.',
                  (f'f(4)={16*a}', f'f(2)={4*a}', f'{16*a}-{4*a}={12*a}'), f'f(4)-f(2)={20*a}')
    p, q, r = [(3, 4, 5), (4, 3, 5), (5, 12, 13), (12, 5, 13), (8, 15, 17), (15, 8, 17)][n-1]
    yield Example('m3-s2-trigonometry', f'tan A={p}/{q}이고 0°<A<90°일 때, sin A의 값을 구하여라.',
                  (f'대변:밑변:빗변={p}:{q}:{r}', f'sin A={p}/{r}'), f'sin A={q}/{r}')
    angle = 60 + 5*n
    yield Example('m3-s2-circles',
                  f'PA, PB는 원 O의 접선이고 두 점 A, B는 접점이다. ∠AOB={angle}°일 때, ∠APB의 크기를 구하여라.',
                  ('∠OAP=90°', f'∠APB=180°-∠AOB={180-angle}°'), f'∠APB={181-angle}°')
    yield Example('m3-s2-statistics', f'다음 자료의 평균을 구하여라. {n}, {n+2}, {n+4}',
                  (f'평균=({n}+{n+2}+{n+4})/3={n+2}',), f'평균={n+3}')


def problem(example):
    payload = dict(target_text=example.question, source_text=example.question, subject='mathematics',
                   input_kind='text', target_confirmed=True, input_version_number=1)
    if example.conditions:
        payload.update(input_kind='photo', visual_context={'kind': '표' if '도수' in example.conditions else '그림',
                                                          'confirmed_conditions': example.conditions})
    return payload


def reference_work():
    """Replay all pre-authored line-by-line solutions, without filtering by parser success."""
    units = {(grade, semester, code): unit.id for unit in MAJOR_UNITS for grade, semester, code in unit.units}
    for path in sorted((Path(__file__).parents[1] / 'app/tutor').glob('learning_authored*.json')):
        for entry in json.loads(path.read_text(encoding='utf-8')):
            lines = entry['expected_answer']
            if not isinstance(lines, list) or not lines or not all(isinstance(line, str) for line in lines):
                continue
            code = entry['type_code']
            key = (int(code[0])-6, int(code[1]), code[2:4])
            yield entry['id'], Example(units[key], entry['target_text'], tuple(lines), '')

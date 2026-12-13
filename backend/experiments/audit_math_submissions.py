"""Fixed independent-mode submissions, separate from generated and bank examples.

The key is a pair of solutions for each problem. No production solver,
answer generator, expected-answer field, OCR or model is used to make the key.
This is a regression sample, not a blinded teacher assessment.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch

from app.tutor.level_test import MAJOR_UNITS
from app.tutor.session_service import initial_state, run_turn
from app.tutor.telemetry import verdict
from .evaluate_tutor import NoProvider


# Unit, prompt, shared valid reasoning, correct last line, erroneous last line.
PAIRS = (
    ('m1-s1-numbers', '다음 수 중 절댓값이 가장 큰 수와 가장 작은 수의 합을 구하시오. -1.7, 1/4, -6, 2, 5',
     ('절댓값의 크기는 1/4<1.7<2<5<6',), '-6+1/4=-5.75', '-6+1/4=-6.25'),
    ('m1-s1-expressions', '5(x-3)=30', ('5x-15=30', '5x=45'), 'x=9', 'x=3'),
    ('m1-s1-coordinates', '수직선에서 기준점의 좌표는 -8이고 한 칸의 간격은 2이다. 기준점에서 오른쪽으로 6칸 이동한 점의 좌표를 구하여라.',
     ('변화량=1*2*6', '-8+12=4'), '4', '-20'),
    ('m1-s2-geometry', '두 삼각형 △ABC와 △DEF의 합동 조건을 말하여라. AB=11, BC=6, DE=11, EF=6, ∠B=42°, ∠E=42°.',
     ('BC=EF', '∠B=∠E', 'AB=DE'), 'SAS 합동', 'SSS 합동'),
    ('m1-s2-plane', '반지름의 길이는 12cm이고 중심각의 크기는 75°인 부채꼴의 넓이를 구하여라.',
     ('S=π*12^2*75/360',), 'S=3000πmm²', 'S=18π°+12π°'),
    ('m1-s2-solid', '밑넓이 7cm², 높이가 7cm인 각기둥의 부피를 구하여라.',
     (), 'V=밑넓이*높이=49mL', 'V=밑넓이*높이=밑넓이*밑넓이=49cm³'),
    ('m1-s2-statistics', '100 m 달리기 도수분포표에서 14초 이상 16초 미만인 계급에 속하는 학생이 전체의 25%이고 이 계급의 도수는 9명일 때, 전체 학생은 몇 명인지 구하시오.',
     ('전체를 x로 두면', '0.25x=9', 'x=36'), '36명', '32명'),
    ('m2-s1-numbers', '다음 분수 13/125가 유한소수인지 순환소수인지 판별하여라.',
     ('분모=5^3',), '유한소수', '순환소수'),
    ('m2-s1-equations', '-4x+7>19', ('-4x>12',), 'x<-3', 'x>-3'),
    ('m2-s1-functions', '기울기가 -3이고 점 (2,5)를 지나는 일차함수의 식을 구하여라.',
     ('b=11',), 'y=-3x+11', 'y=-3x-1'),
    ('m2-s2-shapes', '점 O는 삼각형 ABC의 외심이다. AC=15cm이고 삼각형 AOC의 둘레는 37cm일 때 OB의 길이를 구하여라.',
     ('AO=BO=CO', 'AO+CO+AC=37', 'x+x+15=37', 'x=11'), 'OB=110mm', 'OB=11mm'),
    ('m2-s2-similarity', '△ABC에서 ∠C=90°이고 AB=41cm, AC=9cm일 때, BC의 길이를 구하여라.',
     ('BC²=1681-81=1600',), 'BC=40cm', 'BC=40cm²'),
    ('m2-s2-probability', '공정한 주사위 한 개와 동전 한 개를 던질 때, 동전은 앞면이 나오고 주사위에서 4 이상의 눈이 나올 확률을 구하여라.',
     ('전체 경우의 수=6*2', '조건에 맞는 경우의 수=3'), '1/4', '1/2'),
    ('m3-s1-real', '363의 제곱근을 모두 구하여라.', ('x^2=363',), 'x=±11√3', 'x=±11√2'),
    ('m3-s1-equations', '이차방정식 y²+4y-21=0을 풀어라.',
     ('(y+7)(y-3)=0', 'y=3 또는 y=-7'), '답: y=-7, y=3', '답: y=3'),
    ('m3-s1-functions', '이차함수 y=-3x^2에서 x의 값이 1에서 5로 증가할 때, y의 값의 증가량을 구하여라.',
     ('f(1)=-3', 'f(5)=-75'), '-75-(-3)=-72', '-75-(-3)=-78'),
    ('m3-s2-trigonometry', 'tan A=7/24이고 0°<A<90°일 때, sin A의 값을 구하여라.',
     ('대변:밑변:빗변=7:24:25',), 'sin A=7/25', 'sin A=24/25'),
    ('m3-s2-circles', 'PA, PB는 원 O의 접선이고 두 점 A, B는 접점이다. ∠AOB=118°일 때, ∠APB의 크기를 구하여라.',
     ('∠OAP=90°',), '∠APB=180°-∠AOB=62°', '∠APB=118°'),
    ('m3-s2-statistics', '다음 자료의 평균을 구하여라. 4, 7, 7, 14',
     (), '평균=(4+7+7+14)/4=8', '평균=(4+7+7+14)/4=7'),
)


def submissions(independent):
    if independent:
        # Separately authored without seeing the verifier, templates or answer bank.
        path = Path(__file__).with_name('fixtures') / 'independent_math.json'
        for case in json.loads(path.read_text(encoding='utf-8')):
            yield case['unit'], case['question'], case['correct'], case['incorrect']
    else:
        for unit, text, work, correct, incorrect in PAIRS:
            yield unit, text, (*work, correct), (*work, incorrect)


def audit(*, independent=False):
    rows = []
    with patch('app.tutor.text_fallback.configured_terra_timeout', return_value=None):
        for unit, text, correct, incorrect in submissions(independent):
            problem = dict(input_kind='text', subject='mathematics', source_text=text, target_text=text,
                           input_version_number=1, attempt_mode='independent', target_confirmed=True)
            for expected, lines in [('correct', correct), ('incorrect', incorrect)]:
                steps = [dict(id=str(n), state='active', text=line) for n, line in enumerate(lines, 1)]
                request = dict(intent='submit', student_text='', steps=steps)
                turn = run_turn(problem.copy(), initial_state(), [], request,
                                model_client=NoProvider(), visual_client=NoProvider())
                response, state = turn['response'], turn['state']
                observed, reason = verdict(response)
                check = response.get('verification') or {}
                credit = bool(state['independent_verified'])
                ok = observed == expected and credit == (expected == 'correct') and state['solved'] == credit
                if expected == 'incorrect' and not independent:
                    # Only the regression pairs have a known, shared valid prefix.
                    ok = ok and check.get('first_error_step_id') == steps[-1]['id']
                rows.append(dict(unit=unit, expected=expected, observed=observed, credit=credit,
                                 solved=state['solved'], ok=ok, reason=reason or check.get('reason_code')))
    valid = [r for r in rows if r['expected'] == 'correct']
    missing = sorted({u.id for u in MAJOR_UNITS} - {r['unit'] for r in rows})
    return dict(sample='independent' if independent else 'regression',
                submissions=len(rows), missing_units=missing, passed=sum(r['ok'] for r in rows),
                by_expected={k: dict(Counter(r['observed'] for r in rows if r['expected'] == k))
                             for k in ('correct', 'incorrect')},
                outcomes=dict(Counter(r['observed'] for r in rows)), valid=len(valid),
                held_valid=sum(r['observed'] == 'held' for r in valid),
                false_accepts=sum(r['expected'] == 'incorrect' and
                                  (r['credit'] or r['solved'] or r['observed'] == 'correct') for r in rows),
                failures=[r for r in rows if not r['ok']])


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--independent', action='store_true', help='Replay the separately written 19 problems')
    report = audit(independent=parser.parse_args().independent)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report['failures'] or report['missing_units'])))

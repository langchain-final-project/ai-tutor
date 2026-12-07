"""문제은행 추천에 쓰지 않은 원본으로 새 텍스트 유형의 학생 학습 흐름을 확인한다."""

import pytest

from app.tutor.algebra_practice import _spelling
from app.tutor.candidate_substitution import CANDIDATE_EQUATION, CANDIDATE_INEQUALITY
from app.tutor.grouped_factorization import GROUPED_FACTORIZATION, _gcd_form
from app.tutor.quadratic_double_root import QUADRATIC_DOUBLE_ROOT
from app.tutor.recurring_decimal import RECURRING_DIGIT_TYPE, _fraction_digits
from test_learning_paths import learner, new_tutor
from test_tutor_238_learning_flow import _check_cycle


def _candidate_work(problem):
    comparisons = []
    for candidate in problem.candidates:
        left, right = problem._sides(candidate)
        relation = '<' if left < right else '>' if left > right else '='
        comparisons.append(f'{problem.variable}={candidate}: {left}{relation}{right}')
    result = ','.join(map(str, sorted(problem.answer))) or '해가 없다'
    return (*comparisons, result)


def _digit_work(problem):
    whole, prefix, repeat = _fraction_digits(problem.value)
    decimal = f'{problem.numerator}/{problem.denominator}={whole}.{prefix}({repeat})'
    if problem.position <= len(prefix):
        return decimal, str(problem.answer)
    position = problem.position - len(prefix)
    quotient, remainder = divmod(position, len(repeat))
    return decimal, f'{position}÷{len(repeat)}={quotient} 나머지 {remainder}', str(problem.answer)


def _grouping_work(problem):
    common, other, pairs = problem.groupings[0]
    common_text = _spelling(dict(common))
    grouping = '+'.join(f'({_spelling(_gcd_form(dict(pair))[0])})({common_text})' for pair in sorted(pairs))
    return grouping, f'({_spelling(dict(other))})({common_text})'


def _double_root_work(problem):
    return f'D={_spelling(dict(problem.discriminant))}=0', f'{problem.parameter}={problem.answer}'


TEXT_CASES = (
    # M1_1_03_00041_45891.png: 후보와 방정식을 유지하고 답을 직접 쓰게 한다.
    (CANDIDATE_EQUATION, 'x가 -2 이상 2 이하의 정수일 때, 방정식 3x-1=5의 해를 구하여라.', 'x=2: 6=5',
     ('x=-2: -7<5', 'x=-1: -4<5', 'x=0: -1<5', 'x=1: 2<5', 'x=2: 5=5', '2'), _candidate_work),
    # M2_1_03_00041_46243.png: 부등호의 등호가 포함하는 경계값을 확인한다.
    (CANDIDATE_INEQUALITY, 'x의 값이 -2, -1, 0, 1, 2일 때, 부등식 3x+4≤-2의 해를 구하여라.', 'x=-2: -2≤-2 거짓',
     ('x=-2: -2=-2', 'x=-1: 1>-2', 'x=0: 4>-2', 'x=1: 7>-2', 'x=2: 10>-2', '-2'), _candidate_work),
    # M2_1_01_00042_22667.png: 나머지가 0이면 순환마디의 끝자리다.
    (RECURRING_DIGIT_TYPE, '분수 7/13을 소수로 나타낼 때, 소수점 아래 2010번째 자리의 숫자를 구하여라.',
     '7/13=0.(538460)', ('7/13=0.(538461)', '2010÷6=335 나머지 0', '1'), _digit_work),
    # M3_1_02_00043_61649.png (1)
    (GROUPED_FACTORIZATION, '다음 식을 인수분해하여라. $xy-y+2x-2$', '(x+1)(y+2)',
     ('x(y+2)-(y+2)', '(x-1)(y+2)'), _grouping_work),
    # M3_1_03_00043_62108.png
    (QUADRATIC_DOUBLE_ROOT, '이차방정식 $x^2+8x-3k+4=0$이 중근을 가질 때, 상수 $k$의 값을 구하여라.',
     'D=64-4(4+3k)=0', ('D=64-4(4-3k)=0', 'k=-4'), _double_root_work),
)


@pytest.mark.parametrize(('code', 'body', 'wrong', 'work', 'work_for'), TEXT_CASES, ids=[row[0] for row in TEXT_CASES])
def test_new_text_type_uses_verified_work_and_reaches_fresh_review(learner, code, body, wrong, work, work_for):
    _, _, client, _, clock = learner
    _check_cycle(client, clock, new_tutor(client, body), code, wrong, work, work_for)

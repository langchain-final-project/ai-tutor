from collections import defaultdict

import pytest

from app.tutor.core_m1 import CORE_M1_TYPES, read_core_m1
from app.tutor.learning_catalog import load_catalog
from app.tutor.problem_target import prepare_target


@pytest.mark.parametrize(('prompt', 'wrong', 'proof', 'answer'), (
    ('해수면보다 8m 낮다. +와 - 부호를 사용하여 나타내세요.', '+8m', ('0-8=-8',), '-8m'),
    ('다음을 부호를 사용하여 나타내어라. 7kg 증가', '-7kg', ('증가: 양수',), '+7kg'),
    (r'다음을 부호를 사용하여 나타내어라. 0보다 $\frac{1}{5}$만큼 작은 수',
     '+1/5', (r'0-\frac{1}{5}=-\frac{1}{5}',), '-0.2'),
    (r'다음 수 중 정수가 아닌 유리수를 모두 골라라. $-1, \frac{2}{3}, -\frac{8}{4}, 0.7, 0$',
     '2/3, -8/4, 0.7', ('-8/4=-2',), '0.7, 2/3'),
    ('다음 수 중 정수가 아닌 유리수의 개수를 구하여라. 3, -5/2, 0.2, 0',
     '3개', ('-5/2: 기약분수의 분모는 2',), '2개'),
    ('시속 72km로 t시간 동안 이동한 거리를 문자식으로 나타내어라.',
     '72+t', ('속력=72', '시간=t'), 't*72'),
    ('다음 수량 관계를 문자를 사용한 식으로 나타내어라. 1권에 x원인 공책 10권을 사고 y원을 냈을 때 거스름돈',
     '10x-y', ('낸 돈=y', '공책값=10x'), 'y-10x'),
    ('한 변의 길이가 bcm인 정사각형의 넓이를 문자식으로 나타내어라.',
     '4b', ('가로=b', '세로=b'), 'b^2'),
))
def test_core_m1_first_error_evidence_and_final_answer(prompt, wrong, proof, answer):
    problem = read_core_m1(prompt)
    assert problem is not None
    assert problem.check_step(wrong, set())[:2] == (False, False)
    assert problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, False)
    resolved = set()
    for row in proof[:-1]:
        assert problem.check_step(row, resolved, require_reasoning=True)[:2] == (True, False)
    result = problem.check_step(proof[-1], resolved, require_reasoning=True)
    assert result[0] is True
    assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)


def test_bad_rational_rewrite_and_cosmetic_sign_do_not_count_as_proof():
    problem = read_core_m1('다음 수 중 정수가 아닌 유리수를 모두 골라라. 2/3, -8/4, 0')
    resolved = set()
    assert problem.check_step('2/3=3/4', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('2/3=+2/3', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('2/3', resolved, require_reasoning=True)[:2] == (True, False)


def test_signed_quantity_checks_direction_units_and_explicit_sign():
    problem = read_core_m1('다음을 부호를 사용하여 나타내어라. 7kg 증가')
    assert problem.check_step('증가: 음수', set())[0] is False
    assert problem.check_step('+7원', set())[0] is False
    assert problem.check_step('0+7=+7원', set())[0] is False
    assert problem.check_step('7kg', set())[:2] == (True, False)
    assert problem.check_step(r'$+7 \mathrm{~kg}$', set())[:2] == (True, True)


def test_model_rejects_a_mismatched_role_and_accepts_equivalent_forms():
    text = ('어느 과일 가게에서 토마토는 1kg에 3000원, 사과는 1개에 600원이다. '
            '토마토 xkg과 사과 y개를 사고 A원을 낼 때의 거스름돈을 문자식으로 나타내어라.')
    problem = read_core_m1(text)
    resolved = set()
    assert problem.check_step('토마토값=600x', resolved)[:2] == (False, False)
    for line in ('낸 돈=A', '토마토값=3000x', '사과값=600y'):
        assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('A-(600y+3000x)', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('600y+3000x-A', resolved, require_reasoning=True)[:2] == (False, False)


def test_expression_does_not_strip_the_variable_as_a_unit():
    problem = read_core_m1('다음을 문자식으로 나타내어라. 한 개에 500원 하는 사과 m개의 가격')
    assert problem is not None
    resolved = set()
    assert problem.check_step('한 개 가격=500원', resolved)[:2] == (True, False)
    assert problem.check_step('개수=m', resolved)[:2] == (True, False)
    assert problem.check_step('500m원', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('500mkg', resolved, require_reasoning=True)[:2] == (False, False)


def test_core_m1_catalog_loads_five_distinct_originals_and_math_keys_per_type():
    items, error = load_catalog()
    assert error is None
    originals = defaultdict(set)
    problems = defaultdict(set)
    for item in items:
        code = item['type_code']
        if code in CORE_M1_TYPES:
            prepared = prepare_target(item['target_text'])
            assert prepared.learning_type_code == code
            originals[code].add(item['source_id'])
            problems[code].add(prepared.problem.key)
    assert set(originals) == CORE_M1_TYPES.keys()
    assert all(len(originals[code]) == len(problems[code]) == 5 for code in CORE_M1_TYPES)

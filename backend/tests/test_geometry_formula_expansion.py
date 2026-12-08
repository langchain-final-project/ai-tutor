"""도형 공식과 보기별 풀이 근거를 정확한 식으로 확인한다."""

import pytest
from app.tutor.geometry_problem import read_geometry


@pytest.mark.parametrize(('prompt', 'code', 'wrong', 'answer', 'proof'), [
    ('십각형의 한 꼭짓점에서 그을 수 있는 대각선의 개수를 구하여라.',
     '7206003', '8개', '7개', ('10-3=7',)),
    ('한 꼭짓점에서 그을 수 있는 대각선의 개수가 8개인 다각형을 구하여라.',
     '7206003', '십이각형', '십일각형', ('n=8+3',)),
    ('대각선의 개수가 27개인 다각형의 이름을 구하여라.',
     '7206005', '십각형', '구각형', ('n(n-3)/2=27',)),
    ('내각의 크기의 합이 1980°인 다각형의 변의 개수를 구하여라.',
     '7206018', '12개', '13개', ('(n-2)*180=1980',)),
    ('정이십각형의 한 외각의 크기를 구하여라.',
     '7206025', '162°', '18°', ('360/20=18',)),
    ('한 외각의 크기가 40°인 정다각형의 이름을 구하여라.',
     '7206025', '구각형', '정구각형', ('n=360/40',)),
    ('원의 둘레의 길이가 14πcm인 원의 넓이를 구하여라.',
     '7206042', '49πcm', '49πcm²', ('r=C/(2π)', 'S=πr²')),
    ('원의 넓이가 25πcm²인 원의 둘레를 구하여라.',
     '7206042', '10πcm²', '10πcm', ('r^2=25', 'C=2πr')),
    ('지름의 길이가 8cm이고 호의 길이가 3πcm인 부채꼴의 넓이를 구하여라.',
     '7206045', '12πcm²', '6πcm²', ('r=d/2', 's=r*l/2')),
    ('호의 길이가 16cm이고 반지름의 길이가 10cm인 부채꼴의 넓이를 구하여라.',
     '7206045', '160cm²', '80cm²', ('s=r*l/2',)),
])
def test_formula_requires_relevant_proof_in_independent_work(prompt, code, wrong, answer, proof):
    problem = read_geometry(prompt)
    assert problem and problem.type_code == code
    assert problem.check_step(wrong, set())[:2] == (False, False)
    assert problem.check_step(answer, set(), require_reasoning=True)[:2] == (True, False)
    resolved = set()
    for line in proof:
        assert problem.check_step(line, resolved, require_reasoning=True)[0]
    assert problem.check_step(answer, resolved, require_reasoning=True)[:2] == (True, True)
    assert read_geometry(prompt, catalog_answer=answer) == problem
    assert read_geometry(prompt, catalog_answer=wrong) is None


@pytest.mark.parametrize('prompt', [
    '대각선의 개수가 26개인 다각형을 구하여라.',
    '내각의 크기의 합이 1990°인 다각형을 구하여라.',
    '한 외각의 크기가 37°인 정다각형의 이름을 구하여라.',
    '반지름이 2cm이고 호의 길이가 5πcm인 부채꼴의 넓이를 구하여라.',
    '반지름이 2cm이고 호의 길이가 6πm인 부채꼴의 넓이를 구하여라.',
    '반지름이 1/0cm인 원의 넓이를 구하여라.',
])
def test_formula_refuses_inconsistent_conditions(prompt):
    assert read_geometry(prompt) is None


def test_right_triangle_choices_check_a_comparison_for_every_option():
    prompt = '다음 중 직각삼각형이 아닌 것을 모두 골라라. ㄱ. 3, 4, 5; ㄴ. 4, 6, 8; ㄷ. 1, √2, √3'
    problem = read_geometry(prompt)
    assert problem and problem.type_code == '8208014'
    assert read_geometry(prompt, catalog_answer='②') == problem
    assert read_geometry(prompt, catalog_answer='①,③') is None
    assert problem.check_step('ㄱ,ㄷ', set())[2] == 'pythagorean_choices_changed'
    assert problem.check_step('ㄱ: 3²+4²≠5²', set())[2] == 'pythagorean_square_comparison'
    assert problem.check_step('ㄴ: 4²+6²>8²', set())[2] == 'pythagorean_square_comparison'
    assert problem.check_step('ㄴ: 7²+1²<8²', set())[:2] == (False, False)
    resolved = set()
    for line in ('ㄱ: 3²+4²=5²', 'ㄴ: 4²+6²≠8²'):
        assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('ㄴ', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('ㄷ: (√2)²+1²=(√3)²', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('ㄴ', resolved, require_reasoning=True)[:2] == (True, True)

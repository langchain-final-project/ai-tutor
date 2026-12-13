"""Verified help must explain the result, while scaffold stops one step earlier."""

import pytest

from app.tutor.geometry_triangles import prepare_triangles
from app.tutor.radical_practice import read_radical_practice


@pytest.mark.parametrize(('facts', 'criterion', 'evidence'), [
    ('AB=5, BC=4, DE=5, EF=4, ∠B=50°, ∠E=50°', 'SAS', ('AB=DE', 'BC=EF', '∠ABC=∠DEF', '끼인각')),
    ('AB=5, BC=4, AC=3, DE=5, EF=4, DF=3', 'SSS', ('AB=DE', 'BC=EF', 'AC=DF', '세 쌍')),
    ('∠A=41°, ∠B=60°, ∠D=41°, ∠E=60°, AB=7, DE=7', 'ASA', ('AB=DE', '∠BAC=∠EDF', '∠ABC=∠DEF', '양 끝')),
])
def test_congruence_explains_only_an_established_criterion(facts, criterion, evidence):
    problem, _ = prepare_triangles(f'두 삼각형 △ABC와 △DEF의 합동 조건을 말하여라. {facts}.')
    answer = problem.help({}, 'answer')
    assert criterion in answer and all(claim in answer for claim in evidence)
    scaffold = problem.help({}, 'scaffold')
    assert scaffold != problem.help({}, 'hint')
    assert criterion not in scaffold


def test_sas_uses_the_correct_vertex_for_nonstandard_correspondence():
    target = 'AC=CD, BC=CE일 때 △ABC와 △DEC가 합동인 이유를 구하세요.'
    problem, _ = prepare_triangles(target, 'A-C-D는 일직선, B-C-E는 일직선.')
    answer = problem.help({}, 'answer')
    assert all(part in answer for part in ('AC=CD', 'BC=CE', '∠ACB=∠DCE', 'SAS'))
    wrong = {'first_error_step_id': '1', 'steps': [{'step_id': '1', 'reason': '끼인각을 확인해 보세요.'}]}
    assert problem.help(wrong, 'scaffold') == wrong['steps'][0]['reason']


@pytest.mark.parametrize(('number', 'factors', 'root'), [
    ('50', '25×2', '5√2'),
    ('72', '36×2', '6√2'),
    ('108', '36×3', '6√3'),
])
def test_square_factors_and_both_signs(number, factors, root):
    problem = read_radical_practice(f'{number}의 제곱근을 모두 구하여라.')
    answer = problem.help({}, 'answer')
    assert all(piece in answer for piece in (f'{number}={factors}', f'±{root}', '부호'))
    scaffold = problem.help({}, 'scaffold')
    assert factors in scaffold and root not in scaffold
    assert scaffold != problem.help({}, 'hint')


@pytest.mark.parametrize(('query', 'result'), [
    ('0의 제곱근을 모두 구하여라.', '0 하나'),
    ('16의 음의 제곱근을 구하여라.', '음의 제곱근은 -4'),
    ('18의 양의 제곱근을 구하여라.', '양의 제곱근은 3√2'),
    ('1/2의 양의 제곱근을 구하여라.', '양의 제곱근은 √2/2'),
])
def test_answer_respects_zero_and_sign_restrictions(query, result):
    problem = read_radical_practice(query)
    answer = problem.help({}, 'answer')
    assert result in answer and '±' not in answer

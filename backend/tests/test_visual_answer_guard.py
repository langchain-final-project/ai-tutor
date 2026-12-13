"""Guard public hints against equivalent disclosures of Terra's private answer."""

import pytest

from app.tutor.session_service import run_turn
from app.tutor.visual_service import _answer_leak


def test_final_count_after_an_arithmetic_chain_is_still_an_answer_disclosure():
    assert _answer_leak('전체 학생 수는 10÷0.4=25명입니다.', '25명', '전체 학생 수를 구하여라.')
from test_visual_tutor import Solver, problem, request


LENGTH = 'AC=8cm인 삼각형에서 OB의 길이를 구하여라.'
ANGLE = '∠PQR의 크기를 구하여라.'
SUM = '절댓값이 가장 큰 수와 작은 수의 합을 구하시오.'
CHOICE = '다음 중 옳은 것을 고르시오.'


@pytest.mark.parametrize(('answer', 'target', 'message'), [
    ('8', LENGTH, 'OB는 8cm입니다. 반지름의 성질을 확인해 볼까요?'),
    ('OB=8 cm', LENGTH, r'\(BO=80\,\mathrm{mm}\)'),
    ('정답은 0.08m', LENGTH, 'OB가 8센티미터이니 다음 식을 적어 보세요.'),
    ('0.08m', LENGTH, 'OB=8cm'),
    ('2m²', 'S의 값을 구하시오.', r'\(S = 20000 \mathrm{cm}^{2}\)'),
    ('0.5L', 'V의 값을 구하시오.', 'V는 500cm³입니다.'),
    ('60°', ANGLE, '∠PQR은 60도예요.'),
    (r'\(60^{\circ}\)', ANGLE, r'\(\angle RQP=60^\circ\)'),
    ('-7/2', SUM, '두 수의 합은 -3.5예요.'),
    ('-3.5', SUM, '합은 -7 / 2예요.'),
    ('−3.5', SUM, r'합은 \(-\frac{7}{2}\)입니다.'),
    ('0.25', '확률을 구하시오.', '구하는 값은 25%예요.'),
    ('30명', '전체 학생은 몇 명인가요?', '전체는 30명이에요.'),
    ('3', CHOICE, '3번을 고르세요.'),
    ('③', CHOICE, '3번이 맞아요.'),
    ('3번', CHOICE, '③을 선택하세요.'),
    ('x+2y', '다항식을 정리하시오.', r'마지막에 \(x + 2y\)를 쓰세요.'),
])
def test_blocks_direct_conclusions_and_equivalent_representations(answer, target, message):
    assert _answer_leak(message, answer, target)


@pytest.mark.parametrize(('answer', 'target', 'message'), [
    ('8cm', LENGTH, 'AC의 길이는 8cm입니다. 그다음 단계는 무엇일까요?'),
    ('8cm', LENGTH, '8cm와 같은 길이로 표시한 곳을 찾아보세요.'),
    ('8cm', LENGTH, 'OB=8cm+2cm인 경우를 생각해 보세요.'),
    ('8cm', LENGTH, 'OB=80cm'),
    ('2m²', 'S의 값을 구하시오.', 'S는 2m³입니다.'),
    ('0.5L', 'V의 값을 구하시오.', 'V는 500cm²입니다.'),
    ('60°', ANGLE, '다른 각인 ∠ABC는 60도예요.'),
    ('-7/2', SUM, '중간값은 -3.5입니다.'),
    ('-7/2', SUM, '왼쪽 식에서 -7/2를 빼면 어떻게 될까요?'),
    ('-7/2', SUM, '합은 3.5예요.'),
    ('30명', '전체 학생은 몇 명인가요?', '한 조에 130명이 있다고 생각해 볼까요?'),
    ('3', CHOICE, '3번 조건과 4번 조건의 차이를 확인하세요.'),
    ('③', CHOICE, '③을 먼저 검토해 보세요.'),
    ('3번', CHOICE, '3번을 고르면 안 되는 이유를 살펴보세요.'),
    ('2/0', SUM, '합은 2/0이에요.'),
])
def test_does_not_hide_givens_intermediate_values_or_option_references(answer, target, message):
    assert not _answer_leak(message, answer, target)


def test_replaced_hint_does_not_count_as_help_or_reveal_but_explicit_answer_is_allowed():
    class EquivalentHint(Solver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated['result']['solution']['final_answer'] = 'AB=0.12m'
            return generated

    client = EquivalentHint('AB는 12cm입니다.')
    item = problem()
    first = run_turn(item, {}, [], request(), visual_client=client)
    assert first['response']['reason'] == 'visual_answer_leak_blocked'
    assert '12' not in first['response']['message']
    assert not first['state']['answer_revealed'] and not first['state']['hint_count']
    answer = run_turn(item, first['state'], [], request('answer'), visual_client=client)
    assert answer['response']['message'].startswith('AB=0.12m')
    assert answer['state']['answer_revealed']

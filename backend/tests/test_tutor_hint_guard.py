"""Exercise actual task parsers against generated-style prose, without inference."""

import pytest

from app.tutor.session_evidence import collect_evidence
from app.tutor.tutor_hint_guard import unsafe_hint
from experiments.tutor_curriculum import examples, problem


def evidence(unit, n=3):
    item = next(example for example in examples(n) if example.unit == unit)
    return collect_evidence({'problem': problem(item), 'request': {'intent': 'hint'}, 'state': {}})


@pytest.mark.parametrize(('unit', 'text'), [
    ('m1-s1-numbers', '(5-7)×3+5 = (-2)×3+5 = -6+5 = -1입니다.'),
    ('m1-s1-coordinates', '기준점에서 4칸 이동하므로 5 + 4×3 = 17입니다.'),
    ('m1-s1-coordinates', '5+12=17이 되는 거죠? 맞나요?'),
    ('m1-s2-geometry', '두 변과 그 끼인각이 같으므로 SAS(변-각-변) 조건으로 합동입니다.'),
    ('m1-s2-plane', '8각형의 내각 합은 1080도입니다.'),
    ('m1-s2-solid', r'부피는 \(5^2 \times 7 \times \pi = 175\pi \mathrm{cm}^3\)입니다.'),
    ('m1-s2-statistics', '도수는 10명이므로 전체 학생 수는 10 ÷ 0.4 = 25명입니다.'),
    ('m2-s1-numbers', '11/16은 분모의 소인수가 2뿐이므로 유한소수입니다.'),
    ('m2-s1-numbers', '분모 16을 소인수분해해 보세요. 16 = 2⁴이면 유한소수입니다.'),
    ('m2-s2-shapes', '외심이므로 AO = OC = OB이고 OB = 5cm입니다.'),
    ('m2-s2-shapes', 'OA=OB=OC=5cm'),
    ('m2-s2-shapes', 'BO는 50mm입니다.'),
    ('m2-s2-shapes', 'OA = 5cm입니다. 따라서 OB도 5cm입니다.'),
    ('m2-s2-similarity', 'BC = √(625 - 225) = √400 = 20cm입니다.'),
    ('m2-s2-probability', '두 사건이 독립이므로 1/2 × 2/3 = 1/3입니다.'),
    ('m3-s1-real', r'제곱근은 \(\pm\sqrt{50}\)입니다.'),
    ('m3-s1-real', '50의 제곱근은 √50, -√50입니다.'),
    ('m3-s1-real', '50의 제곱근은 √50 = √(25×2) = 5√2입니다.'),
    ('m3-s1-real', '√50 = 5√2로 정리해요. 반대 부호인 -5√2도 있어요.'),
    ('m3-s1-equations', '따라서 x=1 또는 x=5입니다.'),
    ('m3-s1-functions', '증가량은 80-20=60입니다.'),
    ('m3-s2-trigonometry', 'sin A는 대변/빗변이므로 5/13입니다.'),
    ('m3-s2-trigonometry', r'\(\sin A=\frac{5}{13}\)입니다.'),
    ('m3-s2-circles', '∠APB=105°입니다.'),
    ('m3-s2-circles', '∠APB=180°-∠AOB=105°'),
    ('m3-s2-statistics', '세 자료의 평균은 (3+5+7)/3 = 5입니다.'),
])
def test_generated_conclusions_are_checked_against_the_actual_goal(unit, text):
    assert unsafe_hint(text, evidence(unit)) == 'terminal_answer_removed'


@pytest.mark.parametrize(('unit', 'text'), [
    ('m1-s1-numbers', '괄호 안의 5-7은 -2로 계산돼요. 그 다음 -2×3을 먼저 해보세요.'),
    ('m1-s1-coordinates', '변화량은 3×4=12입니다. 기준점을 확인해 볼까요?'),
    ('m1-s2-geometry', 'SSS, SAS, ASA 중 주어진 조건과 일치하는 것을 골라 볼까요?'),
    ('m1-s2-solid', '밑면의 넓이는 25π cm²입니다. 높이와 연결해 보세요.'),
    ('m1-s2-statistics', '도수는 10명이고 전체의 40%예요. 10 ÷ 0.4로 계산해 보세요.'),
    ('m2-s1-numbers', '기약분수의 분모에 소인수가 2와 5뿐이면 유한소수입니다.'),
    ('m2-s1-numbers', '유한소수인지 순환소수인지 직접 판단해 볼까요?'),
    ('m2-s2-shapes', '주어진 AC의 길이는 6cm입니다. 모든 꼭짓점까지의 거리를 비교해 보세요.'),
    ('m2-s2-similarity', 'BC²=625-225=400입니다. 빗변과 직각변을 확인하세요.'),
    ('m2-s2-probability', '동전 뒷면이 나올 확률은 1/2입니다. 주사위 조건도 살펴볼까요?'),
    ('m3-s1-real', '제곱근은 제곱하여 주어진 수가 되는 수입니다. x²=50에서 시작해요.'),
    ('m3-s2-trigonometry', r'\(\tan A=\frac{5}{12}\)이므로 빗변을 구해 볼까요?'),
    ('m3-s2-circles', '두 각 ∠OAP와 ∠OBP가 각각 90°임을 확인하세요.'),
    ('m3-s2-statistics', '평균을 구할 때는 자료를 모두 더한 뒤 자료 수로 나눠요.'),
])
def test_preserves_intermediate_work_and_general_principles(unit, text):
    assert unsafe_hint(text, evidence(unit)) is None


@pytest.mark.parametrize('n', [1, 2, 4, 5])
def test_changed_givens_change_the_disclosure_check(n):
    observed = evidence('m1-s1-coordinates', n)
    assert unsafe_hint(f'구하는 좌표는 {n + 14}입니다.', observed) == 'terminal_answer_removed'
    assert unsafe_hint('중간값은 17입니다.', observed) is None


@pytest.mark.parametrize('text', [
    '외심은 세 꼭짓점에서 같은 거리にある 점입니다.',
    '대변은 각 A의 против변입니다.',
    '사인 값은 대변/斜변입니다.',
    '기울기는 얼마나 steep하게 오르는지 말해요.',
    '이 식을 展开해서 계산해 보세요.',
])
def test_unexpected_language_is_not_shown(text):
    assert unsafe_hint(text, {}) == 'unexpected_language'


@pytest.mark.parametrize('text', [
    r'각 θ를 정하고 \(\sin \theta\)와 \(\cos \theta\)를 비교하세요.',
    r'점 ABCDE와 \(\overline{AB}\), \(\sqrt{2}\), \(\arctan x\)를 살펴보세요.',
    r'\(\begin{aligned}a+b&=b+a\end{aligned}\)의 양쪽을 비교해 볼까요?',
    '기울기는 Δy / Δx로 구해요. SAS와 ASA 조건을 구별할 수 있나요?',
])
def test_math_notation_does_not_trigger_language_guard(text):
    assert unsafe_hint(text, {}) is None


def test_equation_zero_is_not_a_zero_leading_term():
    observed = evidence('m3-s1-equations')
    assert unsafe_hint('이차항이 0이 되는 형태로 주어졌어요.', observed) == 'generated_math_not_verified'
    assert unsafe_hint('한쪽이 0인 식이므로 다른 쪽을 인수분해해 보세요.', observed) is None

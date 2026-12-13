"""Check proof and conclusion boundaries through the shared submission path."""
import pytest

from app.tutor.linear_function import read_linear_function
from app.tutor.session_service import run_turn
from experiments.evaluate_tutor import NoProvider


def submit(question, *lines):
    problem = dict(source_text=question, target_text=question, input_kind='text', target_confirmed=True,
                   subject='mathematics', attempt_mode='independent', input_version_number=1)
    steps = [dict(id=str(i), text=text, state='active') for i, text in enumerate(lines, 1)]
    return run_turn(problem, {}, [], dict(intent='submit', student_text='', steps=steps),
                    model_client=NoProvider(), visual_client=NoProvider())


ABSOLUTE = '다음 수 중 절댓값이 가장 큰 수와 가장 작은 수의 합을 구하시오. -2.4, 1/2, -4, -2, 3'
QUADRATIC = '이차함수 y=3x²+2x-1에서 x=-3일 때 y의 값을 구하여라.'
PROPORTION = '정비례 관계 y=-4x에서 x=-6일 때 y의 값을 구하시오.'
PRODUCT = '다음 식을 간단히 하시오. (3a²b)³'
RADICAL = '다음 식을 간단히 하시오. √75 - √12'


@pytest.mark.parametrize('question, work', [
    (ABSOLUTE, ('절댓값이 가장 큰 수는 -4이고 가장 작은 수는 1/2이다.', '-4+1/2=-3.5')),
    (ABSOLUTE, ('절대값이 가장 작은 수는 1/2이며, 절댓값이 가장 큰 수는 -4입니다.', '-7/2')),
    (QUADRATIC, ('y=3×(-3)²+2×(-3)-1', 'y=27-6-1=20')),
    (PROPORTION, ('y=-4×(-6)', '따라서 y는 24입니다.')),
    (PRODUCT, ('3³×a⁶×b³', '27a⁶b³')),
    (RADICAL, ('5√3-2√3', '3√3')),
    ('이차방정식 x²-16=0을 풀어라.', ('따라서 (x+4)(x-4)=0', 'x=-4', '∴ x=4')),
])
def test_supported_reasoning_earns_independent_credit(question, work):
    result = submit(question, *work)
    assert result['state']['independent_verified'], result['response']['verification']


@pytest.mark.parametrize('question, work', [
    (ABSOLUTE, ('절댓값이 가장 큰 수는 4이고 가장 작은 수는 1/2이다.', '-4+1/2=-3.5')),
    (ABSOLUTE, ('절댓값이 가장 큰 수는 -4이고 가장 작은 수는 1/2이 아니다.', '-7/2')),
    (QUADRATIC, ('y=20',)),
    (QUADRATIC, ('y=3×(-3)²+2×(-3)-1', 'y=27+6-1', 'y=20')),
    (QUADRATIC, ('f(3)=20', 'y=20')),
    (PROPORTION, ('y=-4×6', 'y=24')),
    (PRODUCT, ('3a⁶b³', '27a⁶b³')),
    (RADICAL, ('4√3-√3', '3√3')),
])
def test_a_correct_number_cannot_hide_missing_or_incorrect_work(question, work):
    result = submit(question, *work)
    assert not result['state']['solved']
    assert not result['state']['independent_verified']


def test_invalid_proportion_is_not_silently_read_as_a_linear_function():
    assert read_linear_function(PROPORTION.replace('-4x', '-4x+1')) is None

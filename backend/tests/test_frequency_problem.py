from fractions import Fraction

import pytest

from app.tutor.frequency_problem import FREQUENCY_TOTAL_TYPE, FrequencyTableTotal, read_frequency_total


@pytest.mark.parametrize('notation', ['$0.25$', r'$\frac{1}{4}$', r'$25\%$'])
def test_relative_frequency_forms_reuse_same_exact_total(notation):
    text = f'어떤 계급의 도수가 8이고 이 계급의 상대도수가 {notation}일 때, 도수의 총합을 구하여라.'
    problem = read_frequency_total(text)
    assert problem is not None
    assert problem.type_code == FREQUENCY_TOTAL_TYPE
    assert problem.ratio == Fraction(1, 4)
    assert problem.target == '(1/4)*x=8'
    assert problem.answer == 32
    assert problem.key == FrequencyTableTotal(16, 18, 25, 8).key
    assert problem.work_text(r'25\%x=8') == '(1/4)x=8'
    assert problem.work_text('$32$') == 'x=32'
    assert problem.work_text('왜 25%로 나누나요?') == '왜 25%로 나누나요?'
    assert problem.matches_answer('$32$')
    assert not problem.matches_answer('31')
    assert not problem.matches_answer('정답 후보는 32와 33이에요.')


@pytest.mark.parametrize('text', [
    '전체 도수가 40이고, 이 계급의 상대도수가 0.3일 때 이 계급의 도수를 구하여라.',
    '어떤 계급의 도수가 12이고 이 계급의 상대도수가 0일 때, 전체 도수를 구하여라.',
    '어떤 계급의 도수가 11이고 이 계급의 상대도수가 40%일 때, 전체 도수를 구하여라.',
    '어떤 계급의 도수가 12이고 이 계급의 상대도수가 120%일 때, 전체 도수를 구하여라.',
    '어떤 계급의 도수가 1 2이고 이 계급의 상대도수가 0.3일 때, 전체 도수를 구하여라.',
    '어떤 계급의 도수가 12이고 이 계급의 상대도수가 0.3일 때, 전체 도수를 구하여라.\n[사진에서 확인한 조건]',
    '150cm 미만인 학생은 12명이고 이는 1학년 전체의 25%를 차지할 때, 2학년 전체 학생 수를 구하여라.',
    '어떤 가반에서 상대도수가 25%인 계급의 학생 수가 8명이었다. 나반 전체 학생 수를 구하여라.',
    '상대도수가 25%인 계급의 학생 수가 8명이었다. 나반 전체 학생 수를 구하여라.',
])
def test_different_targets_and_invalid_facts_cannot_be_promoted(text):
    assert read_frequency_total(text) is None


def test_same_explicit_grade_and_class_are_supported():
    grade = '150cm 미만인 학생은 12명이고 이는 1학년 전체의 25%를 차지할 때, 1학년 전체 학생 수를 구하여라.'
    classroom = '어떤 가반에서 상대도수가 25%인 계급의 학생 수가 8명이었다. 가반 전체 학생 수를 구하여라.'
    assert read_frequency_total(grade).answer == 48
    assert read_frequency_total(classroom).answer == 32


def test_total_frequency_help_waits_for_explicit_answer():
    problem = FrequencyTableTotal(16, 18, 40, 12)
    assert '30' not in problem.help({'first_error_step_id': None}, 'first_hint')
    assert '40%' in problem.help({'first_error_step_id': None}, 'first_hint')
    assert '30' not in problem.help({'first_error_step_id': 's1'}, 'error_hint')
    assert '30명' in problem.help({'first_error_step_id': None}, 'answer')
    assert problem.matches_answer('30명')
    assert not problem.matches_answer('30개')

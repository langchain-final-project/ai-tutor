from fractions import Fraction

import pytest

from app.tutor.frequency_problem import FREQUENCY_TOTAL_TYPE, FrequencyTableTotal, read_frequency_total
from app.tutor.problem_target import prepare_session_target
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from app.tutor.visual_problem import prepare_visual_problem


_PHOTO_STEM = ('다음 도수분포표에서 16초 이상 18초 미만인 계급에 속하는 학생이 전체의 40%일 때 '
               '전체 학생은 몇 명인지 구하시오.')
_CONFIRMED_ROW = '16초 이상 18초 미만인 계급의 도수는 12명'


def test_confirmed_frequency_table_route_survives_incidental_histogram_mention():
    body = '히스토그램을 바탕으로 정리한 자료이다. ' + _PHOTO_STEM
    prepared = prepare_session_target({
        'input_kind': 'photo',
        'target_confirmed': True,
        'target_text': body,
        'source_text': f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{_CONFIRMED_ROW}',
        'visual_context': {'kind': '표', 'confirmed_conditions': _CONFIRMED_ROW},
    })
    assert prepared.clarification is None
    assert prepared.learning_type_code == FREQUENCY_TOTAL_TYPE
    assert prepared.problem.answer == 30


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


@pytest.mark.parametrize('source', (
    '<table class="counts"><caption>달리기 기록</caption><tbody><tr><td>16~18</td>'
    '<td class="value" data-source="ocr">VALUE</td></tr></tbody></table>',
    '| 기록(초) | 도수(명) |\n| :--- | ---: |\n| 16~18 | VALUE |\n| 18~20 | [판독 불가] |',
    '16~18 | VALUE |',
    '16초 이상 18초 미만: VALUE',
    '16−18：VALUE',
    '기록(초)\t도수(명)\n16~18\tVALUE',
    r'\(16 \sim 18\): VALUE',
    r'\begin{array}{|c|c|}\hline 16 \sim 18 & VALUE \\ \end{array}',
))
def test_confirmed_frequency_photo_compares_selected_source_cell_across_table_formats(source):
    def prepare(value):
        return prepare_visual_problem(_PHOTO_STEM + '\n' + source.replace('VALUE', value), _CONFIRMED_ROW)

    confirmed, question = prepare('12')
    assert confirmed.answer == 30 and question is None
    conflict, question = prepare('13')
    assert conflict is None and '도수가 달라요' in question


@pytest.mark.parametrize('source', (
    '',
    '<table><tbody><tr><td>16~18</td><td class="unreadable">&nbsp;</td></tr></tbody></table>',
    '|16~18||',
    '16~18\t',
    '16~18: [판독 불가]',
))
def test_confirmed_frequency_photo_allows_absent_or_empty_ocr_cell(source):
    confirmed, question = prepare_visual_problem(_PHOTO_STEM + '\n' + source, _CONFIRMED_ROW)
    assert confirmed.answer == 30 and question is None


@pytest.mark.parametrize('source', (
    '<table><tbody><tr><td>16~18</td><td>13</td></tr>',
    '<table><tr><td rowspan="2">16~18</td><td>13</td></tr></table>',
    r'\begin{array}{cc}16 \sim 18 & 13',
    '|16~18|13|7|',
    '16~18 13',
    '16~18: 13명?',
))
def test_confirmed_frequency_photo_asks_again_for_malformed_selected_source_cell(source):
    problem, question = prepare_visual_problem(_PHOTO_STEM + '\n' + source, _CONFIRMED_ROW)
    assert problem is None and '본문 표' in question

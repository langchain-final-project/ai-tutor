from fractions import Fraction

import pytest

from app.tutor.frequency_percentage import prepare_frequency_percentage_photo, read_frequency_percentage


STEM = ('다음은 어느 중학교 학생들의 몸무게를 조사하여 나타낸 도수분포표이다. '
        '몸무게가 50 kg 이상 70 kg 미만인 학생은 전체의 몇 %인가?')
NOTES = '30~40:14\n?~50:25\n50~60:A\n60~70:4\n70~80:1\n합계:50'


def test_an_unreadable_excluded_boundary_keeps_the_confirmed_table_without_guessing():
    problem, clarification = prepare_frequency_percentage_photo(STEM, NOTES)
    assert clarification is None
    assert problem.rows[1].lower is None
    assert problem.missing_count == 6
    assert problem.answer == Fraction(20)
    assert [row.interval for row in problem.selected] == ['50~60', '60~70']
    assert read_frequency_percentage(problem.recommendation_text).key == problem.key
    confirmed = NOTES.replace('?~50', '40~50').replace('50~60:A', '50~60:6')
    assert read_frequency_percentage(STEM + '\n' + confirmed).key == problem.key


@pytest.mark.parametrize(('stem', 'notes'), [
    (STEM, NOTES.replace('50~60:A', '?~60:A')),
    (STEM.replace('50 kg 이상', '55 kg 이상'), NOTES),
    (STEM, NOTES.replace('60~70:4', '60~70:B')),
    (STEM, NOTES.replace('합계:50', '합계:40')),
    ('전체 학생 수는 60명이다. ' + STEM, NOTES),
    (STEM + '<table><tr><td rowspan="2">50~60</td><td>8</td></tr></table>', NOTES),
])
def test_needed_or_contradictory_table_facts_ask_for_confirmation(stem, notes):
    problem, clarification = prepare_frequency_percentage_photo(stem, notes)
    assert problem is None
    assert clarification
    assert '20%' not in clarification


def test_unsupported_lower_bound_is_not_reinterpreted_as_an_upper_only_ask():
    unsupported = STEM.replace('50 kg 이상', '50 kg 초과')
    assert read_frequency_percentage(unsupported + '\n' + NOTES) is None


def test_html_to_plain_display_preserves_a_single_empty_cell_and_exact_decimal_answer():
    html = ('다음 표는 학생 전체의 키를 조사해 만든 도수분포표이다. '
            '키가 150 cm 이상 160 cm 미만인 학생은 전체의 몇 %인가? '
            '<table><tbody><tr><th colspan="2">키(cm)</th><th>학생 수(명)</th></tr>'
            '<tr><td colspan="2">140~150</td><td>3</td></tr>'
            '<tr><td colspan="2">150~160</td><td></td></tr>'
            '<tr><td colspan="2">160~170</td><td>2</td></tr>'
            '<tr><td colspan="2">합계</td><td>8</td></tr></tbody></table>')
    problem = read_frequency_percentage(html)
    assert problem.matches_answer(r'$37.5\%$')
    assert not problem.matches_answer('37.5명')
    assert '<table>' not in problem.recommendation_text
    assert '150~160: □' in problem.recommendation_text
    assert read_frequency_percentage(problem.recommendation_text).key == problem.key


@pytest.mark.parametrize('line', ['10/50=20%', '10/50*100=20%', '100*10/50=20', '20%', '백분율=20%'])
def test_percent_work_accepts_equivalent_arithmetic(line):
    problem = read_frequency_percentage(STEM + '\n' + NOTES)
    assert problem.check_step('비율=0.2')[:3] == (True, False, 'frequency_ratio_verified')
    assert problem.check_step(line)[:3] == (True, True, 'frequency_percentage_verified')


def test_work_distinguishes_wrong_class_from_wrong_percentage():
    problem = read_frequency_percentage(STEM + '\n' + NOTES)
    assert problem.check_step('구간=50~60,60~70,70~80')[:3] == (False, False, 'frequency_range_mismatch')
    assert problem.check_step('A=6')[:3] == (True, False, 'frequency_blank_verified')
    assert problem.check_step('A+4=10')[:3] == (True, False, 'frequency_subtotal_verified')
    assert problem.check_step('10/50*100=25%')[:3] == (False, False, 'frequency_percentage_mismatch')


def test_multiline_question_can_use_an_exact_fractional_percentage():
    text = ('다음은 도수분포표이다.\n키가 10 cm 이상 20 cm 미만인 학생은 전체의 몇 %인가?\n'
            '10~20: 1\n20~30: 2\n합계: 3')
    problem = read_frequency_percentage(text)
    assert problem.matches_answer(r'$\frac{100}{3}\%$')
    assert problem.check_step('100/3%')[:2] == (True, True)
    assert problem.check_step('구간도수=1명')[:2] == (True, False)

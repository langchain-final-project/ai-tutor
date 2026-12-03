from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.learning_catalog import _numbered_answer
from app.tutor.statistics_practice import (
    DEVIATION, MEAN, MEDIAN, MODE, STANDARD_DEVIATION, STATISTICS_TYPES, VARIANCE, WEIGHTED_MEAN,
    matches_catalog_answer, prepare_statistics_photo, read_statistics,
)
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING


MANIFEST = Path(__file__).parents[1] / 'app/tutor/learning_curated_statistics.json'
PHOTO_PROMPT = '다음 도수분포표의 평균을 구하여라.'
PHOTO_ROWS = '계급(점) | 도수(명)\n5~10 | 1\n10~15 | 3\n15~20 | 4\n20~25 | 2\n합계 | 10'


def test_thirty_five_distinct_statistical_sources_agree_with_calculation():
    entries = json.loads(MANIFEST.read_text(encoding='utf-8'))
    assert Counter(entry['type_code'] for entry in entries) == dict.fromkeys(STATISTICS_TYPES, 5)
    sources, keys = set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in entries:
            row = bank.execute('''SELECT * FROM questions q WHERE id=? AND NOT EXISTS (
                SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)
            ''', (entry['question_id'],)).fetchone()
            assert row is not None and row['source_topic_code'] == entry['type_code']
            assert not row['figure_text'] and row['question_type'] == '단답형'
            for column, digest in (('question_text', 'source_text_sha256'), ('answer', 'source_answer_sha256')):
                assert sha256(canonical(row[column]).encode()).hexdigest() == entry[digest]
            answer = row['answer']
            if 'subquestion' in entry:
                answer = _numbered_answer(answer, entry['subquestion'])
            problem = read_statistics(entry['target_text'])
            assert problem.type_code == row['source_topic_code']
            assert matches_catalog_answer(problem, answer)
            assert row['source_id'] not in sources and problem.key not in keys
            sources.add(row['source_id'])
            keys.add(problem.key)


@pytest.mark.parametrize('code, prompt, steps, wrong, bare', [
    (MEAN, '다음 자료의 평균을 구하여라. 1, 5, 6',
     ['평균=(1+5+6)/3=4'], '평균=(1+4+7)/3=4', '4'),
    (MEDIAN, '다음 자료의 중앙값을 구하여라. 8, 5, 2, 1',
     ['정렬=8,5,2,1', '중앙값=3.5'], '정렬=1,2,8,5', '3.5'),
    (MODE, '다음 자료의 최빈값을 구하여라. 2,3,7,7,7,8,9,9,9',
     ['도수=2:1,3:1,7:3,8:1,9:3', '최빈값=7과 9'], '도수=7:3,9:2', '7, 9'),
    (DEVIATION, '각 변량의 편차를 구하여라. 12,8,15,9,6',
     ['평균=(12+8+15+9+6)/5=10', '편차=2,-2,5,-1,-4'], '편차=-2,2,-5,1,4', '2,-2,5,-1,-4'),
    (VARIANCE, '다음 자료의 분산을 구하여라.\n편차 자료: -2,-3,x,4,-2',
     ['x=3', '분산=((-2)^2+(-3)^2+3^2+4^2+(-2)^2)/5=8.4'], '분산=(4+9+9+16+4)/4', '8.4'),
    (STANDARD_DEVIATION, '다음 자료의 표준편차를 구하여라. 1, 2, 3, 4, 5',
     ['분산=(4+1+0+1+4)/5=2', '표준편차=√2'], '표준편차=2', '√2'),
    (WEIGHTED_MEAN, f'{PHOTO_PROMPT}\n{PHOTO_ROWS}',
     ['평균=(7.5*1+12.5*3+17.5*4+22.5*2)/10=16'], '평균=160/4=40', '16'),
])
def test_reasoning_and_first_wrong_step(code, prompt, steps, wrong, bare):
    problem = read_statistics(prompt)
    assert problem.type_code == code
    assert problem.check_step(wrong, set(), require_reasoning=True)[0] is False
    assert problem.check_step(bare, set(), require_reasoning=True)[:3] == (
        True, False, 'statistics_reasoning_required',
    )
    resolved = set()
    for step in steps[:-1]:
        assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(steps[-1], resolved, require_reasoning=True)[:2] == (True, True)


def test_weighted_formula_checks_pairing_even_when_the_result_coincides():
    problem = read_statistics(f'{PHOTO_PROMPT}\n0~10 | 1\n10~20 | 2\n20~30 | 1')
    assert problem.check_step('평균=(5*2+15*0+25*2)/4=15', set(), require_reasoning=True)[0] is False
    assert problem.check_step('평균=(5*1+15*2+25*1)/4=15', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('평균=(5*1+30+25*1)/4=15', set(), require_reasoning=True)[:2] == (True, True)
    empty_class = read_statistics(f'{PHOTO_PROMPT}\n0~10 | 1\n10~20 | 0\n20~30 | 1')
    assert empty_class.check_step('평균=(5*1+25*1)/2=15', set(), require_reasoning=True)[:2] == (True, True)


def test_hint_uses_the_first_error_in_the_verifier_report():
    problem = read_statistics(f'{PHOTO_PROMPT}\n{PHOTO_ROWS}')
    report = {'first_error_step_id': 's1', 'steps': [{'step_id': 's1', 'reason_code': 'statistics_count_incorrect'}]}
    assert '도수의 합' in problem.help(report, 'hint')


def test_zero_variance_and_multiple_equal_frequencies():
    sd = read_statistics('다음 자료의 표준편차를 구하여라. 3,3,3')
    assert sd.check_step('분산=(0+0+0)/2=0', set(), require_reasoning=True)[0] is False
    state = set()
    assert sd.check_step('분산=(0+0+0)/3=0', state, require_reasoning=True)[:2] == (True, False)
    assert sd.check_step('표준편차=√0=0', state, require_reasoning=True)[:2] == (True, True)
    mode = read_statistics('다음 자료의 최빈값을 구하여라. 1,1,2,2')
    assert mode.check_step('최빈값=없음', set())[:2] == (True, True)


def test_alternate_deviation_and_second_moment_formulas_show_actual_work():
    deviation = read_statistics('각 변량의 편차를 구하여라. 12,8,10')
    assert deviation.check_step('편차=12-10,8-10,10-10', set(), require_reasoning=True)[:2] == (True, True)
    variance = read_statistics('다음 자료의 분산을 구하여라. 1,2,3')
    assert variance.check_step('분산=(2+5+7)/3-2^2=2/3', set(), require_reasoning=True)[0] is False
    assert variance.check_step('분산=(1^2+2^2+3^2)/3-2^2=2/3', set(), require_reasoning=True)[:2] == (True, True)
    density = read_statistics('다음 자료의 표준편차를 구하여라. 1,2,3')
    assert density.check_step('표준편차=√((1^2+2^2+3^2)/3-2^2)', set(), require_reasoning=True)[:2] == (True, True)


def test_bare_answer_notation_and_repetition_do_not_supply_a_statistics_method():
    problem = read_statistics('다음 자료의 평균을 구하여라. 1,2')
    for expression in ('3/2', '(3/2)', r'\frac{3}{2}', '3/2=03/2', '3/2=1.5'):
        assert problem.check_step(expression, set(), require_reasoning=True)[2] == 'statistics_reasoning_required'
    assert problem.check_step('(1+2)/2=1.5', set(), require_reasoning=True)[:2] == (True, True)


def test_photo_uses_confirmed_rows_only():
    candidate = (f'{PHOTO_PROMPT}\n<table><tr><td>계급(점)</td><td>도수</td></tr>'
                 '<tr><td>5~10</td><td>11</td></tr><tr><td>10~15</td><td>2</td></tr></table>')
    problem, clarification = prepare_statistics_photo(candidate)
    assert problem is None and '원본 표' in clarification
    problem, clarification = prepare_statistics_photo(candidate, PHOTO_ROWS)
    assert clarification is None and problem.answer == 16
    checked = f'{candidate}\n{VISUAL_CONDITIONS_HEADING}\n{PHOTO_ROWS}'
    assert read_statistics(checked).key == problem.key
    assert prepare_statistics_photo(PHOTO_PROMPT, PHOTO_ROWS.replace('합계 | 10', '합계 | 9'))[0] is None
    assert prepare_statistics_photo(PHOTO_PROMPT, PHOTO_ROWS.replace('10~15 | 3', '10~16 | 3'))[0] is None
    assert prepare_statistics_photo('학생들의 평균을 구하여라.', '자료: 8, 7, 9')[0].answer == 8


def test_recommended_photo_question_has_one_goal_and_complete_data():
    assert read_statistics('다음 자료의 평균과 표준편차를 각각 구하여라. 1,3,5') is None
    assert read_statistics('다음 자료의 평균을 구하여라. 1,x,5') is None
    assert read_statistics('다음 자료의 분산을 구하여라.\n편차 자료: 1,x,□') is None
    assert read_statistics('다음 자료의 분산을 구하여라.\n편차 자료: 1,2,3') is None


def test_explicit_observation_count_checks_typed_and_confirmed_photo_data():
    prompt = '5명의 학생의 점수이다. 평균을 구하여라.'
    assert read_statistics(f'{prompt}\n자료: 1,2,3,4') is None
    assert prepare_statistics_photo(prompt, '자료: 1,2,3,4')[0] is None
    assert prepare_statistics_photo(prompt, '자료: 1,2,3,4,5')[0].answer == 3
    assert prepare_statistics_photo(f'11명의 학생을 조사했다. {PHOTO_PROMPT}', PHOTO_ROWS)[0] is None
    assert prepare_statistics_photo(f'10명의 학생을 조사했다. {PHOTO_PROMPT}', PHOTO_ROWS)[0].answer == 16


def test_a_photo_can_supply_values_for_deviations_explicitly_given_in_the_body():
    prompt = '다음 표는 학생 5명의 편차를 나타낸 것이다. 분산을 구하여라.'
    problem, clarification = prepare_statistics_photo(prompt, '자료: -2,-3,x,4,-2')
    assert not clarification and problem.given_deviations and problem.data[2] == 3
    assert problem_key_for_reordered_deviations(problem)


def problem_key_for_reordered_deviations(first):
    second = read_statistics('분산을 구하여라.\n편차 자료: x, -2, 4, -3, -2')
    return first.key == second.key


def test_unworkable_standard_deviation_is_not_routed_as_supported():
    # The exact radical arithmetic cannot represent a nonsquare radicand this large.
    assert read_statistics('다음 자료의 표준편차를 구하여라. 0, 999999, 1') is None

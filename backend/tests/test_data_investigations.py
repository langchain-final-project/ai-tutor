"""Test verified graphs and exact differences from theory through the learning cycle."""

import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

import pytest
from app.tutor.data_investigations import (
    BOX_COMPARISON,
    BOX_PLOT,
    DATA_INVESTIGATION_TYPES,
    EXPERIMENTAL_PROBABILITY,
    SCATTER_NO_ASSOCIATION,
    SCATTER_PLOT,
    SITUATION_GRAPH,
    matches_data_investigation_answer,
    read_data_investigation,
)
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture
SITUATION = ('시간에 따른 물의 양을 선분으로 이은 생활 상황 그래프를 그려라. 물의 양이 일정한 총 시간을 구하여라.'
             '\n가로축: 시간(분)\n세로축: 물의 양(L)\n좌표 자료: (0,0), (3,6), (7,6), (9,2)')
SCATTER = ('두 자료의 산점도를 그리고 x값이 2 이상이고 y값이 4 이하인 점의 개수를 구하여라.'
           '\n가로축: 연습 시간(시간)\n세로축: 기록(점)\n좌표 자료: (1,3), (2,3), (2,5), (4,4), (5,6)')
BOX = ('자료의 상자그림을 그리고 사분위범위를 구하여라. 자료 수가 홀수이면 중앙값을 빼고 양쪽을 나누어라.'
       '\n가로축: 점수(점)\n자료: 2, 4, 5, 6, 8, 9, 12')
COMPARE = ('두 집단의 상자그림을 같은 눈금에 그리고 중앙값과 사분위범위로 분포를 비교하여라.'
           '\n가로축: 점수(점)\n자료 A: 1, 2, 3, 4, 5\n자료 B: 2, 4, 6, 8, 10')
NO_ASSOCIATION = ('두 변량의 산점도를 그리고 상관관계의 방향을 판단하여라.'
                  '\n가로축: 길이(cm)\n세로축: 무게(g)\n좌표 자료: (1,2), (2,8), (3,7), (4,1), (5,4), (6,9), (7,2), (9,7), (11,3)')
EXPERIMENT = ('공정한 주사위를 여러 번 던져 실험의 상대도수와 이론확률을 비교하고, 어느 시행 기록이 이론확률에 더 가까운지 구하여라.'
              '\n같은 가능성인 전체 경우의 수: 6\n사건에 해당하는 경우의 수: 2\n기록 A: 20회 중 9회\n기록 B: 60회 중 21회')
MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/learning_authored_data_investigations.json'
NEW_INVESTIGATIONS = {BOX_COMPARISON, SCATTER_NO_ASSOCIATION}


def _plot(rows):
    return '@drawing ' + json.dumps({'rows': [[str(a), str(b)] for a, b in rows]}, ensure_ascii=False)


def _experiment_work(a='9/20', b='7/20', comparison='B', gaps=True):
    work = ['이론확률=1/3', f'기록 A의 상대도수={a}', f'기록 B의 상대도수={b}']
    if gaps:
        work.extend(('기록 A의 차이=7/60', '기록 B의 차이=|1/3-7/20|=1/60'))
    return tuple([*work, f'가까운 기록={comparison}'])


def test_situation_needs_both_marks_and_graph_interpretation():
    plot = read_data_investigation(SITUATION)
    assert plot.type_code == SITUATION_GRAPH and plot.answer == 4
    assert read_data_investigation(SITUATION.replace('(9,2)', '(3,5)')) is None
    assert read_data_investigation(SITUATION.replace('선분으로 이은 ', '')) is None
    assert read_data_investigation(SITUATION.replace('일정한 총 시간', '가장 큰 증가량')).answer == 6
    assert read_data_investigation(SITUATION.replace('일정한 총 시간', '가장 큰 감소량')).answer == 4
    resolved = set()
    assert plot.check_step(_plot(plot.expected_rows), resolved)[:3] == (True, False, 'data_plot_interpretation_required')
    assert plot.check_step('일정한 시간=7-3=5분', resolved)[2] == 'data_plot_interpretation'
    assert plot.check_step('일정한 시간=7-3=4분', resolved, require_reasoning=True)[:2] == (True, True)
    assert plot.check_drawing({'rows': [['0', '0'], ['0', '1']]})[2] == 'data_plot_duplicate'


def test_scatter_accepts_same_x_and_distinguishes_count_of_points_from_observations():
    extended = SCATTER + ', (2,3)'
    problem = read_data_investigation(extended)
    assert problem.type_code == SCATTER_PLOT
    assert len(problem.data) == 6 and len(problem.expected_rows) == 5 and problem.answer == 2
    assert read_data_investigation(extended.replace('점의 개수', '자료의 개수')).answer == 3
    assert problem.check_step(_plot(reversed(problem.expected_rows)), set())[2] == 'data_plot_interpretation_required'
    assert problem.check_step(_plot((*problem.expected_rows, (2, 3))), set())[2] == 'data_plot_duplicate'
    assert problem.check_step(_plot((*problem.expected_rows, (2, ''))), set())[2] == 'data_plot_partial'


def test_box_uses_median_halves_and_allows_quarter_unit_marks():
    original = read_data_investigation(BOX)
    assert original.box_values == (2, 4, 6, 9, 12)
    assert read_data_investigation(BOX.replace('중앙값을 빼고', '중앙값을 포함하고')) is None
    even = read_data_investigation(BOX.split('자료:')[0] + '자료: -2, 1, 2.5, 3, 4, 5.5, 6, 9')
    assert even.box_values == (-2, 1.75, 3.5, 5.75, 9)
    assert even.drawing['x_min'] < 0 and even.drawing['statistics']['x_step'] == 0.25
    correct = _plot(even.expected_rows)
    assert matches_data_investigation_answer(even, ['사분위범위=5.75-1.75=4', correct])
    assert matches_data_investigation_answer(even, ['Q₃-Q₁=5.75-1.75=4', correct])
    assert not matches_data_investigation_answer(even, ['사분위범위=Q_3-Q_1', correct])
    assert not matches_data_investigation_answer(even, ['사분위범위=1.75-5.75=-4', correct])
    assert matches_data_investigation_answer(even, ['사분위범위=(5.75점)-(1.75점)=4점', correct])
    assert not matches_data_investigation_answer(even, ['사분위범위=(6.75점)-(2.75점)=4점', correct])


def _box_comparison_work():
    return ('A 중앙값=3', 'B 중앙값=6', 'A 사분위범위=9/2-3/2=3', 'B 사분위범위=9-3=6',
            '중앙값이 큰 집단=B', '사분위범위가 큰 집단=B', _plot(read_data_investigation(COMPARE).expected_rows))


def test_box_comparison_requires_same_scale_two_plots_and_each_claim():
    compare = read_data_investigation(COMPARE)
    assert compare.type_code == BOX_COMPARISON
    assert compare.drawing['statistics']['box_groups'] == ['A', 'B']
    assert compare.drawing['x_max'] >= 10
    resolved = set()
    assert compare.check_step('중앙값이 큰 집단=A', resolved)[2] == 'data_plot_comparison'
    assert compare.check_step('B 사분위범위=3', resolved)[2] == 'data_plot_comparison_measure'
    assert compare.check_step('A 사분위범위=5-2=3', resolved)[2] == 'data_plot_comparison_measure'
    work = list(_box_comparison_work())
    assert matches_data_investigation_answer(compare, work)
    good = 'A 사분위범위=(9/2점)-(3/2점)=3점'
    assert matches_data_investigation_answer(compare, [*work[:2], good, *work[3:]])
    for false in ('5점-2점', '(5)-(2)', '1+2'):
        assert not matches_data_investigation_answer(compare, [*work[:2], f'A 사분위범위={false}', *work[3:]])
    assert not matches_data_investigation_answer(compare, work[4:])
    assert not matches_data_investigation_answer(compare, work[:-1])
    assert read_data_investigation(COMPARE.replace('자료 B:', '자료 A:')) is None
    swapped = COMPARE.replace('자료 A:', '자료 C:').replace('자료 B:', '자료 A:').replace('자료 C:', '자료 B:')
    assert problem_key(swapped) == compare.key


def test_scatter_distinguishes_no_clear_association_from_insufficient_or_curved_data():
    scatter = read_data_investigation(NO_ASSOCIATION)
    assert scatter.type_code == SCATTER_NO_ASSOCIATION and scatter.answer == '없음'
    assert matches_data_investigation_answer(scatter, ['상관관계=없음', _plot(scatter.expected_rows)])
    assert not matches_data_investigation_answer(scatter, ['상관관계=양의 상관관계', _plot(scatter.expected_rows)])
    heading = NO_ASSOCIATION.partition('좌표 자료: ')[0] + '좌표 자료: '
    assert read_data_investigation(heading + '(0,2), (1,1), (2,2), (3,1)') is None
    assert read_data_investigation(heading + '(0,16), (1,9), (2,4), (3,1), (4,0), (5,1), (6,4), (7,9), (8,16)') is None


def test_experiment_checks_ratios_and_rejects_unfounded_comparison():
    problem = read_data_investigation(EXPERIMENT)
    assert problem.type_code == EXPERIMENTAL_PROBABILITY
    assert read_data_investigation(EXPERIMENT.replace('20회 중 9회', '20회 중 21회')) is None
    assert read_data_investigation(EXPERIMENT.replace('기록 B:', '기록 A:')) is None
    assert read_data_investigation(EXPERIMENT.replace('더 가까운지', '항상 더 가까운지')) is None
    assert matches_data_investigation_answer(problem, list(_experiment_work()))
    assert not matches_data_investigation_answer(problem, list(_experiment_work(comparison='A')))
    assert not matches_data_investigation_answer(problem, list(_experiment_work(gaps=False)))


@pytest.mark.parametrize('prompt', (SITUATION, SCATTER, BOX, EXPERIMENT, COMPARE, NO_ASSOCIATION))
def test_photo_data_is_read_only_from_the_same_confirmed_problem(prompt):
    body, _, data = prompt.partition('\n')
    source = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{data}'
    session = dict(input_kind='photo', source_text=source, target_text=source)
    missing = prepare_session_target(session)
    assert missing.problem is None and '확인란' in missing.clarification

    session['visual_context'] = {'confirmed_conditions': data}
    expected = prepare_target(prompt)
    checked = prepare_session_target(session)
    assert checked.learning_type_code == expected.learning_type_code
    assert checked.problem.key == expected.problem.key
    assert checked.analysis.get('drawing') == expected.analysis.get('drawing')
    assert prepare_session_target(dict(session, target_confirmed=False)).problem is None
    assert prepare_session_target(dict(session, target_text='바꾼 문제. ' + prompt)).problem is None


def test_photo_merges_complementary_rows_and_refuses_conflicting_values():
    body, _, data = SCATTER.rpartition('\n')
    session = dict(input_kind='photo', source_text=body, target_text=body)
    session['visual_context'] = {'confirmed_conditions': '세로축： 기록(점)\n' + data}
    checked = prepare_session_target(session)
    assert checked.learning_type_code == SCATTER_PLOT
    session['visual_context']['confirmed_conditions'] += '\n세로축: 거리(m)'
    ambiguous = prepare_session_target(session)
    assert ambiguous.problem is None and '원본' in ambiguous.clarification


def test_confirmed_photo_plot_appears_in_the_tutor_and_recommends_a_fresh_problem(learner, approved_visual_type):
    _, app, client, _, _ = learner
    body, _, data = SCATTER.partition('\n')
    endpoint, version = _upload_with_transcription(app, client, 'statistics-frequency.png', body)
    missing, version = _confirm_and_start(client, endpoint, body, version)
    assert missing['target_selection']['status'] == 'open_problem'
    approved_visual_type(SCATTER_PLOT)
    source, _ = _confirm_and_start(client, endpoint, f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{data}', version)
    assert source['target_selection']['drawing']['statistics']['mode'] == 'scatter'
    wrong, _ = turn(client, source['id'], lines=(_plot(((2, 6),)),))
    assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    checked, _ = turn(client, source['id'], lines=('개수=2', _plot(read_data_investigation(SCATTER).expected_rows)))
    assert checked['state']['solved']
    path = next_activity(client, start(client, source))
    assert path['type']['code'] == SCATTER_PLOT and path['history'][-1]['is_new_question']


def test_investigation_authored_stock_is_grade_eligible_and_hides_gold_answers():
    items, error = load_catalog()
    assert error is None
    selected = [item for item in items if item['type_code'] in DATA_INVESTIGATION_TYPES]
    assert Counter(item['type_code'] for item in selected) == (
        dict.fromkeys(DATA_INVESTIGATION_TYPES, 5) | dict.fromkeys(NEW_INVESTIGATIONS, 6)
    )
    assert len({item['source_id'] for item in selected}) == len({problem_key(item['target_text']) for item in selected}) == 32
    assert all(item.get('source_kind') == 'authored' for item in selected)
    for item in selected:
        prepared = prepare_target(item['target_text'])
        assert prepared.learning_type_code == item['type_code']
        assert not {'expected_answer', 'answer', 'model_answer'} & item.keys()
        if item['type_code'] != EXPERIMENTAL_PROBABILITY:
            drawing = prepared.analysis['drawing']
            assert drawing['kind'] == 'statistics'
            assert not {'expected_answer', 'answer', 'rows', 'points'} & (drawing.keys() | drawing['statistics'].keys())


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'correct', 'reason'), (
    (SITUATION_GRAPH, SITUATION, _plot(((0, 1),)),
     ('일정한 시간=4', _plot(((0, 0), (3, 6), (7, 6), (9, 2)))), 'data_plot_point'),
    (SCATTER_PLOT, SCATTER, _plot(((2, 6),)),
     ('개수=2', _plot(((1, 3), (2, 3), (2, 5), (4, 4), (5, 6)))), 'data_plot_point'),
    (BOX_PLOT, BOX, _plot((('중앙값', 8),)),
     ('사분위범위=5', _plot((('최솟값', 2), ('제1사분위수', 4), ('중앙값', 6), ('제3사분위수', 9), ('최댓값', 12)))),
     'data_plot_box_position'),
    (BOX_COMPARISON, COMPARE, '중앙값이 큰 집단=A', _box_comparison_work(), 'data_plot_comparison'),
    (SCATTER_NO_ASSOCIATION, NO_ASSOCIATION, '상관관계=양의 상관관계',
     ('상관관계=없음', _plot(read_data_investigation(NO_ASSOCIATION).expected_rows)), 'data_plot_interpretation'),
    (EXPERIMENTAL_PROBABILITY, EXPERIMENT, '기록 A의 상대도수=20/9', _experiment_work(), 'experiment_relative_wrong'),
))
def test_investigation_wrong_row_new_independent_work_and_review(learner, code, prompt, wrong, correct, reason):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    assert source['type_match']['selected_type']['source_topic_code'] == code
    failed, _ = turn(client, source['id'], lines=(wrong,))
    verification = failed['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == 'line-1'
    assert verification['steps'][0]['reason_code'] == reason
    fixed, _ = turn(client, source['id'], lines=correct)
    assert fixed['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code
    answers = {entry['target_text']: entry['expected_answer'] for entry in json.loads(MANIFEST.read_text())}
    originals = set()
    stages = [('practice', 0), ('independent', 0), ('review', 1)]
    if code in NEW_INVESTIGATIONS:
        stages.extend((('review', 3), ('review', 7)))
    for phase, days in stages:
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
        clock['now'] += timedelta(days=days)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        work = answers[attempt['target_text']]
        if phase == 'independent':
            partial = work[-1:] if code != EXPERIMENTAL_PROBABILITY else [line for line in work if '차이' not in line]
            if partial:
                result, _ = turn(client, attempt['id'], lines=partial)
                assert not result['state']['independent_verified']
        solved, _ = turn(client, attempt['id'], lines=work)
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        saved = client.get(f"/tutor-sessions/{attempt['id']}").json()
        assert saved['events'][-1]['steps'][-1]['text'] == work[-1]
        path = read(client, path)
    assert len(originals) == len(stages) and path['history'][-1]['outcome']['code'] == 'review_pass'

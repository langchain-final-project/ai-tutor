"""Check student-created statistics answers, including their saved learning paths."""

import json
from collections import Counter
from datetime import timedelta

import pytest
from app.tutor.bank_type_matcher import question_focus
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.statistics_drawing import (
    HISTOGRAM_CREATE,
    POLYGON_CREATE,
    RELATIVE_GRAPH_CREATE,
    RELATIVE_TABLE_CREATE,
    STATISTICS_DRAWING_TYPES,
    STEM_CREATE,
    TABLE_CREATE,
    prepare_statistics_drawing_photo,
    read_statistics_drawing,
)
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture

RELATIVE_SOURCE = '\n계급 | 도수\n10~20 | 3\n20~30 | 4\n30~40 | 5\n합계 | 12'
RELATIVE_TABLE = '학교 달리기 기록의 상대도수 분포표를 만들어라.' + RELATIVE_SOURCE
RELATIVE_GRAPH = '학교 달리기 기록의 상대도수의 분포를 그래프로 나타내어라.' + RELATIVE_SOURCE
RELATIVE_CREATION_TYPES = {RELATIVE_TABLE_CREATE, RELATIVE_GRAPH_CREATE}


def _drawing(rows):
    return '@drawing ' + json.dumps({'rows': [[str(cell) for cell in row] for row in rows]}, ensure_ascii=False)


def _complete(problem):
    answers = problem._answers()
    if problem.type_code == STEM_CREATE:
        return _drawing([(stem, ' '.join(map(str, leaves))) for stem, (leaves,) in answers.items()])
    return _drawing([(key, *cells) for key, cells in answers.items()])


def test_confirmed_relative_frequency_photo_replaces_provisional_type(learner):
    _, app, client, _, _ = learner
    body = '학생 20명의 기록을 보고 상대도수 분포표를 만들어라.'
    data = '계급 | 도수\n10~20 | 3\n20~30 | 9\n30~40 | 8\n합계 | 20'
    endpoint, version = _upload_with_transcription(app, client, 'statistics-frequency.png', body)
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    assert incomplete['target_selection']['status'] == 'open_problem'
    source, _ = _confirm_and_start(client, endpoint, f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{data}', version)
    assert source['type_match']['selected_type']['source_topic_code'] == RELATIVE_TABLE_CREATE
    assert source['state']['goal_concept'] == STATISTICS_DRAWING_TYPES[RELATIVE_TABLE_CREATE][1]
    resolved, _ = turn(client, source['id'], lines=(_drawing([('10~20', '3/20'), ('20~30', '9/20'), ('30~40', '2/5'), ('합계', 1)]),))
    assert resolved['state']['solved']
    path = next_activity(client, start(client, source))
    assert path['type']['code'] == RELATIVE_TABLE_CREATE and path['history'][-1]['is_new_question']


def test_statistics_stock_has_independent_sources_per_type():
    items, error = load_catalog()
    assert error is None
    selected = [item for item in items if item['type_code'] in STATISTICS_DRAWING_TYPES]
    assert Counter(item['type_code'] for item in selected) == (
        dict.fromkeys(STATISTICS_DRAWING_TYPES, 5) | dict.fromkeys(RELATIVE_CREATION_TYPES, 6)
    )
    assert len({item['source_id'] for item in selected}) == len(selected) == len({problem_key(i['target_text']) for i in selected})
    assert sum(item.get('source_kind') == 'authored' for item in selected) == 15
    for item in selected:
        target = prepare_target(item['target_text'])
        assert target.learning_type_code == question_focus(item['target_text'])[0] == item['type_code']
        assert target.analysis['drawing']['kind'] == 'statistics'
        assert not {'answer', 'model_answer', 'expected_answer', 'rows'} & target.analysis['drawing'].keys()


@pytest.mark.parametrize(('code', 'prompt', 'invalid', 'reason'), [
    (STEM_CREATE, '자료를 줄기와 잎 그림으로 나타내어라.\n자료: 12, 15, 15, 21, 21, 22, 33',
     [(1, '2 5')], 'statistics_drawing_leaves'),
    (TABLE_CREATE, '자료를 보고 도수분포표를 만들어라.\n자료: 2, 4, 5, 6, 10\n계급 경계: 0, 5, 10, 15',
     [('0~5', 3)], 'statistics_drawing_frequency'),
    (HISTOGRAM_CREATE, '도수분포표를 보고 히스토그램을 그려라.\n계급 | 도수\n20~30 | 4\n30~40 | 5\n40~50 | 8',
     [(20, 35, 4)], 'statistics_drawing_boundary'),
    (POLYGON_CREATE, '도수분포표를 보고 도수분포다각형을 그려라.\n계급 | 도수\n11~18 | 3\n18~25 | 0\n25~32 | 4',
     [(11, 3)], 'statistics_drawing_location'),
    (RELATIVE_TABLE_CREATE, RELATIVE_TABLE, [('10~20', '3/4')], 'statistics_drawing_relative_frequency'),
    (RELATIVE_GRAPH_CREATE, RELATIVE_GRAPH, [(15, '1/3')], 'statistics_drawing_relative_frequency'),
])
def test_statistics_drawing_uses_first_error_then_fresh_independent_and_review(learner, code, prompt, invalid, reason):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    assert source['target_selection']['drawing']['kind'] == 'statistics'
    failed, _ = turn(client, source['id'], lines=(_drawing(invalid),))
    verification = failed['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == 'line-1'
    assert verification['steps'][0]['reason_code'] == reason
    solved, _ = turn(client, source['id'], lines=(_complete(read_statistics_drawing(prompt)),))
    assert solved['state']['solved']

    path = start(client, solved)
    assert path['type']['code'] == code
    originals = set()
    stages = [('practice', 0), ('independent', 0), ('review', 1)]
    if code in RELATIVE_CREATION_TYPES:
        stages.extend((('review', 3), ('review', 7)))
    for phase, days in stages:
        clock['now'] += timedelta(days=days)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = read_statistics_drawing(attempt['target_text'])
        assert problem.type_code == code
        answer = _complete(problem)
        solved, _ = turn(client, attempt['id'], lines=(answer,))
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(originals) == len(stages) and path['history'][-1]['outcome']['code'] == 'review_pass'


def test_relative_drawings_require_exact_values_and_reject_mismatched_totals():
    table = read_statistics_drawing(RELATIVE_TABLE)
    correct = [('10~20', '25%'), ('20~30', '4/12'), ('30~40', '5/12'), ('합계', '100%')]
    assert table.check_step(_drawing(correct), set())[1]
    assert not table.check_step(_drawing([*correct[:1], ('20~30', '0.33'), *correct[2:]]), set())[0]
    assert not table.check_step(_drawing(correct[:-1]), set())[1]
    assert read_statistics_drawing(RELATIVE_TABLE.replace('합계 | 12', '합계 | 10')) is None
    assert read_statistics_drawing(RELATIVE_TABLE.replace('계급 | 도수', '계급 | 상대도수')) is None
    assert read_statistics_drawing(RELATIVE_TABLE.replace('만들어라.', '만들어라. 소수 둘째 자리까지 적어라.')) is None

    graph = read_statistics_drawing(RELATIVE_GRAPH)
    assert graph.check_step(_drawing([(5, 0), (15, '0.25'), (25, '1/3'), (35, '5/12'), (45, 0)]), set())[1]
    assert graph.check_step(_drawing([(5, '1/12')]), set())[2] == 'statistics_drawing_relative_frequency'
    assert graph.check_step(_drawing([(20, '1/3')]), set())[2] == 'statistics_drawing_location'
    body, _, data = RELATIVE_GRAPH.partition('\n')
    assert prepare_statistics_drawing_photo(body, '')[0] is None
    assert prepare_statistics_drawing_photo(body, data)[0].key == graph.key
    conflicting = data.replace('10~20 | 3', '10~20 | 6').replace('합계 | 12', '합계 | 15')
    assert prepare_statistics_drawing_photo(RELATIVE_GRAPH, conflicting)[0] is None


def test_student_drawings_accept_reordered_rows_and_defer_incomplete_answers():
    problem = read_statistics_drawing('표를 보고 도수분포다각형을 그려라.\n계급 | 도수\n1~4 | 3\n4~7 | 0')
    assert problem.check_step(_drawing([(2.5, 3), (5.5, 0)]), set())[:3] == (True, False, 'statistics_drawing_partial')
    assert problem.check_step(_drawing([(7 / 2 + 5, 0), (5.5, 0), (2.5, 3), (-0.5, 0)]), set())[1]
    assert not problem.check_step(_drawing([(8.5, 0), (5.5, 0), (2.5, 3), (-0.5, 0), ('', 4)]), set())[1]
    error = problem.check_step(_drawing([(2.5, 3), (2.5, 3)]), set())
    assert error[:3] == (False, False, 'statistics_drawing_duplicate')
    assert problem.check_step('(-0.5, 0)', set())[:2] == (True, False)


def test_bare_or_conflicting_photo_data_cannot_produce_a_statistics_answer():
    body = '학교 운동 기록을 도수분포표로 작성한 것이다. 표를 보고 히스토그램을 그려라.'
    assert prepare_statistics_drawing_photo(body, '')[0] is None
    invalid = '계급 | 도수\n10~20 | 3\n20~30 | 5\n합계 | 9'
    incomplete, question = prepare_statistics_drawing_photo(body, invalid)
    assert incomplete is None and '원본 표' in question
    confirmed, question = prepare_statistics_drawing_photo(body, invalid.replace('합계 | 9', '합계 | 8'))
    assert confirmed.type_code == HISTOGRAM_CREATE and question is None
    assert read_statistics_drawing(confirmed.source_text).key == confirmed.key
    assert read_statistics_drawing('히스토그램에서 도수가 가장 큰 계급을 구하여라.\n' + invalid) is None


@pytest.mark.parametrize(('title', 'data', 'altered'), (
    ('도수분포표를 보고 히스토그램을 그려라.',
     '계급 | 도수\n10~20 | 3\n20~30 | 7', '계급 | 도수\n10~20 | 1\n20~30 | 9'),
    ('도수분포표를 보고 도수분포다각형을 그려라.',
     '계급 | 도수\n10~20 | 3\n20~30 | 7', '계급 | 도수\n10~20 | 1\n20~30 | 9'),
    ('자료를 줄기와 잎 그림으로 나타내어라.', '자료: 11, 15, 16, 22', '자료: 11, 14, 16, 22'),
    ('자료를 보고 도수분포표를 만들어라.',
     '자료: 2, 4, 5, 6\n계급 경계: 0, 5, 10', '자료: 2, 5, 6, 7\n계급 경계: 0, 5, 10'),
))
def test_photo_data_must_match_the_confirmed_problem_body(title, data, altered):
    body = f'{title}\n{data}'
    session = dict(input_kind='photo', source_text=body, target_text=body,
                   visual_context={'confirmed_conditions': data})
    assert prepare_session_target(session).problem.data == read_statistics_drawing(body).data
    session['visual_context']['confirmed_conditions'] = altered
    prepared = prepare_session_target(session)
    assert prepared.problem is None and '문제 본문과 확인란' in prepared.clarification

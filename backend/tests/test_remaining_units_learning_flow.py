"""새 단원의 직접 입력·사진 학습과 서로 다른 문제에서 반복된 막힘을 확인한다."""

from collections import Counter
from datetime import timedelta

import pytest

from app.tutor.geometry_solids import SOLID_TYPES
from app.tutor.geometry_trig import TRIG_GIVEN_RATIO, TRIG_RATIO
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.probability import COMPLEMENT, ORDERED_COUNT
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.quadratic_function_practice import QUADRATIC_FUNCTION_TYPES
from app.tutor.radical_practice import RADICAL_TYPES
from app.tutor.statistics_practice import STATISTICS_TYPES, WEIGHTED_MEAN
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING

from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription, _work_for
from test_learning_paths import learner, login, new_tutor, next_activity, read, start, turn


WORK = {
    'M3_1_01_00041_45387.png': ('x²=81/64', 'x=±9/8'),
    'M3_1_01_00043_63341.png': ('x²=100', 'x=±10'),
    'M3_1_01_00043_63342.png': ('x²=0', 'x=0'),
    'M3_1_04_00043_65006.png': ('y=-(x-4)^2/2+7', '(4,7)'),
    'M3_1_04_00043_65086.png': ('y=(x-3)^2+4', '(3,4)'),
    'M3_1_04_00043_64928.png': ('y=(x+1)^2-4', '(-1,-4),x=-1'),
    'M3_2_07_00041_96708.png': ('평균=(15*1+45*5+75*8+105*4+135*2)/20=76.5',),
    'M3_2_07_00041_97022.png': ('평균=(2*2+6*7+10*13+14*5+18*3)/30=10',),
    'M3_2_07_00043_09702.png': ('평균=(3*4+5*8+7*6+9*2)/20=5.6',),
    'M3_2_05_00044_41778.png': ('sin C=AB/AC=15/17',),
    'M3_2_05_00044_41888.png': ('sin A=BC/AC=3/5',),
    'M3_2_05_00044_41759.png': ('sin A=BC/AB=4/5',),
    'M3_2_05_00044_41920.png': ('cos B=BC/AB=2/3', 'AB=9'),
    'M3_2_05_00044_41773.png': ('tan A=BC/AB=4/3', 'AB=6'),
}
STAT_BODY = '다음 도수분포표의 평균을 구하여라.'
STAT_NOTES = '계급(점) | 도수(명)\n5~10 | 1\n10~15 | 3\n15~20 | 4\n20~25 | 2\n합계 | 10'
STAT_WRONG = '평균=160/4=40'
STAT_WORK = ('평균=(7.5*1+12.5*3+17.5*4+22.5*2)/10=16',)


def test_four_units_have_at_least_five_checked_originals_per_type():
    codes = SOLID_TYPES.keys() | RADICAL_TYPES.keys() | QUADRATIC_FUNCTION_TYPES.keys() | STATISTICS_TYPES.keys()
    items, error = load_catalog()
    assert error is None
    items = [item for item in items if item['type_code'] in codes]
    counts = Counter(item['type_code'] for item in items)
    assert counts.keys() == codes and min(counts.values()) >= 5
    assert len({item['source_id'] for item in items}) == len(items)
    assert len({problem_key(item['target_text']) for item in items}) == len(items)


def _complete_path(client, clock, source, code, wrong, correction):
    lines = (wrong, *correction)
    first, _ = turn(client, source['id'], lines=lines)
    feedback = first['events'][-1]['response']
    assert feedback['action'] == 'retry'
    assert feedback['verification']['first_error_step_id'] == 'line-1'
    assert not first['state']['solved'] and not first['state']['assisted']
    hint, _ = turn(client, source['id'], intent='hint', lines=lines)
    assert hint['events'][-1]['response']['action'] == 'error_hint'
    assert hint['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    assert hint['state']['assisted'] and not hint['state']['solved']
    fixed, _ = turn(client, source['id'], lines=correction)
    assert fixed['state']['solved'] and fixed['state']['assisted']
    signatures = {problem_key(source['target_text'])}
    path = start(client, source)
    assert path['type']['code'] == code
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            assert client.post('/auth/logout').status_code == 204
            login(client, register=False)
            assert read(client, path)['review_due_at'] == path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        session = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        key = problem_key(session['target_text'])
        assert key and key not in signatures
        signatures.add(key)
        lines = WORK[path['history'][-1]['source_question_id']]
        checked, _ = turn(client, session['id'], lines=lines)
        assert checked['state']['solved'], checked['events'][-1]['response']
        if phase != 'practice':
            assert checked['state']['independent_verified'] and not checked['state']['assisted']
        path = read(client, path)
    assert path['review_count'] == 1
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'correction'), (
    ('9101002', '72의 제곱근을 모두 구하여라.', 'x=6', ('x²=72', 'x=±6√2')),
    ('9104037', '이차함수 y=-2x²-8x+5의 그래프에서 꼭짓점의 좌표를 구하여라.',
     'x=2', ('y=-2(x+2)^2+13', '(-2,13)')),
))
def test_unseen_text_problem_starts_independent_and_review(learner, code, prompt, wrong, correction):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    assert source['target_selection']['status'] == 'structured_reasoning'
    _complete_path(client, clock, source, code, wrong, correction)


def test_photo_statistics_uses_reviewed_rows_and_starts_learning(learner, approved_visual_type):
    _, app, client, _, clock = learner
    endpoint, version = _upload_with_transcription(app, client, 'statistics-frequency.png', STAT_BODY)
    initial, version = _confirm_and_start(client, endpoint, STAT_BODY, version)
    question, _ = turn(client, initial['id'], intent='hint')
    assert question['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not client.get(f"/tutor-sessions/{initial['id']}/learning-availability").json()['available']

    text = f'{STAT_BODY}\n\n{VISUAL_CONDITIONS_HEADING}\n{STAT_NOTES}'
    approved_visual_type(WEIGHTED_MEAN)
    source, _ = _confirm_and_start(client, endpoint, text, version)
    assert source['target_selection']['status'] == 'structured_reasoning'
    assert client.get(f'{endpoint}/tutor-targets').json()['status'] == 'structured_reasoning'
    _complete_path(client, clock, source, WEIGHTED_MEAN, STAT_WRONG, STAT_WORK)


def test_detected_photo_table_cells_are_not_a_confirmed_statistics_answer():
    target = (f'{STAT_BODY}\n<table><tr><td>계급(점)</td><td>도수</td></tr>'
              '<tr><td>0~10</td><td>2</td></tr><tr><td>10~20</td><td>1</td></tr></table>')
    assert prepare_target(target).learning_type_code == WEIGHTED_MEAN
    session = {'input_kind': 'photo', 'source_text': target, 'target_text': target, 'target_confirmed': True}
    assert prepare_session_target(session).problem is None
    checked = prepare_session_target({
        **session, 'visual_context': {'confirmed_conditions': STAT_NOTES},
    })
    assert checked.learning_type_code == WEIGHTED_MEAN
    assert checked.problem.check_step(STAT_WORK[0], set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('source_code', 'practice_code', 'prompts', 'wrong', 'fixed', 'reason'), (
    (
        COMPLEMENT, ORDERED_COUNT,
        ('공정한 주사위 한 개를 던질 때, 나온 눈이 2의 배수가 아닐 확률을 구하여라.',
         '공정한 주사위 한 개를 던질 때, 나온 눈이 5가 아닐 확률을 구하여라.'),
        '전체 경우의 수=4', ('1-1/6=5/6',), 'probability_total',
    ),
    (
        TRIG_GIVEN_RATIO, TRIG_RATIO,
        tuple(f'직각삼각형 ABC에서 ∠C=90°, BC={length}, sin B=√5/3일 때, AB의 길이를 구하여라.'
              for length in (6, 8)),
        'sin B=BC/AB=2/3', ('cos B=BC/AB=2/3', 'AB=12'), 'trig_wrong_ratio',
    ),
))
def test_repeated_error_changes_practice_type_and_returns_to_original_type(
        learner, source_code, practice_code, prompts, wrong, fixed, reason):
    _, _, client, _, clock = learner

    def record(text):
        source = new_tutor(client, text)
        error, _ = turn(client, source['id'], lines=(wrong,))
        assert error['events'][-1]['response']['evidence']['reason_code'] == reason
        return source

    record(prompts[0])
    duplicate = record(prompts[0])
    original_path = start(client, duplicate)
    assert original_path['type']['code'] == source_code
    original_path = next_activity(client, original_path)
    original_practice = client.get(f"/tutor-sessions/{original_path['active_session_id']}").json()
    assert prepare_session_target(original_practice).learning_type_code == source_code

    source = record(prompts[1])
    corrected, _ = turn(client, source['id'], lines=fixed)
    assert corrected['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == source_code and path['remediation']['concept_cards']
    path = next_activity(client, path)
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    problem = prepare_session_target(practice).problem
    assert problem.type_code == practice_code
    if practice_code == ORDERED_COUNT:
        lines = (f'조건에 맞는 경우의 수={problem.count}', str(problem.answer))
    else:
        lines = _work_for(problem, path['history'][-1]['source_question_id'])
    result, _ = turn(client, practice['id'], lines=lines)
    assert result['state']['solved']
    for phase in ('independent', 'review'):
        path = read(client, path)
        if phase == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        session = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = prepare_session_target(session).problem
        assert problem.type_code == source_code
        if source_code == COMPLEMENT:
            lines = (f'전체 경우의 수={problem.total}', f'조건에 맞는 경우의 수={problem.count}', str(problem.answer))
        else:
            lines = WORK[path['history'][-1]['source_question_id']]
        checked, _ = turn(client, session['id'], lines=lines)
        assert checked['state']['independent_verified'] and not checked['state']['assisted']
    assert read(client, path)['review_count'] == 1

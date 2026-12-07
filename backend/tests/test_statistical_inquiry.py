import json
from datetime import timedelta
from pathlib import Path

from app.db import learning_paths
from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_target
from app.tutor.statistical_inquiry import INQUIRY_TASK, STATISTICAL_INQUIRY
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture
PROMPT = '통계 탐구: 두 위치에서 잰 그림자 길이 비교'
MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/learning_authored_statistical_inquiry.json'


def inquiry_work(*, first_height='13/3', comparison='second', question='어느 위치의 그림자가 더 길까?'):
    payload = {
        'kind': 'statistical_inquiry', 'question': question, 'measure': '그림자 길이(cm)',
        'method': '같은 시각에 같은 막대를 세우고 재었어요.',
        'groups': [{'name': '창가', 'values': '3, 4, 6', 'height': first_height},
                   {'name': '마당', 'values': '5, 6, 8', 'height': '19/3'}],
        'comparison': comparison,
    }
    return '@drawing ' + json.dumps(payload, ensure_ascii=False)


def test_inquiry_validates_figure_and_conclusion_against_each_submission():
    problem = prepare_target(PROMPT).problem
    assert problem.check_step(inquiry_work(first_height='13'), set())[2] == 'inquiry_mean'
    assert problem.check_step(inquiry_work(comparison='first'), set())[2] == 'inquiry_conclusion'
    assert problem.check_step(inquiry_work(question=''), set())[2] == 'inquiry_incomplete'
    assert problem.check_step(inquiry_work(comparison=''), set())[2] == 'inquiry_conclusion_needed'
    assert problem.check_step(inquiry_work(), set())[:2] == (True, True)
    assert problem.check_step(inquiry_work(), set(), require_reasoning=True)[:3] == (True, False, 'drawing_reason_needed')
    full = json.loads(inquiry_work().removeprefix('@drawing '))
    full['question'] = '어' * 55
    full['method'] = '측' * 62
    full['measure'] = '단' * 28
    full['groups'] = [
        {'name': name * 18, 'values': ', '.join(['9999.99'] * 8), 'height': '9999.99'}
        for name in ('갑', '을')
    ]
    full['comparison'] = 'same'
    submitted = '@drawing ' + json.dumps(full, ensure_ascii=False)
    assert len(submitted) > 512
    assert problem.check_step(submitted, set())[:2] == (True, True)


def test_inquiry_catalog_has_verified_distinct_scenarios_without_answer_leaks():
    items, error = load_catalog()
    assert error is None
    prepared = [item for item in items if item['type_code'] == STATISTICAL_INQUIRY]
    assert len(prepared) == 6
    assert len({problem_key(item['target_text']) for item in prepared}) == 6
    for item in prepared:
        assert 'expected_answer' not in item
        drawing = prepare_target(item['target_text']).analysis['drawing']
        assert drawing['kind'] == 'statistical_inquiry'
        assert len(drawing['inquiry_groups']) == 2
        assert all(group.keys() == {'name', 'values'} for group in drawing['inquiry_groups'])


def test_inquiry_first_error_independent_completion_and_three_reviews(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, PROMPT)
    assert source['target_selection']['drawing']['kind'] == 'statistical_inquiry'
    failed, _ = turn(client, source['id'], lines=(inquiry_work(first_height='13'),))
    verification = failed['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == 'line-1'
    assert verification['steps'][0]['reason_code'] == 'inquiry_mean'
    fixed, _ = turn(client, source['id'], lines=(inquiry_work(),))
    assert fixed['state']['solved']
    assert not fixed['state']['independent_verified']

    path = start(client, source)
    assert path['type']['code'] == STATISTICAL_INQUIRY
    answers = {record['target_text']: record['expected_answer'] for record in json.loads(MANIFEST.read_text())}
    seen = set()
    practice_answer = None
    for phase, days in [('practice', 0), ('independent', 0), ('review', 1), ('review', 3), ('review', 7)]:
        if days:
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=days)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        seen.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        drawing = attempt['target_selection']['drawing']
        assert len(drawing['inquiry_groups']) == 2
        if phase == 'practice':
            practice_answer = answers[attempt['target_text']]
        elif phase == 'independent':
            wrong_data, _ = turn(client, attempt['id'], lines=(practice_answer,))
            assert not wrong_data['state']['solved']
            assert not wrong_data['state']['independent_verified']
            assert wrong_data['events'][-1]['response']['verification']['judgement'] == 'incorrect'
        solved, _ = turn(client, attempt['id'], lines=(answers[attempt['target_text']],))
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(seen) == 5 and path['review_count'] == 3
    assert path['history'][-1]['outcome']['code'] == 'review_pass'


def test_existing_open_inquiry_assessment_gets_a_replacement_in_the_same_phase(learner, monkeypatch):
    _, _, client, _, _ = learner
    source = new_tutor(client, PROMPT)
    path = next_activity(client, start(client, source))
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    answers = {row['target_text']: row['expected_answer'] for row in json.loads(MANIFEST.read_text())}
    solved, _ = turn(client, practice['id'], lines=(answers[practice['target_text']],))
    assert solved['state']['solved']

    original = learning_paths._candidate

    def old_catalog(*args, **kwargs):
        item, fresh, reason, mode, prerequisite = original(*args, **kwargs)
        if item is not None and mode == 'independent':
            old_prompt = f"{item['target_text'].splitlines()[0]}\n{INQUIRY_TASK}"
            item = {**item, 'target_text': old_prompt, 'question_text': old_prompt}
        return item, fresh, reason, mode, prerequisite

    with monkeypatch.context() as legacy:
        legacy.setattr(learning_paths, '_candidate', old_catalog)
        path = next_activity(client, read(client, path))
    old_id = path['history'][-1]['session_id']
    assert not client.get(f'/tutor-sessions/{old_id}').json()['can_submit']
    assert path['status'] == 'activity_changed' and path['active_session_id'] is None
    replacement = next_activity(client, path)
    assert replacement['phase'] == 'independent'
    assert replacement['history'][-2]['outcome']['code'] == 'activity_changed'
    activity = client.get(f"/tutor-sessions/{replacement['active_session_id']}").json()
    assert activity['id'] != old_id and activity['can_submit']
    assert len(activity['target_selection']['drawing']['inquiry_groups']) == 2

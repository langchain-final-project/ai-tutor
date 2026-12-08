"""Verify SSS construction operations, alternate orientations, and independent review."""

import json
from datetime import timedelta
from pathlib import Path

import pytest

from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.problem_target import prepare_target
from app.tutor.triangle_construction import (
    ASA_CONSTRUCTION,
    SAS_CONSTRUCTION,
    TRIANGLE_CONSTRUCTION,
    matches_triangle_construction_answer,
    prepare_triangle_construction_photo,
    read_triangle_construction,
)
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture
PROMPT = '세 변의 길이가 AB=5cm, BC=3cm, CA=4cm인 삼각형 ABC를 자와 컴퍼스로 작도하여라.'
MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/learning_authored_triangle_construction.json'
BASES = {'a': ('B', 'C'), 'b': ('A', 'C'), 'c': ('A', 'B')}
SIDES = {'A': 'a', 'B': 'b', 'C': 'c'}


def _drawing(actions):
    return '@drawing ' + json.dumps({'actions': actions})


def _actions(base='c', orientation='upper', reverse=False):
    left, right = BASES[base]
    arcs = [{'kind': 'arc', 'center': left, 'length': SIDES[right]},
            {'kind': 'arc', 'center': right, 'length': SIDES[left]}]
    joins = [{'kind': 'join', 'from': left}, {'kind': 'join', 'from': right}]
    return [{'kind': 'base', 'length': base}, *(reversed(arcs) if reverse else arcs),
            {'kind': 'intersection', 'side': orientation}, *(reversed(joins) if reverse else joins)]


def test_construction_recognizes_exact_labeled_side_lengths_and_rejects_unavailable_forms():
    problem = read_triangle_construction(PROMPT)
    assert problem.key == (TRIANGLE_CONSTRUCTION, (3, 4, 5))
    assert problem.key == read_triangle_construction('세 변 a=8, b=10, c=6인 △ABC를 작도하시오.').key
    for prompt in (
        PROMPT.replace('CA=4cm', 'CA=2cm'),
        PROMPT.replace('CA=4cm', 'BC=4cm'),
        PROMPT.replace('CA=4cm', 'CA=4m'),
        '두 변의 길이가 AB=5cm, BC=3cm이고 끼인각 ∠A=90°인 삼각형 ABC를 작도하여라.',
        '한 변 AB의 길이가 5cm이고 ∠A=45°, ∠C=75°인 삼각형 ABC를 작도하여라.',
    ):
        assert read_triangle_construction(prompt) is None


def test_construction_replays_geometric_dependencies_and_only_scores_completed_triangle():
    problem = read_triangle_construction(PROMPT)
    for side in BASES:
        for orientation in ('upper', 'lower'):
            for reverse in (False, True):
                valid = _actions(side, orientation, reverse)
                assert problem.check_step(_drawing(valid), set(), require_reasoning=True)[:2] == (True, True)
                assert problem.check_step(_drawing(valid[:-1]), set(), require_reasoning=True)[2] == 'drawing_partial'
    wrong_radius = _actions()
    wrong_radius[1]['length'] = 'a'
    assert problem.check_step(_drawing(wrong_radius), set())[2:] == (
        'construction_radius', '2번째 조작을 확인해 보세요. A에서 새 꼭짓점까지 이어질 변의 길이를 반지름으로 사용해 보세요.',
    )
    valid = _actions()
    assert problem.check_step(_drawing([valid[0], valid[3], *valid[1:3]]), set())[2] == 'construction_intersection'
    assert problem.check_step(_drawing([*valid[:-1], valid[-2]]), set())[2] == 'construction_join'
    assert problem.check_step('AB=5cm', set())[:2] == (True, False)
    assert not matches_triangle_construction_answer(problem, '@drawing {"actions":[],"points":[[0,0],[3,0],[0,4]]}')
    equilateral = read_triangle_construction('세 변 a=4, b=4, c=4인 △ABC를 작도하시오.')
    assert matches_triangle_construction_answer(equilateral, _drawing(wrong_radius))


def test_three_sides_accepts_a_separate_request_to_explain_the_construction():
    problem = read_triangle_construction(PROMPT + ' 작도 순서를 써라.')
    payload = {'actions': _actions()}
    assert problem.check_drawing(payload)[2] == 'construction_reason_needed'
    assert problem.check_drawing({**payload, 'reason': '두 반직선의 교점'})[2] == 'construction_reason'
    assert problem.check_drawing({**payload, 'reason': '두 원의 교점'})[:2] == (True, True)


def test_construction_photo_requires_and_reconciles_the_confirmed_lengths_and_angles():
    body = '다음 조건을 만족하는 삼각형 ABC를 작도하여라. 작도 순서를 써라.'
    notes = '작도 조건: 두 변의 길이가 AB=5cm, BC=3cm이고 끼인각 ∠B=60°'
    missing, clarification = prepare_triangle_construction_photo(body, '')
    assert missing is None and clarification
    prepared, clarification = prepare_triangle_construction_photo(body, notes)
    assert clarification is None
    assert prepared.type_code == SAS_CONSTRUCTION
    assert prepared.drawing['construction']['angles'] == {'B': 60}
    terse, _ = prepare_triangle_construction_photo(body, 'AB=5cm, BC=3cm\n∠B=60°')
    assert terse.drawing == prepared.drawing
    assert prepare_triangle_construction_photo(body, notes.replace('∠B', '∠A'))[0] is None
    contradiction = prepare_triangle_construction_photo(prepared.source_text, notes.replace('60°', '80°'))
    assert contradiction[0] is None and contradiction[1]


@pytest.mark.parametrize(('code', 'wrong_from', 'wrong_reason'), (
    (SAS_CONSTRUCTION, 'A', '두 반직선의 교점'),
    (ASA_CONSTRUCTION, 'A', '반직선과 원의 교점'),
))
def test_angle_construction_scores_copy_intersection_and_reason(code, wrong_from, wrong_reason):
    stock = [entry for entry in json.loads(MANIFEST.read_text()) if entry['type_code'] == code]
    for entry in stock:
        problem = prepare_target(entry['target_text']).problem
        assert problem.type_code == code and problem.drawing['construction']['explanation']
        good = json.loads(entry['expected_answer'].removeprefix('@drawing '))
        assert problem.check_drawing(good)[:2] == (True, True)
        assert problem.check_drawing({**good, 'reason': wrong_reason})[2] == 'construction_reason'
        assert problem.check_drawing({'actions': good['actions']})[2] == 'construction_reason_needed'
    sample = stock[0]
    problem = read_triangle_construction(sample['target_text'])
    actions = json.loads(sample['expected_answer'].removeprefix('@drawing '))['actions']
    swapped = {**actions[1], 'from': wrong_from}
    assert problem.check_drawing({'actions': [actions[0], swapped]})[2] == 'construction_angle'
    assert problem.check_drawing({'actions': [actions[0], actions[3]]})[2] == 'construction_intersection'
    if code == ASA_CONSTRUCTION:
        other_direction = 'upper' if actions[2]['side'] == 'lower' else 'lower'
        assert problem.check_drawing({'actions': [*actions[:2], {**actions[2], 'side': other_direction}]})[2] == 'construction_ray_side'


def test_construction_authored_stock_uses_five_distinct_shapes():
    items, error = load_catalog()
    assert error is None
    selected = [item for item in items if item['type_code'] == TRIANGLE_CONSTRUCTION]
    assert len({item['source_id'] for item in selected}) == len({problem_key(item['target_text']) for item in selected}) == 5
    assert all(item.get('source_kind') == 'authored' for item in selected)
    for item in selected:
        prepared = prepare_target(item['target_text'])
        assert prepared.learning_type_code == TRIANGLE_CONSTRUCTION
        assert set(prepared.analysis['drawing']['construction']) == {'lengths'}
        assert not {'expected_answer', 'answer', 'model_answer'} & item.keys()
    for code in (SAS_CONSTRUCTION, ASA_CONSTRUCTION):
        variants = [item for item in items if item['type_code'] == code]
        assert len({problem_key(item['target_text']) for item in variants}) == len(variants) == 6


@pytest.mark.parametrize(('prompt', 'code'), (
    (PROMPT, TRIANGLE_CONSTRUCTION),
    ('두 변의 길이가 AB=5cm, BC=3cm이고 끼인각이 90°인 삼각형 ABC를 작도하여라.', SAS_CONSTRUCTION),
    ('한 변 AB의 길이가 5cm이고 ∠A=43°, ∠B=73°인 삼각형 ABC를 작도하여라.', ASA_CONSTRUCTION),
))
def test_construction_retry_independent_new_problem_and_review(learner, prompt, code):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    assert source['target_selection']['drawing']['kind'] == 'construction'
    if code == TRIANGLE_CONSTRUCTION:
        answer = _drawing(_actions())
    else:
        answer = next(entry['expected_answer'] for entry in json.loads(MANIFEST.read_text()) if entry['type_code'] == code)
    payload = json.loads(answer.removeprefix('@drawing '))
    wrong_first = [payload['actions'][0], {'kind': 'arc', 'center': 'A', 'length': 'a'}]
    wrong, _ = turn(client, source['id'], lines=(_drawing(wrong_first),))
    verification = wrong['events'][-1]['response']['verification']
    assert verification['first_error_step_id'] == 'line-1'
    assert verification['steps'][0]['reason_code'] == 'construction_radius'
    fixed, _ = turn(client, source['id'], lines=(answer,))
    assert fixed['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == code
    stock = {entry['target_text']: entry['expected_answer'] for entry in json.loads(MANIFEST.read_text())}
    originals = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        answer = stock[attempt['target_text']]
        if phase == 'independent':
            partial = json.loads(answer.removeprefix('@drawing '))['actions'][:-1]
            insufficient, _ = turn(client, attempt['id'], lines=(_drawing(partial),))
            assert not insufficient['state']['independent_verified']
        solved, _ = turn(client, attempt['id'], lines=(answer,))
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(originals) == 3 and path['history'][-1]['outcome']['code'] == 'review_pass'

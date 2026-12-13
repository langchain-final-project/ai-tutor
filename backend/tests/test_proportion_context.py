"""Verify relation modeling, trusted photo rows, and independent review."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from app.tutor import learning_catalog as catalog
from app.tutor.problem_target import prepare_session_target, prepare_target
from app.tutor.proportion_context import (
    DIRECT_PROPORTION,
    INVERSE_PROPORTION,
    matches_proportion_context_answer,
    read_proportion_context,
)
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, next_activity, read, start, turn

learner = _learner_fixture

TABLE_ASK = '다음 표를 보고 정비례인지 반비례인지 말하고, 관계식을 구하여라.'
MISSING_ASK = '다음 표를 보고 정비례인지 반비례인지 말하고, 표의 빈칸을 채우고 관계식을 구하여라.'
DIRECT_PROMPT = ('시속 40 km로 달리는 자동차가 x시간 동안 달린 거리를 y km라고 한다. '
                 '두 변수 사이의 관계를 말하고 x와 y 사이의 관계식을 구하여라.')
INVERSE_PROMPT = ('6000 m를 일정한 속력으로 이동하는 데 걸린 시간을 x분, 속력을 분속 y m라고 한다. '
                  '두 변수 사이의 관계를 말하고 x와 y 사이의 관계식을 구하여라.')


@pytest.mark.parametrize(('prompt', 'code', 'work'), [
    (DIRECT_PROMPT, DIRECT_PROPORTION, ['거리=속력×시간', 'y=40x']),
    (INVERSE_PROMPT, INVERSE_PROPORTION, ['xy=6000', 'y=6000/x']),
    (f'{MISSING_ASK}\n좌표 자료: (1, 32), (2, 16), (4, 8), (8, □)', INVERSE_PROPORTION,
     ['1×32=2×16=32', 'x=8, y=4', 'y=32/x']),
    (f'{TABLE_ASK}\n좌표 자료: (-2, 6), (-1, 3), (0, 0), (1, -3)', DIRECT_PROPORTION,
     ['6/(-2)=3/(-1)=-3', 'y=-3x']),
])
def test_proportion_needs_grounded_evidence_for_independent_completion(prompt, code, work):
    prepared = prepare_target(prompt)
    assert prepared.learning_type_code == code
    assert matches_proportion_context_answer(prepared.problem, work)
    assert not matches_proportion_context_answer(prepared.problem, work[-1:])


@pytest.mark.parametrize('rows', [
    '(1, 2), (2, 4), (3, 7)',  # neither pattern
    '(-1, -2), (1, 2)',  # both fit these rows
    '(0, 0), (1, 2)',  # only one observed nonzero x
    '(1, 3), (1, 6)',  # conflicting observations
    '(1, □), (1, 6), (2, 12)',  # a duplicate x with an empty y
    '(2, 12), (3, 8), (0, -1)',  # reciprocal cannot include x=0
])
def test_proportion_does_not_conclude_a_relation_from_inadequate_rows(rows):
    assert read_proportion_context(f'{TABLE_ASK}\n좌표 자료: {rows}') is None


def test_proportion_does_not_accept_advanced_condition_or_unchecked_photo_table():
    assert read_proportion_context(f'{DIRECT_PROMPT} 단, 기본 거리는 5 km로 한다.') is None
    source = f'{TABLE_ASK}\n좌표 자료: (1, 8), (2, 16), (3, 24)'
    session = {'input_kind': 'photo', 'target_text': source, 'source_text': source, 'target_confirmed': True}
    assert '원본 표' in prepare_session_target(session).clarification
    session['visual_context'] = {'confirmed_conditions': '좌표 자료: (1, 8), (2, 4), (4, 2)'}
    confirmed = prepare_session_target(session)
    assert confirmed.learning_type_code == INVERSE_PROPORTION
    assert confirmed.problem.constant == 8
    session['visual_context']['confirmed_conditions'] += '\n좌표 자료: (1, 8), (2, 16), (4, 32)'
    assert prepare_session_target(session).clarification


def test_proportion_rejects_wrong_rule_or_row_and_can_finish_with_a_blank_last():
    problem = prepare_target(f'{MISSING_ASK}\n좌표 자료: (2, 10), (4, 20), (7, □)').problem
    resolved = set()
    assert problem.check_step('반비례', resolved)[2] == 'proportion_relation'
    assert problem.check_step('6/2=3', resolved)[2] == 'proportion_table_reason'
    assert problem.check_step('10/2=20/4=5', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('y=5x', resolved, require_reasoning=True)[2] == 'proportion_table_incomplete'
    assert problem.check_step('x=7, y=35', resolved, require_reasoning=True)[:2] == (True, True)


def test_proportion_path_uses_new_originals_and_records_three_reviews(learner):
    _, _, client, _, clock = learner
    bank = Path(catalog.__file__).with_name('learning_authored_proportion_context.json')
    expected = {row['target_text']: row['expected_answer'] for row in json.loads(bank.read_text(encoding='utf-8'))}
    source = new_tutor(client, DIRECT_PROMPT)
    wrong, _ = turn(client, source['id'], lines=('반비례',))
    assert wrong['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    fixed, _ = turn(client, source['id'], lines=('거리=속력×시간', 'y=40x'))
    assert fixed['state']['solved']
    path = start(client, source)
    assert path['type']['code'] == DIRECT_PROPORTION
    originals = set()
    for phase, wait in [('practice', 0), ('independent', 0), ('review', 1), ('review', 3), ('review', 7)]:
        clock['now'] += timedelta(days=wait)
        path = next_activity(client, read(client, path))
        assert path['phase'] == phase and path['history'][-1]['is_new_question']
        originals.add(path['history'][-1]['source_question_id'])
        attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        solved, _ = turn(client, attempt['id'], lines=expected[attempt['target_text']])
        assert solved['state']['solved']
        assert solved['state']['independent_verified'] is (phase != 'practice')
        path = read(client, path)
    assert len(originals) == 5
    assert path['review_count'] == 3

"""Verify authored review maths and explicit preservation of owned reservations."""
from datetime import datetime, UTC, timedelta
from fractions import Fraction
import json
from pathlib import Path

import pytest

from app.db import learning_paths as paths
from app.db.solution_records import ConflictError, solution_connection
from app.tutor import learning_catalog as catalog
from app.tutor.geometry_review_exercises import prepare_review_exercise, matches_review_answer
from test_tutor_api import problem, start, tutor

ITEMS = json.loads((Path(__file__).resolve().parents[1] / 'app/tutor/learning_authored_scheduled_geometry_reviews.json').read_text(encoding='utf-8'))
NOW = datetime(2026, 12, 15, 3, 0, tzinfo=UTC)


@pytest.mark.parametrize('item', ITEMS, ids=lambda row: row['id'])
def test_authored_answers_and_work_are_exact_and_wrong_answers_fail(item):
    parsed, clarification = prepare_review_exercise(item['target_text'])
    assert parsed and not clarification and parsed.type_code == item['type_code']
    assert matches_review_answer(parsed, item['expected_answer'])
    assert not matches_review_answer(parsed, '999999')
    resolved = set()
    for text in item['verified_work']:
        correct, complete, *_ = parsed.check_step(text, resolved, require_reasoning=True)
        assert correct
    assert complete


def test_review_conditions_are_self_contained_and_do_not_infer_missing_photo_data():
    for code in ('7205049', '7207040', '9205008'):
        item = next(row for row in ITEMS if row['type_code'] == code)
        assert prepare_review_exercise(item['target_text'], '사진에서 추정한 추가 조건')[0] is None
        assert prepare_review_exercise(item['target_text'] + ' 반지름은 다를 수도 있다.')[0] is None
    copy, _ = prepare_review_exercise(ITEMS[0]['target_text'])
    assert not copy.check_step('XY=XY', set(), require_reasoning=True)[1]
    assert not copy.check_step('2cm^2', set())[0]


def test_catalog_contains_distinct_valid_new_exercises_for_all_missing_types():
    manifest = Path(catalog.__file__).with_name('learning_authored_scheduled_geometry_reviews.json')
    validated = list(catalog._authored_items(catalog._optional_manifests((manifest,)), ()))
    assert len(validated) == 42
    for code, count in (('7205049', 18), ('7207040', 12), ('9205008', 12)):
        rows = [row for row in validated if row['type_code'] == code]
        assert len(rows) == count
        assert len({catalog._catalog_problem_key(row['target_text']) for row in rows}) == count


@pytest.mark.parametrize('code', ['7205049', '7207040', '9205008'])
def test_new_review_work_finishes_through_the_tutor_and_wrong_work_does_not(code):
    from app.tutor.session_service import initial_state, run_turn
    from app.db.learning_paths import _supports_verification
    item = next(row for row in ITEMS if row['type_code'] == code)
    class NoModel:
        def generate(self, *args, **kwargs):
            raise RuntimeError('No remote model is used in this test')
    problem = {'target_text': item['target_text'], 'source_text': item['target_text'],
        'target_confirmed': True, 'subject': 'mathematics', 'input_kind': 'text', 'attempt_mode': 'review',
        'learning_context': {'mode': 'review', 'type_code': code}}
    steps = [{'id': str(i), 'text': text, 'state': 'active'} for i, text in enumerate(item['verified_work'])]
    result = run_turn(problem, initial_state(), [], {'intent': 'submit', 'steps': steps, 'student_text': ''},
                      model_client=NoModel(), visual_client=NoModel(), text_client=NoModel())
    assert _supports_verification(item, 'review')
    assert result['state']['solved'] and result['response']['tool_supported']
    assert result['response']['verification']['judgement'] == 'correct'
    wrong = run_turn(problem, initial_state(), [], {'intent': 'submit', 'steps': [
        {'id': 'wrong', 'text': '999999', 'state': 'active'}], 'student_text': ''},
        model_client=NoModel(), visual_client=NoModel(), text_client=NoModel())
    assert not wrong['state']['solved']


def reservation(tutor):
    database, _, client, _, owner = tutor
    source = start(client, problem(client))
    due = paths._stamp(NOW - timedelta(days=2))
    with solution_connection(database, write=True) as c:
        root = c.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()
        state = json.loads(root[0]); state['_private_work_marker'] = {'keep': [1, 2]}
        c.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(state), source['id']))
        ident = c.execute('''INSERT INTO learning_paths
            (source_session_id,type_code,type_name,phase,review_due_at,policy_version)
            VALUES(?,?,?,'review_due',?,?)''',
            (source['id'], '7103048', catalog.TYPES['7103048'].name, due, paths.HELP_POLICY)).lastrowid
    return database, owner, source, ident, due, state


def test_reservation_adoption_preserves_due_work_and_counts_without_inventing_credit(tutor):
    database, owner, source, ident, due, original = reservation(tutor)
    with solution_connection(database, write=True) as c:
        assert paths.adopt_scheduled_reviews(c, owner_id=owner, path_ids=[ident], now=NOW) == [ident]
        path = paths._owned(c, ident, owner)
        assert path['review_due_at'] == due and path['review_count'] == 0
        assert path['policy_version'] == catalog.POLICY_VERSION
        revision = path['revision']
        state = json.loads(c.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()[0])
        assert all(state[key] == value for key, value in original.items())
        assert state['scheduled_review_enrollment']['path_id'] == ident
        assert c.execute('SELECT COUNT(*) FROM learning_activities WHERE path_id=?', (ident,)).fetchone()[0] == 0
        assert c.execute('SELECT COUNT(*) FROM tutor_turns WHERE session_id=?', (source['id'],)).fetchone()[0] == 0
        assert paths.adopt_scheduled_reviews(c, owner_id=owner, path_ids=[ident], now=NOW) == []
        assert paths._owned(c, ident, owner)['revision'] == revision


def test_preserved_review_schedules_next_round_only_after_an_actual_verified_attempt(tutor):
    database, owner, _, ident, due, _ = reservation(tutor)
    with solution_connection(database, write=True) as c:
        paths.adopt_scheduled_reviews(c, owner_id=owner, path_ids=[ident], now=NOW)
        path = paths._owned(c, ident, owner)
        opened = paths.advance(c, path_id=ident, owner_id=owner, expected_revision=path['revision'], now=NOW)
        activity = paths._activities(c, ident)[-1]
        path = paths._owned(c, ident, owner)
        assert activity['mode'] == 'review' and activity['status'] == 'active'
        assert path['review_count'] == 0 and path['review_due_at'] == due
        paths.persist_outcome(c, activity, path, {'code': 'checked', 'verified_complete': True,
                             'independent_verified': True, 'assisted': False}, now=NOW)
        saved = paths._owned(c, ident, owner)
        assert saved['phase'] == 'review_due' and saved['review_count'] == 1
        assert saved['review_due_at'] == paths._stamp(NOW + timedelta(days=3))
        assert not any(row['mode'] == 'independent' for row in paths._activities(c, ident))


def test_adoption_is_owner_scoped_and_unavailable_candidates_do_not_change_any_record(tutor, monkeypatch):
    database, owner, source, ident, _, _ = reservation(tutor)
    with solution_connection(database, write=True) as c:
        with pytest.raises(LookupError):
            paths.adopt_scheduled_reviews(c, owner_id='another-student', path_ids=[ident], now=NOW)
        before = c.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()[0]
        monkeypatch.setattr(paths, '_candidate', lambda *_args, **_kwargs: (None, False, 'no new items', 'review', None))
        with pytest.raises(ConflictError, match='no new items'):
            paths.adopt_scheduled_reviews(c, owner_id=owner, path_ids=[ident], now=NOW)
        assert paths._owned(c, ident, owner)['policy_version'] == paths.HELP_POLICY
        assert c.execute('SELECT state_json FROM tutor_sessions WHERE id=?', (source['id'],)).fetchone()[0] == before

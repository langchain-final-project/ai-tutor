"""Level-test grades feed owner-scoped recommendations and answer-only evidence."""

from contextlib import closing
import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db import diagnostics, level_tests
from app.db.solution_records import solution_connection
from app.tutor import diagnostic, level_test_supply as supply
from app.tutor.unit_type_matcher import DEFAULT_BANK
from test_level_tests import begin, change
from test_tutor_api import login, tutor


def _legacy_unsupported(item):
    try:
        return not diagnostic.supported(item)
    except ValueError:
        return True


def test_level_test_practice_refreshes_results_without_duplicate_or_pending_evidence(tutor, monkeypatch):
    database, app, web, _, owner = tutor
    initial = begin(web)
    base = f"/level-tests/{initial['id']}"
    with solution_connection(database) as connection:
        state = level_tests._owned(connection, owner, initial['id'])
    fresh = level_tests.policy.fresh_items(supply.bank_candidates(DEFAULT_BANK), state['items'])
    available_concepts = {(item['type_code'], card['concept_id']) for item in fresh for card in item['concepts']}
    missed, missed_concept = next(
        (item, card['concept_id']) for item in state['items'] if _legacy_unsupported(item)
        and supply.judge(item, '99999') == 'incorrect' for card in item['concepts']
        if (item['type_code'], card['concept_id']) in available_concepts
    )
    pending = next(item for item in state['items'] if item != missed)
    answers = {item['id']: item['expected_answer'] for item in state['items']}
    answers.update({missed['id']: '99999', pending['id']: '판정보류 표현'})
    submission = {'request_id': 'level-evidence-submit',
                  'answers': [change(item, answers[item['id']]) for item in initial['items']]}
    result = web.post(f'{base}/submit', json=submission)
    assert result.status_code == 200, result.text
    result = result.json()
    assert result['score'] == {'correct': 8, 'incorrect': 1, 'unanswered': 0, 'pending': 1, 'total': 10}
    practice = result['remediation']
    assert practice['assessment_id'] == initial['id'] and practice['phase'] == 'remediation'
    assert {concept['concept_id'] for concept in practice['concepts']} == {c['concept_id'] for c in missed['concepts']}
    assert all(concept['answered'] == 0 for concept in practice['concepts'])
    assert web.post(f'{base}/submit', json=submission).json() == result
    assert web.post(f'{base}/submit', json={**submission, 'request_id': 'second-submit-key'}).json() == result
    with solution_connection(database) as connection:
        events = diagnostics._read(connection, owner, initial['id'])['events']
    assert len(events) == 9
    assert len({event['request_id'] for event in events}) == 9
    evidence = {event['evidence']['assessment']['item_id']: event['evidence'] for event in events}
    assert pending['id'] not in evidence
    missed_evidence = evidence[missed['id']]
    assert missed_evidence['schema_version'] == 'learning_evidence.v1'
    assert missed_evidence['mapping']['status'] == 'confirmed'
    assert missed_evidence['mapping']['concept_ids'] == [card['concept_id'] for card in missed['concepts']]
    assert missed_evidence['answer_check']['judgement'] == 'incorrect'
    assert missed_evidence['assessment']['item_version'] == missed['version']
    assert missed_evidence['outcome']['independent_verified'] is None

    # Exercise the reviewed bank source where the legacy diagnostic has no answer parser.
    monkeypatch.setattr(diagnostic, 'supply', lambda *_: None)
    path = f"/diagnostics/{practice['assessment_id']}"
    assert web.get('/diagnostics').json()[0]['id'] == practice['assessment_id']
    with TestClient(app) as mobile:
        login(mobile, register=False)
        opened = mobile.get(path).json()
        recommended = mobile.post(f'{path}/next', json={'expected_revision': opened['revision'], 'concept_id': missed_concept})
        assert recommended.status_code == 200, recommended.text
        recommended = recommended.json()
        assert 'expected_answer' not in recommended['current']
        with solution_connection(database) as connection:
            item = diagnostics._read(connection, owner, initial['id'])['current']
        assert item['type_code'] == missed['type_code'] and item['id'] not in answers
        assert missed_concept in item['concept_ids']
        answer = {'request_id': 'level-practice-answer', 'expected_revision': recommended['revision'],
                  'item_id': item['id'], 'answer': item['expected_answer']}
        graded = mobile.post(f'{path}/answers', json=answer)
        assert graded.status_code == 200, graded.text
        assert graded.json()['last_result']['correct']
        assert mobile.post(f'{path}/answers', json=answer).json() == graded.json()
    concepts = web.get(base).json()['remediation']['concepts']
    assert next(concept for concept in concepts if concept['concept_id'] == missed_concept)['answered'] == 1
    history = web.get('/level-tests').json()['results'][0]
    assert history['remediation']['concepts'] == concepts
    assert history['remediation']['answered'] == 1
    with TestClient(app) as stranger:
        login(stranger, 'level-evidence-other@example.com')
        assert stranger.get(path).status_code == 404
        assert stranger.get('/diagnostics').json() == []


def test_submitted_round_backfill_preserves_unanswered_and_runs_once(tutor):
    database, app, web, _, owner = tutor
    initial = begin(web)
    url = f"/level-tests/{initial['id']}"
    assert web.post(f'{url}/submit', json={'request_id': 'blank-evidence-submit'}).status_code == 200
    with solution_connection(database, write=True) as connection:
        connection.execute('DELETE FROM diagnostic_assessments WHERE id=?', (initial['id'],))
    with TestClient(app) as restarted:
        login(restarted, register=False)
        assert restarted.get(url).json()['remediation']['assessment_id'] == initial['id']
    with solution_connection(database, write=True) as connection:
        level_tests.link_submitted_evidence(connection)
        events = diagnostics._read(connection, owner, initial['id'])['events']
    assert len(events) == 10
    assert all(event['evidence']['assessment']['judgement'] == 'unanswered' for event in events)
    assert all(event['evidence']['answer_check']['judgement'] == 'incorrect' for event in events)


def test_same_type_practice_only_updates_concepts_linked_to_the_new_question(monkeypatch):
    first, second = 'first-concept', 'second-concept'
    item = {'id': 'level-item', 'type_code': '7103048', 'type_name': '일차방정식', 'version': 'approved',
            'concepts': [{'concept_id': first, 'title': '첫 개념'}, {'concept_id': second, 'title': '둘째 개념'}],
            'target_text': '2(x+1)=6'}
    assessment = str(uuid4())
    round_state = {'id': assessment, 'items': [item], 'judgements': {item['id']: 'incorrect'},
                   'policy_version': 'level-test-v1', 'scope': {'current_units': [[1, 1, '03']]},
                   'submitted_at': '2026-12-12T00:00:00+00:00'}
    mapped = [first]

    def focused_question(origin, _level, _used, seed, _bank):
        return {'id': seed, 'type_code': origin['type_code'], 'target_text': '2(x+1)=10',
                'question_text': '2(x+1)=10', 'concept_ids': mapped.copy()}

    monkeypatch.setattr(diagnostic, 'supply', focused_question)
    monkeypatch.setattr(supply, 'practice_bank_items', lambda _: ())
    with closing(sqlite3.connect(':memory:')) as connection:
        diagnostics.migrate(connection)
        diagnostics.register_level_test(connection, owner_id='owner', round_state=round_state)
        state = diagnostics.snapshot(connection, owner_id='owner', assessment_id=assessment)
        for attempt in range(3):
            state = diagnostics.next_item(connection, owner_id='owner', assessment_id=assessment,
                expected_revision=state['revision'], bank_database='unused', concept_id=first)
            state = diagnostics.answer(connection, owner_id='owner', assessment_id=assessment,
                expected_revision=state['revision'], item_id=state['current']['id'], answer='4',
                request_id=f'focused-answer-{attempt}')
        concepts = {concept['concept_id']: concept for concept in state['remediation']['concepts']}
        assert concepts[first]['status'] == 'practiced' and concepts[first]['answered'] == 3
        assert concepts[second]['status'] == 'needs_practice' and concepts[second]['answered'] == 0
        assert state['phase'] == 'remediation' and state['remediation']['answered'] == 3
        blocked = diagnostics.next_item(connection, owner_id='owner', assessment_id=assessment,
            expected_revision=state['revision'], bank_database='unused', concept_id=second)
        assert blocked['blocked_reason'] and blocked['remediation']['concepts'][1]['status'] == 'unavailable'
        assert blocked['remediation']['concepts'][0]['status'] == 'practiced'

        mapped.append(second)
        restored = diagnostics.next_item(connection, owner_id='owner', assessment_id=assessment,
            expected_revision=blocked['revision'], bank_database='unused', concept_id=second)
        assert not restored['blocked_reason'] and second in restored['current']['concept_ids']
        assert restored['remediation']['concepts'][1]['status'] == 'needs_practice'
        assert restored['remediation']['answered'] == 3

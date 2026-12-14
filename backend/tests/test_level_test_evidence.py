"""Level-test grades feed owner-scoped recommendations and answer-only evidence."""

from contextlib import closing
import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db import diagnostics, level_tests
from app.db.solution_records import solution_connection
from app.tutor import diagnostic, diagnostic_generation, level_test_supply as supply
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
    monkeypatch.setattr(diagnostic_generation, 'supply', lambda *_: None)
    monkeypatch.setattr(diagnostic_generation, 'bank_fallback', lambda *_: None)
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


def _completion_fixture(connection, *, two_types=False):
    first, second = 'first-concept', 'second-concept'
    item = {'id': 'level-item', 'type_code': '7103048', 'type_name': '일차방정식', 'version': 'approved',
            'concepts': [{'concept_id': first, 'title': '첫 개념'}, {'concept_id': second, 'title': '둘째 개념'}],
            'target_text': '2(x+1)=6'}
    items = [item]
    if two_types:
        items.append({**item, 'id':'second-type', 'type_code':'7103047',
                      'concepts':[{'concept_id':first,'title':'첫 개념'}], 'target_text':'2x+3=9'})
    assessment = str(uuid4())
    round_state = {'id': assessment, 'items': items,
                   'judgements': {i['id']:'incorrect' for i in items},
                   'policy_version': 'level-test-v1', 'scope': {'current_units': [[1, 1, '03']]},
                   'submitted_at': '2026-12-12T00:00:00+00:00'}
    diagnostics.migrate(connection)
    diagnostics.register_level_test(connection, owner_id='owner', round_state=round_state)
    return assessment, first, second


def test_three_correct_type_finishes_even_if_another_concept_has_no_attempts(monkeypatch):
    levels=[]
    def focused_question(origin, level, _used, seed, _bank):
        n=int(seed.rsplit(':',1)[1]);levels.append(level)
        return {'id':seed, 'type_code':origin['type_code'], 'target_text':f'2x+3={2*(n+4)+3}',
                'question_text':f'2x+3={2*(n+4)+3}', 'concept_ids':['first-concept']}
    monkeypatch.setattr(diagnostic_generation,'supply',focused_question)
    monkeypatch.setattr(supply,'practice_bank_items',lambda _: ())
    with closing(sqlite3.connect(':memory:')) as connection:
        assessment,first,second=_completion_fixture(connection)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id=assessment)
        for attempt in range(3):
            state=diagnostics.next_item(connection,owner_id='owner',assessment_id=assessment,
                expected_revision=state['revision'],bank_database='unused',concept_id=first)
            values=dict(owner_id='owner',assessment_id=assessment,expected_revision=state['revision'],
                        item_id=state['current']['id'],answer=str(attempt+4),request_id=f'focused-{attempt}')
            state=diagnostics.answer(connection,**values)
            assert diagnostics.answer(connection,**values)==state
        assert levels==[1,2,3]
        assert state['types'][0]['streak']==3 and state['types'][0]['completed']
        assert state['phase']=='completed'
        concepts={c['concept_id']:c for c in state['remediation']['concepts']}
        assert concepts[first]['status']==concepts[second]['status']=='practiced'
        assert concepts[first]['answered']==3 and concepts[second]['answered']==0
        assert diagnostics.next_item(connection,owner_id='owner',assessment_id=assessment,
            expected_revision=state['revision'],bank_database='unused',concept_id=second)==state


def test_type_streak_resets_across_concepts_without_changing_the_learning_flow(monkeypatch):
    levels=[];mapped=['first-concept']
    def question(origin,level,_used,seed,_bank):
        n=int(seed.rsplit(':',1)[1]);levels.append(level)
        return {'id':seed,'type_code':origin['type_code'],'target_text':f'2x+3={2*(n+4)+3}',
                'question_text':f'2x+3={2*(n+4)+3}','concept_ids':mapped.copy()}
    monkeypatch.setattr(diagnostic_generation,'supply',question)
    with closing(sqlite3.connect(':memory:')) as connection:
        assessment,first,second=_completion_fixture(connection)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id=assessment)
        for n,correct in enumerate([True,False,True,True,True]):
            mapped[:]=[first if n%2==0 else second]
            state=diagnostics.next_item(connection,owner_id='owner',assessment_id=assessment,
                expected_revision=state['revision'],bank_database='unused',concept_id=mapped[0])
            state=diagnostics.answer(connection,owner_id='owner',assessment_id=assessment,
                expected_revision=state['revision'],item_id=state['current']['id'],
                answer=str(n+4) if correct else '999',request_id=f'mixed-{n}')
            assert state['types'][0]['streak']==[1,0,1,2,3][n]
            assert state['types'][0]['completed']==(n==4)
        assert levels==[1,2,1,2,3]
        assert state['phase']=='completed'


def test_concept_card_waits_for_other_types_but_completed_type_is_not_reissued(monkeypatch):
    issued=[]
    def question(origin,level,_used,seed,_bank):
        if origin['type_code']=='7103047' and issued.count('7103048')<3:
            return None
        n=int(seed.rsplit(':',1)[1]);issued.append(origin['type_code'])
        return {'id':seed,'type_code':origin['type_code'],'target_text':f'2x+3={2*(n+4)+3}',
                'question_text':f'2x+3={2*(n+4)+3}','concept_ids':['first-concept']}
    monkeypatch.setattr(diagnostic_generation,'supply',question)
    monkeypatch.setattr(supply,'practice_bank_items',lambda _: ())
    with closing(sqlite3.connect(':memory:')) as connection:
        assessment,first,second=_completion_fixture(connection,two_types=True)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id=assessment)
        for code in ('7103048','7103047'):
            for n in range(3):
                state=diagnostics.next_item(connection,owner_id='owner',assessment_id=assessment,
                    expected_revision=state['revision'],bank_database='unused',concept_id=first)
                assert state['current']['type_code']==code
                state=diagnostics.answer(connection,owner_id='owner',assessment_id=assessment,
                    expected_revision=state['revision'],item_id=state['current']['id'],answer=str(n+4),request_id=f'{code}-{n}')
            if code=='7103048':
                concepts={c['concept_id']:c for c in state['remediation']['concepts']}
                assert concepts[first]['status']=='needs_practice'
                assert concepts[first]['completed_type_count']==1
                assert concepts[second]['status']=='practiced' and concepts[second]['answered']==0
                assert state['phase']=='remediation'
        assert issued==['7103048']*3+['7103047']*3
        assert state['phase']=='completed'


def test_saved_concept_based_flags_are_projected_from_type_streaks_without_rewriting():
    import json
    with closing(sqlite3.connect(':memory:')) as connection:
        assessment,first,second=_completion_fixture(connection)
        raw=diagnostics._read(connection,'owner',assessment)
        node=raw['types']['7103048'];node.update(streak=3,answered=3,level=4,completed=False)
        raw['phase']='remediation'
        encoded=json.dumps(raw)
        connection.execute('UPDATE diagnostic_assessments SET state_json=? WHERE id=?',(encoded,assessment))
        viewed=diagnostics.snapshot(connection,owner_id='owner',assessment_id=assessment)
        assert viewed['phase']=='completed' and viewed['types'][0]['completed']
        assert diagnostics.listing(connection,owner_id='owner')[0]==viewed
        assert diagnostics.level_test_remediation(connection,'owner',assessment)['phase']=='completed'
        assert connection.execute('SELECT state_json FROM diagnostic_assessments WHERE id=?',(assessment,)).fetchone()[0]==encoded
        node.update(streak=0,completed=True);raw['phase']='completed'
        connection.execute('UPDATE diagnostic_assessments SET state_json=? WHERE id=?',(json.dumps(raw),assessment))
        viewed=diagnostics.snapshot(connection,owner_id='owner',assessment_id=assessment)
        assert viewed['phase']=='remediation' and not viewed['types'][0]['completed']



def test_switching_selected_types_preserves_each_unanswered_problem(monkeypatch):
    calls=[]
    def question(origin,level,_used,seed,_bank):
        calls.append(origin['type_code'])
        return {'id':seed,'type_code':origin['type_code'],
                'target_text':'2x+3=11' if origin['type_code']=='7103048' else '3x+1=13',
                'question_text':origin['type_code'],'concept_ids':['first-concept']}
    monkeypatch.setattr(diagnostic_generation,'supply',question)
    with closing(sqlite3.connect(':memory:')) as connection:
        ident,_,_=_completion_fixture(connection,two_types=True)
        def choose(state,code):
            return diagnostics.next_item(connection,owner_id='owner',assessment_id=ident,
                expected_revision=state['revision'],bank_database='unused',type_code=code)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id=ident)
        state=choose(state,'7103048');first=state['current']['id']
        state=choose(state,'7103047');second=state['current']['id']
        assert first!=second and state['current']['type_code']=='7103047'
        assert all(t['answered']==0 and t['streak']==0 for t in state['types'])
        state=choose(state,'7103048');assert state['current']['id']==first
        state=choose(state,'7103047');assert state['current']['id']==second
        assert calls==['7103048','7103047']
        saved=diagnostics._read(connection,'owner',ident)
        assert len(saved['used'])==2
        assert len(saved['pending_items'])==1
        with __import__('pytest').raises(ValueError):choose(state,'unregistered')
        assert diagnostics.snapshot(connection,owner_id='owner',assessment_id=ident)==state


def test_legacy_concept_link_switches_away_from_unrelated_current(monkeypatch):
    mapped=[]
    def question(origin,level,_used,seed,_bank):
        return {'id':seed+':'+mapped[0],'type_code':origin['type_code'],'target_text':'2x+3=11',
                'question_text':mapped[0],'concept_ids':mapped.copy()}
    monkeypatch.setattr(diagnostic_generation,'supply',question)
    with closing(sqlite3.connect(':memory:')) as connection:
        ident,first,second=_completion_fixture(connection)
        def choose(state,focus):
            mapped[:]=[focus]
            return diagnostics.next_item(connection,owner_id='owner',assessment_id=ident,
                expected_revision=state['revision'],bank_database='unused',concept_id=focus)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id=ident)
        state=choose(state,first);original=state['current']['id']
        state=choose(state,second);assert state['current']['concept_ids']==[second]
        state=choose(state,first);assert state['current']['id']==original


def test_depletion_is_scoped_to_a_type_and_survives_opening_another_type(monkeypatch):
    available = {'7103047'}

    def question(origin, level, used, seed, bank):
        if origin['type_code'] in available:
            return {'id': seed, 'type_code': origin['type_code'], 'target_text': '2x+3=11',
                    'question_text': '2x+3=11', 'concept_ids': ['first-concept']}

    monkeypatch.setattr(diagnostic_generation, 'supply', question)
    monkeypatch.setattr(diagnostic_generation, 'bank_fallback', lambda *_: None)
    monkeypatch.setattr(supply, 'practice_bank_items', lambda _: ())
    with closing(sqlite3.connect(':memory:')) as connection:
        assessment, first, second = _completion_fixture(connection, two_types=True)

        def open_type(code, revision):
            return diagnostics.next_item(connection, owner_id='owner', assessment_id=assessment,
                expected_revision=revision, bank_database='unused', type_code=code)

        depleted = open_type('7103048', 0)
        assert depleted['blocked_reason'] and not depleted['current']
        assert [node['unavailable'] for node in depleted['remediation']['types']] == [True, False]
        statuses = {item['concept_id']: item['status'] for item in depleted['remediation']['concepts']}
        assert statuses == {first: 'needs_practice', second: 'unavailable'}
        other = open_type('7103047', depleted['revision'])
        assert other['current'] and not other['blocked_reason']
        saved = diagnostics.level_test_remediation(connection, 'owner', assessment)
        assert [node['unavailable'] for node in saved['types']] == [True, False]
        available.add('7103048')
        retried = open_type('7103048', other['revision'])
        assert not any(node['unavailable'] for node in retried['remediation']['types'])
        resumed = open_type('7103047', retried['revision'])
        assert resumed['current']['id'] == other['current']['id']

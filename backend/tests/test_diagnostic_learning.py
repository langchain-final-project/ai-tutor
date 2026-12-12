"""Temporary DB tests: answer-only policy, ownership, fresh items and retry safety."""
import json
import sqlite3
from uuid import uuid4
from copy import deepcopy
import pytest
from app.db import diagnostics as db
from app.db.solution_records import ConflictError
from app.tutor import diagnostic as policy, learning_catalog as catalog


def item(i, code='7103047', target=None):
    return {'id': str(i), 'source_id': str(i), 'source_question_id': str(i),
        'source_question_text': target or f'2x+3={i*2+3}', 'target_text': target or f'2x+3={i*2+3}',
        'type_code': code, 'type_name': '일차방정식', 'unit': (1,1,'03'),
        'question_text': target or f'2x+3={i*2+3}'}


@pytest.fixture
def store(monkeypatch):
    connection = sqlite3.connect(':memory:')
    db.migrate(connection)
    index = catalog.CatalogIndex([item(i) for i in range(1,12)])
    monkeypatch.setattr(catalog, 'recommendation_index', lambda _: (index, None))
    monkeypatch.setattr(catalog, 'concept_cards', lambda _: [{'concept_id':'m1.s1.u03.c001'}])
    yield connection
    connection.close()


def start(c, owner='a'):
    return db.register_results(c,owner_id=owner,assessment_id=uuid4(),grade=1,semester=1,
        results=[{'item':item(1),'correct':False}])


def submit(c, state, text, **extra):
    return db.answer(c, owner_id='a', assessment_id=state['id'], expected_revision=state['revision'],
        item_id=state['current']['id'], answer=text, request_id=uuid4(), **extra)


def raw(c,s):
    return db._read(c,'a',s['id'])


def test_sequence():
    level, streak = 1,0
    for correct, expected in [(True,(2,1,False)),(False,(1,0,False)),(True,(2,1,False)),
        (True,(3,2,False)),(False,(2,0,False)),(True,(3,1,False)),(True,(4,2,False)),(True,(5,3,True))]:
        result = policy.next_state(level,streak,correct)
        assert tuple(result.values()) == expected
        level,streak=result['level'],result['streak']
    assert policy.next_state(1,2,False)['level']==1


@pytest.mark.parametrize('answer,correct',[('1',True),('x=1',True),('2/2',True),('x=2',False),('2x=2',False)])
def test_final_answer(answer,correct):
    assert policy.grade(item(1),answer) is correct


def test_diagnostic_to_completion_and_private_evidence(store):
    s=start(store)
    assert s['phase']=='remediation'
    assert 'origin' not in json.dumps(s)
    assert s['phase']=='remediation' and s['types'][0]['level']==1
    ids=set()
    for count in range(3):
        s=db.next_item(store,owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],bank_database='unused')
        assert s['current']['id'] not in ids
        ids.add(s['current']['id'])
        current=raw(store,s)['current']
        answer=current.get('adaptive',{}).get('expected_answer')
        if answer is None:
            from app.tutor.step_verifier import _equation
            answer='x='+str(_equation(current['target_text'],'x')['root'])
        s=submit(store,s,answer)
        assert s['types'][0]['streak']==count+1
        assert 'expected_answer' not in json.dumps(s)
        assert 'learning_evidence' not in json.dumps(s)
    assert s['phase']=='completed'
    assert s['current'] is None
    evidence=raw(store,s)['events'][-1]['evidence']
    assert evidence['schema_version']=='learning_evidence.v1'
    assert evidence['evaluation_kind']=='answer_only'
    assert evidence['outcome']['independent_verified'] is None
    assert evidence['outcome']['performance']=='unknown'
    assert evidence['help']['hint_display_count'] is None
    assert store.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()==[('diagnostic_assessments',)]


def test_ownership_and_revision(store):
    s=start(store)
    s=db.next_item(store,owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],bank_database='unused')
    with pytest.raises(LookupError):db.snapshot(store,owner_id='other',assessment_id=s['id'])
    with pytest.raises(ConflictError):db.answer(store,owner_id='a',assessment_id=s['id'],expected_revision=9,
        item_id=s['current']['id'],answer='1',request_id=uuid4())
    with pytest.raises(ConflictError):db.answer(store,owner_id='a',assessment_id=s['id'],expected_revision=0,
        item_id='forged',answer='1',request_id=uuid4())
    assert raw(store,s)['events']==[]


def test_idempotent_submission_and_restart(store):
    s=start(store)
    s=db.next_item(store,owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],bank_database='unused')
    values=dict(owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],item_id=s['current']['id'],
        answer='999',request_id=uuid4())
    out=db.answer(store,**values)
    assert db.answer(store,**values)==out
    assert len(raw(store,s)['events'])==1
    with pytest.raises(ConflictError):db.answer(store,**dict(values,answer='1'))
    assert db.register_results(store,owner_id='a',assessment_id=s['id'],grade=1,semester=1,results=[{'item':item(1),'correct':False}])==out


def test_all_correct_no_remediation(store):
    s=db.register_results(store,owner_id='a',assessment_id=uuid4(),grade=1,semester=1,results=[{'item':item(1),'correct':True}])
    assert s['phase']=='completed' and s['types']==[]


def test_wrong_resets_and_unknown_no_mutation(store,monkeypatch):
    s=start(store)
    s=db.next_item(store,owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],bank_database='unused')
    monkeypatch.setattr(policy,'grade',lambda *_:None)
    with pytest.raises(ValueError):submit(store,s,'anything')
    assert db.snapshot(store,owner_id='a',assessment_id=s['id'])==s


def test_bank_fallback_and_exhaustion(store,monkeypatch):
    monkeypatch.setattr(policy,'module_for',lambda _:None)
    origin=item(1)
    result=policy.supply(origin,3,[origin],'seed','unused')
    assert result['id']!='1'
    assert result['diagnostic_difficulty']['effective_level'] is None
    assert result['diagnostic_difficulty']['requested_level']==3
    assert policy.supply(origin,1,[item(i) for i in range(1,12)],'seed','unused') is None


def test_type_isolation(store,monkeypatch):
    index=catalog.CatalogIndex([item(1),item(2,'7103048',target='2(x+1)=6')])
    monkeypatch.setattr(catalog,'recommendation_index',lambda _: (index,None))
    s=db.register_results(store,owner_id='a',assessment_id=uuid4(),grade=1,semester=1,results=[{'item':item(1),'correct':False},{'item':item(2,'7103048',target='2(x+1)=6'),'correct':False}])
    assert len(s['types'])==2
    before=deepcopy(s['types'][1])
    s=db.next_item(store,owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],bank_database='unused')
    s=submit(store,s,'0')
    other=next(n for n in s['types'] if n['code']==before['code'])
    assert other==before


def test_resume_and_exhaustion_retains_progress(store,monkeypatch):
    s=start(store)
    monkeypatch.setattr(policy,'supply',lambda *_:None)
    s=db.next_item(store,owner_id='a',assessment_id=s['id'],expected_revision=s['revision'],bank_database='unused')
    assert s['blocked_reason'] and s['phase']=='remediation' and s['types'][0]['streak']==0
    assert db.snapshot(store,owner_id='a',assessment_id=s['id'])==s


def test_read_does_not_change_or_issue(store):
    s=start(store)
    assert db.listing(store,owner_id='a')==[s]
    assert db.listing(store,owner_id='b')==[]
    assert db.snapshot(store,owner_id='a',assessment_id=s['id'])==s



def test_api_owner_retry_no_client_grading(tmp_path, monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.diagnostic_api import create_diagnostic_router
    from app.db.solution_records import solution_connection
    path=tmp_path/'diagnostic.sqlite3'
    with sqlite3.connect(path) as c:
        db.migrate(c)
        monkeypatch.setattr(catalog,'concept_cards',lambda _: [])
        s=db.register_results(c,owner_id='a',assessment_id=uuid4(),grade=1,semester=1,
            results=[{'item':item(1),'correct':False}])
    index=catalog.CatalogIndex([item(i) for i in range(1,12)])
    monkeypatch.setattr(catalog,'recommendation_index',lambda _: (index,None))
    account=['a']
    def owner():
        if not account[0]:raise HTTPException(401,'login required')
        return account[0]
    app=FastAPI();app.include_router(create_diagnostic_router(path,owner,bank_database='unused'))
    with TestClient(app) as client:
        assert client.post('/diagnostics',json={'correct':False}).status_code==405
        assert client.get('/diagnostics').json()[0]['id']==s['id']
        assert client.post(f"/diagnostics/{s['id']}/answers",json={
            'request_id':'test_request','expected_revision':0,'item_id':'forged','answer':'1','correct':True}).status_code==422
        response=client.post(f"/diagnostics/{s['id']}/next",json={'expected_revision':0})
        assert response.status_code==200,response.text
        current=response.json()
        assert 'adaptive' not in str(current) and 'expected_answer' not in str(current)
        values={'request_id':'request_12345678','expected_revision':current['revision'],
            'item_id':current['current']['id'],'answer':'99999'}
        first=client.post(f"/diagnostics/{s['id']}/answers",json=values)
        assert first.status_code==200,first.text
        assert first.json()['last_result']['correct'] is False
        assert client.post(f"/diagnostics/{s['id']}/answers",json=values).json()==first.json()
        account[0]='other'
        assert client.get(f"/diagnostics/{s['id']}").status_code==404
        assert client.get(f"/diagnostics/{s['id']}/image").status_code==404
        assert client.get('/diagnostics').json()==[]
        account[0]=None
        assert client.get('/diagnostics').status_code==401


def test_duplicate_external_failures_are_one_type(store):
    s=db.register_results(store,owner_id='a',assessment_id=uuid4(),grade=1,semester=1,
        results=[{'item':item(1),'correct':False},{'item':item(2),'correct':False}])
    assert len(s['types'])==1 and s['types'][0]['streak']==0
    with pytest.raises(ConflictError):
        db.register_results(store,owner_id='a',assessment_id=s['id'],grade=1,semester=1,
            results=[{'item':item(1),'correct':True}])


def test_regressing_uses_baseline_ladder_not_last_generated(store):
    origin=item(1)
    first=policy.supply(origin,1,[origin],'base','unused')
    high=policy.supply(origin,3,[origin,first],'high','unused')
    low=policy.supply(origin,1,[origin,first,high],'low','unused')
    assert first['adaptive']['profile']==low['adaptive']['profile']
    assert high['adaptive']['profile']!=low['adaptive']['profile']
    assert len({policy.fingerprint(i) for i in [origin,first,high,low]})==4
    assert low['type_code']==origin['type_code']


def test_unsupported_external_item_does_not_claim_completion(store,monkeypatch):
    monkeypatch.setattr(policy,'supported',lambda _:False)
    s=start(store)
    assert s['phase']=='unsupported'
    assert s['coverage']['unsupported_types']
    assert not s['types']



@pytest.mark.parametrize('target,code',[
 ('일차부등식 3x+5<20의 해를 구하여라.','8103011'),
 ('연립방정식 2x+y=6;3x-2y=-5를 대입법으로 풀어라.','8104012'),
 ('기울기가 2이고 점 (1,5)를 지나는 일차함수의 식을 구하여라.','8105045')])
def test_existing_generation_families_answer_grading(target,code,store):
    origin=item(1,code,target)
    first=policy.supply(origin,1,[origin],'family-start','unused')
    assert first is not None
    assert first['type_code']==code
    assert first['diagnostic_difficulty']['effective_level']==1
    assert policy.grade(first,first['adaptive']['expected_answer']) is True
    raised=policy.supply(origin,2,[origin,first],'family-raised','unused')
    assert raised is not None
    assert policy.grade(raised,raised['adaptive']['expected_answer']) is True



def test_register_rejects_wrong_type_unit(store):
    wrong=item(1);wrong['unit']=(2,1,'03')
    with pytest.raises(ValueError):
        db.register_results(store,owner_id='a',assessment_id=uuid4(),grade=2,semester=1,
            results=[{'item':wrong,'correct':False}])
    assert db.listing(store,owner_id='a')==[]



@pytest.mark.parametrize('target,answer,correct',[
 ('1/2+1/3','5/6',True),('1/2+1/3','0.5',False),
 ('0.4+7.3','7.7',True),('(-1/6)+(-5/3)','-11/6',True),
 ('2/5-2/3+1-5/6','-1/10',True),('2/5-2/3+1-5/6','1/10',False),
 ('(-3)+(+5)','2',True),
])
def test_answer_only_arithmetic_support_uses_exact_verification(target,answer,correct):
    question={'target_text':target}
    assert policy.supported(question)
    assert policy.grade(question,answer) is correct


def test_addition_catalog_fallback_is_not_discarded_when_generation_is_unavailable(store,monkeypatch):
    monkeypatch.setattr(policy,'module_for',lambda _:None)
    origin=item(100,'7102020',target=r'다음 중에서 절댓값이 가장 큰 수와 절댓값이 가장 작은 수의 합을 구하여라. $ -2.4   \frac{1}{2}   -4   -2   3 $')
    candidate=item(101,'7102020',target='(-1/6)+(-5/3)')
    monkeypatch.setattr(catalog,'recommendation_index',lambda _: (catalog.CatalogIndex([candidate]),None))
    selected=policy.supply(origin,1,[origin],'addition-fallback','unused')
    assert selected is not None and selected['type_code']=='7102020'
    assert policy.grade(selected,'-11/6') is True

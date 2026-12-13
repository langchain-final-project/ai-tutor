"""Real per-question starts, exact answer checks, and isolated remediation policy."""
from contextlib import closing
from copy import deepcopy
from fractions import Fraction as F
import json
import re
import sqlite3

import pytest

from app.db import diagnostics, level_tests
from app.tutor import diagnostic, diagnostic_generation as generation, diagnostic_shapes
from app.tutor import level_test_supply
from app.tutor.unit_type_matcher import DEFAULT_BANK


@pytest.fixture(scope='module')
def bank():
    return level_test_supply.bank_candidates(DEFAULT_BANK)


def source(bank, code='7102020'):
    return deepcopy(next(item for item in bank if item['type_code']==code))


def test_every_reviewed_question_has_its_own_validated_source_matched_start(bank):
    doc=generation.manifest()
    assert len(doc['questions'])==len(doc['paths'])==72
    assert doc['bank_only']=={}
    assert len({e['path_id'] for e in doc['questions'].values()})==72
    for item in bank:
        binding=generation.binding_for(item);path=generation._path(binding)
        assert path['stages'][binding['starting_level']-1]==path['baseline_recipe']
        assert path['type_code']==item['type_code'] and path['unit']==list(item['unit'])
        assert len(path['stages'])>binding['starting_level']
        for ident in path['stages']:
            generation._validate(doc['recipes'][ident])


@pytest.mark.parametrize('ident',sorted(generation.manifest()['questions']))
def test_all_source_starts_and_form_expansions_are_fresh_and_exactly_gradable(bank,ident):
    origin=deepcopy(next(i for i in bank if i['id']==ident))
    binding=generation.binding_for(origin);path=generation._path(binding)
    used=list(bank);templates=[]
    for level in range(path['starting_level'],len(path['stages'])+1):
        item=generation.supply(origin,level,used,f'path-regression:{ident}:{level}',DEFAULT_BANK)
        assert item is not None,(ident,level)
        assert item['level_test_generated']
        assert item['type_code']==origin['type_code']
        assert level_test_supply.judge(item,item['expected_answer'])=='correct'
        wrong='(999999999, 999999999)' if item['expected_answer'].startswith('(') else '999999999'
        assert level_test_supply.judge(item,wrong)=='incorrect'
        assert diagnostic.fingerprint(item) not in {diagnostic.fingerprint(i) for i in used}
        assert item['diagnostic_difficulty']['effective_level']==level
        templates.append(item['diagnostic_difficulty']['template_id']);used.append(item)
    assert len(set(templates))==len(templates)


def test_absolute_selection_starts_with_selection_not_bare_fraction_addition(bank,monkeypatch):
    origin=source(bank);module=diagnostic.module_for(origin['type_code'])
    monkeypatch.setattr(module,'profile',lambda *_:pytest.fail('must use frozen conditions'))
    monkeypatch.setattr(diagnostic,'supply',lambda *_a,**_k:pytest.fail('shared provider called'))
    used=[origin];binding=generation.binding_for(origin);start=binding['starting_level']
    for offset in range(3):
        item=generation.supply(origin,start+offset,used,f'absolute-forms:{offset}',DEFAULT_BANK)
        assert item and '절댓값' in item['question_text']
        values=list(map(F,item['question_text'].splitlines()[-1].split(', ')))
        ordered=sorted(values,key=abs)
        large,small=((1,1),(2,1),(2,2))[offset]
        assert F(item['expected_answer'])==sum(ordered[:small]+ordered[-large:])
        used.append(item)


@pytest.mark.parametrize('change',['revision','path_hash','type','unit','unknown_id'])
def test_unreviewed_changes_never_guess_a_start(bank,change):
    item=source(bank)
    if change=='revision':item.pop('generation_binding');item['version']='new'
    elif change=='unknown_id':item.pop('generation_binding');item['id']='unknown'
    elif change=='path_hash':item['generation_binding']['path_sha256']='tampered'
    elif change=='unit':item['unit']=[2,1,'02']
    else:item['type_code']='7102030'
    assert generation.binding_for(item) is None
    assert generation.supply(item,1,[],'invalid',DEFAULT_BANK) is None


def _register(connection,origin):
    diagnostics.migrate(connection);level_tests.migrate(connection)
    diagnostics.register_level_test(connection,owner_id='owner',round_state={
        'id':'round','items':[origin],'judgements':{origin['id']:'incorrect'},
        'scope':{'current_units':[[1,1,'02']]},'submitted_at':'2026-12-12',
        'policy_version':'level-test-v1'})


def test_type_streak_up_down_and_completion_keep_question_matched_baseline(bank,monkeypatch):
    origin=source(bank);start=generation.binding_for(origin)['starting_level']
    monkeypatch.setattr(diagnostic,'supply',lambda *_a,**_k:pytest.fail('shared path used'))
    with closing(sqlite3.connect(':memory:')) as connection:
        _register(connection,origin)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id='round')
        original_events=deepcopy(diagnostics._read(connection,'owner','round')['events'])
        levels=[]
        for n,correct in enumerate([True,False,True,True,True]):
            state=diagnostics.next_item(connection,owner_id='owner',assessment_id='round',
                expected_revision=state['revision'],bank_database=DEFAULT_BANK,type_code='7102020')
            item=diagnostics._read(connection,'owner','round')['current']
            assert item and item['level_test_generated']
            assert 'generation_binding' not in json.dumps(state)
            assert 'expected_answer' not in state['current']
            levels.append(item['diagnostic_difficulty']['effective_level'])
            state=diagnostics.answer(connection,owner_id='owner',assessment_id='round',
                expected_revision=state['revision'],item_id=item['id'],request_id=f'answer-{n}',
                answer=item['expected_answer'] if correct else '999999999')
            assert state['types'][0]['streak']==[1,0,1,2,3][n]
        assert levels==[start,start+1,start,start+1,start+2]
        assert state['phase']=='completed'
        final=diagnostics._read(connection,'owner','round')
        assert final['events'][:len(original_events)]==original_events
        assert final['types']['7102020']['answered']==5
        assert all(e['evidence']['outcome']['independent_verified'] is not True for e in final['events'])


def test_legacy_progress_moves_to_the_matched_start_without_resetting_streak_or_answers(bank):
    origin=source(bank)
    with closing(sqlite3.connect(':memory:')) as connection:
        _register(connection,origin)
        state=diagnostics._read(connection,'owner','round');node=state['types']['7102020']
        node['origin']['generation_binding']={'schema_version':'diagnostic-template-binding-v1',
            'starting_level':1,'recipe_id':'diagnostic:7102020','recipe_sha256':'old'}
        node.update(level=2,streak=1,answered=1)
        diagnostics._save(connection,'owner',state,state['revision'])
        result=diagnostics.next_item(connection,owner_id='owner',assessment_id='round',
            expected_revision=state['revision'],bank_database=DEFAULT_BANK,type_code='7102020')
        assert result['types'][0]['level']==3
        assert result['types'][0]['streak']==1 and result['types'][0]['answered']==1
        assert result['current']['diagnostic_difficulty']['effective_level']==3


def test_graph_change_fails_closed(bank,monkeypatch):
    origin=source(bank);module=diagnostic.module_for(origin['type_code'])
    graph=deepcopy(module.load_graph());graph['templates']['M1-7102020-01']['source_text']='changed'
    monkeypatch.setattr(module,'load_graph',lambda:graph)
    assert generation.supply(origin,2,[],'bad-graph',DEFAULT_BANK) is None


def test_generated_test_item_keeps_actual_verified_conditions(bank):
    origin=source(bank,'7103048');module=diagnostic.module_for(origin['type_code'])
    profile=module.profile('-3*(2*x-1)+2*x=-x-6',origin['type_code'])
    item=module.generate(code=origin['type_code'],origin=profile,previous=profile,result='unknown',
        mode='practice',review_round=0,seen=[],seed='generated-test')
    binding=generation.inherit_generated(item,origin)
    assert binding
    path=generation._path(binding);recipe=path['generated_recipes'][path['stages'][path['starting_level']-1]]
    assert recipe['profile']==item['adaptive']['profile']
    result=generation.supply({**item,'generation_binding':binding},binding['starting_level'],
        [item],'generated-practice',DEFAULT_BANK)
    assert result and result['level_test_generated']


def test_fraction_equation_uses_fractional_answer_when_the_source_has_one(bank):
    origin=next(i for i in bank if i['id']=='M1_1_03_00041_42197.png')
    binding=generation.binding_for(origin)
    item=generation.supply(origin,binding['starting_level'],[origin],'fractional-root',DEFAULT_BANK)
    assert item and F(item['expected_answer'].split('=')[1]).denominator!=1


def test_remainder_conditions_and_midpoint_are_exact(bank):
    for code in ['7101031','7104001']:
        origin=source(bank,code);binding=generation.binding_for(origin)
        item=generation.supply(origin,binding['starting_level'],[origin],f'structured:{code}',DEFAULT_BANK)
        assert item
        if code=='7101031':
            conditions=re.findall(r'를 (\d+)로 나눈 나머지는 (\d+)',item['target_text'])
            assert len(conditions)==3
            assert all(int(item['expected_answer'])%int(d)==int(r) for d,r in conditions)
        else:
            a,b=map(F,re.findall(r'[AB]\((-?\d+)\)',item['target_text']))
            assert F(item['expected_answer'])==(a+b)/2

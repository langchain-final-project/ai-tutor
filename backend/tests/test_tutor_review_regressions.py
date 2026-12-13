"""Regressions from the reported circumcenter, notation and type review cases."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app.ocr.terra import MODEL
from app.tutor.completion import tutoring_status
from app.tutor.handwriting_math import fraction_page_ids
from app.tutor.session_service import initial_state, run_turn
from app.tutor.type_fallback import TerraTypeReviewer, TypeObservation, review_input_type
from app.tutor.visual_classification import POLICY, classification_context, reconcile_classification
from app.tutor.visual_solver import input_key
from test_tutor_api import tutor, start, turn
from test_tutor_policy import Model
from test_visual_tutor import Solver, problem as visual_problem, request
from test_visual_classification import GEOMETRY, SCATTER, G_SCOPE, S_SCOPE, observation
from test_notebook_tutor import page


CIRCUMCENTER = '점 O는 삼각형 ABC의 외심이다. AC=14cm이고 삼각형 AOC의 둘레는 30cm일 때 OB의 길이를 구하여라.'
WORK = ['AO=BO=CO','AO+CO+AC=30','x+x+14=30','x=8','OB=8cm']


def rows(texts):
    return [{'id':f's{i}', 'text':text, 'state':'active'} for i,text in enumerate(texts)]


def test_actual_circumcenter_submission_with_implicit_x_is_correct_and_finished():
    result=run_turn({'target_text':CIRCUMCENTER,'source_text':CIRCUMCENTER,'target_confirmed':True},
        initial_state(),[],request('submit',rows(WORK)),model_client=Model())
    assert result['response']['verification']['judgement']=='correct'
    assert result['response']['verification']['completion']=='complete'
    assert result['state']['solved']


@pytest.mark.parametrize('text',[r'\angle OBC=\angle OCB','<OBC=<OCB','AO=BO=CO',r'\sqrt{x+1}',r'AB\cong CD'])
def test_geometry_symbols_auto_include_original_without_manual_diagram_checkbox(text):
    assert fraction_page_ids([page()], [{'id':'ink-page-one-row','state':'active','text':text}])=={'page-one'}
    assert not fraction_page_ids([page()], [{'id':'ink-page-one-row','state':'deleted','text':text}])


def test_real_inequality_is_not_rewritten_or_mistaken_for_an_angle():
    from app.tutor.handwriting_math import normalize_geometry_notation
    assert not fraction_page_ids([page()], [{'id':'ink-page-one-row','state':'active','text':'x < 3'}])
    assert normalize_geometry_notation('<OBC = <OCB') == r'\angle OBC = \angle OCB'
    assert normalize_geometry_notation('x < 3') == 'x < 3'
    assert normalize_geometry_notation('ABC < DEF') == 'ABC < DEF'
    assert normalize_geometry_notation('<OBC = 35°') == r'\angle OBC = 35°'


def test_edited_O_row_clears_the_old_D_question_before_generating_the_next_review():
    value=visual_problem(); state=initial_state()
    old=rows(['AD=BD=CD','∠OBC=∠OCB','35°'])
    new=rows(['AO=BO=CO','∠OBC=∠OCB','35°'])
    state['last_steps']=old
    state['visual_learning']={'input_key':input_key(value),'concepts':{},'evidence':[],
        'pending_check':{'id':'clarify-O-D','question':'D인가요, O인가요?','concept_id':None,'step_id':'s0'}}

    class Corrected(Solver):
        def generate(self,p,context):
            assert context['pending_check'] is None and context['changed_step_ids']==['s0']
            assert context['student_text_source']=='keyboard'
            generated=super().generate(p,context)
            generated['result']['solution']['final_answer']='35°'
            generated['result']['review'].update(judgement='correct',completion='complete')
            generated['result']['review']['steps'][-1]['role']='final_answer'
            return generated

    checked=run_turn(value,state,[],{**request('submit',new),'work_input_mode':'keyboard'},visual_client=Corrected())
    assert checked['response']['action']=='tutor_complete'
    assert checked['state']['visual_learning']['pending_check'] is None
    assert state['last_steps']==old  # Reviewing never mutates the saved prior state.


def test_AI_complete_review_offers_an_alternative_without_ending_the_assessment():
    from app.tutor.learning_evidence import needs_alternative_practice
    value=visual_problem();value['attempt_mode']='review'
    class Complete(Solver):
        def generate(self,p,context):
            generated=super().generate(p,context)
            generated['result']['review'].update(judgement='correct',completion='complete')
            generated['result']['review']['steps'][-1]['role']='final_answer'
            return generated
    checked=run_turn(value,initial_state(),[],request('submit',rows(['AB=6+6=12'])),visual_client=Complete())
    assert checked['response']['action']=='undetermined'
    assert tutoring_status(checked['state'])['status']=='in_progress'
    assert needs_alternative_practice(checked['state'],[{'intent':'submit','response':checked['response']}])
    assert not checked['state']['independent_verified'] and not checked['response']['tool_supported']


def matcher():
    original={'status':'candidates','selected_type':None,'auto_select_allowed':False,
        'method':'retrieval','candidates':[dict(GEOMETRY)],'scope':G_SCOPE,
        'classifier_version':'problem-bank-retrieval-v10-cumulative-evidence',
        'data_version':'test-bank','reasons':['not enough evidence']}
    return SimpleNamespace(catalog={GEOMETRY['source_topic_code']:GEOMETRY['source_topic_name'],
            SCATTER['source_topic_code']:SCATTER['source_topic_name']},
        scopes={GEOMETRY['source_topic_code']:G_SCOPE,SCATTER['source_topic_code']:S_SCOPE},
        data_version='test-bank',predict=lambda *a,**k:deepcopy(original))


def test_catalog_search_recovers_a_type_missing_from_all_old_candidates():
    value=visual_problem();value['type_match']={'selected_type':GEOMETRY,'candidates':[GEOMETRY]}
    context=classification_context(value,matcher())
    result=reconcile_classification(value,observation(representation='scatterplot',grade=3,semester=2,
        unit_code='07',concept_name='산점도의 해석',task='조건을 만족하는 점의 비율',candidate_topic_code=None),
        context,image_ids={'source'})
    assert result['crosscheck']['status']=='corrected' and result['selected_type']==SCATTER
    assert result['candidates']==[{**SCATTER,'scope':S_SCOPE}]
    assert result['classifier_reference']['selected_type']==GEOMETRY


def test_weak_OCR_classification_calls_terra_once_and_refresh_really_retries(tutor,monkeypatch):
    _,_,client,_,_=tutor
    monkeypatch.setattr('app.submission_api.get_unit_matcher',lambda _:matcher())
    calls=[]
    class Reviewer:
        def classify(self,p,context,images):
            calls.append((p,context,images))
            assert not images
            return TypeObservation(**observation(representation='scatterplot',grade=3,semester=2,
                unit_code='07',concept_name='산점도의 해석',task='두 점수의 합이 기준 이상인 비율 구하기',
                candidate_topic_code=None,image_ids=['source']).model_dump(exclude={'image_ids'}),image_ids=[])
    monkeypatch.setattr(TerraTypeReviewer,'from_env',staticmethod(lambda:Reviewer()))
    question='산점도에서 두 과목 성적의 합이 150점 이상인 학생의 비율을 구하시오.'
    uploaded=client.post('/submissions/text',json={'content_text':question}).json()
    endpoint=f"/submissions/{uploaded['id']}"
    confirmed=client.post(endpoint+'/confirm',json={'content_text':question,'expected_version_number':1})
    assert confirmed.status_code==200,confirmed.text
    reference=confirmed.json()['type_match']
    assert reference['selected_type']==SCATTER and reference['crosscheck']['status']=='agreed'
    assert len(calls)==1
    loaded=client.get(endpoint)
    assert loaded.status_code==200 and loaded.json()['type_match']['selected_type']==SCATTER
    assert len(calls)==1
    refreshed=client.post(endpoint+'/type-match',json={'expected_version_number':1})
    assert refreshed.status_code==200,refreshed.text
    assert refreshed.json()['selected_type']==SCATTER and len(calls)==2


def test_type_transport_sends_only_relevant_catalog_metadata_and_one_structured_call():
    calls=[]
    context=classification_context({'target_text':'산점도의 해석'},matcher(),force=True)
    class Transport:
        def generate_response(self,payload):
            calls.append(payload)
            return {'status':'completed','model':MODEL,'text':json.dumps({
                **observation(representation='scatterplot',grade=3,semester=2,unit_code='07').model_dump(),
                'image_ids':[]})}
    result=TerraTypeReviewer(Transport()).classify({'target_text':'산점도에서 비율 구하기'},context,[])
    assert result.image_ids==[] and len(calls)==1
    data=json.loads(calls[0]['input'][0]['content'][0]['text'])
    assert '_catalog_types' not in data['type_context']
    assert calls[0]['max_output_tokens']==1536 and calls[0]['text']['format']['strict']


def test_type_reviewer_failure_hides_incompatible_candidates_and_keeps_OCR_text(tutor,monkeypatch):
    _,_,client,_,_=tutor
    monkeypatch.setattr('app.submission_api.get_unit_matcher',lambda _:matcher())
    question='산점도에서 조건을 만족하는 학생의 비율을 구하시오.'
    sid=client.post('/submissions/text',json={'content_text':question}).json()['id']
    response=client.post(f'/submissions/{sid}/confirm',json={'content_text':question,'expected_version_number':1})
    assert response.status_code==200,response.text
    value=response.json()
    assert value['latest_input']['content_text']==question
    assert value['type_match']['selected_type'] is None and not value['type_match']['candidates']
    assert value['type_match']['crosscheck']['status']=='pending'


def test_recognized_scatterplot_without_a_catalog_type_keeps_its_concept_and_no_wrong_candidates():
    m=matcher();m.catalog.pop(SCATTER['source_topic_code']);m.scopes.pop(SCATTER['source_topic_code'])
    current={'id':1,'input_kind':'text','latest_input':{'content_text':'산점도에서 학생 비율을 구하시오.',
        'confirmed_at':'2026-12-12T00:00:00Z','version_number':1}}
    class Reviewer:
        def classify(self,p,context,images):
            return TypeObservation(**observation(representation='scatterplot',grade=3,semester=2,
                unit_code='07',concept_name='산점도의 해석',candidate_topic_code=None).model_dump(exclude={'image_ids'}),image_ids=[])
    value=review_input_type(current,m.predict(),m,None,'owner',reviewer=Reviewer())
    assert value['crosscheck']['status']=='unmapped'
    assert value['crosscheck']['observation']['concept_name']=='산점도의 해석'
    assert value['selected_type'] is None and value['candidates']==[]


def test_input_changed_during_type_review_never_receives_the_old_classification(tutor,monkeypatch):
    _,_,client,_,_=tutor
    monkeypatch.setattr('app.submission_api.get_unit_matcher',lambda _:matcher())
    question='산점도에서 조건을 만족하는 비율을 구하시오.'
    sid=client.post('/submissions/text',json={'content_text':question}).json()['id']
    class Reviewer:
        def classify(self,*args):
            changed=client.patch(f'/submissions/{sid}/input',json={'content_text':'수정한 새 문제', 'expected_version_number':1})
            assert changed.status_code==200,changed.text
            return TypeObservation(**observation().model_dump(exclude={'image_ids'}),image_ids=[])
    monkeypatch.setattr(TerraTypeReviewer,'from_env',staticmethod(lambda:Reviewer()))
    response=client.post(f'/submissions/{sid}/confirm',json={'content_text':question,'expected_version_number':1})
    assert response.status_code==409
    current=client.get(f'/submissions/{sid}').json()
    assert current['latest_input']['content_text']=='수정한 새 문제'
    assert current['type_match'] is None

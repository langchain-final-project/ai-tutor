"""Notebook pixels, OCR, policy and saved references keep separate responsibilities."""

import base64
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.db.submissions import submission_connection
from app.tutor.notebook_input import NotebookPage
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_solver import TerraVisualSolver
from test_tutor_api import tutor, problem, start, turn, login
from test_visual_tutor import Solver


def page(*, diagram=False, color='navy'):
    out=BytesIO()
    with Image.new('RGB',(100,80),color) as image: image.save(out,'PNG')
    content=out.getvalue()
    return {'id':'page-one','sha256':sha256(content).hexdigest(),
            'data_url':'data:image/png;base64,'+base64.b64encode(content).decode(), 'has_diagram':diagram}


def decode(value):
    return base64.b64decode(value['data_url'].split(',',1)[1])


def test_completed_history_omits_image_bytes_and_retains_pending_recovery(tutor, monkeypatch):
    from app.db import tutor_sessions

    database, _, client, _, owner = tutor
    session = start(client, problem(client))
    endpoint = f'/tutor-sessions/{session["id"]}/turns'
    completed = {**turn('notebook-completed'), 'notebook': [page()]}
    saved = client.post(endpoint, json=completed).json()
    pending = {**turn('notebook-pending', revision=1), 'notebook': [page(color='red')]}
    original = tutor_sessions.query_all
    histories = []

    def trace(connection, sql, params=()):
        rows = original(connection, sql, params)
        if 'FROM tutor_turns' in sql:
            histories.append([json.loads(row['request_json']) for row in rows])
        return rows

    monkeypatch.setattr(tutor_sessions, 'query_all', trace)
    with submission_connection(database, write=True) as connection:
        queries = []
        connection.set_trace_callback(queries.append)
        params = {'session_id': session['id'], 'owner_id': owner}
        reservation, _ = tutor_sessions.reserve(connection, **params, request=pending)
        assert reservation['events'] == saved['events']
        assert len(histories[0]) == 1 and 'notebook' not in histories[0][0]
        assert not any('FROM problem_ocr_results' in sql or 'FROM sqlite_master' in sql for sql in queries)
        snapshot = tutor_sessions.snapshot(connection, **params)
        assert snapshot['pending_request']['notebook'] == pending['notebook']
        assert len(histories[1]) == 2 and 'notebook' not in histories[1][0]
        assert histories[1][1]['notebook'] == pending['notebook']
        # Original records still support photo recovery and same-id replay.
        raw = connection.execute('SELECT request_json FROM tutor_turns WHERE request_id=?',
                                 (completed['request_id'],)).fetchone()[0]
        assert json.loads(raw)['notebook'] == completed['notebook']


class NotebookSolver(Solver):
    def __init__(self, *, complete=False, forged_condition=False):
        super().__init__()
        self.complete, self.forged_condition = complete, forged_condition

    def generate(self, problem, context):
        generated=super().generate(problem,context)
        value=generated['result']
        value['solution']['conditions']=[
            {'id':'c1','statement':'2(x+2)=3(x-1)','source':'text','image_id':None,'bbox':None,'uncertain':False,'evidence':'문제 본문'},
            {'id':'c2','statement':'미지수 x의 값을 구한다.','source':'text','image_id':None,'bbox':None,'uncertain':False,'evidence':'문제의 물음'},
        ]
        for goal in value['solution']['goals']: goal['image_ids']=[]
        for step in value['review']['steps']:
            step['image_ids']=['student-page-one']
            step['role']='final_answer' if self.complete else 'work'
        if self.complete: value['review'].update(judgement='correct',completion='complete')
        if self.forged_condition:
            value['solution']['conditions'][0].update(source='image',image_id='student-page-one',bbox=[.1,.1,.9,.9])
        return generated


@pytest.mark.parametrize('damage',['url','hash','bytes'])
def test_notebook_rejects_unbound_or_external_pixels(damage):
    value=page()
    if damage=='url': value['data_url']='https://example.com/student.png'
    elif damage=='hash': value['sha256']='0'*64
    else: value['data_url']='data:image/png;base64,!!!'
    with pytest.raises(ValueError): NotebookPage.model_validate(value)


def test_text_notebook_uses_existing_verifier_and_retains_owned_original(tutor,monkeypatch):
    database,_,client,runner,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    def no_vision(*args,**kwargs): raise AssertionError('Text-only handwriting must not call Terra')
    class NoVision:
        generate=no_vision
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=NoVision()))
    notebook=page()
    body={**turn('notebook-text-001',intent='submit'), 'student_text':'', 'steps':[
        {'id':'work','text':'2x+4=3x-3','state':'active'}, {'id':'answer','text':'x=7','state':'active'},
    ],'notebook':[notebook]}
    response=client.post(endpoint+'/turns',json=body)
    assert response.status_code==200,response.text
    saved=response.json()
    assert saved['events'][-1]['response']['verification']['judgement']=='correct'
    assert saved['state']['solved']
    assert saved['state']['last_notebook']['pages'][0]['sha256']==notebook['sha256']
    image_url=saved['state']['last_notebook']['pages'][0]['image_url']
    assert client.get(image_url.removeprefix('/api')).content==decode(notebook)
    assert 'data:image' not in json.dumps(saved)
    assert client.post(endpoint+'/turns',json=body).json()['revision']==saved['revision']
    again=client.post(endpoint+'/turns',json={**turn('notebook-reference-002',revision=1,intent='hint'),
        'steps':body['steps'],'notebook_ref':body['request_id']})
    assert again.status_code==200,again.text
    assert again.json()['state']['last_notebook']['request_id']==body['request_id']
    with submission_connection(database) as connection:
        raw=json.loads(connection.execute('SELECT request_json FROM tutor_turns WHERE session_id=? AND request_id=?',
            (session['id'],'notebook-reference-002')).fetchone()[0])
        assert 'notebook' not in raw and raw['notebook_ref']==body['request_id']
    with TestClient(tutor[1]) as other:
        assert other.get(image_url.removeprefix('/api')).status_code==401
        login(other,'notebook-other@example.com')
        assert other.get(image_url.removeprefix('/api')).status_code==404
    another=start(client,problem(client))
    forged=client.post(f'/tutor-sessions/{another["id"]}/turns',json={**turn('notebook-forged-001'),
        'notebook_ref':body['request_id']})
    assert forged.status_code==422


def test_a_student_diagram_routes_to_vision_even_for_a_text_problem_and_ink_changes_invalidate_completion(tutor,monkeypatch):
    _,_,client,runner,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    solver=NotebookSolver(complete=True)
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=solver))
    body={**turn('notebook-visual-001',intent='submit'),'student_text':'','steps':[],'notebook':[page(diagram=True)]}
    first=client.post(endpoint+'/turns',json=body)
    assert first.status_code==200,first.text
    value=first.json()
    assert value['state']['visual_tutoring']['status']=='completed'
    assert not value['state']['solved'] and not value['state']['independent_verified']
    assert solver.problems[0]['_visual_images'][0]['kind']=='student_work'
    assert solver.problems[0]['_visual_images'][0]['data']==decode(body['notebook'][0])
    assert solver.contexts[0]['steps'][0]['id']=='ink-image-page-one'
    assert value['events'][-1]['steps'][0]['id']=='ink-image-page-one'
    assert 'data_url' not in json.dumps(solver.contexts[0])
    second=client.post(endpoint+'/turns',json={**turn('notebook-visual-002',revision=1),
        'steps':[],'notebook_ref':'notebook-visual-001'})
    assert second.status_code==200,second.text
    assert len(solver.contexts)==1  # Same pixels and work already completed.
    edited=client.post(endpoint+'/turns',json={**turn('notebook-visual-003',revision=2,intent='submit'),'student_text':'',
        'steps':[],'notebook':[page(diagram=True,color='red')]})
    assert edited.status_code==200,edited.text
    assert len(solver.contexts)==2
    assert edited.json()['state']['visual_tutoring']['work_fingerprint']!=value['state']['visual_tutoring']['work_fingerprint']


def test_student_diagram_is_never_accepted_as_a_given_problem_condition(tutor,monkeypatch):
    _,_,client,runner,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    solver=NotebookSolver(forged_condition=True)
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=solver))
    body={**turn('notebook-untrusted-001'),'steps':[],'notebook':[page(diagram=True)]}
    response=client.post(endpoint+'/turns',json=body)
    assert response.status_code==503
    saved=client.get(endpoint).json()
    assert saved['revision']==0 and saved['events']==[]
    assert saved['pending_request']['notebook']==body['notebook']


def test_visual_work_can_survive_qwen_transcription_failure_without_claiming_text_accuracy(tutor,monkeypatch):
    from app.ocr.llama import OCRError
    _,_,client,_,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    def failed(*args,**kwargs): raise OCRError('model unavailable')
    monkeypatch.setattr('app.submission_api.read_student_work',failed)
    upload={'file':('diagram.png',decode(page(diagram=True)),'image/png')}
    assert client.post(endpoint+'/work-photo',files=upload).status_code==503
    visual=client.post(endpoint+'/work-photo',data={'visual_work':'true'},files=upload)
    assert visual.status_code==200,visual.text
    assert visual.json()['lines']==[] and visual.json()['image_sha256']==page(diagram=True)['sha256']


def test_ocr_misreading_is_not_an_incorrect_student_calculation(tutor,monkeypatch):
    _,_,client,runner,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    class Mismatch(NotebookSolver):
        def generate(self,p,context):
            generated=super().generate(p,context)
            value=generated['result']
            for step in value['review']['steps']:
                if step['step_id']=='ocr':
                    step.update(role='ocr_candidate',judgement='undetermined',reason='원본은 올바른 식이며 OCR 후보와 다릅니다.')
                else: step.update(role='final_answer',judgement='correct')
            value['review'].update(judgement='correct',completion='complete')
            value['diagnosis'].update(error_kind='calculation',step_id='ocr')
            return generated
    solver=Mismatch()
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=solver))
    body={**turn('notebook-ocr-001',intent='submit'),'student_text':'','steps':[
        {'id':'ocr','text':'6/2=6','state':'active'},
    ],'notebook':[page(diagram=True)]}
    result=client.post(endpoint+'/turns',json=body)
    assert result.status_code==200,result.text
    response=result.json()['events'][-1]['response']
    assert response['action']=='tutor_complete'
    assert response['visual_diagnosis']['error_kind']=='none'
    assert response['visual_understanding']==[]
    assert 'visual_learning' not in result.json()['state']
    assert response['visual_review']['current_judgement']=='correct'


def test_image_revision_records_correction_without_promoting_mastery(tutor,monkeypatch):
    _,_,client,runner,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    class Revising(NotebookSolver):
        def generate(self,p,context):
            generated=super().generate(p,context)
            value=generated['result']
            error=context['steps'][0]['text']=='2x+4=3x+3'
            value['review'].update(judgement='incorrect' if error else 'correct',completion='incomplete',
                first_error_step_id='equation' if error else None)
            if error:
                value['review']['steps'][0]['judgement']='incorrect'
                value['diagnosis'].update(error_kind='concept_application',step_id='equation',
                    concept_id='expansion',concept_name='분배법칙',check_question=None)
            return generated
    solver=Revising()
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=solver))
    first=client.post(endpoint+'/turns',json={**turn('notebook-revision-001',intent='submit'),'student_text':'',
        'steps':[{'id':'equation','text':'2x+4=3x+3','state':'active'}],'notebook':[page(diagram=True)]})
    assert first.status_code==200,first.text
    second=client.post(endpoint+'/turns',json={**turn('notebook-revision-002',revision=1,intent='submit'),'student_text':'',
        'steps':[{'id':'equation','text':'2x+4=3x-3','state':'active'}],'notebook':[page(diagram=True,color='red')]})
    assert second.status_code==200,second.text
    corrected=second.json()['events'][-1]['response']['visual_revision_corrections']
    assert len(corrected)==1 and corrected[0]['step_id']=='equation' and not corrected[0]['verified']
    assert not second.json()['state']['independent_verified']
    assert client.get(endpoint+'/learning-evidence').json()['events'][-1]['visual_observation']['corrections'][0]['step_id']=='equation'


def test_original_pixels_are_image_parts_and_not_json_prompt_text():
    from app.ocr.terra import MODEL
    notebook=page(diagram=True)
    captured=[]
    context={'steps':[{'id':'ink-image-page-one','state':'active','text':'학생 필기 그림'}],
             'has_work':True,'selected_action':'guide'}
    p={'source_text':'2(x+2)=3(x-1)','target_text':'2(x+2)=3(x-1)','target_confirmed':True,
       '_visual_images':[{'id':'student-page-one','kind':'student_work','source':'student_handwriting',
                          'data':decode(notebook),'sha256':notebook['sha256']}]}
    value=NotebookSolver().generate(p,context)['result']
    class Transport:
        def generate_response(self,payload):
            captured.append(payload)
            return {'status':'completed','model':MODEL,'text':json.dumps(value),'usage':{}}
    TerraVisualSolver(Transport()).generate(p,context)
    parts=captured[0]['input'][0]['content']
    assert len([part for part in parts if part['type']=='input_image'])==1
    assert all('data:image' not in part['text'] for part in parts if part['type']=='input_text')


def test_saved_notebook_reference_is_rejected_after_problem_changes(tutor,monkeypatch):
    _,_,client,runner,_=tutor
    sid=problem(client);session=start(client,sid);endpoint=f'/tutor-sessions/{session["id"]}'
    first=client.post(endpoint+'/turns',json={**turn('notebook-stale-001'),'notebook':[page()]})
    assert first.status_code==200,first.text
    changed=client.post(f'/submissions/{sid}/confirm',json={'content_text':'x+1=3','expected_version_number':1})
    assert changed.status_code==200,changed.text
    stale=client.post(endpoint+'/turns',json={**turn('notebook-stale-002',revision=1),'notebook_ref':'notebook-stale-001'})
    assert stale.status_code==409


def test_clearing_notebook_drops_current_work_but_preserves_help_history():
    from test_tutor_policy import Model
    state=initial_state()
    state.update(last_steps=[{'id':'old','state':'active','text':'x=7'}],assisted=True,hint_count=1,solved=True,
                 last_notebook={'request_id':'earlier-submission','pages':[{'id':'old-page'}]})
    p={'subject':'mathematics','source_text':'2(x+2)=3(x-1)','target_text':'2(x+2)=3(x-1)','target_confirmed':True}
    result=run_turn(p,state,[],{'intent':'hint','steps':[],'student_text':'','notebook_reset':True},model_client=Model())
    assert result['state']['last_steps']==[] and 'last_notebook' not in result['state']
    assert result['state']['assisted'] and result['state']['hint_count']>=1
    assert not result['state']['solved'] and state['last_steps'][0]['text']=='x=7'


def test_original_curated_geometry_is_loaded_alongside_student_drawing(tutor,monkeypatch):
    from app.db import tutor_sessions
    _,_,client,runner,_=tutor
    session=start(client,problem(client));endpoint=f'/tutor-sessions/{session["id"]}'
    original=tutor_sessions.reserve
    original_pixels=decode(page(color='blue'))
    def reserved(*args,**kwargs):
        reservation,cached=original(*args,**kwargs)
        if reservation: reservation['problem']['geometry_image']={'question_id':'curated-fixture','sha256':sha256(original_pixels).hexdigest()}
        return reservation,cached
    monkeypatch.setattr(tutor_sessions,'reserve',reserved)
    monkeypatch.setattr('app.tutor_api.geometry_image',lambda ident,digest: original_pixels)
    solver=NotebookSolver()
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=solver))
    response=client.post(endpoint+'/turns',json={**turn('notebook-curated-001'),'notebook':[page(diagram=True)]})
    assert response.status_code==200,response.text
    images=solver.problems[0]['_visual_images']
    assert [(item['id'],item['kind']) for item in images]==[('geometry-source','figure'),('student-page-one','student_work')]
    assert images[0]['data']==original_pixels

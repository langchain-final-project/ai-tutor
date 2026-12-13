"""One exercise keeps its internal tasks and finishes only after all required tasks."""

import json

import pytest

from app.db import tutor_sessions
from app.db.submissions import submission_connection
from app.tutor.problem_target import analyze_target
from app.tutor.question_items import question_items
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_service import run_visual_turn
from app.tutor.visual_solver import VisualTutorResponse, VisualTutorFollowupResponse, TerraVisualSolver
from app.ocr.terra import MODEL
from test_tutor_api import tutor
from test_visual_tutor import Solver, problem, request, photo, ocr_result
from test_ocr_target_handoff import SHARED, QUESTION_7


SCATTER = ('01 다음 보기의 산점도를 보고 물음에 답하시오.\n'
    '(1) 양의 상관관계가 있는 산점도를 모두 찾으시오.\n'
    '(2) 음의 상관관계가 있는 산점도를 모두 찾으시오.\n'
    '(3) 상관관계가 없는 산점도를 모두 찾으시오.')
GEOMETRY = '5 다음 원뿔을 보고 물음에 답하시오.\n(1) 밑면의 넓이를 구하시오.\n(2) 부피를 구하시오.'
GRAPH = '함수의 그래프를 보고 물음에 답하시오.\n(가) 기울기를 구하시오.\n(나) 절편을 구하시오.'
ALGEBRA = '다음 방정식을 풀어라. (1) 2x=4 (2) 3x=9'


@pytest.mark.parametrize('text,count', [(SCATTER,3),(GEOMETRY,2),(GRAPH,2),(ALGEBRA,2),
    ('다음 물음에 답하시오.\n(a) 평균을 구하시오.\n(b) 중앙값을 구하시오.',2),
    ('함수 f(x)=2x+1에서 다음 값을 각각 구하시오.\n(가) f(2)\n(나) f(3)',2),
    ('다음 물음에 답하시오.\n⑴ 넓이를 구하시오.\n⑵ 둘레를 구하시오.',2)])
def test_internal_questions_stay_together_for_different_topics_and_labels(text,count):
    result = analyze_target(text)
    assert result['status'] == 'open_problem' and result['choices'] == []
    assert len(result['question_items']) == count
    assert len({item['id'] for item in result['question_items']}) == count


@pytest.mark.parametrize('text', [
    '다음 조건을 만족하는 도형은?\n(가) 내각이 모두 같다.\n(나) 한 꼭짓점에서 그을 수 있는 대각선은 7개이다.',
    '다음 중 옳은 것은?\n(1) 평균을 구하려면 합을 사용한다.\n(2) 중앙값을 구하려면 정렬한다.',
    '다음 계산 과정 중 (가), (나)에 쓰인 법칙은 무엇인가?',
    '다음 보기 중 옳은 것을 고르시오.\nㄱ. 기울기\nㄴ. 절편',
    '점 (1, 2), (2, 3)을 지나는 직선의 기울기를 구하시오.',
    '다음 조건을 만족하는 x를 구하시오.\n(가) x>2\n(나) x<5',
])
def test_conditions_choices_and_references_are_not_internal_questions(text):
    assert question_items(text) == []


def test_independent_exercises_keep_shared_table_and_all_their_internal_tasks():
    source = SHARED + '\n6\n(1) 평균을 구하시오.\n(2) 중앙값을 구하시오.\n7\n' + QUESTION_7
    preview = analyze_target(source)
    assert preview['status'] == 'selection_required'
    first, second = preview['choices']
    assert [row['id'] for row in preview['choices']] == ['subquestion-6','subquestion-7']
    assert SHARED in first['target_text'] and '(1)' in first['target_text'] and '(2)' in first['target_text']
    assert QUESTION_7 not in first['target_text']
    assert analyze_target(first['target_text'])['status'] == 'open_problem'
    assert QUESTION_7 in second['target_text'] and '중앙값을 구하시오.' not in second['target_text']


def test_reference_to_an_earlier_item_does_not_create_an_extra_task():
    text = '다음 물음에 답하시오.\n(1) 밑면의 넓이를 구하시오.\n(2) (1)의 결과를 이용하여 부피를 구하시오.'
    items = question_items(text)
    assert len(items) == 2
    assert '(1)의 결과' in items[1]['question_text']


def test_previously_reviewed_bank_excerpts_remain_available_without_a_student_picker():
    from app.tutor.learning_catalog import _selected_target
    text = '다음 방정식을 풀어라. (1) 2x=4 (2) 3x=9'
    assert analyze_target(text)['choices'] == []
    assert _selected_target(text,1) == '2x=4'
    assert _selected_target(text,2) == '3x=9'


class ItemSolver(Solver):
    def __init__(self, judgements, *, omit_last=False, no_evidence=False):
        super().__init__()
        self.judgements, self.omit_last, self.no_evidence = judgements, omit_last, no_evidence

    def generate(self, problem, context):
        generated = super().generate(problem, context)
        result = generated['result']
        result['solution']['final_answer'] = '물음별 정답 전체'
        result['review']['completion'] = 'complete' if context['has_work'] else 'no_work'
        result['review']['item_reviews'] = []
        for index, item in enumerate(context['question_items']):
            judgement = self.judgements[index] if context['has_work'] else 'not_answered'
            row = context['steps'][min(index,len(context['steps'])-1)] if context['steps'] else None
            ids = [row['id']] if row and judgement != 'not_answered' and not self.no_evidence else []
            result['review']['item_reviews'].append({
                'item_id':item['id'],'label':item['label'],'judgement':judgement,
                'complete':judgement=='correct','step_ids':ids,'reason':'학생이 쓴 답을 검토했어요.'})
            if judgement == 'incorrect' and row:
                result['review']['steps'][index]['judgement'] = 'incorrect'
        if self.omit_last:
            result['review']['item_reviews'].pop()
        return generated


def value(text=SCATTER):
    result = problem()
    result.update(target_text=text, source_text=text)
    return result


def work(count=3):
    return [{'id':f's{i+1}','text':f'({i+1}) 학생 답','state':'active'} for i in range(count)]


@pytest.mark.parametrize('text', [SCATTER,GEOMETRY,GRAPH,ALGEBRA])
def test_all_required_items_correct_complete_the_same_tutor(text):
    count = len(question_items(text))
    solver = ItemSolver(['correct']*count)
    result = run_visual_turn(value(text),initial_state(),[],request('submit',work(count)),client=solver)
    assert result['response']['action'] == 'tutor_complete'
    assert result['state']['visual_tutoring']['status'] == 'completed'
    assert len(result['response']['visual_review']['item_reviews']) == count
    assert len(solver.contexts) == 1
    assert result['state']['hint_count'] == 0
    assert result['state']['solved'] is False  # An AI review is not a tool proof.


@pytest.mark.parametrize('judgements,omit,expected', [
    (['correct','not_answered','not_answered'],False,['correct','not_answered','not_answered']),
    (['correct','incorrect','correct'],False,['correct','incorrect','correct']),
    (['correct','undetermined','correct'],False,['correct','undetermined','correct']),
    (['correct','correct','correct'],True,['correct','correct','undetermined']),
])
def test_partial_wrong_or_missing_item_reviews_never_complete_everything(judgements,omit,expected):
    result = run_visual_turn(value(),initial_state(),[],request('submit',work()),
                             client=ItemSolver(judgements,omit_last=omit))
    assert result['response']['action'] != 'tutor_complete'
    assert result['state']['visual_tutoring']['status'] == 'in_progress'
    assert [item['judgement'] for item in result['response']['visual_review']['item_reviews']] == expected


def test_correct_items_require_student_evidence_and_an_empty_work_is_not_an_error():
    result = run_visual_turn(value(),initial_state(),[],request('submit',work()),
                             client=ItemSolver(['correct']*3,no_evidence=True))
    assert result['response']['action'] != 'tutor_complete'
    assert all(item['judgement']=='undetermined' for item in result['response']['visual_review']['item_reviews'])
    empty = run_visual_turn(value(),initial_state(),[],request('hint'),client=ItemSolver(['correct']*3))
    assert all(item['judgement']=='not_answered' for item in empty['response']['visual_review']['item_reviews'])


def test_all_item_completions_determine_overall_completion_without_extra_questions():
    class UnnecessaryFollowup(ItemSolver):
        def generate(self,p,context):
            result=super().generate(p,context)
            result['result']['review']['completion']='incomplete'
            return result
    result=run_visual_turn(value(),initial_state(),[],request('submit',work()),
                           client=UnnecessaryFollowup(['correct']*3))
    assert result['response']['action']=='tutor_complete'


def test_unanswered_item_explanations_are_not_exposed_as_hidden_answers():
    class LeakingReason(ItemSolver):
        def generate(self,p,context):
            generated=super().generate(p,context)
            generated['result']['review']['item_reviews'][-1]['reason']='PRIVATE_UNANSWERED_RESULT'
            return generated
    result=run_visual_turn(value(),initial_state(),[],request('submit',work(1)),
                           client=LeakingReason(['correct','not_answered','not_answered']))
    from app.tutor.visual_service import public_state
    assert 'PRIVATE_UNANSWERED_RESULT' not in json.dumps(result['response'])
    assert 'PRIVATE_UNANSWERED_RESULT' not in json.dumps(public_state(result['state']))
    assert 'PRIVATE_UNANSWERED_RESULT' in json.dumps(result['state']['visual_solution'])


def test_a_later_submission_can_complete_previously_unanswered_items():
    first = run_visual_turn(value(),initial_state(),[],request('submit',work(1)),
                            client=ItemSolver(['correct','not_answered','not_answered']))
    next_work = work()
    second = run_visual_turn(value(),first['state'],[],request('submit',next_work),client=ItemSolver(['correct']*3))
    assert second['response']['action']=='tutor_complete'


def test_grouped_text_question_uses_one_text_review_instead_of_selecting_an_equation():
    class TextItems(ItemSolver):
        def generate(self,p,context):
            generated=super().generate(p,context)
            result=generated['result']
            result['solution']['conditions']=[{'id':'c1','statement':ALGEBRA,'source':'text','image_id':None,
                                               'evidence':'확인한 문제 본문','bbox':None,'uncertain':False}]
            result['solution']['derived_conditions']=[]
            for row in [*result['solution']['goals'],*result['review']['steps']]:
                row.update(image_ids=[],condition_ids=['c1'])
            return generated
    p={'target_text':ALGEBRA,'source_text':ALGEBRA,'target_confirmed':True,'subject':'mathematics','input_kind':'text'}
    solver=TextItems(['correct','correct'])
    result=run_turn(p,initial_state(),[],request('submit',work(2)),text_client=solver)
    assert result['response']['action']=='tutor_complete'
    assert result['response']['review_mode']=='text'
    assert len(solver.contexts)==1 and len(solver.contexts[0]['question_items'])==2


def test_real_provider_adapter_preserves_item_reviews_before_policy_validation():
    class Transport:
        def generate_response(self, payload):
            context = json.loads(payload['input'][0]['content'][0]['text'])
            generated = ItemSolver(['correct']*3).generate(value(),context)
            return {'status':'completed','model':MODEL,'text':json.dumps(generated['result'])}
    result = run_visual_turn(value(),initial_state(),[],request('submit',work()),client=TerraVisualSolver(Transport()))
    assert result['response']['action']=='tutor_complete'
    for contract in (VisualTutorResponse,VisualTutorFollowupResponse):
        schema=contract.model_json_schema()
        assert 'item_reviews' in schema['$defs']['ResponseWorkReview']['required']


def test_ocr_handoff_keeps_one_exercise_and_saves_each_item_review(tutor,monkeypatch):
    database,app,client,_,owner = tutor
    recognized={**ocr_result(),'text':SCATTER}
    class Pipeline:
        def stream(self,image):
            yield {'type':'result','result':recognized}
    monkeypatch.setattr('app.ocr_jobs.read_problem_visuals',lambda image,value,**kwargs:value)
    upload=client.post('/submissions/photo',files={'files':('scatter.png',photo(),'image/png')})
    sid=upload.json()['id']
    app.state.ocr_jobs.pipeline_factory=Pipeline
    assert client.post(f'/submissions/{sid}/ocr').status_code==202
    app.state.ocr_jobs.executor.submit(lambda:None).result(timeout=10)
    assert client.post(f'/submissions/{sid}/confirm',json={'content_text':SCATTER,'expected_version_number':1}).status_code==200
    preview=client.get(f'/submissions/{sid}/tutor-targets').json()
    assert preview['status']=='open_problem' and preview['choices']==[]
    start=client.post(f'/submissions/{sid}/tutor-sessions',json={'expected_input_version_number':1,'target_text':SCATTER})
    assert start.status_code==201,start.text
    session=start.json()
    assert session['can_submit'] and session['target_text']==SCATTER
    with submission_connection(database) as connection:
        saved=tutor_sessions.saved_problem(connection,session_id=session['id'],owner_id=owner)
        assert saved['source_text']==SCATTER and saved['visual_problem_package']
    runner=tutor[3]
    monkeypatch.setattr(type(runner),'__call__',lambda self,p,s,e,r:run_turn(p,s,e,r,visual_client=ItemSolver(['correct']*3)))
    submitted=client.post(f'/tutor-sessions/{session["id"]}/turns',json={
        'request_id':'multi-items-finish','expected_revision':session['revision'],'intent':'submit',
        'steps':work(),'student_text':''})
    assert submitted.status_code==200,submitted.text
    snapshot=client.get(f'/tutor-sessions/{session["id"]}').json()
    assert snapshot['events'][-1]['response']['action']=='tutor_complete'
    assert len(snapshot['events'][-1]['response']['visual_review']['item_reviews'])==3

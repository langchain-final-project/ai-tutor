"""Correct intermediate work is feedback, not a delivered mathematical hint."""

import pytest

from app.tutor.review_planner import plan_review, record_help
from app.tutor.session_service import initial_state, run_turn
from app.tutor.student_request import asks_for_help, current_request_text
from app.tutor.visual_solver import VisualTutorResponse, VisualTutorFollowupResponse
from test_tutor_policy import Model
from test_visual_tutor import Solver, problem, request
from test_tutor_api import tutor, problem as create_problem, start


def row(text, identifier='work'):
    return {'id': identifier, 'text': text, 'state': 'active'}


class Reviewed(Solver):
    def __init__(self, *, request_kind='none', judgement='correct', completion='incomplete',
                 diagnosis='none', diagnostic_step=None):
        super().__init__()
        self.kind, self.judgement, self.completion = request_kind, judgement, completion
        self.diagnosis, self.diagnostic_step = diagnosis, diagnostic_step

    def generate(self, problem, context):
        generated = super().generate(problem, context)
        value = generated['result']
        value['review'].update(request_kind=self.kind, judgement=self.judgement, completion=self.completion)
        for step in value['review']['steps']:
            step['judgement'] = self.judgement
        if self.completion == 'complete':
            value['review']['steps'][-1]['role'] = 'final_answer'
        if self.diagnosis != 'none':
            value['diagnosis'].update(error_kind=self.diagnosis, step_id=self.diagnostic_step,
                concept_id='cone_area', concept_name='원뿔의 옆넓이',
                check_question='D인가요, O인가요?' if self.diagnosis == 'visual_reading' else '공식의 원리를 설명해 볼까요?')
        # These candidates must never escape through the confirmation action.
        value['guidance'] = dict.fromkeys(value['guidance'], '부채꼴의 호의 길이와 반지름은 각각 무엇인가요?')
        return generated


@pytest.mark.parametrize('work', [
    '옆넓이는 πrl로 구하겠습니다.', '두 삼각형은 AA 닮음입니다.',
    'AO=BO=CO', '대응각의 크기가 같습니다.', '점 A를 중심으로 같은 반지름의 원을 그립니다.',
    'A의 좌표를 y=ax+1에 대입하겠습니다.',
])
def test_correct_geometry_progress_confirms_without_help_or_another_call(work):
    client = Reviewed()
    checked = run_turn(problem(), initial_state(), [], request('submit', [row(work)]), visual_client=client)
    state, response = checked['state'], checked['response']
    assert response['action'] == 'work_confirmation'
    assert '맞아요' not in response['message'] and '이어가' in response['message']
    # Display the AI opinion without claiming mathematical proof or completion.
    assert response['step_feedback'] == [{'step_id': 'work', 'status': 'ai_correct', 'label': 'AI 검토: 맞음'}]
    assert response['visual_review']['verified'] is False
    assert response['verification']['action'] == 'unsupported'
    assert not state['solved']
    assert response['guidance'] == {'kind': 'notice', 'next_hint_intent': 'hint'}
    assert state['hint_count'] == 0 and not state['assisted']
    assert state['visual_tutoring']['status'] == 'in_progress'
    assert 'help_progress' not in response and '_help_progress' not in state
    assert len(client.contexts) == 1
    assert not state['independent_verified']


@pytest.mark.parametrize('question', ['이렇게 풀어도 되나요?', '이 방법이 맞는지 알려주세요.', '제가 세운 식이 맞나요?'])
@pytest.mark.parametrize('intent', ['submit', 'more_help'])
def test_confirmation_questions_do_not_become_help(question, intent):
    checked = run_turn(problem(), initial_state(), [], request(intent, [row('AO=BO=CO')], question),
                       visual_client=Reviewed(request_kind='confirmation'))
    assert checked['response']['action'] == 'work_confirmation'
    assert not checked['state']['assisted'] and checked['state']['hint_count'] == 0


@pytest.mark.parametrize('intent,text,kind', [
    ('hint', '', 'none'), ('more_help', '', 'none'),
    ('submit', '다음에 어떻게 하나요?', 'help'),
    ('submit', '진행이 막혔어요.', 'none'),
])
def test_new_support_is_delivered_and_recorded(intent, text, kind):
    checked = run_turn(problem(), initial_state(), [], request(intent, [row('AO=BO=CO')], text),
                       visual_client=Reviewed(request_kind=kind))
    assert checked['response']['action'] in {'next_step', 'guide', 'scaffold'}
    assert checked['response']['guidance']['kind'] == 'hint'
    assert checked['state']['hint_count'] == 1 and checked['state']['assisted']
    assert checked['response']['help_progress']['step'] >= 1


def test_optional_concept_probe_does_not_override_valid_partial_work():
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('S=πrl')]),
                       visual_client=Reviewed(diagnosis='concept_application'))
    assert checked['response']['action'] == 'work_confirmation'
    assert checked['state']['visual_learning']['concepts'] == {}
    assert checked['state']['visual_learning']['pending_check'] is None


def test_unclear_letter_is_input_confirmation_not_concept_help():
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('AD=BD=CD')]),
                       visual_client=Reviewed(judgement='undetermined', completion='unknown',
                                              diagnosis='visual_reading', diagnostic_step='work'))
    assert checked['response']['action'] == 'ask_confirmation'
    assert checked['response']['message'] == 'D인가요, O인가요?'
    assert checked['response']['guidance']['kind'] == 'notice'
    assert not checked['state']['assisted'] and checked['state']['hint_count'] == 0
    assert checked['state']['visual_learning']['concepts'] == {}


@pytest.mark.parametrize('judgement,diagnosis', [('incorrect', 'concept_application'), ('undetermined', 'none')])
def test_wrong_or_unverified_work_is_not_confirmed(judgement, diagnosis):
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('面積=周長')]),
                       visual_client=Reviewed(judgement=judgement, diagnosis=diagnosis, diagnostic_step='work'))
    assert checked['response']['action'] != 'work_confirmation'


def test_locally_valid_calculation_cannot_override_an_incorrect_overall_solution():
    class WrongTarget(Reviewed):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated['result']['review']['judgement'] = 'incorrect'
            return generated
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('원의 둘레=2πr')]),
                       visual_client=WrongTarget())
    assert checked['response']['action'] != 'work_confirmation'
    assert not checked['state']['assisted']


def test_conflicting_diagnosis_does_not_invent_help_or_a_concept_deficit():
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('S=πrl')]),
                       visual_client=Reviewed(diagnosis='concept_application', diagnostic_step='work'))
    assert checked['response']['action'] == 'undetermined'
    assert not checked['state']['assisted']
    assert checked['state']['visual_learning']['concepts'] == {}


def test_repeated_confirmation_then_completion_preserves_actual_help_history():
    value, state, client = problem(), initial_state(), Reviewed()
    for _ in range(2):
        checked = run_turn(value, state, [], request('submit', [row('AO=BO=CO')]), visual_client=client)
        state = checked['state']
        assert state['hint_count'] == 0
        summary = record_help({}, state, {'request_id':'confirm', 'intent':'submit'}, checked['response'])
        assert summary['counts'] == {} and summary['hint_count'] == 0
    helped = run_turn(value, state, [], request('hint', [row('AO=BO=CO')]), visual_client=client)
    done = run_turn(value, helped['state'], [], request('submit', [row('AB=6+6=12')]),
                    visual_client=Reviewed(completion='complete'))
    assert done['response']['action'] == 'tutor_complete'
    assert done['state']['hint_count'] == 1 and done['state']['assisted']
    assert done['state']['visual_tutoring']['outcome'] == 'completed_with_help'


def test_no_help_confirmation_keeps_independent_review_goal():
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('AO=BO=CO')]), visual_client=Reviewed())
    summary = record_help({}, checked['state'], {'request_id':'confirm', 'intent':'submit'}, checked['response'])
    assert plan_review(summary, round_number=1, anchor='2026-12-12T10:00:00Z')['goal']['focus'] == 'independent_attempt'


def test_old_question_is_not_a_new_help_request():
    old = row('공식이 기억이 안 나요', 'old')
    state = {**initial_state(), 'last_steps':[old], 'hint_count':1, 'assisted':True}
    payload = request('submit', [old, row('S=πrl')])
    assert not asks_for_help(current_request_text(payload, state))
    state['last_student_text'] = '다음에 어떻게 하나요?'
    payload['student_text'] = state['last_student_text']
    assert not asks_for_help(current_request_text(payload, state))
    checked = run_turn(problem(), state, [], payload, visual_client=Reviewed())
    assert checked['response']['action'] == 'work_confirmation'
    assert checked['state']['hint_count'] == 1  # Preserve only the actual old help.


def test_verified_correct_partial_work_needs_no_generation():
    client = Model()
    checked = run_turn({'target_text':'2x+6=12', 'source_text':'방정식을 풀어라.', 'target_confirmed':True},
                       initial_state(), [], request('submit', [row('2x=6')]), model_client=client)
    assert checked['response']['action'] == 'work_confirmation'
    assert checked['state']['hint_count'] == 0 and client.calls == 0
    confirmation = request('more_help', [row('2x=6')], '이 식이 맞나요?')
    result = run_turn({'target_text':'2x+6=12', 'source_text':'방정식을 풀어라.', 'target_confirmed':True},
                      initial_state(), [], confirmation, model_client=client)
    assert result['response']['action'] == 'work_confirmation'
    assert not result['state']['assisted'] and client.calls == 0


def test_actual_new_numeric_error_is_still_corrected():
    checked = run_turn(problem(), initial_state(), [], request('submit', [row('6/2=4')]), visual_client=Reviewed())
    assert checked['response']['action'] == 'retry'
    assert checked['state']['hint_count'] == 0
    assert checked['response']['numeric_checks'][0]['judgement'] == 'incorrect'


def test_request_kind_is_required_in_both_live_response_schemas():
    for contract in (VisualTutorResponse, VisualTutorFollowupResponse):
        schema = contract.model_json_schema()
        review = schema['$defs']['ResponseWorkReview']
        assert 'request_kind' in review['required']


def test_api_persists_confirmation_without_help_and_replay_does_not_increment_it(tutor, monkeypatch):
    _, _, client, runner, _ = tutor
    def execute(self, problem, state, events, payload):
        return run_turn(problem, state, events, payload, model_client=Model())
    monkeypatch.setattr(type(runner), '__call__', execute)
    snapshot = start(client, create_problem(client))
    url = f"/tutor-sessions/{snapshot['id']}/turns"
    payload = {'request_id':'confirmation-api-1', 'expected_revision':snapshot['revision'], 'schedule_review':True,
               **request('submit', [row('2x+4=3x-3')])}
    posted = client.post(url, json=payload)
    assert posted.status_code == 200, posted.text
    saved = posted.json()
    assert saved['events'][-1]['response']['action'] == 'work_confirmation'
    assert saved['state']['hint_count'] == 0 and not saved['state']['assisted']
    assert saved['state']['help_summary']['counts'] == {}
    replay = client.post(url, json=payload)
    assert replay.status_code == 200 and replay.json()['revision'] == saved['revision']
    restored = client.get(f"/tutor-sessions/{snapshot['id']}").json()
    assert restored['state']['help_summary']['hint_count'] == 0
    assert len(restored['events']) == 1
    helped = client.post(url, json={**payload, 'request_id':'actual-help-api-2',
                                   'expected_revision':restored['revision'], 'intent':'hint'}).json()
    assert helped['state']['hint_count'] == 1 and helped['state']['assisted']
    completed = client.post(url, json={**payload, 'request_id':'complete-api-3',
        'expected_revision':helped['revision'], 'steps':[row('2x+4=3x-3'), row('x=7', 'answer')]}).json()
    assert completed['state']['solved']
    assert completed['state']['hint_count'] == completed['state']['help_summary']['hint_count'] == 1
    assert completed['state']['help_summary']['outcome'] == 'completed_with_help'

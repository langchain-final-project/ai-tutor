"""Exercise the common policy at the authenticated student endpoint."""

from datetime import datetime, timedelta
import json
import sqlite3

import pytest

from app import tutor_api
from app.db.solution_records import solution_connection
from app.tutor.learning_state import WORK_CONFIRMATION_MESSAGE
import test_learning_paths as flows
from test_learning_paths import learner as _learner
from test_personalized_learning_flow import photo_tutor


learner = _learner

EQUATION = '2(x+2)=3(x-1)'
CARD_PROBLEM = (
    '서로 다른 빨간 카드 3장과 파란 카드 2장이 들어 있는 상자에서 카드 두 장을 동시에 무작위로 뽑는다. '
    '같은 색의 카드를 뽑을 확률을 구하여라.'
)


@pytest.fixture
def model(monkeypatch):
    class ScriptedModel:
        message = None

        def __init__(self):
            self.actions = []

        def generate(self, problem, context, action):
            self.actions.append(action)
            assert self.message is not None, f'Unexpected model call for {action}'
            return {'message': self.message, 'model': 'scripted-tutor-policy', 'usage': {}}

    instance = ScriptedModel()
    monkeypatch.setattr(flows, 'Model', lambda: instance)
    return instance


def latest_response(snapshot):
    return snapshot['events'][-1]['response']


def tutor_url(session_id):
    return f'/tutor-sessions/{session_id}'


@pytest.mark.parametrize(('generated', 'legitimate'), (
    ('두 장을 뽑는 모든 경우를 어떻게 셀 수 있을까요?', True),
    ('같은 색의 카드를 뽑을 확률은 1/3이에요.', False),
))
def test_unsupported_text_and_confirmed_photo_share_visible_policy(learner, model, generated, legitimate):
    _, app, client, _, _ = learner
    text = flows.new_tutor(client, CARD_PROBLEM)
    confirmed_photo = photo_tutor(app, client, CARD_PROBLEM)
    messages = []
    model.message = generated
    for source in (text, confirmed_photo):
        calls = len(model.actions)
        hinted, _ = flows.turn(client, source['id'], intent='hint')
        response = latest_response(hinted)
        displayed_help = response['action'] in {'first_hint', 'scaffold', 'guide'}
        assert hinted['state']['hint_count'] == int(displayed_help)
        assert hinted['state']['assisted'] == displayed_help
        assert not (hinted['state']['answer_revealed'] or hinted['state']['independent_verified'])
        assert not any(fraction in response['message'] for fraction in ('1/3', '2/5'))
        if legitimate:
            assert displayed_help
            assert response['message'] == generated
        else:
            assert response.get('answer_exposure_blocked') is True
            assert response['action'] == 'request_attempt'
            assert not displayed_help
        messages.append((response['action'], response['message']))

        answered, _ = flows.turn(client, source['id'], intent='answer')
        answer = latest_response(answered)
        assert len(model.actions) == calls + 2
        assert answer['action'] == ('scaffold' if legitimate else 'request_attempt')
        assert '답은 아직 확인하지 못했어요' in answer['message']
        assert (generated in answer['message']) == legitimate
        assert answered['state']['hint_count'] == 2 * int(legitimate)
        assert answered['state']['assisted'] == legitimate
        assert not answered['state']['answer_revealed']

    assert messages[0] == messages[1]
    assert model.actions == ['first_hint', 'scaffold'] * 2


def test_displayed_verified_answer_does_not_increment_hint_count(learner, model):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, EQUATION)
    model.message = '정답은 x=7입니다. 검산하면 좌변은 18이고 우변은 100입니다.'
    answered, _ = flows.turn(client, source['id'], intent='answer')
    response = latest_response(answered)
    assert response['action'] == 'answer'
    assert '100' not in response['message'] and '18' in response['message']
    assert answered['state']['answer_revealed'] and answered['state']['assisted']
    assert answered['state']['hint_count'] == 0
    assert not (answered['state']['solved'] or answered['state']['independent_verified'])
    assert response['source'] == 'verified_answer' and not model.actions


def test_question_only_submit_preserves_the_previous_completed_work(learner, model):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, EQUATION)
    completed, _ = flows.turn(client, source['id'], lines=('2x+4=3x-3', 'x=7'))
    assert completed['state']['solved']
    question, _ = flows.turn(client, source['id'], text='왜 같은 수로 나누나요?')
    assert latest_response(question)['reason'] == 'verified_concept_follow_up'
    assert question['state']['hint_count'] == 1
    for key in ('solved', 'learning_status', 'last_steps', 'last_work_fingerprint', 'attempts'):
        assert question['state'][key] == completed['state'][key]
    assert model.actions == []


def test_inequality_boundary_question_explains_inclusion_without_displaying_the_range(learner, model):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, '5x-9≤2x+6')

    explained, _ = flows.turn(client, source['id'], intent='more_help', lines=('3x≤15',),
                              text='경계값 5를 답의 범위에 넣을 수 있는 이유가 뭔가요?')

    response = latest_response(explained)
    assert response['reason'] == 'verified_concept_follow_up'
    assert '양변이 같아져요' in response['message']
    assert '등호가 없으면' in response['message']
    assert '5' not in response['message']
    assert explained['state']['hint_count'] == 1
    assert not explained['state']['answer_revealed']
    assert not model.actions


@pytest.mark.parametrize(('generated', 'blocked'), (
    (r'부등식 $3x \le 15$의 해의 범위는 $x \le 5$입니다.', True),
    ('1. 5 ≥ x이에요.', True),
    (r'이제 $x\leq5$입니다.', True),
    ('x < 5가 최종 범위예요.', True),
    ('x는 5 이하가 돼요.', True),
    (r'해의 범위는 $(-\infty,5]$입니다.', True),
    ('계수 3은 0보다 크므로 부등호를 그대로 둘 수 있어요.', False),
    (r'$3x \le 15$에서 양변을 어떤 수로 나누어야 할까요?', False),
))
def test_inequality_hint_checks_the_answer_shape_without_blocking_intermediate_work(learner, model, generated, blocked):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, '5x-9≤2x+6')
    model.message = generated

    hinted, _ = flows.turn(client, source['id'], intent='more_help', lines=('3x≤15',),
                           text='여기에서 다음에 무엇을 하면 되나요?')

    response = latest_response(hinted)
    assert bool(response.get('answer_exposure_blocked')) == blocked
    if blocked:
        assert response['output_guard'] == 'terminal_answer_removed'
        assert '양변을 나누면' in response['message']
    else:
        assert response['message'] == generated
    assert hinted['state']['hint_count'] == 1
    assert not hinted['state']['answer_revealed']


def test_statement_with_a_reason_is_still_submitted_as_work(learner, model):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, CARD_PROBLEM)
    statement = '확률은 2/5입니다. 이유는 같은 색인 경우가 4가지이고 전체는 10가지이기 때문입니다.'
    saved, _ = flows.turn(client, source['id'], text=statement)
    assert latest_response(saved)['action'] == 'undetermined'
    assert saved['state']['last_student_text'] == statement
    assert saved['state']['attempts'] == 1 and saved['state']['hint_count'] == 0
    assert not saved['state']['assisted']
    assert model.actions == []


def test_switching_hint_buttons_waits_for_new_work_after_one_scaffold(learner, model):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, '2x+3=17')
    model.message = '왼쪽의 문자항을 혼자 남기려면 어떤 연산을 할까요?'
    turns = (('hint', 'first_hint'), ('hint', 'request_attempt'), ('more_help', 'scaffold'),
             ('hint', 'request_attempt'), ('more_help', 'request_attempt'))
    hints = 0
    for intent, action in turns:
        result, _ = flows.turn(client, source['id'], intent=intent)
        assert latest_response(result)['action'] == action
        hints += int(action in {'first_hint', 'scaffold'})
        assert result['state']['hint_count'] == hints
        assert result['state']['attempts'] == 0

    progressed, _ = flows.turn(client, source['id'], lines=('2x=14',))
    assert latest_response(progressed)['action'] == 'work_confirmation'
    assert latest_response(progressed)['message'] == WORK_CONFIRMATION_MESSAGE
    assert progressed['state']['hint_count'] == 2
    assert progressed['state']['assisted'] and not progressed['state']['solved']
    assert progressed['state']['attempts'] == 1
    assert model.actions == ['first_hint']


def test_another_question_does_not_reopen_an_already_answered_question(learner, model):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, EQUATION)
    first_question = '왜 식을 먼저 전개해야 하나요?'
    other_question = '왜 같은 수로 나누나요?'
    for question in (first_question, other_question):
        answered, _ = flows.turn(client, source['id'], text=question, intent='more_help')
        assert latest_response(answered)['reason'] == 'verified_concept_follow_up'

    repeated, _ = flows.turn(client, source['id'], text=first_question, intent='hint')
    assert latest_response(repeated)['action'] == 'request_attempt'
    assert repeated['state']['hint_count'] == 2
    assert model.actions == []


def test_valid_hint_survives_a_retried_write_and_is_counted_once(learner, model, monkeypatch):
    _, _, client, _, _ = learner
    source = flows.new_tutor(client, EQUATION)
    model.message = '양쪽 괄호를 각각 전개한 식을 한 줄에 적어 볼까요?'
    endpoint = tutor_url(source['id'])
    request = {'request_id': 'common-policy-retry', 'expected_revision': source['revision'], 'intent': 'hint'}
    original_finish = tutor_api.records.finish

    def fail_first(*args, **kwargs):
        monkeypatch.setattr(tutor_api.records, 'finish', original_finish)
        assert original_finish(*args, **kwargs)
        raise sqlite3.OperationalError('simulated failure after writing the turn')

    monkeypatch.setattr(tutor_api.records, 'finish', fail_first)
    failed = client.post(endpoint + '/turns', json=request)
    assert failed.status_code == 503, failed.text
    waiting = client.get(endpoint).json()
    assert waiting['events'] == []
    assert waiting['state']['hint_count'] == 0
    assert waiting['pending_request']['request_id'] == request['request_id']

    retried = client.post(endpoint + '/turns', json=request)
    assert retried.status_code == 200, retried.text
    saved = retried.json()
    assert latest_response(saved)['message'] == model.message
    assert len(saved['events']) == 1
    assert saved['state']['hint_count'] == 1 and saved['state']['assisted']
    assert not saved['state']['answer_revealed']
    assert client.post(endpoint + '/turns', json=request).json() == saved
    assert model.actions == ['first_hint', 'first_hint']


def test_assessment_uses_corrected_work_and_keeps_equivalent_alternative(learner, model):
    _, _, client, source, clock = learner
    path = flows.independent(client, source)
    session_id = path['active_session_id']
    assert path['phase'] == 'independent'
    assert path['history'][-1]['is_new_question']
    incorrect, _ = flows.turn(client, session_id, lines=('x=99', 'x=2'))
    assert latest_response(incorrect)['action'] == 'retry'
    assert latest_response(incorrect)['verification']['first_error_step_id'] == 'line-1'
    assert incorrect['state']['hint_count'] == 0 and not incorrect['state']['assisted']
    assert not incorrect['state']['independent_verified']
    assert flows.read(client, path)['phase'] == 'independent'

    padded, _ = flows.turn(client, session_id, lines=('x=2 → x+0=2 → x=2',))
    assert latest_response(padded)['action'] == 'continue'
    assert not padded['state']['independent_verified']
    assert flows.read(client, path)['review_due_at'] is None

    revised = client.post(tutor_url(session_id) + '/turns', json={
        'request_id': 'common-policy-corrected', 'expected_revision': padded['revision'], 'intent': 'submit',
        'steps': [{'id': 'line-1', 'text': 'x=99', 'state': 'deleted'},
                  {'id': 'line-2', 'text': '-x=-2'}, {'id': 'line-3', 'text': '2=x'}],
    })
    assert revised.status_code == 200, revised.text
    completed = revised.json()
    assert latest_response(completed)['action'] == 'complete'
    assert completed['state']['independent_verified']
    assert completed['state']['hint_count'] == 0 and not completed['state']['assisted']
    scheduled = flows.read(client, path)
    assert scheduled['phase'] == 'review_due'
    assert scheduled['history'][-1]['outcome']['code'] == 'independent_pass'
    assert datetime.fromisoformat(scheduled['review_due_at']) == clock['now'] + timedelta(days=1)
    assert model.actions == []


def test_recorded_hint_in_legacy_state_prevents_independent_success(learner, model):
    database, _, client, source, clock = learner
    path = flows.independent(client, source)
    session_id = path['active_session_id']
    model.message = '양변에 할 같은 연산을 한 가지 골라 볼까요?'
    hinted, _ = flows.turn(client, session_id, intent='hint')
    assert hinted['state']['hint_count'] == 1
    assert hinted['state']['assisted'] and not hinted['state']['answer_revealed']
    legacy_state = dict(hinted['state'])
    del legacy_state['assisted']
    with solution_connection(database, write=True) as connection:
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (json.dumps(legacy_state), session_id))

    calls_before_submit = list(model.actions)
    completed, _ = flows.turn(client, session_id, lines=('-x=-2', '2=x'))
    assert latest_response(completed)['action'] == 'complete'
    assert completed['events'][0] == hinted['events'][0]
    assert completed['state']['solved'] and completed['state']['assisted']
    assert not completed['state']['independent_verified']
    assert completed['state']['learning_status'] == 'solved_with_help'
    assert completed['state']['hint_count'] == 1
    path = flows.read(client, path)
    assert path['phase'] == 'review_due' and path['status'] == 'review_scheduled'
    assert datetime.fromisoformat(path['review_due_at']) == clock['now'] + timedelta(days=1)
    outcome = path['history'][-1]['outcome']
    assert outcome['code'] == 'independent_assisted_complete'
    assert outcome['assisted'] and not outcome['independent_verified'] and not outcome['mastery_claim']
    assert model.actions == calls_before_submit

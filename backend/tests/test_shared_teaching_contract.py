"""Same learner protection across input modes, classification retries and adapters."""
import json
from types import SimpleNamespace

import pytest

from app.tutor.inference import measure_turn, record_usage
from app.tutor.qwen_tutor_prompt import build_qwen_messages
from app.tutor.solver_text import SolverTextTutorClient
from app.tutor.solver_config import SOL_MODEL, TERRA_MODEL
from app.tutor.visual_answer_guard import exposes_answer
from app.tutor.visual_service import run_visual_turn, _prepare_terra_type
from app.tutor.visual_policy import numeric_checks
from app.tutor.question_items import question_items
from test_question_items import ALGEBRA, ItemSolver, value
from test_visual_tutor import request, Solver, problem


@pytest.mark.parametrize('claim', ['(2)의 정답은 x=3이에요.', 'x=6/2입니다.', '두 번째 값은 3입니다.', '(2) x=3'])
def test_item_final_value_guard(claim):
    assert exposes_answer(claim, '(1) x=2 (2) x=3', ALGEBRA)
    assert not exposes_answer('두 번째 식에서 양변에 같은 연산을 해 볼까요?', '(1) x=2 (2) x=3', ALGEBRA)


def test_pronoun_refers_to_requested_angle():
    assert exposes_answer('이 각의 크기는 60도예요.', '∠PQR=60°', '∠PQR의 크기를 구하여라.')
    assert not exposes_answer('다른 각인 ∠ABC는 60도예요.', '∠PQR=60°', '∠PQR의 크기를 구하여라.')


@pytest.mark.parametrize('mode', ['visual', 'text'])
@pytest.mark.parametrize('intent', ['hint', 'more_help'])
def test_item_answers_hidden_in_guidance_and_step_review(mode, intent):
    class Leak(ItemSolver):
        def generate(self, problem, context):
            out = super().generate(problem, context)
            candidate = '(2)의 정답은 x=3이에요.'
            for field in out['result']['guidance']:
                out['result']['guidance'][field] = candidate
            out['result']['solution']['final_answer'] = '(1) x=2 (2) x=3'
            out['result']['review']['steps'][0]['reason'] = candidate
            return out

    work = [dict(id='one', text='(1) x=2', state='active')]
    result = run_visual_turn(value(ALGEBRA), {}, [], request(intent, work), input_mode=mode,
                             client=Leak(['correct', 'not_answered']))
    assert result['response']['reason'] == 'visual_answer_leak_blocked'
    assert 'x=3' not in str(result['response'])
    assert not result['state']['hint_count'] and not result['state']['answer_revealed']


@pytest.mark.parametrize('mode', ['visual', 'text'])
def test_labeled_equalities_override_false_ai_completion(mode):
    rows = [dict(id='left', text='(1) 2+2=5', state='active'), dict(id='right', text='(2) 3+3=6', state='active')]
    result = run_visual_turn(value(ALGEBRA), {}, [], request('submit', rows), input_mode=mode,
                             client=ItemSolver(['correct', 'correct']))
    answer = result['response']
    assert answer['action'] == 'retry'
    assert answer['visual_review']['current_first_error_step_id'] == 'left'
    assert answer['visual_review']['current_judgement'] == 'incorrect'
    assert [x['judgement'] for x in answer['visual_review']['item_reviews']] == ['incorrect', 'correct']
    assert answer['numeric_checks'][0]['item_id'] == 'item-1'
    assert not result['state']['assisted'] and not result['state']['solved']
    assert result['state']['visual_tutoring']['status'] == 'in_progress'


def test_one_step_with_two_labels_preserves_numeric_context():
    checks = numeric_checks([dict(id='a', text='(1) 2+2=4 (2) 6/2=4', state='active')], items=question_items(ALGEBRA))
    assert [(c['item_id'], c['judgement']) for c in checks] == [('item-1', 'correct'), ('item-2', 'incorrect')]
    assert numeric_checks([], '(2)*3=6', items=question_items(ALGEBRA))[0]['judgement'] == 'correct'


def test_verified_arithmetic_does_not_confirm_unchecked_geometry():
    class Contradiction(Solver):
        def generate(self, problem, context):
            out = super().generate(problem, context)
            out['result']['review'].update(judgement='incorrect', first_error_step_id='s')
            out['result']['review']['steps'][0].update(judgement='incorrect')
            out['result']['diagnosis'].update(error_kind='calculation', step_id='s')
            return out
    checked = run_visual_turn(problem(), {}, [], request('submit', [dict(id='s', text='2+2=4', state='active')]),
                              client=Contradiction())
    assert checked['response']['reason'] == 'calculation_scope_conflict'
    assert checked['response']['numeric_checks'][0]['judgement'] == 'correct'
    assert checked['response']['visual_review']['current_judgement'] == 'undetermined'
    assert not checked['state']['independent_verified']


def test_type_call_count_cost_and_retry(monkeypatch):
    calls = []
    class TemporaryFailure:
        def classify(self, *args):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError('temporarily unavailable')
            record_usage(dict(input_tokens=9, output_tokens=1))
            return SimpleNamespace(status='uncertain', model_dump=lambda: {'status': 'uncertain'})
    monkeypatch.setattr('app.tutor.type_fallback.TerraTypeReviewer.from_env', TemporaryFailure)
    @measure_turn
    def turn(before):
        state = {}
        _prepare_terra_type(problem(), before, state, {'visual_type_context': {}})
        return dict(state=state, response={})
    first = turn({})
    assert first['response']['usage']['failed_calls'] == 1
    assert first['response']['usage']['unpriced_calls'] == 1
    second = turn(first['state'])
    assert second['response']['usage']['terra_calls'] == 1
    assert second['response']['usage']['estimated_api_cost_nanos'] == 14000
    assert len(calls) == 2


@pytest.mark.parametrize('model', [SOL_MODEL, TERRA_MODEL])
def test_same_prompt_for_providers(model):
    captured = []
    def generate(payload):
        captured.append(payload)
        return {'status': 'completed', 'model': model, 'text': json.dumps({'message': '한 단계씩 풀어 볼까요?'})}
    client = SolverTextTutorClient(SimpleNamespace(generate_response=generate), model=model)
    item = {'target_text': '2x+3=7'}
    ctx = {'verified_solution': 'x=2', 'reason': 'student_follow_up', 'student_text': '왜 빼나요?'}
    client.generate(item, ctx, 'guide')
    system, user = build_qwen_messages(item, ctx, 'guide')
    assert captured[0]['instructions'] == system['content']
    assert captured[0]['input'][0]['content'][0]['text'] == user['content']
    assert 'x=2' not in str(captured)

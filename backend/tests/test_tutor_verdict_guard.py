"""Check public tutor responses with deliberately contradictory provider output."""

import pytest

from app.tutor.session_service import run_turn
from app.tutor.visual_answer_guard import exposes_answer
from app.tutor.visual_service import public_state
from test_question_items import ALGEBRA, ItemSolver, value
from test_tutor_policy import Model, PROBLEM, request
from test_visual_tutor import Solver


@pytest.mark.parametrize('line, message, judgement', [
    ('2x+4=3x+3', '모두 맞아요. 완벽하게 잘 풀었어요.', 'incorrect'),
    ('2x+4=3x+3', '틀린 부분은 없어요.', 'incorrect'),
    ('2x+4=3x+3', '올바른 풀이입니다.', 'incorrect'),
    ('2x+4=3x+3', '맞았어!', 'incorrect'),
    ('2x+4=3x-3', '계산 실수가 있어요.', 'correct'),
    ('2x+4=3x-3', '첫 줄에 오류가 있습니다.', 'correct'),
])
def test_followup_cannot_reverse_current_verification(line, message, judgement):
    model = Model(message)
    result = run_turn(PROBLEM, {}, [], dict(request('hint', line), student_text='이게 왜 틀렸나요?'),
                      model_client=model)
    response = result['response']
    assert response['verification']['judgement'] == judgement
    assert response['output_guard'] == 'current_verified_work_preserved'
    assert response['guidance']['kind'] == 'notice'
    assert message not in response['message'] and model.calls == 1
    assert not result['state']['assisted']


CENTER = ('다음 그림에서 점 O는 삼각형 ABC의 외심이다. AC=14cm이고 '
          '삼각형 AOC의 둘레는 30cm일 때 OB의 길이를 구하여라.')


class OppositeReview(Solver):
    def generate(self, problem, context):
        out = super().generate(problem, context)
        body = out['result']
        body['solution'].update(final_answer='OB=8cm', solution_summary='둘레에서 AC를 빼고 2로 나눕니다.')
        review = body['review']
        review['steps'][-1]['role'] = 'final_answer'
        if context['steps'][-1]['text'] == 'OB=8cm':
            review.update(judgement='incorrect', first_error_step_id='s4')
            review['steps'][3].update(judgement='incorrect', reason='틀렸어요.')
            body['diagnosis'].update(error_kind='calculation', step_id='s4')
        else:
            review.update(judgement='correct', completion='complete')
        return out


def center_request(radius, mode='keyboard'):
    return dict(request('submit', 'AO=BO=CO', 'AO+CO+AC=30', 'x+x+14=30',
                        f'x={radius}', f'OB={radius}cm'), work_input_mode=mode)


@pytest.mark.parametrize('radius, mode, status, action', [
    (9, 'keyboard', 'incorrect', 'retry'),
    (8, 'keyboard', 'undetermined', 'undetermined'),
    (9, 'handwriting', 'undetermined', 'ask_confirmation'),
])
def test_visual_model_cannot_override_supported_equations(radius, mode, status, action):
    model = OppositeReview()
    turn = run_turn(value(CENTER), {}, [], center_request(radius, mode), visual_client=model)
    response, state = turn['response'], turn['state']
    assert response['action'] == action
    assert response['visual_review']['current_judgement'] == status
    assert response['visual_review']['steps'][3]['judgement'] == status
    assert response['visual_review']['current_first_error_step_id'] == ('s4' if status == 'incorrect' else None)
    assert response['text_verification']['scope'] == (
        'confirmed_text_only' if mode == 'keyboard' else 'ocr_transcription_only')
    assert state['visual_tutoring']['status'] == 'in_progress'
    assert not state['independent_verified'] and not state['assisted']
    assert not state['visual_learning']['evidence']
    assert 'submission_key' not in state['visual_solution']['turn']


def test_stale_completion_is_rechecked_and_corrected_input_has_priority():
    model = OppositeReview()
    item = value(CENTER)
    prior = run_turn(item, {}, [], center_request(9), visual_client=model)['state']
    prior['visual_solution']['policy_version'] = 'old'
    prior['visual_tutoring']['status'] = 'completed'
    again = run_turn(item, prior, [], center_request(9), visual_client=model)
    assert again['response']['action'] == 'retry'
    assert len(model.contexts) == 2
    assert again['state']['attempts'] == 1


class LeakingReview(ItemSolver):
    def __init__(self, claim):
        super().__init__(['correct', 'not_answered'])
        self.claim = claim

    def generate(self, problem, context):
        out = super().generate(problem, context)
        body = out['result']
        solution = body['solution']
        solution['final_answer'] = '(1) x=2 (2) x=3'
        solution['conditions'][0].update(statement=self.claim, evidence=self.claim)
        if not problem.get('_visual_images'):
            for condition in solution['conditions']:
                condition.update(source='text', image_id=None, bbox=None)
            for row in solution['goals'] + body['review']['steps']:
                row['image_ids'] = []
        body['review']['steps'][0]['reason'] = self.claim
        body['review']['item_reviews'][0]['reason'] = self.claim
        body['diagnosis'].update(reason=self.claim, student_interpretation=self.claim)
        body['guidance'] = dict.fromkeys(body['guidance'], self.claim)
        body['message'] = self.claim
        return out


@pytest.mark.parametrize('intent', ['hint', 'more_help'])
@pytest.mark.parametrize('mode', ['text', 'visual'])
@pytest.mark.parametrize('claim', ['두 번째는 x=3이 맞아요.', '(2)에서는 x=3을 대입하면 양변이 같아요.'])
def test_unanswered_item_is_private_across_hints_and_all_public_fields(intent, mode, claim):
    solver = LeakingReview(claim)
    item = value(ALGEBRA) if mode == 'visual' else dict(target_text=ALGEBRA, input_kind='text')
    client = {mode + '_client': solver}
    result = run_turn(item, {}, [], request(intent, '(1) x=2'), **client)
    assert result['response']['reason'] == 'visual_answer_leak_blocked'
    assert 'x=3' not in str(result['response']) + str(public_state(result['state']))
    assert not result['state']['hint_count'] and not result['state']['answer_revealed']
    answer = run_turn(item, result['state'], [], request('answer', '(1) x=2'), **client)
    assert answer['state']['answer_revealed'] and 'x=3' in answer['response']['message']
    assert len(solver.contexts) == 1


@pytest.mark.parametrize('claim', [
    '두 번째 식의 해로 3을 적으세요.', '두 번째는 3이라고 써요.', '두 번째 식의 해는 삼입니다.',
    r'두 번째는 \(x=\frac{6}{2}\)가 맞아요.',
    '두 번째 식에서는 x에 3을 넣으면 돼요.', '두 번째는 x=1+2입니다.',
    '두 번째 x의 값은 3으로 나와요.', '두 번째 식은 x=3이라고 하면 돼요.',
    '두 번째도 6÷2가 맞습니다.', '두 번째에는 3이 들어가요.', '두 번째는 x = 3일 때 성립해요.',
])
def test_missing_answer_labels_do_not_allow_explicit_subanswers(claim):
    assert exposes_answer(claim, None, ALGEBRA)
    assert not exposes_answer('두 번째 식 3x=9에서 양변에 어떤 연산을 할까요?', None, ALGEBRA)
    assert not exposes_answer('두 번째 식에서 양변을 3으로 나눠 보세요.', None, ALGEBRA)

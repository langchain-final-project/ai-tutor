"""검증 경로와 판정은 문항 번호, 입력 UI, 모델 가용성에 의존하지 않는다."""

from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from app.tutor.session_evidence import prepare_session_target
from app.tutor.session_service import run_turn
from test_selective_tutor import photo
from test_tutor_policy import Model, request


@pytest.mark.parametrize('target,work', [
    ('２ｙ＋４＝１０', ('풀이: ２ｙ＝６', '정답은 3입니다.')),
    ('1÷2+3-4', ('1/2-1', '답: -0.5')),
    (r'1/2+3\times 2-4', ('1/2+6-4', '5/2')),
    ('3⋅(4-1)+5', ('3·3+5', '9+5=14')),
    ('-2x+4≤8', ('-2x≤4', 'x≥-2')),
    ('x=3일 때, 2x+1의 값을 구하여라.', ('2⋅3+1=7',)),
])
def test_confirmed_text_and_photo_share_one_proof_and_no_inference(target, work):
    problem, load = photo(target)
    problem['visual_problem_package']['visual_content_assessment'] = {
        'content_type': 'uncertain', 'vision_input_required': True,
    }
    body = request('submit', *work)
    before = deepcopy(body)
    client = Mock()
    client.generate.side_effect = AssertionError('unexpected inference')
    for value in ({'target_text': target}, problem):
        with patch('app.tutor.session_evidence.prepare_session_target', wraps=prepare_session_target) as parse, \
                patch('app.tutor.session_service._model_context', side_effect=AssertionError('unused context')):
            result = run_turn(value, {}, [], body, model_client=client, visual_client=client,
                              text_client=client, load_problem_images=load)
        parse.assert_called_once()
        response = result['response']
        assert response['action'] == 'complete'
        assert response['verification']['judgement'] == 'correct'
        assert [s['text'] for s in response['verification']['steps']] == list(work)
        assert result['state']['solved'] and not result['state']['assisted']
    load.assert_not_called()
    assert body == before


@pytest.mark.parametrize('target,text', [
    ('-4+1/2', r'-4+\frac{1}{2}=-\frac{7}{2}'),
    ('2y=6', '답: 3'),
    ('3×(4-1)+5', '9+5=14'),
    ('２＋３', r'정답은 \(５\)입니다.'),
])
def test_typed_and_step_inputs_preserve_original_text(target, text):
    model = Model()
    for body in (request('submit', text), dict(request('submit'), student_text=text)):
        result = run_turn({'target_text': target}, {}, [], body, model_client=model)
        assert result['state']['solved']
        assert result['response']['verification']['steps'][0]['text'] == text
    assert not model.calls


@pytest.mark.parametrize('target,lines', [
    ('1/2+3*2-4', ['1/2+6-4', '6-4', '5/2']),
    ('2y+4=10', ['2y=6', '답: 4', '정답은 3입니다.']),
    ('-3x+9≤15', ['-3x≤6', 'x≤-2', 'x≥-2']),
])
def test_correct_last_value_cannot_cancel_an_active_error(target, lines):
    model = Model()
    problem = {'target_text': target}
    submitted = request('submit', *lines)
    wrong = run_turn(problem, {}, [], submitted, model_client=model)
    assert wrong['response']['action'] == 'retry'
    assert wrong['response']['verification']['first_error_step_id'] == 's2'
    assert not wrong['state']['solved']
    submitted['steps'][1]['state'] = 'deleted'
    fixed = run_turn(problem, wrong['state'], [], submitted, model_client=model)
    assert fixed['state']['solved'] and fixed['state']['attempts'] == 2
    assert fixed['response']['verification']['steps'][1]['skipped']
    assert not model.calls


@pytest.mark.parametrize('target,lines', [
    ('2x+4=10', ('2x=6', 'x=3/', 'x=3')),
    ('2x+4=10', ('2x=6', '읽기 어려운 줄', 'x=3')),
    ('2×(1+4)-2', ('2×5-2', '8/','8')),
])
def test_partial_work_keeps_valid_prefix_and_requests_only_unresolved_line(target, lines):
    model = Model()
    result = run_turn({'target_text': target}, {}, [], request('submit', *lines), model_client=model)
    answer = result['response']
    assert answer['action'] == 'ask_confirmation'
    assert '2번째 줄' in answer['message']
    assert answer['verification']['valid_prefix_until_step_id'] == 's1'
    assert answer['verification']['earliest_unresolved_step_id'] == 's2'
    assert not result['state']['solved'] and not model.calls


def test_ambiguous_inline_work_is_never_a_request_for_a_hint():
    model = Model()
    body = dict(request('submit'), student_text=r'x=1\frac{1}{2}')
    result = run_turn({'target_text': '2x=3'}, {}, [], body, model_client=model)
    assert result['response']['action'] == 'ask_confirmation'
    assert result['response']['verification']['steps'][0]['reason_code'] == 'ambiguous_notation'
    assert not model.calls and not result['state']['assisted']


@pytest.mark.parametrize('mode', ['independent', 'review'])
def test_mixed_arithmetic_requires_work_in_assessment(mode):
    problem = {'target_text': '4×(3-1)-5', 'attempt_mode': mode}
    model = Model()
    only = run_turn(problem, {}, [], request('submit', '3'), model_client=model)
    assert only['response']['action'] == 'continue'
    assert not only['state']['independent_verified']
    fixed = run_turn(problem, only['state'], [], request('submit', '4×2-5', '8-5=3'), model_client=model)
    assert fixed['state']['independent_verified']
    assert not model.calls


@pytest.mark.parametrize('target,value', [('1/2+3*2-4', '5/2'), ('2÷4-0.25', '1/4')])
def test_mixed_arithmetic_help_and_answer_are_distinct(target, value):
    model = Model()
    problem = {'target_text': target}
    hint = run_turn(problem, {}, [], request('hint'), model_client=model)
    assert '곱셈과 나눗셈' in hint['response']['message']
    assert not hint['state']['answer_revealed']
    answer = run_turn(problem, hint['state'], [], request('answer'), model_client=model)
    assert answer['response']['source'] == 'verified_answer'
    assert value in answer['response']['message'] and not model.calls


@pytest.mark.parametrize('change', ['source', 'revision', 'question', 'condition', 'group', 'conflict'])
def test_positive_visual_evidence_or_changed_input_is_not_silently_dropped(change):
    problem, load = photo('2x+1=7')
    package = problem['visual_problem_package']
    body = request('hint')
    if change == 'source':
        problem['source_text'] = '2x+1=9'
    elif change == 'revision':
        package['input_version_number'] = 0
    elif change == 'question':
        body['student_text'] = '그래프도 설명해 주세요.'
    elif change == 'condition':
        package['visual_conditions'] = [{'statement': '원본에서 확인할 점'}]
    elif change == 'group':
        package['visual_routing'] = {'groups': [{'id': 'figure'}]}
    else:
        problem['type_match'] = {'crosscheck': {'status': 'conflict'}}
    with patch('app.tutor.visual_service.run_visual_turn') as visual:
        run_turn(problem, {}, [], body, load_problem_images=load)
    visual.assert_called_once()
    load.assert_called_once()


def test_every_answer_computes_from_current_target_without_model_inference():
    model = Model('정답은 x=3이에요. 2x=6이므로 양변을 2로 나눠요.')
    first = run_turn({'target_text': '2x+1=7'}, {}, [], request('answer'), model_client=model)
    assert not model.calls
    for target, value in (('2x+1=7', 'x=3'), ('4y+2=10', 'y=2')):
        result = run_turn({'target_text': target}, first['state'], [], request('answer'), model_client=model)
        response = result['response']
        assert response['source'] == 'verified_answer'
        assert response['usage'] == {} and value in response['message']
        assert not result['state']['solved'] and not result['state']['hint_count']
    assert not model.calls


def test_ambiguous_model_fraction_does_not_break_the_turn():
    model = Model(r'먼저 1\frac{2}{5}를 생각해 보세요.')
    result = run_turn({'target_text': '새로운 확률 문제'}, {}, [], request('hint'), model_client=model)
    assert result['response']['action'] == 'request_attempt'
    assert result['response']['output_guard'] == 'generated_math_not_verified'
    assert not result['state']['solved']


@pytest.mark.parametrize('target,scale', [
    ('0.6(2t-1)=0.2(t+7)', 10),
    ('0.2(0.3y-1)=4', 100),
    ('-0.125p+1=0.5', 1000),
])
def test_decimal_questions_use_all_coefficients_after_expansion(target, scale):
    model = Model()
    problem = {'target_text': target}
    first = run_turn(problem, {}, [], request('hint'), model_client=model)
    assert '양변' in first['response']['message']
    question = dict(request('more_help'), student_text='소수점을 없애려면 양변에 무엇을 곱해요?')
    result = run_turn(problem, first['state'], [], question, model_client=model)
    assert f'양변에 {scale}을 곱' in result['response']['message']
    assert not model.calls and not result['state']['answer_revealed']


@pytest.mark.parametrize('target', ['-3(2x-1)=3', '5-4(3n+5)=8', '3=y-(y+3)+2y'])
def test_first_hint_keeps_the_sign_before_a_parenthesized_term(target):
    model = Model()
    first = run_turn({'target_text': target}, {}, [], request('hint'), model_client=model)
    assert '부호' in first['response']['message']
    assert not model.calls and not first['state']['answer_revealed']


@pytest.mark.parametrize('target', ['1/2÷1/4', r'1\div 2/3', '1/2 / 1/4', '1+2÷1/2'])
def test_unclear_fraction_divisor_requests_grouping_without_guessing(target):
    model = Model()
    for intent in ('answer', 'submit'):
        result = run_turn({'target_text': target}, {}, [], request(intent, '2'), model_client=model)
        assert result['response']['action'] == 'ask_confirmation'
        assert '분수 전체' in result['response']['message']
        assert not result['state']['solved']
    assert not model.calls


@pytest.mark.parametrize('target', ['1/2÷(1/4)', r'\frac{1}{2}\div\frac{1}{4}', '8÷2÷2'])
def test_fraction_and_sequential_division_have_unambiguous_forms(target):
    model = Model()
    result = run_turn({'target_text': target}, {}, [], request('submit', '2'), model_client=model)
    assert result['state']['solved'] and not model.calls
    unclear = run_turn({'target_text': target}, {}, [], request('submit', '1/2÷1/4=2'), model_client=model)
    assert unclear['response']['action'] == 'ask_confirmation'
    assert '분수 전체' in unclear['response']['message']

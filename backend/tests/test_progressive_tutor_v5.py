"""V5 policy regression tests with independent numbers and synthetic model replies."""

from unittest.mock import Mock

import pytest

from app.tutor.concept_reference import concept_reference, definition_only
from app.tutor.help_intent import asks_only_for_answer, explicit_help_request
from app.tutor.progressive_help import repeated_hint
from app.tutor.session_service import run_turn
from app.tutor.terra_tutor_prompt import build_terra_prompt
from experiments.tutor_curriculum import examples, problem


def request(intent, text=''):
    return dict(intent=intent, student_text=text, steps=[])


@pytest.mark.parametrize('variant', [1, 4, 6])
def test_verified_additional_hints_give_a_new_step_without_another_call(variant):
    for example in examples(variant):
        value = problem(example)
        client = Mock()
        client.generate.return_value = {'message': '어디에 분배법칙을 쓸 수 있을까요?'}
        first = run_turn(value, {}, [], request('hint'), model_client=client)
        calls = client.generate.call_count
        history = [{'request': request('hint'), 'response': first['response']}]
        more = run_turn(value, first['state'], history, request('more_help'), model_client=client)
        assert more['response']['action'] == 'scaffold', example.unit
        assert more['response']['message'] != first['response']['message'], example.unit
        assert not more['state']['answer_revealed']
        assert client.generate.call_count == calls, example.unit
        assert more['state']['hint_count'] == 2


def test_repeated_model_replacements_do_not_repeat_a_displayed_hint():
    item = next(ex for ex in examples(3) if ex.unit == 'm2-s1-functions')
    model = Mock()
    model.generate.side_effect = [{'message': '정답은 y=2x+5입니다.'}, {'message': '따라서 y=2x+5예요.'}]
    first = run_turn(problem(item), {}, [], request('more_help', '이 식을 쉽게 설명해 줘.'), model_client=model)
    second = run_turn(problem(item), first['state'], [], request('more_help', '그게 왜 그래요?'), model_client=model)
    assert first['response']['answer_exposure_blocked']
    assert second['response']['answer_exposure_blocked']
    assert second['response']['message'] != first['response']['message']
    assert not second['state']['answer_revealed']


def test_history_handles_markers_and_preserves_digits():
    history = {'history': [{'status': 'historical_help_not_current_work'}, {'message': '2.5를 보세요.'}]}
    assert repeated_hint('2.5 를 보세요!', history)
    assert not repeated_hint('25를 보세요.', history)
    assert not repeated_hint('-2.5를 보세요.', history)
    prefix = '양변에 같은 수를 곱하면 양쪽의 값이 같다는 관계가 유지돼요. 양변에 곱한 수를 확인해 봐요.'
    assert repeated_hint(prefix + ' 이해했나요?', {'history': [{'message': prefix + ' 할 수 있나요?'}]})
    assert not repeated_hint(prefix + ' x=2', {'history': [{'message': prefix + ' x=3'}]})


@pytest.mark.parametrize('text', ['이해가 안 돼', '그 부분 더 쉽게', '이해 안 돼요.'])
def test_short_follow_up_is_an_explicit_request(text):
    assert explicit_help_request(text)


def test_direct_request_cannot_reveal_answer_during_hints():
    assert not asks_only_for_answer('답을 알려주지 말고 원리만 설명해 주세요.')
    model = Mock()
    for intent in ('hint', 'more_help'):
        for example in examples(2):
            result = run_turn(problem(example), {}, [], request(intent, '정답만 보여줘.'), model_client=model)
            assert result['response']['action'] == 'scaffold', example.unit
            assert not result['state']['answer_revealed']
    model.generate.assert_not_called()


@pytest.mark.parametrize('text_only', [True, False])
def test_terra_context_boundaries(text_only):
    entry = {'student_text': '분배법칙이란 무엇인가요?', 'message': '두 항에 각각 곱해요.'}
    ctx = dict(has_work=False, steps=[], student_text='그게 왜 그래요? 더 쉽게 설명해 주세요.',
               help_question=True, selected_action='scaffold', previous_help=[
                   {'action': 'answer', 'message': '숨긴 정답'}, entry, entry],
               recent_dialogue=[entry], previous_solution=None, must_add_support=True)
    value = {'target_text': '2(x+1)=8', 'source_text': '2(x+1)=8'}
    prompt, data = build_terra_prompt(value, ctx, text_only=text_only)
    assert data['previous_help'] == [entry] and 'recent_dialogue' not in data
    assert 'problem_text' not in data and '숨긴 정답' not in str(data)
    assert '각각' in data['concept_definition']
    assert '쉬운 비유' in prompt and '성립 조건' in prompt and 'diagnosis' not in prompt
    assert ('도형, 함수 그래프' in prompt) is (not text_only)
    prompt, data = build_terra_prompt(value, dict(ctx, selected_action='answer'), text_only=text_only)
    assert not data['previous_help'] and 'must_add_support' not in data and 'scaffold_strategy' not in prompt
    assert '정답 요청입니다' in prompt and '도움을 요청하는 질문' not in prompt
    steps = [{'state': 'deleted', 'text': '삭제한 줄'}, {'state': 'active', 'text': '2x=6'}]
    prompt, data = build_terra_prompt(value, dict(ctx, has_work=True, steps=steps,
                                                  text_verification={'steps': steps}), text_only=text_only)
    assert '삭제한 줄' not in str(data) and len(steps) == 2
    assert 'review.steps' in prompt and '필기 원본' not in prompt


def test_reference_is_separate_from_grading_and_only_used_for_a_definition():
    assert '이웃하지 않는' in definition_only('대각선이란 무엇인가요?')
    assert definition_only('대각선이 왜 필요한가요?') is None
    assert concept_reference('소수란 무엇인가요?', []) is None
    assert '분모' in concept_reference('더 쉽게', [{'student_text': '기약분수의 뜻은?'}])
    client = Mock()
    item = next(ex for ex in examples(4) if ex.unit == 'm2-s2-shapes')
    turn = run_turn(problem(item), {}, [], request('more_help', '외심이란 무엇인가요?'), model_client=client)
    assert turn['response']['source'] == 'concept_reference'
    assert not turn['state']['solved'] and not turn['state']['attempts']
    client.generate.assert_not_called()


@pytest.mark.parametrize(('message', 'block'), [
    ('틀린 부분은 없어요. 양변이 같아야 하기 때문이에요.', False),
    ('이 줄은 맞지 않아요.', True),
    ('왼쪽 계산에서 오류가 발생했어요.', True),
])
def test_preserve_verified_correct_work(message, block):
    model = Mock()
    model.generate.return_value = {'message': message}
    ask = request('more_help', '그게 왜 그래요?')
    ask['steps'] = [{'id': 's1', 'text': '10-6x=4x-20', 'state': 'active'}]
    value = {'target_text': '7-3(2x-1)=4x-20', 'subject': 'mathematics'}
    response = run_turn(value, {}, [], ask, model_client=model)['response']
    assert response['verification']['judgement'] == 'correct'
    assert (response.get('output_guard') == 'current_verified_work_preserved') is block
    assert (response['message'] == message) is not block


def test_verified_example_requires_matching_history_and_a_request_to_rephrase():
    item = next(ex for ex in examples(4) if ex.unit == 'm3-s1-real')
    model = Mock()
    initial = request('more_help', '제곱근이 무슨 뜻인가요?')
    first = run_turn(problem(item), {}, [], initial, model_client=model)
    history = [{'request': initial, 'response': first['response']}]
    question = request('more_help', '그게 왜 그래요? 더 쉽게 설명해 주세요.')
    simpler = run_turn(problem(item), first['state'], history, question, model_client=model)
    assert '정사각형' in simpler['response']['message']
    assert '제곱근' in first['response']['message']
    model.generate.assert_not_called()
    model.generate.return_value = {'message': '근호 안에서 제곱인수를 찾아볼까요?'}
    application = request('more_help', '방금 설명한 개념을 이 문제에 어떻게 적용해요?')
    turn = run_turn(problem(item), first['state'], history, application, model_client=model)
    assert turn['response']['source'] == 'model'
    assert model.generate.call_args.args[1]['recent_dialogue'][0]['student_text'] == initial['student_text']
    assert '진행하지 마세요' not in model.generate.call_args.args[1]['scaffold_strategy']
    assert '제곱' in model.generate.call_args.args[1]['grounded_next_operation']

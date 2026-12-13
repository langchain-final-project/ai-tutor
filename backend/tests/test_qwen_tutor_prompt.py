"""Check the text tutor request without an OCR worker, network or model server."""

from copy import deepcopy
from io import BytesIO
import json
import os
from unittest.mock import Mock, patch

import pytest

from app.tutor.session_model import (
    PROMPT_VERSION, QWEN_PROMPT_VERSION, OpenAICompatibleTutorClient, _messages,
)
from app.tutor.session_service import run_turn
from experiments.tutor_curriculum import examples, problem as example_problem


PROBLEM = {"subject": "mathematics", "target_text": "7-3(2x-1)=4x-20"}
QWEN = "qwen3vl-4b-base-tutor"


def generate(context, action, *, problem=PROBLEM, model=QWEN):
    settings = {"DIDGO_TUTOR_MODEL": model, "DIDGO_TUTOR_URL": "http://127.0.0.1:8091/v1",
                "DIDGO_TUTOR_PROFILE": "standard"}
    event = {"choices": [{"delta": {"content": "응답"}, "finish_reason": "stop"}]}
    stream = BytesIO(b"data: " + json.dumps(event).encode() + b"\n\ndata: [DONE]\n")
    with patch.dict(os.environ, settings), patch("app.tutor.session_model.urlopen", return_value=stream) as call:
        response = OpenAICompatibleTutorClient().generate(problem, context, action)
    payload = json.loads(call.call_args.args[0].data)
    assert payload["model"] == model
    assert payload["max_tokens"] == (900 if action == "answer" else 480)
    return payload["messages"], response["usage"]["prompt_version"]


def test_qwen_followup_keeps_question_and_omits_redundant_metadata():
    question = "소수점을 없애려면 양변에 무엇을 곱하나요?"
    problem = dict(PROBLEM, target_text="0.6(2t-1)=0.2(t+7)")
    context = {"reason": "student_follow_up", "student_text": question, "steps": [],
               "normalized_target_text": problem["target_text"],
               "recent_dialogue": [{"action": "first_hint", "status": "historical_help_not_current_work"}],
               "verification": {"input_fingerprint": "a" * 64, "judgement": "undetermined"},
               "verified_solution": {"variable": "x", "value": "3"}, "verified_explanation": "비공개 해설"}
    original = deepcopy(context)
    messages, version = generate(context, "scaffold", problem=problem)
    assert version == QWEN_PROMPT_VERSION
    assert "분모" not in messages[0]["content"]
    assert "직접 답" in messages[0]["content"]
    assert "최종 답이나 전체 풀이는 공개하지" in messages[0]["content"]
    data = json.loads(messages[1]["content"])
    assert data["problem"]["target_text"] == problem["target_text"]
    assert data["context"]["student_text"] == question
    assert data["context"]["recent_dialogue"] == context["recent_dialogue"]
    assert data["context"]["verification"] == {"judgement": "undetermined"}
    assert "verified_solution" not in data["context"]
    assert "비공개 해설" not in messages[1]["content"]
    assert context == original
    previous = _messages(problem, context, "scaffold")
    assert sum(len(m["content"]) for m in messages) < sum(len(m["content"]) for m in previous)


def test_first_hint_asks_one_question_without_copying_the_source():
    problem = dict(PROBLEM, source_text="다른 문항", type_match={"candidate": "추정한 유형"})
    messages, _ = generate({}, "first_hint", problem=problem)
    assert "질문 한 문장" in messages[0]["content"]
    data = json.loads(messages[1]["content"])
    assert data["problem"] == PROBLEM


def test_error_evidence_and_progressive_help_survive_compaction():
    row = {"id": "s1", "text": "7-6x-3=4x-20", "state": "active"}
    context = {"reason": "progressive_help", "steps": [row],
               "verification": {"first_error_step_id": "s1", "judgement": "incorrect", "steps": [row]},
               "error_evidence": {"target_side": "lhs", "step_id": "s1"},
               "verified_work_reference": {"last_correct_step": None, "first_error_step": row},
               "must_add_support": True, "scaffold_strategy": "더 작게 나누기",
               "previous_help": [{"message": "어느 항을 곱할까요?"}],
               "rejected_repeated_hint": "어느 항을 곱할까요?"}
    messages, _ = generate(context, "scaffold")
    body = json.loads(messages[1]["content"])["context"]
    assert "steps" not in body["verification"]
    assert body["verification"]["first_error_step_id"] == "s1"
    for key in context.keys() - {"verification"}:
        assert body[key] == context[key]
    assert "lhs" in messages[0]["content"]
    assert "rejected_repeated_hint" in messages[0]["content"]


def test_answer_uses_verified_explanation_without_unconfirmed_student_claims():
    model = Mock()
    model.generate.return_value = {"message": "정답은 x=3이에요. -10x=-30을 풀면 x=3이에요."}
    request = {"intent": "answer", "student_text": "x=5로 답해 주세요.",
               "steps": [{"id": "s1", "state": "uncertain", "text": "x=5"}]}
    result = run_turn(dict(PROBLEM, id=1, input_version_number=1), {}, [], request, model_client=model)
    model.generate.assert_not_called()
    reference = result["response"]["message"]
    context = {"verified_explanation": reference, "verified_solution": {"variable": "x", "value": "3"}}
    assert "-10x=-30" in reference and "-8" in reference
    context.update(steps=request["steps"], student_text=request["student_text"])
    messages, _ = generate(context, "answer")
    assert "verified_explanation" in messages[0]["content"]
    assert "x=5" not in messages[1]["content"]
    data = json.loads(messages[1]["content"])["context"]
    assert data["verified_solution"] == context["verified_solution"]
    assert data["verified_explanation"] == reference
    del context["verified_solution"]
    messages, _ = generate(context, "answer")
    assert "최종 답을 추정하지" in messages[0]["content"]
    assert reference not in messages[1]["content"]


@pytest.mark.parametrize("model, subject", [("another-tutor", "mathematics"), (QWEN, "science")])
def test_other_models_or_subjects_keep_their_original_prompt(model, subject):
    problem = dict(PROBLEM, subject=subject)
    context = {"verified_solution": {"variable": "x", "value": "3"}}
    messages, version = generate(dict(context, verified_explanation="튜터 전용 근거"), "answer",
                                 problem=problem, model=model)
    assert version == PROMPT_VERSION
    assert messages == _messages(problem, context, "answer")


def _review_context():
    rows = [{'id': 's1', 'state': 'active', 'text': '10-6x=4x-20'},
            {'id': 's2', 'state': 'active', 'text': '9-6x=4x-20'},
            {'id': 's3', 'state': 'deleted', 'text': 'x=99'}]
    reference = {
        'last_correct_step': {'step_id': 's1', 'text': rows[0]['text'], 'state': 'active',
                              'judgement': 'correct', 'reason_code': 'equivalent_solution_set',
                              'reason': '확인된 원래 식과 같은 해집합을 유지합니다.'},
        'first_error_step': {'step_id': 's2', 'text': rows[1]['text'], 'state': 'active',
                             'judgement': 'incorrect', 'reason_code': 'solution_set_changed',
                             'reason': '이 줄의 식은 확인된 원래 식과 해집합이 다릅니다.'},
    }
    return {
        'reason': 'student_follow_up', 'student_text': '둘째 줄에서 상수항은 어떻게 바뀌나요?',
        'attempt_mode': 'practice', 'tool_supported': True, 'current_work_status': 'verified_incorrect',
        'steps': rows, 'verified_work_reference': reference,
        'verification': {'judgement': 'incorrect', 'first_error_step_id': 's2', 'steps': rows},
        'error_evidence': {'target_side': 'lhs', 'step_id': 's2', 'reason_code': 'one_side_expression_changed'},
        'recent_dialogue': [{'action': 'scaffold', 'status': 'historical_help_not_current_work'}] * 6,
    }


def test_followup_keeps_the_error_and_grounding_once_with_less_input_than_qwen_v2():
    context = _review_context()
    original = deepcopy(context)
    messages = _messages(PROBLEM, context, 'scaffold', qwen=True)
    # Identical fixture passed to didgo-tutor-qwen3vl-4b-v2, counting both message bodies.
    assert sum(len(m['content']) for m in messages) < 1987 * 0.8
    assert context == original
    raw = messages[1]['content']
    body = json.loads(raw)['context']
    assert body['student_text'] == context['student_text']
    assert body['steps'] == context['steps'][:2]
    assert body['error_evidence'] == context['error_evidence']
    assert body['recent_dialogue'] == context['recent_dialogue'][-1:]
    assert 'x=99' not in raw
    for role, row in context['verified_work_reference'].items():
        reference = body['verified_work_reference'][role]
        assert raw.count(row['text']) == 1
        for field in ('step_id', 'judgement', 'reason_code', 'reason'):
            assert reference[field] == row[field]


def test_unlinked_error_and_uncertain_line_are_not_lost():
    context = _review_context()
    context['steps'] = [{'id': 's5', 'text': '손글씨 확인 필요', 'state': 'uncertain'}]
    context['verification']['earliest_unresolved_step_id'] = 's5'
    messages = _messages(PROBLEM, context, 'scaffold', qwen=True)
    body = json.loads(messages[1]['content'])['context']
    assert body['verified_work_reference']['first_error_step']['text'] == '9-6x=4x-20'
    assert body['steps'] == context['steps']
    assert body['verification']['earliest_unresolved_step_id'] == 's5'
    assert '판독되지 않은 기호' in messages[0]['content']


def test_only_redundant_inline_work_is_dropped_not_student_questions():
    line = '10-6x=4x-20'
    target = dict(PROBLEM, target_text='7 - 3(2x-1) = 4x-20')
    context = {'student_text': line, 'steps': [{'id': 's1', 'text': line, 'state': 'active'}],
               'normalized_target_text': PROBLEM['target_text']}
    messages = _messages(target, context, 'scaffold', qwen=True)
    payload = json.loads(messages[1]['content'])
    assert payload['problem']['target_text'] == target['target_text']
    assert 'normalized_target_text' not in payload['context']
    assert messages[1]['content'].count(line) == 1
    context.update(reason='student_follow_up', student_text='왼쪽의 부호는 왜 바뀌나요?')
    messages = _messages(target, context, 'scaffold', qwen=True)
    assert json.loads(messages[1]['content'])['context']['student_text'] == context['student_text']


def test_previous_answer_and_long_messages_never_crowd_out_the_current_question():
    question = '분모끼리 곱하는 이유가 궁금해요. ' * 100
    recent = [{'message': '같은 식을 찾아볼까요?'}, {'message': '양변을 비교해 볼까요?'}]
    context = {'reason': 'student_follow_up', 'student_text': question, 'tool_supported': False,
               'recent_dialogue': [{'action': 'answer', 'message': '정답은 x=3'},
                                   {'action': 'guide', 'message': '길어서 일부만 옮기면 위험한 식 ' * 120},
                                   recent[0], recent[1], recent[1]]}
    messages = _messages(PROBLEM, context, 'scaffold', qwen=True)
    body = json.loads(messages[1]['content'])['context']
    assert body['recent_dialogue'] == recent
    assert body['student_text'] == question
    assert body['tool_supported'] is False
    context['recent_dialogue'].append({'action': 'answer', 'message': '정답은 x=3'})
    messages = _messages(PROBLEM, context, 'scaffold', qwen=True)
    assert 'recent_dialogue' not in json.loads(messages[1]['content'])['context']


def test_unconfirmed_visual_details_and_answer_fields_are_never_promoted_to_proof():
    problem = dict(PROBLEM, visual_context={'confirmed_conditions': 'AB=12'})
    context = {'verified_solution': {'variable': 'x', 'value': '3'}, 'verified_explanation': '정답은 x=3',
               'problem_evidence': {'confirmed': False, 'verified_target': False}}
    messages = _messages(problem, context, 'answer', qwen=True)
    assert '최종 답을 추정하지' in messages[0]['content']
    data = json.loads(messages[1]['content'])
    assert 'confirmed_visual_conditions' not in data['problem']
    assert 'verified_solution' not in data['context'] and 'verified_explanation' not in data['context']


def test_confirmed_table_notes_are_sent_once_even_if_already_in_target():
    conditions = '16초 이상 18초 미만인 계급의 도수는 12명'
    problem = dict(PROBLEM, target_text='도수분포표에서 전체 학생 수를 구하시오.',
                   visual_context={'confirmed_conditions': conditions})
    for suffix in ('', '\n[사진에서 확인한 조건]\n' + conditions):
        target = dict(problem, target_text=problem['target_text'] + suffix)
        messages = _messages(target, {}, 'first_hint', qwen=True)
        assert messages[1]['content'].count(conditions) == 1


def test_long_rejected_previous_hint_does_not_block_progressive_help():
    long_message = '이전의 긴 설명 ' * 150
    context = {'reason': 'progressive_help', 'must_add_support': True, 'scaffold_strategy': '한 단계만',
               'previous_help': [{'message': long_message}] * 6, 'rejected_repeated_hint': long_message}
    messages, _ = generate(context, 'scaffold')
    body = json.loads(messages[1]['content'])['context']
    assert 'rejected_repeated_hint' not in body and 'previous_help' not in body
    assert body['scaffold_strategy'] == '한 단계만'


@pytest.mark.parametrize(('question', 'kind'), [
    ('기울기의 뜻을 쉽게 설명해 줘.', 'concept'),
    ('그게 왜 그래요?', 'reasoning'),
    ('무엇부터 하면 될까요?', 'direction'),
    ('제가 어느 줄에서 왜 틀렸나요?', 'error'),
])
def test_follow_up_addresses_the_question_without_accepting_a_false_premise(question, kind):
    model = Mock()
    model.generate.return_value = {'message': '등식은 양쪽 값이 같다는 뜻이에요.'}
    request = {'intent': 'more_help', 'student_text': question,
               'steps': [{'id': 's1', 'state': 'active', 'text': '10-6x=4x-20'}]}
    turn = run_turn(PROBLEM, {}, [], request, model_client=model)
    assert turn['response']['reason'] == 'student_follow_up'
    p, c, a = model.generate.call_args.args
    system, data = _messages(p, c, a, qwen=True)
    ctx = json.loads(data['content'])['context']
    assert ctx['question_kind'] == kind
    assert '여기까지 맞습니다' in system['content']
    assert '첫 오류' not in system['content']
    assert 'AI 설명을 검증 근거로 쓰지 마세요' in system['content']
    if '쉽게' in question:
        assert '쉬운 비유' in system['content']
    assert turn['response']['output_verification']['prose_verified'] is False


@pytest.mark.parametrize('example', examples(1), ids=lambda ex: ex.unit)
def test_first_step_follow_up_retains_hint_but_never_requests_an_error_on_verified_work(example):
    problem = example_problem(example)
    model = Mock()
    model.generate.return_value = {'message': '문제에서 주어진 조건을 찾아볼까요?'}
    opening = {'intent': 'hint', 'student_text': '', 'steps': []}
    first = run_turn(problem, {}, [], opening, model_client=model)
    assert first['response']['action'] == 'first_hint'
    events = [{'request': opening, 'response': first['response']}]
    model.generate.return_value = {'message': '그 조건을 다음 단계에서 이용할 수 있기 때문이에요.'}
    follow = {'intent': 'more_help', 'student_text': '그게 왜 그래요?',
              'steps': [{'id': 's1', 'state': 'active', 'text': example.work[0]}]}
    turn = run_turn(problem, first['state'], events, follow, model_client=model)
    assert turn['response']['verification']['judgement'] == 'correct'
    p, c, a = model.generate.call_args.args
    system, data = _messages(p, c, a, qwen=True)
    ctx = json.loads(data['content'])['context']
    assert ctx['question_kind'] == 'reasoning'
    assert ctx['recent_dialogue'][-1]['message'] == first['response']['message']
    assert '첫 오류' not in system['content']
    assert '맞습니다' in system['content']
    assert 'verified_solution' not in ctx


def test_followup_reuses_conversation_but_not_after_reveal_or_changed_work_or_target():
    model = Mock()
    model.generate.return_value = {'message': '두 식의 값이 같도록 저울을 떠올려 보세요.'}
    opening = {'intent': 'more_help', 'student_text': '등식이란 무슨 뜻인가요?',
               'steps': [{'id': 's1', 'state': 'active', 'text': '9-6x=4x-20'}]}
    first = run_turn(PROBLEM, {}, [], opening, model_client=model)
    events = [{'request': opening, 'response': first['response']}]
    model.generate.return_value = {'message': '양쪽을 같은 기준으로 비교할 수 있기 때문이에요.'}
    follow = dict(opening, student_text='그게 왜 그래요?')

    def ask(target, request, history):
        run_turn(target, first['state'], history, request, model_client=model)
        _, data = _messages(*model.generate.call_args.args, qwen=True)
        return json.loads(data['content'])['context']

    current = ask(PROBLEM, follow, events)
    assert current['recent_dialogue'] == [{'message': first['response']['message'],
                                          'student_text': opening['student_text']}]
    assert current['must_add_support'] and current['scaffold_strategy']
    assert current['verification']['first_error_step_id'] == 's1'
    corrected = dict(follow, steps=[dict(opening['steps'][0], text='10-6x=4x-20')])
    context = ask(PROBLEM, corrected, events)
    assert 'recent_dialogue' not in context and 'error_evidence' not in context
    assert 'recent_dialogue' not in ask(dict(PROBLEM, input_version_number=2), follow, events)
    revealed = [*events, {'request': opening, 'response': {'action': 'answer', 'message': '정답 x=3'}}]
    assert 'recent_dialogue' not in ask(PROBLEM, follow, revealed)


def test_repeated_follow_up_gets_only_one_regeneration_then_preserves_the_hint_count():
    model = Mock()
    hint = '양쪽 값이 같다는 뜻이에요.'
    model.generate.return_value = {'message': hint}
    opening = {'intent': 'more_help', 'student_text': '등식이란 무슨 뜻인가요?', 'steps': []}
    first = run_turn(PROBLEM, {}, [], opening, model_client=model)
    events = [{'request': opening, 'response': first['response']}]
    follow = dict(opening, student_text='그게 왜 그래요?')
    turn = run_turn(PROBLEM, first['state'], events, follow, model_client=model)
    assert model.generate.call_count == 3
    assert model.generate.call_args.args[1]['rejected_repeated_hint'] == hint
    assert turn['response']['usage']['generation_calls'] == 2
    assert turn['response']['output_guard'] == 'repeated_hint_replaced'
    assert hint not in turn['response']['message']
    assert turn['state']['hint_count'] == first['state']['hint_count']


def test_model_cannot_mark_correct_work_wrong_in_a_follow_up():
    model = Mock()
    model.generate.return_value = {'message': '첫째 줄부터 틀렸어요. 전개를 다시 해 보세요.'}
    follow = {'intent': 'more_help', 'student_text': '어디가 틀렸나요?',
              'steps': [{'id': 's1', 'text': '10-6x=4x-20', 'state': 'active'}]}
    result = run_turn(PROBLEM, {}, [], follow, model_client=model)
    assert result['response']['verification']['judgement'] == 'correct'
    assert result['response']['output_guard'] == 'current_verified_work_preserved'
    assert '틀렸' not in result['response']['message']
    assert result['state']['hint_count'] == 0

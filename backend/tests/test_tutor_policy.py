"""교육 행동·도움 이력·검증 경계를 작은 가짜 모델로 확인한다."""

from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.tutor.session_model import OllamaTutorClient, OpenAICompatibleTutorClient, TutorModelError, _messages, _student_message, create_tutor_client
from app.tutor.problem_target import analyze_target, prepare_session_target
from app.tutor.session_service import _evidence, _guard_output, _model_context, initial_state, run_turn
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING, visual_context


PROBLEM = {"id": 1, "input_version_number": 1, "subject": "mathematics",
           "source_text": "다음 방정식을 풀어라.", "target_text": "2(x+2)=3(x-1)"}


class Model:
    def __init__(self, message="괄호 밖의 수가 안의 각 항에 어떻게 곱해지는지 확인해 볼까요?"):
        self.message, self.calls, self.context = message, 0, None

    def generate(self, problem, context, action):
        self.calls += 1
        self.context = context
        return {"message": self.message, "model": "test-only", "usage": {"input_tokens": 12, "output_tokens": 9}}


def request(intent="submit", *lines):
    return {"intent": intent, "student_text": "", "steps": [
        {"id": f"s{i}", "text": line, "state": "active"} for i, line in enumerate(lines, 1)
    ]}


def guarded_answer(problem, message):
    """정답 버튼은 자체 해설을 쓰므로 생성 문장 검산을 별도로 실행한다."""
    observed = _evidence({'problem': problem, 'request': request('answer'), 'state': {}})['observation']
    return _guard_output({'message': message, 'action': 'answer', 'source': 'model'},
                         observed, target_text=problem['target_text'])


def answer_context(problem, payload, events=()):
    state = initial_state()
    turn = {'problem': problem, 'request': payload, 'state': state, 'events': events}
    turn.update(_evidence(turn))
    return _model_context(turn, state, 'answer', 'explicit_answer_request',
                          has_work=bool(payload.get('steps')), fresh_follow_up=False, concept_help_requested=False)


class TutorPolicyTests(unittest.TestCase):
    def test_linear_step_and_free_text_use_the_same_equation_notation(self):
        problem = dict(PROBLEM, target_text="2x+6=12")
        original = r"정답은 \(x=\frac{6}{2}\)입니다."
        for work in (request("submit", original), dict(request("submit"), student_text=original)):
            with self.subTest(work=work):
                model = Model()
                result = run_turn(problem, {}, [], work, model_client=model)
                checked = result["response"]["verification"]
                self.assertEqual((checked["judgement"], checked["completion"]), ("correct", "complete"))
                self.assertEqual(checked["steps"][0]["text"], original)
                self.assertEqual(model.calls, 0)

    def test_korean_step_and_free_text_keep_the_same_student_claim(self):
        problem = dict(PROBLEM, target_text="2x+6=12")
        for equation, judgement in (("x+3=6", "correct"), ("x+6=6", "incorrect")):
            original = f"양변을 2로 나누면 {equation}"
            for work in (request("submit", original), dict(request("submit"), student_text=original)):
                with self.subTest(work=work):
                    model = Model()
                    result = run_turn(problem, {}, [], work, model_client=model)
                    checked = result["response"]["verification"]
                    self.assertEqual((checked["judgement"], checked["completion"]), (judgement, "incomplete"))
                    self.assertEqual(checked["steps"][0]["text"], original)
                    self.assertEqual(model.calls, 0)

    def test_korean_equation_uses_the_same_verified_hint_without_a_model(self):
        problem = dict(PROBLEM, target_text="2x+6=12")
        for previous, wrong in (("2x=6", "x=5"),
                                ("양변에서 6을 빼면 2x=6", "정답은 x=5입니다.")):
            with self.subTest(previous=previous, wrong=wrong):
                model = Model()
                response = run_turn(problem, {}, [], request("hint", previous, wrong),
                                    model_client=model)["response"]
                self.assertEqual(response["verification"]["first_error_step_id"], "s2")
                self.assertEqual(response["source"], "verified_error_hint")
                self.assertIn("나눌 수는 2", response["message"])
                self.assertEqual(model.calls, 0)

    def test_auxiliary_calculation_uses_the_same_verified_line_for_feedback(self):
        source = dict(PROBLEM, target_text="2x+6=12")
        model = Model()
        checked = run_turn(source, {}, [], request("submit", "2x=6", "6÷2=3", "∴ x=3"), model_client=model)
        self.assertTrue(checked["state"]["solved"])
        self.assertEqual(model.calls, 0)
        wrong = run_turn(source, {}, [], request("hint", "2x=6", "6÷2=4", "x=3"), model_client=model)
        self.assertEqual(wrong["response"]["verification"]["first_error_step_id"], "s2")
        self.assertEqual(wrong["response"]["source"], "verified_error_hint")
        self.assertIn("등호 양쪽", wrong["response"]["message"])
        self.assertFalse(wrong["state"]["solved"])
        self.assertEqual(model.calls, 0)

    def test_structured_verification_uses_the_same_geometry_as_the_session(self):
        body = '원 O에서 ∠AOB=120°이고 P는 큰 호 AB 위에 있다. ∠APB의 크기를 구하여라.'
        pasted = f'{body}\n{VISUAL_CONDITIONS_HEADING}\nP는 작은 호 AB 위에 있다.'
        problem = dict(PROBLEM, source_text=pasted, target_text=pasted, input_kind='text', attempt_mode='independent')
        result = run_turn(problem, {}, [], request('submit', '∠APB=∠AOB/2=60°'), model_client=Model())
        self.assertTrue(result['state']['independent_verified'])

    def test_probability_photo_requires_the_same_confirmed_question(self):
        body = '공정한 주사위 한 개를 던질 때, 나온 눈이 5가 아닐 확률을 구하여라.'
        photo = dict(PROBLEM, input_kind='photo', target_text=body, source_text=body, target_confirmed=True)
        self.assertEqual(prepare_session_target(photo).learning_type_code, '8209044')
        for unconfirmed in (dict(photo, target_confirmed=False), dict(photo, source_text=body.replace('5', '4'))):
            prepared = prepare_session_target(unconfirmed)
            self.assertIsNone(prepared.problem)
            self.assertTrue(prepared.clarification)

    def test_reciprocal_photo_reads_the_stem_and_notes_separately(self):
        body = '오른쪽 그림은 반비례 관계를 나타내는 식 y=a/x의 그래프이다. 이때 a-b의 값은?'
        notes = '오른쪽 점 A의 좌표는 (6,4)\n왼쪽 점 B의 좌표는 (-8,b)'
        text = f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}'
        photo = dict(PROBLEM, input_kind='photo', target_text=text, source_text=text)
        prepared = prepare_session_target(dict(photo, visual_context=visual_context(photo, text)))
        self.assertEqual(prepared.problem.answer, 27)

    def test_photo_visual_conditions_require_student_confirmation_before_hint(self):
        for task, expected, note in (
            ('그림에서 삼각형의 넓이를 구하여라.', '각도', '밑변 8, 높이 5'),
            ('다음 그래프에서 점의 높이를 구하여라.', '눈금', '세로축 한 칸은 2이고 점은 원점에서 위로 네 칸'),
            ('다음 표를 보고 총 도수를 구하여라.', '행·열', '두 행의 도수는 4와 5'),
        ):
            with self.subTest(task=task):
                source = {'input_kind': 'photo', 'condition_extraction': {'conditions': [{'value': '검수되지 않은 OCR 값'}]}}
                model = Model('원본에서 확인한 값이 어떤 관계인지 한 줄로 적어 볼까요?')
                missing = dict(source, source_text=task, target_text=task, visual_context=visual_context(source, task))
                blocked = run_turn(missing, {}, [], request('answer'), model_client=model)
                self.assertEqual(blocked['response']['reason'], 'visual_conditions_missing')
                self.assertIn(expected, blocked['response']['message'])
                self.assertEqual(model.calls, 0)
                self.assertFalse(blocked['state']['assisted'])
                self.assertFalse(blocked['state']['answer_revealed'])
                text = task + '\n[사진에서 확인한 조건]\n' + note
                confirmed = dict(missing, source_text=text, visual_context=visual_context(source, text))
                hinted = run_turn(confirmed, {}, [], request('hint'), model_client=model)
                self.assertEqual(hinted['response']['action'], 'first_hint')
                self.assertEqual(model.calls, 1)
                payload = json.loads(_messages(confirmed, {}, 'first_hint')[1]['content'])
                self.assertEqual(payload['problem']['confirmed_visual_conditions'], note)
                self.assertNotIn('condition_extraction', payload['problem'])

    def test_visual_verification_requires_supported_expression_and_matching_confirmed_facts(self):
        graph = ('그림에서 직선 y=x/2와 선분 AB의 교점 P의 좌표를 구하여라. '
                 'OA와 OB의 길이가 같고 삼각형 AOB의 넓이는 18이다.')
        facts = ('O는 원점이고 A는 y축의 양의 부분, B는 x축의 양의 부분에 있다. '
                 '선분 OA와 OB의 길이가 같고 삼각형 AOB의 넓이는 18이다.')
        table = ('다음 도수분포표에서 16초 이상 18초 미만인 계급에 속하는 학생이 '
                 '전체의 40%일 때 전체 학생은 몇 명인지 구하시오.')
        for target, note in (
            (graph, facts.replace('넓이는 18', '넓이는 8')),
            (graph, 'A는 y축의 양의 부분'),
            (graph.replace('x/2', 'x^2/2'), facts),
            (graph.replace('넓이는 18', '넓이는 −18'), facts),
            (graph.replace('OA와 OB의 길이가 같고', 'OA=2*OB이고'), facts),
            (graph.replace('OA와 OB의 길이가 같고', 'OA의 길이는 OB의 길이의 두 배이고'), facts),
            (graph + ' A는 음의 y축 위에 있다.', facts),
            (graph + ' A와 B는 각각 양의 x축과 양의 y축 위에 있다.', facts),
            (graph + ' O=(1,0)이다.', facts),
            (graph + ' A=(0,5)이다.', facts),
            (graph + r' A=(0,\frac{5}{2})이다.', facts),
            (graph, facts + ' B=(5,0)이다.'),
            (graph.replace('18이다', '18/2이다'), facts.replace('18이다', '18/2이다')),
            (table, '18초 이상 20초 미만인 계급의 도수는 12명'),
            (table + '\n16~18: 13', '16초 이상 18초 미만인 계급의 도수는 12명'),
            (table + '\n| 16~18 | 13 |', '16초 이상 18초 미만인 계급의 도수는 12명'),
            (table + '<table><tr><td>16~18</td><td>13</td></tr></table>',
             '16초 이상 18초 미만인 계급의 도수는 12명'),
            (table + r'\begin{array}{|c|c|}\hline 16 \sim 18 & 13 \\ \end{array}',
             '16초 이상 18초 미만인 계급의 도수는 12명'),
        ):
            with self.subTest(target=target, note=note):
                source = {'input_kind': 'photo'}
                text = target + '\n[사진에서 확인한 조건]\n' + note
                problem = dict(source, source_text=text, target_text=text, visual_context=visual_context(source, text))
                model = Model()
                result = run_turn(problem, {}, [], request('answer'), model_client=model)
                self.assertEqual(result['response']['action'], 'ask_confirmation')
                self.assertFalse(result['response']['tool_supported'])
                self.assertFalse(result['state']['answer_revealed'])
                self.assertEqual(model.calls, 0)

    def test_composite_assessments_need_grounded_work_and_accept_direct_calculation(self):
        graph = ('그림에서 직선 y=x/2와 선분 AB의 교점 P의 좌표를 구하여라. '
                 'OA와 OB의 길이가 같고 삼각형 AOB의 넓이는 18이다.')
        note = ('O는 원점이고 A는 y축의 양의 부분, B는 x축의 양의 부분에 있다. '
                '선분 OA와 OB의 길이가 같고 삼각형 AOB의 넓이는 36/2이다.')
        source = graph + '\n[사진에서 확인한 조건]\n' + note
        photo = dict(PROBLEM, input_kind='photo', source_text=source, target_text=graph)
        photo['visual_context'] = visual_context(photo, source)
        percentage = ('다음 도수분포표를 보고 50kg 이상 70kg 미만인 학생은 전체의 몇 %인지 구하여라.\n'
                      '30~40: 14\n40~50: 25\n50~60: A\n60~70: 4\n70~80: 1\n합계: 50')
        total = '어떤 계급의 도수가 12이고 이 계급의 상대도수가 0.4일 때, 도수의 총합을 구하여라.'
        cases = (
            (photo, ('P=(4,2)',), ('x+y=6', 'P=(4,2)')),
            (dict(PROBLEM, target_text='두 일차방정식 x+y=11, x-y=3의 그래프의 교점의 좌표를 구하여라.'),
             ('(7,4)',), ('2x=14', '(7,4)')),
            (dict(PROBLEM, target_text=percentage), ('20%',), ('10÷50=20%',)),
            (dict(PROBLEM, target_text=percentage), ('2÷10=20%',), ('(6+4)÷50×100=20%',)),
            (dict(PROBLEM, target_text=total), ('30',), ('12÷0.4=30',)),
        )
        for mode in ('independent', 'review'):
            for problem, insufficient, genuine in cases:
                with self.subTest(mode=mode, insufficient=insufficient):
                    learner = dict(problem, attempt_mode=mode)
                    model = Model()
                    partial = run_turn(learner, {}, [], request('submit', *insufficient), model_client=model)
                    verification = partial['response']['verification']
                    self.assertEqual(partial['response']['action'], 'continue')
                    self.assertEqual(verification['judgement'], 'correct')
                    self.assertEqual(verification['completion'], 'incomplete')
                    self.assertFalse(partial['state']['solved'] or partial['state']['assisted'])
                    self.assertIn('근거', partial['response']['message'])
                    complete = run_turn(learner, partial['state'], [], request('submit', *genuine), model_client=model)
                    self.assertEqual(complete['response']['action'], 'complete')
                    self.assertTrue(complete['state']['independent_verified'])
                    self.assertEqual(model.calls, 0)

    def test_frequency_total_checks_the_original_relation_before_calculation(self):
        target = '어떤 계급의 도수가 12이고 이 계급의 상대도수가 0.4일 때, 도수의 총합을 구하여라.'
        problem = dict(PROBLEM, target_text=target)
        model = Model()
        for lines, expected_step, expected_reason in (
            (('0.3x=9', 'x=30'), 's1', 'frequency_total_setup'),
            (('x=9÷0.3',), 's1', 'frequency_total_setup'),
            (('12/x=0.4', 'x=29'), 's2', 'frequency_total_calculation'),
            (('12÷40%=29',), 's1', 'frequency_total_calculation'),
            (('12÷0.5-0.1=30',), 's1', 'frequency_total_calculation'),
        ):
            with self.subTest(lines=lines):
                result = run_turn(problem, {}, [], request('hint', *lines), model_client=model)
                verification = result['response']['verification']
                self.assertEqual(result['response']['action'], 'error_hint')
                self.assertEqual(verification['first_error_step_id'], expected_step)
                self.assertEqual(result['response']['evidence']['concept_error'], expected_reason)
                self.assertNotIn('x=30', result['response']['message'])
        correct = run_turn(problem, {}, [], request('submit', '40%x=12', '0.3x=9', 'x=30'), model_client=model)
        self.assertEqual(correct['response']['action'], 'complete')
        self.assertEqual(model.calls, 0)

    def test_geometry_hint_with_conflicting_conclusions_is_not_shown(self):
        target = '평행사변형에서 밑변 4 cm, 높이 3 cm인 삼각형을 잘라냈어요. 남은 넓이를 구하여라.'
        problem = dict(PROBLEM, target_text=target)
        for hint in (
            '남은 넓이는 66 cm²입니다. 따라서 남은 넓이는 84 - 6 = 78 cm²입니다.',
            '남은 넓이는 60 cm²입니다. 남은 넓이 = 84 cm² - 6 cm² = 60 cm²입니다.',
        ):
            with self.subTest(hint=hint):
                result = run_turn(problem, {}, [], request('hint'), model_client=Model(hint))
                self.assertEqual(result['response']['output_guard'], 'contradictory_conclusions')
                self.assertFalse(result['state']['answer_revealed'])
                self.assertFalse(result['state']['assisted'])

    def test_unverified_card_probability_answer_asks_for_work_without_recording_help(self):
        target = ('서로 다른 빨간 카드 3장과 파란 카드 2장이 들어 있는 상자에서 카드 두 장을 동시에 무작위로 뽑는다. '
                  '같은 색의 카드를 뽑을 확률을 구하여라.')
        for input_kind in ('text', 'photo'):
            with self.subTest(input_kind=input_kind):
                problem = dict(PROBLEM, source_text=target, target_text=target, input_kind=input_kind,
                               target_confirmed=True)
                model = Model('같은 색의 카드를 뽑을 확률은 1/3이에요.')
                result = run_turn(problem, {}, [], request('answer'), model_client=model)
                self.assertEqual(result['response']['action'], 'request_attempt')
                self.assertEqual(result['response']['reason'], 'terminal_answer_blocked')
                self.assertIn('답은 아직 확인하지 못했어요', result['response']['message'])
                self.assertNotIn('1/3', result['response']['message'])
                self.assertFalse(result['response']['tool_supported'])
                self.assertEqual(model.calls, 1)
                self.assertEqual(model.context['reason'], 'answer_not_verified')
                self.assertFalse(result['state']['answer_revealed'])
                self.assertFalse(result['state']['assisted'])
                self.assertFalse(result['state']['independent_verified'])

    def test_graph_follow_up_uses_verified_concepts_without_a_model(self):
        cases = (
            ('두 점 (-4,5),(2,-7)을 지나는 직선의 기울기를 구하여라.', '(5-(-7))/(-4-2)',
             '두 점을 반대 순서로 빼도 왜 되나요?', '나눈 값이 같아요', '분자의 값을 분모'),
            ('기울기가 -3이고 점 (2,5)를 지나는 일차함수의 식을 구하여라.', 'b=11',
             '왜 점의 두 좌표를 대입하나요?', '함수식을 만족해요', '구한 상수항'),
            ('기울기가 4이고 y절편이 -7인 일차함수의 식을 구하여라.', 'a=4',
             '상수항이 y절편인 이유가 궁금해요.', 'x항이 사라져요', '기울기를 확인했어요'),
        )
        for text, work, question, reason, next_step in cases:
            with self.subTest(text=text):
                problem = dict(PROBLEM, target_text=text, attempt_mode='independent')
                model = Model()
                payload = request('submit', work)
                first = run_turn(problem, {}, [], payload, model_client=model)
                self.assertEqual(first['response']['action'], 'continue')
                self.assertFalse(first['state']['assisted'])
                events = [{**payload, 'response': first['response']}]
                follow_up = dict(request('more_help', work), student_text=question)
                result = run_turn(problem, first['state'], events, follow_up, model_client=model)
                self.assertEqual(result['response']['reason'], 'verified_concept_follow_up')
                self.assertIn(reason, result['response']['message'])
                self.assertIn(next_step, result['response']['message'])
                self.assertEqual(model.calls, 0)
                self.assertEqual(result['state']['hint_count'], 1)
                self.assertTrue(result['state']['assisted'])
                self.assertFalse(result['state']['answer_revealed'])

                alternate = Model('동치인 관계를 나타낸다면 식의 형태를 바꿔 쓸 수 있어요.')
                explained = run_turn(problem, first['state'], events,
                                     dict(follow_up, student_text='다른 형태의 식도 쓸 수 있나요?'), model_client=alternate)
                self.assertEqual(explained['response']['source'], 'model')
                self.assertEqual(explained['response']['reason'], 'student_follow_up')
                self.assertEqual(explained['response']['message'], alternate.message)
                self.assertEqual(explained['state']['hint_count'], 1)

    def test_linked_practice_and_assessment_completion_require_submitted_work(self):
        for mode in ('practice', 'independent', 'review'):
            for intent in ('hint', 'more_help', 'answer'):
                with self.subTest(mode=mode, intent=intent):
                    context = {'mode': mode} if mode == 'practice' else None
                    problem = dict(PROBLEM, target_text='3x=12', attempt_mode=mode, learning_context=context)
                    model = Model('정답은 x=4예요. 양변을 3으로 나누면 돼요.')
                    payload = request(intent, 'x=12/3')
                    result = run_turn(problem, {}, [], payload, model_client=model)
                    help_delivered = intent == 'answer'
                    self.assertEqual(result['response']['action'], 'answer' if help_delivered else 'request_attempt')
                    self.assertFalse(result['state']['solved'] or result['state']['independent_verified'])
                    self.assertEqual(result['state']['assisted'], help_delivered)
                    self.assertEqual(result['state']['attempts'], 0)
                    self.assertEqual(model.calls, 0)
                    events = [{**payload, 'response': result['response'], 'state_after': result['state']}]
                    submitted = run_turn(problem, result['state'], events, request('submit', 'x=12/3'), model_client=model)
                    self.assertTrue(submitted['state']['solved'])
                    self.assertEqual(submitted['state']['attempts'], 1)
                    self.assertEqual(submitted['state']['independent_verified'], mode != 'practice' and not help_delivered)

    def test_first_and_changed_work_questions_get_a_concept_explanation(self):
        problem = dict(PROBLEM, target_text='두 점 (-4,5),(2,-7)을 지나는 직선의 기울기를 구하여라.')
        question = '두 점을 반대 순서로 빼도 왜 되나요?'
        first = dict(request('more_help', '(5-(-7))/(-4-2)'), student_text=question)
        changed = dict(request('more_help', '(-7-5)/(2-(-4))'), student_text=question)
        model, state, events = Model(), {}, []
        for payload, action in ((first, 'scaffold'), (first, 'request_attempt'), (changed, 'scaffold')):
            result = run_turn(problem, state, events, payload, model_client=model)
            state, reply = result['state'], result['response']
            events.append({**payload, 'response': reply, 'state_after': state})
            self.assertEqual(reply['action'], action)
            if action == 'scaffold':
                self.assertEqual(reply['reason'], 'verified_concept_follow_up')
                self.assertIn('나눈 값이 같아요', reply['message'])
                self.assertIn('분자의 값을 분모', reply['message'])
        self.assertEqual(model.calls, 0)
        self.assertEqual(state['hint_count'], 2)
        self.assertFalse(state['answer_revealed'])

    def test_practice_concept_question_after_correct_submission_keeps_the_solved_record(self):
        problem = dict(PROBLEM, target_text='두 점 (-4,5),(2,-7)을 지나는 직선의 기울기를 구하여라.')
        model = Model()
        original = request('submit', '(5-(-7))/(-4-2)', '-2')
        previous = run_turn(problem, {}, [], original, model_client=model)
        self.assertEqual(previous['response']['action'], 'complete')
        events = [{**original, 'response': previous['response'], 'state_after': previous['state']}]
        question = dict(request('more_help'), student_text='두 점을 반대 순서로 빼도 왜 되나요?')
        answered = run_turn(problem, previous['state'], events, question, model_client=model)
        self.assertEqual(answered['response']['reason'], 'verified_concept_follow_up')
        self.assertIn('나눈 값이 같아요', answered['response']['message'])
        self.assertNotIn('정리해 볼까요', answered['response']['message'])
        self.assertTrue(answered['state']['solved'])
        self.assertEqual(answered['state']['learning_status'], 'solved_without_recorded_help')
        self.assertEqual(answered['state']['hint_count'], 1)
        self.assertEqual(model.calls, 0)

    def test_changed_work_question_uses_current_evidence_without_generated_claims(self):
        problem = dict(PROBLEM, target_text='3x+5<=4x-9', attempt_mode='independent')
        model = Model('미지수는 100이에요.')
        original = request('submit', '14<=7x')
        previous = run_turn(problem, {}, [], original, model_client=model)
        events = [{**original, 'response': previous['response'], 'state_after': previous['state']}]
        changed = dict(request('more_help', '5<=x-9'), student_text='왜 같은 항을 빼나요?')
        result = run_turn(problem, previous['state'], events, changed, model_client=model)
        self.assertEqual(result['response']['reason'], 'verified_concept_follow_up')
        self.assertIn('두 식의 차가 그대로', result['response']['message'])
        self.assertEqual(result['response']['verification']['steps'][0]['text'], '5<=x-9')
        self.assertNotIn('100', result['response']['message'])
        self.assertEqual(model.calls, 0)
        self.assertTrue(result['state']['assisted'])
        self.assertFalse(result['state']['answer_revealed'])

        self.assertEqual(result['response']['source'], 'verified_scaffold')
        self.assertEqual(result['state']['hint_count'], 1)

    def test_inequality_help_uses_the_actual_side_and_first_changed_term(self):
        problem = dict(PROBLEM, target_text='0.4x-0.5<0.5x+0.5')
        current = run_turn(problem, {}, [], request('hint', '-1<0.1x'), model_client=Model())
        self.assertEqual(current['response']['action'], 'next_step')
        self.assertIn('오른쪽 문자항의 계수는 양수 1/10', current['response']['message'])

        problem = dict(PROBLEM, target_text='3x+5<=4x-9')
        wrong = run_turn(problem, {}, [], request('hint', '3x+5<=4x-9', '14<=7x', '2<=x'), model_client=Model())
        self.assertEqual(wrong['response']['verification']['first_error_step_id'], 's2')
        self.assertIn('오른쪽의 4x에서 3x를 빼면', wrong['response']['message'])
        self.assertNotIn('14<=x', wrong['response']['message'])

        problem = dict(PROBLEM, target_text='0.3x-1/2*x<=1.2+1/3*x')
        missing_variable = run_turn(problem, {}, [], request('hint', '3/10-1/2*x<=12/10+1/3*x'), model_client=Model())
        self.assertEqual(missing_variable['response']['verification']['first_error_step_id'], 's1')
        self.assertIn('문자도 그대로 남겼는지', missing_variable['response']['message'])

    def test_new_inequality_question_is_answered_after_repeated_scaffold(self):
        problem = dict(PROBLEM, target_text='3x+5<=4x-9', attempt_mode='independent')
        model = Model('양변에서 같은 항을 빼면 대소 관계가 유지돼요. 한쪽의 문자항을 없애는 데 이 성질을 써 볼까요?')
        state, events = {}, []
        for intent in ('submit', 'more_help', 'more_help'):
            payload = request(intent, '3x+5<=4x-9', '14<=7x')
            result = run_turn(problem, state, events, payload, model_client=model)
            state = result['state']
            events.append({**payload, 'response': result['response']})
        self.assertEqual(result['response']['action'], 'request_attempt')
        count = state['hint_count']
        payload['student_text'] = '왜 왼쪽 문자항을 빼나요?'
        answered = run_turn(problem, state, events, payload, model_client=model)
        self.assertEqual(answered['response']['reason'], 'verified_concept_follow_up')
        self.assertIn('두 식의 차가 그대로', answered['response']['message'])
        self.assertEqual(answered['response']['verification']['first_error_step_id'], 's2')
        self.assertEqual(answered['state']['hint_count'], count + 1)
        self.assertTrue(answered['state']['assisted'])
        self.assertFalse(answered['state']['independent_verified'])
        model.message = '그렇게 계산하면 x≥14예요.'
        guarded = run_turn(problem, state, events, payload, model_client=model)['response']
        self.assertEqual(guarded['source'], 'verified_scaffold')
        self.assertNotIn('x≥14', guarded['message'])
        self.assertEqual(model.calls, 0)

    def test_products_and_division_use_exact_values_and_current_work_for_help(self):
        cases = (
            ('(-3/5)*(-10/9)', '7102035', ('-2/3',), ('2/3',), '약분'),
            ('(-3/4)÷(1/2)*(-2)', '7102042', ('(-3/8)*(-2)',), ('(-3/2)*(-2)', '3'), '역수'),
            ('8÷2*3', '7102042', ('4/3',), ('4*3', '12'), '왼쪽'),
            (r'\frac{3}{4}\div\frac{1}{2}', '7102042', ('3/8',), ('3/2',), '역수'),
        )
        for text, code, wrong_lines, correct_lines, hint in cases:
            with self.subTest(text=text):
                p = dict(PROBLEM, target_text=text)
                model = Model()
                first = run_turn(p, {}, [], request('hint'), model_client=model)
                self.assertEqual(first['response']['target_analysis']['arithmetic_type_code'], code)
                self.assertIn(hint, first['response']['message'])
                wrong = run_turn(p, first['state'], [], request('submit', *wrong_lines), model_client=model)
                self.assertEqual(wrong['response']['verification']['first_error_step_id'], 's1')
                more = run_turn(p, wrong['state'], [], request('more_help'), model_client=model)
                self.assertNotEqual(more['response']['message'], first['response']['message'])
                fixed = run_turn(p, more['state'], [], request('submit', *correct_lines), model_client=model)
                self.assertTrue(fixed['state']['solved'] and fixed['state']['assisted'])
                self.assertEqual(model.calls, 0)
        mixed = run_turn(dict(PROBLEM, target_text='2*3+1'), {}, [], request('submit', '6+1', '7'), model_client=Model())
        self.assertTrue(mixed['state']['solved'])
        for text in ('3÷0', '1/(2-2)', '(-2)^3', '2**3', '1 2*3'):
            self.assertEqual(analyze_target(text)['status'], 'open_problem', text)

    def test_additional_help_without_work_advances_using_the_problem(self):
        cases = (
            ("어떤 수에 6을 더한 값은 그 수의 2배보다 5만큼 작다. 어떤 수를 구하세요.", r"6|2|5", r"x\s*=\s*11"),
            ("연속한 두 짝수의 합이 58일 때, 두 수 중 큰 수를 구하여라.", r"2|58", r"\b30\b"),
            ("(+18)+(-9)", r"18|9", r"답은\s*9"),
            ("3/8+(-1/8)", r"8|3", r"1\s*/\s*4|0\.25"),
            ("(4x+5)+(2x-6)을 간단히 하세요.", r"4|5|2|6", r"6x\s*-\s*1"),
            ("6-(2-5)+□=7", r"6|2|5|7|9", r"(?:x|□)\s*=\s*-2"),
            ("어떤 수에 3을 더해야 할 것을 잘못하여 빼었더니 5가 되었다. 바르게 계산한 값을 구하여라.", r"3|5", r"\b11\b"),
        )
        for text, given_number, final_answer in cases:
            with self.subTest(text=text):
                problem = dict(PROBLEM, source_text=text, target_text=text)
                model = Model()
                first = run_turn(problem, {}, [], request("hint"), model_client=model)
                events = [{**request("hint"), "response": first["response"], "state_after": first["state"]}]
                more = run_turn(problem, first["state"], events, request("more_help"), model_client=model)
                reply, state = more["response"], more["state"]
                self.assertEqual(reply["action"], "scaffold")
                self.assertNotEqual(reply["message"], first["response"]["message"])
                self.assertRegex(reply["message"], given_number)
                self.assertNotRegex(reply["message"], final_answer)
                self.assertEqual(state["attempts"], 0)
                self.assertEqual(state["hint_count"], 2)
                self.assertTrue(state["assisted"])
                self.assertFalse(state["answer_revealed"])

    def test_repeated_help_waits_for_work_after_one_verified_follow_up(self):
        model, events = Model(), []
        first = run_turn(PROBLEM, {}, events, request("hint"), model_client=model)
        self.assertEqual(first["response"]["message"], model.message)
        self.assertEqual(first["state"]["hint_count"], 1)
        self.assertEqual(model.calls, 1)
        events.append({**request("hint"), "response": first["response"]})
        scaffold = run_turn(PROBLEM, first["state"], events, request("more_help"), model_client=model)
        self.assertEqual(scaffold["response"]["source"], "verified_scaffold")
        self.assertEqual(scaffold["state"]["hint_count"], 2)
        events.append({**request("more_help"), "response": scaffold["response"]})
        state = scaffold["state"]
        for _ in range(2):
            follow_up = run_turn(PROBLEM, state, events, request("more_help"), model_client=model)
            response, state = follow_up["response"], follow_up["state"]
            self.assertEqual(response["action"], "request_attempt")
            self.assertNotIn(model.message, response["message"])
            self.assertEqual(state["hint_count"], 2)
            self.assertEqual(state["attempts"], 0)
            self.assertEqual(model.calls, 1)
            events.append({**request("more_help"), "response": response})

    def test_more_help_for_wrong_word_setup_stops_repeating_after_a_scaffold(self):
        text = "어떤 수에 6을 더한 값은 그 수의 2배보다 5만큼 작다. 어떤 수를 구하세요."
        problem = dict(PROBLEM, source_text=text, target_text=text)
        model, events, state = Model("‘보다’ 앞의 값이 기준이에요. 기준보다 작아지려면 더할까요, 뺄까요?"), [], {}

        def turn(intent, *lines, student_text=""):
            nonlocal state
            payload = request(intent, *lines)
            payload["student_text"] = student_text
            result = run_turn(problem, state, events, payload, model_client=model)
            state = result["state"]
            events.append({**payload, "response": result["response"], "state_after": state})
            return result["response"]

        wrong = turn("submit", "y+6=2y+5")
        scaffold = turn("more_help")
        self.assertEqual(scaffold["action"], "scaffold")
        self.assertNotEqual(wrong["message"], scaffold["message"])
        self.assertEqual(scaffold["verification"]["first_error_step_id"], "s1")
        prior_count = state["hint_count"]
        prompt = turn("more_help")
        self.assertEqual(prompt["action"], "request_attempt")
        self.assertNotEqual(prompt["message"], scaffold["message"])
        self.assertEqual(state["hint_count"], prior_count)
        question = "어느 값에서 5를 빼야 할지 모르겠어요."
        follow_up = turn("more_help", student_text=question)
        self.assertEqual(follow_up["action"], "scaffold")
        self.assertEqual(follow_up['reason'], 'verified_concept_follow_up')
        self.assertIn('2y에서 5만큼 뺀 값', follow_up['message'])
        self.assertEqual(model.calls, 0)
        self.assertEqual(state["hint_count"], prior_count + 1)
        fixed = turn("submit", "y+6=2y-5", "y=11")
        self.assertEqual(fixed["action"], "complete")
        self.assertTrue(state["solved"] and state["assisted"])
        self.assertFalse(state["independent_verified"])
        self.assertEqual(state["attempts"], 2)

    def test_integer_arithmetic_checks_each_number_and_uses_sign_hints(self):
        problem = dict(PROBLEM, target_text="다음을 계산하여라. (-8)-(-3)")
        model = Model()
        wrong = run_turn(problem, {}, [], request("hint", "-8-3=-11", "-5"), model_client=model)
        check = wrong["response"]["verification"]
        self.assertEqual(check["first_error_step_id"], "s1")
        self.assertIn("빼는 수의 부호", wrong["response"]["message"])
        self.assertFalse(wrong["state"]["solved"])
        partial = run_turn(problem, {}, [], request("submit", "-8+3"), model_client=model)
        self.assertEqual(partial["response"]["verification"]["completion"], "incomplete")
        retry = run_turn(problem, wrong["state"], [], request("submit", "(-8)-(-3)=-8+3=-5"), model_client=model)
        self.assertTrue(retry["state"]["solved"] and retry["state"]["assisted"])
        solution = run_turn(problem, {}, [], request("answer"), model_client=model)
        self.assertIn("-5", solution["response"]["message"])
        self.assertTrue(solution["state"]["answer_revealed"])
        addition = dict(PROBLEM, target_text="(+18)+(-9)")
        hint = run_turn(addition, {}, [], request("hint"), model_client=model)
        self.assertIn("절댓값의 차", hint["response"]["message"])
        self.assertTrue(run_turn(addition, {}, [], request("submit", "+9"), model_client=model)["state"]["solved"])
        parenthesized = dict(PROBLEM, target_text="다음을 계산해 보세요. (1)+(2)")
        self.assertTrue(run_turn(parenthesized, {}, [], request("submit", "3"), model_client=model)["state"]["solved"])
        self.assertEqual(model.calls, 0)

    def test_rational_arithmetic_checks_exact_values_and_stops_at_first_wrong_line(self):
        problem = dict(PROBLEM, target_text='3/8+(-1/8)')
        model = Model()
        hint = run_turn(problem, {}, [], request('hint'), model_client=model)
        self.assertIn('통분', hint['response']['message'])
        self.assertNotIn('1/4', hint['response']['message'])
        wrong = run_turn(problem, {}, [], request('submit', '(3-1)/8', '4/8', '0.25'), model_client=model)
        self.assertEqual(wrong['response']['verification']['first_error_step_id'], 's2')
        self.assertFalse(wrong['state']['solved'])
        for answer in ('0.25', '1/4', '2/8'):
            with self.subTest(answer=answer):
                retry = run_turn(problem, {}, [], request('submit', f'(3-1)/8={answer}'), model_client=model)
                self.assertTrue(retry['state']['solved'])
        decimal = dict(PROBLEM, target_text='0.1+0.2')
        self.assertTrue(run_turn(decimal, {}, [], request('submit', '0.3'), model_client=model)['state']['solved'])
        self.assertFalse(run_turn(decimal, {}, [], request('submit', '0.30000000000000004'), model_client=model)['state']['solved'])
        self.assertEqual(model.calls, 0)

    def test_numbered_rational_calculations_keep_each_confirmed_target(self):
        text = r'다음을 계산하여라. ⑴ $ (+5)-[-6.3] $ ⑵ $ \frac{2}{5}-\frac{2}{3}+1-\frac{5}{6} $'
        parsed = analyze_target(text)
        self.assertEqual(parsed['status'], 'open_problem')
        self.assertEqual([analyze_target(item['question_text'])['arithmetic_type_code']
                          for item in parsed['question_items']], ['7102023', '7102030'])
        for mixed in ('1/2+3*2-4', '1÷2+3-4'):
            with self.subTest(mixed=mixed):
                self.assertEqual(analyze_target(mixed)['status'], 'rational_arithmetic')
        for outside_scope in ('1/0+2', '1 2+3/4', '2÷1/3+4', '1+2/(3-3)'):
            with self.subTest(outside_scope=outside_scope):
                self.assertEqual(analyze_target(outside_scope)['status'], 'open_problem')

    def test_consecutive_sum_checks_offsets_and_the_requested_answer(self):
        two = dict(PROBLEM, target_text="연속한 두 짝수의 합이 58일 때, 두 수 중 큰 수를 구하여라.")
        three = dict(PROBLEM, target_text="연속하는 세 짝수의 합이 84일 때, 이 세 짝수를 구하여라.")
        model = Model()
        cases = (
            (two, ("30",), "word_setup_required", False),
            (two, ("x+(x+1)=58", "30"), "word_setup_gap", False),
            (two, ("x+(x+2)=56",), "word_setup_total", False),
            (two, ("x+(x+2)=58", "x=28"), "word_answer_required", False),
            (two, ("x+(x+2)=58", "28"), "word_answer_mismatch", False),
            (two, ("x+(x+2)=58", "x=32", "30"), "observed_error", False),
            (two, ("x+(x+2)=58", "x=28", "답: 30"), "word_answer_verified", True),
            (two, ("58=(y-2)+y", "y=30"), "verified_observed_steps", True),
            (three, ("x+(x+1)+(x+5)=84", "26, 28, 30"), "word_setup_gap", False),
            (three, ("(m-2)+m+(m+2)=84", "m=28", "30,26,28"), "word_answer_verified", True),
        )
        for problem, lines, reason, solved in cases:
            with self.subTest(lines=lines):
                out = run_turn(problem, {}, [], request("submit", *lines), model_client=model)
                self.assertEqual(out["response"]["verification"]["reason_code"], reason)
                self.assertEqual(out["state"]["solved"], solved)
        new_problem = dict(PROBLEM, target_text="연속하는 두 자연수의 합은 21이다. 이때 두 자연수 중 큰 수를 구하세요.")
        out = run_turn(new_problem, {}, [], request("submit", "(n-1)+n=21", "n=11"), model_client=model)
        self.assertTrue(out["state"]["solved"])
        negative = dict(PROBLEM, target_text="연속한 두 홀수의 합이 −8일 때 이 두 홀수를 구하여라.")
        out = run_turn(negative, {}, [], request("submit", "x+(x+2)=-8", "-5, -3"), model_client=model)
        self.assertTrue(out["state"]["solved"])
        hint = run_turn(two, {}, [], request("hint"), model_client=model)
        self.assertIn("짝수 사이의 간격", hint["response"]["message"])
        self.assertNotIn("30", hint["response"]["message"])
        answer = run_turn(two, {}, [], request("answer"), model_client=model)
        self.assertIn("묻는 답은 30", answer["response"]["message"])
        self.assertTrue(answer["state"]["answer_revealed"])
        self.assertEqual(model.calls, 0)

    def test_word_problem_checks_new_numbers_and_accepts_equivalent_setups(self):
        problem = dict(PROBLEM, target_text="어떤 수에 6을 더한 값은 그 수의 2배보다 5만큼 작다. 어떤 수를 구하세요.")
        model = Model()
        hint = run_turn(problem, {}, [], request("hint"), model_client=model)
        self.assertIn("비교 기준", hint["response"]["message"])
        self.assertNotIn("=", hint["response"]["message"])
        self.assertTrue(hint["state"]["assisted"])
        for setup, final in (("n+6=2n-5", "n=11"), ("2n=n+11", "n=11"), ("2m-(m+6)=5", "m=11")):
            with self.subTest(setup=setup):
                out = run_turn(problem, {}, [], request("submit", setup, final), model_client=model)
                self.assertTrue(out["state"]["solved"])
        for first, reason in (("n=11", "word_setup_required"), ("3n=33", "word_setup_mismatch"),
                              ("n+6=2n+5", "word_setup_mismatch"), ("n+=2n-5", "word_setup_unreadable")):
            with self.subTest(first=first):
                out = run_turn(problem, {}, [], request("submit", first, "n=11"), model_client=model)
                self.assertEqual(out["response"]["verification"]["reason_code"], reason)
                self.assertFalse(out["state"]["solved"])
        self.assertEqual(model.calls, 0)

    def test_first_hint_has_no_student_attempt_and_keeps_input_unchanged(self):
        state, model = initial_state(), Model()
        before = deepcopy((PROBLEM, state))
        result = run_turn(PROBLEM, state, [], request("hint"), model_client=model)
        self.assertEqual(result["response"]["action"], "first_hint")
        self.assertEqual(result["state"]["attempts"], 0)
        self.assertTrue(result["state"]["assisted"])
        self.assertEqual(result["state"]["hint_count"], 1)
        self.assertEqual((PROBLEM, state), before)
        self.assertNotIn("verified_solution", model.context)

    def test_verified_error_and_corrected_work_preserve_assistance(self):
        submitted = run_turn(PROBLEM, initial_state(), [], request("submit", "2x+2=3x-3"), model_client=Model())
        self.assertEqual(submitted["response"]["action"], "retry")
        self.assertFalse(submitted["state"]["assisted"])
        wrong = run_turn(PROBLEM, submitted["state"], [], request("hint", "2x+2=3x-3"), model_client=Model())
        self.assertTrue(wrong["state"]["assisted"])
        self.assertEqual(wrong["response"]["verification"]["judgement"], "incorrect")
        self.assertEqual(wrong["response"]["evidence"]["target_side"], "lhs")
        corrected = run_turn(PROBLEM, wrong["state"], [], request("submit", "2x+4=3x-3", "x=7"), model_client=Model())
        self.assertEqual(corrected["response"]["action"], "complete")
        self.assertEqual(corrected["state"]["attempts"], 2)
        self.assertEqual(corrected["state"]["learning_status"], "solved_with_help")
        self.assertFalse(corrected["state"]["independent_verified"])
        self.assertTrue(corrected["state"]["needs_independent_check"])

    def test_last_right_answer_does_not_remove_active_wrong_step(self):
        result = run_turn(PROBLEM, initial_state(), [], request("submit", "2x+2=3x-3", "x=7"), model_client=Model())
        self.assertEqual(result["response"]["verification"]["judgement"], "incorrect")
        self.assertFalse(result["state"]["solved"])

    def test_constant_removal_hint_uses_verified_direction_without_a_model(self):
        cases = (
            ("(x-6)+(x-6)+(x-6)=18", ("(x-6)+(x-6)+(x-6)=18", "3x-18=18", "3x=38", "x=12"),
             "s3", "양변에 각각 18만큼 더해야", "오른쪽은 18 + 18"),
            ("14=2x+4", ("16=2x",), "s1", "양변에서 각각 4만큼 빼야", "왼쪽은 14 - 4"),
        )
        for equation, lines, error_step, direction, calculation in cases:
            with self.subTest(equation=equation):
                problem = dict(PROBLEM, target_text=equation)
                model = Model("3x - 18 = 18에서 18을 양변에서 빼면 어떻게 되나요?")
                wrong = run_turn(problem, initial_state(), [], request("hint", *lines), model_client=model)
                self.assertEqual(wrong["response"]["verification"]["first_error_step_id"], error_step)
                self.assertIn(direction, wrong["response"]["message"])
                self.assertNotIn(calculation, wrong["response"]["message"])
                extra = run_turn(problem, wrong["state"], [], request("more_help"), model_client=model)
                self.assertIn(calculation, extra["response"]["message"])
                self.assertEqual(extra["state"]["hint_count"], 2)
                self.assertTrue(extra["state"]["assisted"])
                self.assertFalse(extra["state"]["answer_revealed"])
                self.assertEqual(model.calls, 0)

    def test_fraction_first_hint_uses_the_sign_of_the_visible_constant(self):
        for equation, operation in (
            ("(3/2)*x-4=5", "양변에 각각 4만큼 더해야"),
            ("5=(3/2)*x+4", "양변에서 각각 4만큼 빼야"),
        ):
            with self.subTest(equation=equation):
                model = Model("양변에서 4를 빼세요.")
                result = run_turn(dict(PROBLEM, target_text=equation), {}, [], request("hint"), model_client=model)
                self.assertEqual(result["response"]["action"], "first_hint")
                self.assertEqual(result["response"]["source"], "verified_first_hint")
                self.assertIn(operation, result["response"]["message"])
                self.assertEqual(result["state"]["hint_count"], 1)
                self.assertFalse(result["state"]["answer_revealed"])
                self.assertEqual(model.calls, 0)

    def test_grouped_fraction_first_hint_uses_the_verified_next_action_without_a_model(self):
        problem = dict(PROBLEM, target_text="x+(x+x/2)/2=6x-4")
        model = Model("17분의 16을 먼저 대입해 볼까요?")
        result = run_turn(problem, {}, [], request("hint"), model_client=model)
        self.assertEqual(result["response"]["action"], "first_hint")
        self.assertEqual(result["response"]["source"], "verified_first_hint")
        self.assertIn("분모를 없애려면", result["response"]["message"])
        self.assertEqual(result["response"]["guidance"], {"kind": "hint", "next_hint_intent": "more_help"})
        self.assertEqual(result["state"]["hint_count"], 1)
        self.assertFalse(result["state"]["answer_revealed"])
        self.assertEqual(model.calls, 0)

    def test_confirmed_photo_equation_reuses_verified_explanation_on_answer_request(self):
        target = "08 다음 방정식을 풀어라.\nx+(x+x/2)/2=6x-4"
        problem = dict(PROBLEM, input_kind="photo", source_text=target, target_text=target)
        model = Model()
        result = run_turn(problem, {}, [], request("answer"), model_client=model)
        self.assertEqual(result["response"]["source"], "verified_answer")
        self.assertEqual(result["response"]["action"], "answer")
        self.assertIsNone(result["response"]["guidance"]["kind"])
        self.assertTrue(result["state"]["answer_revealed"])
        self.assertEqual(model.calls, 0)

    def test_distribution_error_gets_verified_hint_and_additional_help(self):
        cases = (
            (PROBLEM["target_text"], "2x+2=3x-3", "왼쪽", "(2) × (2)"),
            ("2(x+2)=-3(x-1)", "2x+4=-3x-3", "오른쪽", "(-3) × (-1)"),
        )
        for equation, line, side, operation in cases:
            with self.subTest(equation=equation):
                problem, model = dict(PROBLEM, target_text=equation), Model("전개하면 2x+2가 맞아요.")
                wrong = run_turn(problem, {}, [], request("hint", line), model_client=model)
                extra = run_turn(problem, wrong["state"], [], request("more_help"), model_client=model)
                self.assertEqual(wrong["response"]["verification"]["first_error_step_id"], "s1")
                self.assertEqual(wrong["response"]["source"], "verified_error_hint")
                self.assertIn(side, wrong["response"]["message"])
                self.assertNotIn(operation, wrong["response"]["message"])
                self.assertIn(operation, extra["response"]["message"])
                self.assertEqual(extra["state"]["hint_count"], 2)
                self.assertFalse(extra["state"]["answer_revealed"])
                self.assertEqual(model.calls, 0)

    def test_verified_division_hint_quotes_the_wrong_student_line_and_keeps_the_next_step(self):
        model = Model("x=9가 정답입니다.")
        result = run_turn(dict(PROBLEM, target_text="3x=12"), {}, [], request("hint", "x=9"), model_client=model)
        self.assertEqual(result["response"]["source"], "verified_error_hint")
        self.assertEqual(result["response"]["verification"]["judgement"], "incorrect")
        self.assertIn("적은 식 ‘x=9’", result["response"]["message"])
        self.assertIn("나눌 수는 3", result["response"]["message"])
        self.assertNotIn("x=4", result["response"]["message"])
        self.assertFalse(result["state"]["answer_revealed"])
        self.assertEqual(model.calls, 0)

    def test_correct_prefix_gets_confirmation_without_an_automatic_hint(self):
        result = run_turn(PROBLEM, initial_state(), [], request("submit", "2x+4=3x-3"), model_client=Model())
        self.assertEqual(result["response"]["action"], "work_confirmation")
        self.assertEqual(result["response"]["verification"]["judgement"], "correct")
        self.assertFalse(result["state"]["solved"])

    def test_corrected_prefix_does_not_repeat_historical_error(self):
        wrong = run_turn(PROBLEM, initial_state(), [], request("submit", "2x+2=3x-3"), model_client=Model())
        events = [{"student_text": "", "response": wrong["response"]}]
        model = Model("지금은 맞지만 좌변 2x+2라고 쓴 부분은 틀렸습니다. 다시 계산해 주세요.")
        corrected = run_turn(PROBLEM, wrong["state"], events, request("submit", "2x+4=3x-3"), model_client=model)
        self.assertEqual(corrected["response"]["action"], "work_confirmation")
        self.assertEqual(corrected["response"]["verification"]["judgement"], "correct")
        self.assertNotIn("틀렸", corrected["response"]["message"])
        self.assertNotIn("2x+2", corrected["response"]["message"])
        self.assertEqual(corrected["response"]["message"], "여기까지 맞아요. 풀이를 이어가 보세요.")
        self.assertEqual(corrected["response"]["source"], "policy")
        self.assertEqual(model.calls, 0)

    def test_verified_progress_confirms_without_another_automatic_hint(self):
        first = run_turn(PROBLEM, initial_state(), [], request("hint"), model_client=Model())
        repeated = Model(first["response"]["message"].replace(" ", "  "))
        result = run_turn(PROBLEM, first["state"], [{"response": first["response"]}],
                          request("submit", "2x+4=3x-3"), model_client=repeated)
        self.assertEqual(result["response"]["source"], "policy")
        self.assertEqual(result["response"]["message"], "여기까지 맞아요. 풀이를 이어가 보세요.")
        self.assertNotIn("x=7", result["response"]["message"])
        self.assertEqual(result["response"]["verification"]["judgement"], "correct")
        self.assertEqual(repeated.calls, 0)

    def test_more_help_shows_one_verified_step_without_calling_model_or_final_answer(self):
        prefix = run_turn(PROBLEM, initial_state(), [], request("submit", "2x+4=3x-3"), model_client=Model())
        model = Model()
        result = run_turn(PROBLEM, prefix["state"], [], request("more_help"), model_client=model)
        self.assertEqual(result["response"]["source"], "verified_scaffold")
        self.assertIn("4=x-3", result["response"]["message"])
        self.assertNotIn("x=7", result["response"]["message"])
        self.assertEqual(model.calls, 0)
        self.assertTrue(result["state"]["assisted"])
        self.assertEqual(result["state"]["hint_count"], prefix["state"]["hint_count"] + 1)
        self.assertEqual(result["state"]["help_level"], 2)
        self.assertEqual(result["state"]["attempts"], prefix["state"]["attempts"])

    def test_new_freeform_submission_does_not_reverify_old_completed_steps(self):
        previous = run_turn(PROBLEM, initial_state(), [], request("submit", "x=7"), model_client=Model())
        body = request("submit")
        body["student_text"] = "모르겠어요."
        result = run_turn(PROBLEM, previous["state"], [], body, model_client=Model())
        self.assertEqual(result["response"]["action"], "scaffold")
        self.assertFalse(result["state"]["solved"])
        self.assertEqual(result["state"]["last_steps"], [])
        self.assertEqual(result["state"]["attempts"], 1)

    def test_uncertain_line_requests_confirmation_without_model_call(self):
        model, body = Model(), request("submit", "x?7")
        body["steps"][0]["state"] = "uncertain"
        result = run_turn(PROBLEM, initial_state(), [], body, model_client=model)
        self.assertEqual(result["response"]["action"], "ask_confirmation")
        self.assertEqual(result["response"]["verification"]["judgement"], "undetermined")
        self.assertEqual(model.calls, 0)

    def test_confirmed_first_error_precedes_later_uncertain_line(self):
        body = request("submit", "2x=20", "x=10")
        body["steps"][1]["state"] = "uncertain"
        result = run_turn(PROBLEM, initial_state(), [], body, model_client=Model())
        response = result["response"]
        self.assertEqual(response["action"], "retry")
        self.assertFalse(result["state"]["assisted"])
        self.assertEqual(response["verification"]["first_error_step_id"], "s1")
        self.assertEqual(response["verification"]["earliest_unresolved_step_id"], "s2")
        self.assertFalse(result["state"]["solved"])

    def test_independent_word_problem_recovers_after_input_checks(self):
        problem = dict(PROBLEM, attempt_mode="independent",
                       target_text="어떤 수에 5를 더하고 2배 한 값은 어떤 수의 4배보다 6만큼 작다고 한다. 어떤 수를 구하여라.")
        correct = ("(x+5)*2=4x-6", "2x+10=4x-6", "16=2x", "8=x")
        unreadable = request("submit", "(x+5)2=4x-6", *correct[1:])
        different_case = request("submit", correct[0], *(line.replace("x", "X") for line in correct[1:]))
        uncertain = request("submit", "□로 읽은 줄", *correct)
        uncertain["steps"][0]["state"] = "uncertain"
        for body, line, reason in (
            (unreadable, "1번째 줄", "곱셈"),
            (different_case, "2번째 줄", "대소문자"),
            (uncertain, "1번째 줄", "지운 줄"),
        ):
            with self.subTest(reason=reason):
                model = Model()
                blocked = run_turn(problem, initial_state(), [], body, model_client=model)
                self.assertIn(line, blocked["response"]["message"])
                self.assertIn(reason, blocked["response"]["message"])
                self.assertEqual(blocked["response"]["verification"]["judgement"], "undetermined")
                self.assertFalse(blocked["state"]["independent_verified"])
                fixed = request("submit", *correct)
                if body is uncertain:
                    fixed = deepcopy(uncertain)
                    fixed["steps"][0]["state"] = "deleted"
                result = run_turn(problem, blocked["state"], [], fixed, model_client=model)
                self.assertTrue(result["state"]["independent_verified"])
                self.assertFalse(result["state"]["assisted"])
                self.assertEqual(result["state"]["hint_count"], 0)
                self.assertEqual(model.calls, 0)
        incorrect = run_turn(problem, initial_state(), [], request("submit", *correct[:3], "9=x"), model_client=Model())
        self.assertEqual(incorrect["response"]["verification"]["first_error_step_id"], "s4")
        self.assertEqual(incorrect["response"]["verification"]["judgement"], "incorrect")

    def test_unsupported_problem_still_allows_guidance_without_tool_proof(self):
        problem = dict(PROBLEM, target_text="(4x^3+5)+(2x^2-6)을 간단히 하세요.")
        model = Model()
        result = run_turn(problem, initial_state(), [], request("hint"), model_client=model)
        self.assertEqual(result["response"]["action"], "first_hint")
        self.assertFalse(result["response"]["tool_supported"])
        self.assertEqual(result["response"]["verification"]["judgement"], "undetermined")
        self.assertNotIn("invalid_syntax", json.dumps(model.context))

    def test_expression_marks_first_error_checks_completion_and_requests_clarification(self):
        problem = dict(PROBLEM, target_text="(4x+5)+(2x-6)을 간단히 하세요.")
        model = Model()
        wrong = run_turn(problem, {}, [], request("hint", "6x+1", "6x-1"), model_client=model)
        result = wrong["response"]["verification"]
        self.assertEqual(result["first_error_step_id"], "s1")
        self.assertEqual(result["judgement"], "incorrect")
        self.assertIn("상수항", wrong["response"]["message"])
        self.assertFalse(wrong["state"]["solved"])

        valid = run_turn(problem, wrong["state"], [], request("submit", "4x+5+2x-6"), model_client=model)
        self.assertEqual(valid["response"]["verification"]["completion"], "incomplete")
        solved = run_turn(problem, valid["state"], [], request("submit", "4x+5+2x-6=6x-1"), model_client=model)
        self.assertTrue(solved["state"]["solved"])
        self.assertEqual(solved["response"]["target_analysis"]["status"], "linear_expression")

        uncertain = run_turn(problem, {}, [], request("submit", "6x+?"), model_client=model)
        self.assertEqual(uncertain["response"]["action"], "ask_confirmation")
        self.assertEqual(uncertain["response"]["verification"]["judgement"], "undetermined")
        self.assertFalse(uncertain["state"]["solved"])
        self.assertEqual(model.calls, 0)

    def test_numbered_equations_in_one_task_preserve_all_parts(self):
        targets = ("다음 방정식을 풀어라.\n(1) 4/3x-3=x+6\n(2) 1/4x-1/2=-2/5x+2\n(3) 2/3x-1/6=3/2x",
                   "\n".join(("다음 방정식을 풀어라.", r"(1) $\frac{4}{3}x-3=x+6$",
                              r"(2) $\frac{1}{4}x-\frac{1}{2}=-\frac{2}{5}x+2$",
                              r"(3) $\frac{2}{3}x-\frac{1}{6}=\frac{3}{2}x$")))
        for target in targets:
            items = analyze_target(target)["question_items"]
            self.assertEqual([item["label"] for item in items], ["(1)", "(2)", "(3)"])
            self.assertTrue(all("=" in item["question_text"] for item in items))

    def test_distinct_numbered_problems_request_selection_without_calling_a_model(self):
        targets = ("1. 방정식 2x=4를 풀어라.\n2. 방정식 3x=9를 풀어라.\n3. 방정식 5x=15를 풀어라.",)
        for target in targets:
            problem = dict(PROBLEM, source_text=target, target_text=target)
            original = deepcopy(problem)
            for intent in ("hint", "more_help", "submit", "answer"):
                with self.subTest(target=target, intent=intent):
                    model = Model("저는 먼저 1번을 선택하고 양변에 3을 곱해볼게요.")
                    result = run_turn(problem, initial_state(), [], request(intent, "4x-9=3x+18", "x=27",
                        "5x-10=-8x+40", "x=-50/13", "x=-1/5"), model_client=model)
                    self.assertEqual(result["response"]["action"], "select_target")
                    self.assertEqual(result["response"]["reason"], "multiple_subquestions")
                    self.assertEqual(len(result["response"]["target_analysis"]["choices"]), 3)
                    self.assertEqual(model.calls, 0)
                    self.assertEqual(result["state"]["attempts"], 0)
                    self.assertEqual(result["state"]["hint_count"], 0)
                    self.assertFalse(result["state"]["answer_revealed"])
            self.assertEqual(problem, original)

    def test_selected_fraction_equations_complete_without_repeating_the_first_hint(self):
        cases = ((r"\frac{4}{3}x-3=x+6", ("4x-9=3x+18", "x=27")),
                 (r"\frac{2}{3}x-\frac{1}{6}=\frac{3}{2}x", ("4x-1=9x", "x=-1/5")))
        for target, lines in cases:
            with self.subTest(target=target):
                problem, model = dict(PROBLEM, target_text=target), Model("저는 1번을 선택하고 양변에 3을 곱해볼게요.")
                original = deepcopy(problem)
                result = run_turn(problem, initial_state(), [], request("submit", *lines), model_client=model)
                self.assertTrue(result["response"]["tool_supported"])
                self.assertEqual(result["response"]["action"], "complete")
                self.assertEqual(model.calls, 0)
                self.assertEqual(problem, original)

    def test_selected_second_fraction_equation_reports_the_actual_sign_error(self):
        problem = dict(PROBLEM, target_text=r"\frac{1}{4}x-\frac{1}{2}=-\frac{2}{5}x+2", attempt_mode="independent")
        model = Model()
        result = run_turn(problem, initial_state(), [], request("submit", "5x-10=-8x+40", "x=-50/13"), model_client=model)
        self.assertTrue(result["response"]["tool_supported"])
        self.assertEqual(result["response"]["verification"]["judgement"], "incorrect")
        self.assertEqual(result["response"]["verification"]["first_error_step_id"], "s2")
        self.assertEqual(model.calls, 0)

    def test_confirmed_unsupported_work_is_recorded_without_using_a_model(self):
        model = Model()
        result = run_turn(PROBLEM, initial_state(), [], request("submit", "양변에서 같은 수를 뺐어요."), model_client=model)
        self.assertEqual(result["response"]["action"], "undetermined")
        self.assertEqual(result["response"]["verification"]["reason_code"], "unsupported_observation")
        self.assertFalse(result["response"]["tool_supported"])
        self.assertEqual(model.calls, 0)

    def test_variable_denominator_explains_pending_verdict_for_plain_and_ocr_targets(self):
        ocr = "\n".join((r"방정식 \(\frac{1}{2-\frac{1}{x}}=\frac{2}{3}\)를 풀면?",
                         r"① \(x=1\)", r"② \(x=2\)"))
        for target in ("1/(2-1/x)=2/3", ocr):
            for answer in ("x=2", "x=-2"):
                with self.subTest(target=target, answer=answer):
                    problem = dict(PROBLEM, source_text=ocr, target_text=target)
                    model = Model()
                    work = request("submit", "x/(2x-1)=2/3", "3x=4x-2", answer)
                    result = run_turn(problem, initial_state(), [], work, model_client=model)
                    response, state = result["response"], result["state"]
                    self.assertEqual(response["action"], "undetermined")
                    self.assertEqual(response["verification"]["judgement"], "undetermined")
                    self.assertEqual(response["verification"]["reason_code"], "variable_denominator")
                    self.assertIn("분모에 문자가 있어", response["message"])
                    self.assertEqual(model.calls, 0)
                    self.assertEqual(state["last_steps"], work["steps"])
                    self.assertEqual(state["attempts"], 1)
                    self.assertEqual(state["hint_count"], 0)
                    self.assertFalse(state["solved"])
                    help_result = run_turn(problem, state, [], request("more_help"), model_client=model)
                    self.assertEqual(help_result["response"]["action"], "scaffold")
                    self.assertEqual(model.calls, 1)

    def test_direct_answer_request_records_exposure_without_solving_for_student(self):
        model = Model("양변을 정리하면 x=7이에요.")
        events = [{"student_text": "모르겠어요", "response": {"message": "어떻게 계산하면 될까요?"}}]
        result = run_turn(PROBLEM, initial_state(), events, request("answer"), model_client=model)
        self.assertEqual(result["response"]["action"], "answer")
        self.assertEqual(model.calls, 0)
        self.assertEqual(result['response']['source'], 'verified_answer')
        self.assertIn('양변은 모두 18', result['response']['message'])
        context = answer_context(PROBLEM, request('answer'), events)
        self.assertEqual(context["verified_solution"], {"variable": "x", "value": "7"})
        self.assertTrue(result["state"]["answer_revealed"])
        self.assertTrue(result["state"]["assisted"])
        self.assertFalse(result["state"]["solved"])
        self.assertFalse(result["state"]["independent_verified"])
        self.assertEqual(result["state"]["attempts"], 0)
        self.assertEqual(context["recent_dialogue"], [])
        self.assertEqual(context["required_output"], "final_answer_first_then_worked_explanation_and_check")

    def test_answer_request_without_displayed_answer_leaves_help_history_intact(self):
        model = Model("정답은 x=7이에요.")

        problem = dict(PROBLEM, target_text="아직 검증하지 못한 수학 문제")
        result = run_turn(problem, initial_state(), [], request("answer"), model_client=model)
        self.assertEqual(model.calls, 1)
        self.assertNotIn("x=7", result["response"]["message"])

        self.assertEqual(result["response"]["action"], "request_attempt")
        self.assertFalse(result["state"]["answer_revealed"])
        self.assertFalse(result["state"]["assisted"])
        self.assertEqual(result["state"]["hint_count"], 0)
        self.assertEqual(result["state"]["max_help_level"], 0)
        self.assertEqual(result["state"]["learning_status"], "in_progress")

    def test_model_failure_keeps_verified_answer_and_follows_up_without_false_help(self):
        model = Model()
        with patch.object(model, "generate", side_effect=TutorModelError("생성 중단")):
            answer = run_turn(PROBLEM, initial_state(), [], request("answer"), model_client=model)
            question = dict(request("more_help"), student_text="왜 분모를 없애려고 5를 곱하나요?")
            follow_up = run_turn(PROBLEM, initial_state(), [], question, model_client=model)

        self.assertEqual(answer["response"]["source"], "verified_answer")
        self.assertIn("x=7", answer["response"]["message"])
        self.assertTrue(answer["state"]["answer_revealed"])
        self.assertEqual(answer["state"]["hint_count"], 0)
        self.assertEqual(follow_up["response"]["reason"], "follow_up_unavailable")
        self.assertEqual(follow_up["response"]["action"], "request_attempt")
        self.assertFalse(follow_up["state"]["assisted"])

    def test_why_expansion_is_useful_explains_the_principle_and_records_help(self):
        model = Model()
        request_data = dict(request('more_help'), student_text='왜 식을 먼저 전개해야 하나요?')
        result = run_turn(PROBLEM, {}, [], request_data, model_client=model)
        self.assertEqual(result['response']['reason'], 'verified_concept_follow_up')
        self.assertIn('분배법칙', result['response']['message'])
        self.assertIn('다른 연산', result['response']['message'])
        self.assertTrue(result['state']['assisted'])
        self.assertEqual(result['state']['hint_count'], 1)
        self.assertEqual(model.calls, 0)

    def test_answer_leak_in_hint_is_replaced_and_recorded(self):
        result = run_turn(PROBLEM, initial_state(), [], request("hint"), model_client=Model("정답은 x=7입니다."))
        self.assertNotIn("x=7", result["response"]["message"])
        self.assertEqual(result["response"]["source"], "guarded_model")
        self.assertFalse(result["state"]["answer_revealed"])

    def test_guarded_first_hint_uses_the_confirmed_problem(self):
        model = Model("2(x+2)를 전개하면 2x+2가 돼요.")
        result = run_turn(PROBLEM, {}, [], request("hint"), model_client=model)
        self.assertEqual(model.calls, 1)
        self.assertEqual(result["response"]["output_guard"], "generated_math_not_verified")
        self.assertIn("괄호 앞의 2", result["response"]["message"])
        self.assertFalse(result["state"]["answer_revealed"])

    def test_guard_recognizes_only_checked_student_equation_quoted_for_review(self):
        inputs = request("hint", "x+4=3x-3")
        quote = "현재 식 `x + 4 = 3x - 3`을 확인해 보세요."
        text = quote + " 왼쪽 괄호 앞의 2를 두 항에 모두 곱해 볼까요?"
        model = Model(text)
        result = run_turn(PROBLEM, {}, [], inputs, model_client=model)
        self.assertEqual(model.calls, 1)
        self.assertEqual(result["response"]["message"], text)
        self.assertEqual(result["response"]["verification"]["judgement"], "incorrect")
        for message, guard in (
            ("현재 식 `x+4=3x-3`이 맞아요.", "generated_math_not_verified"),
            ("현재 식 `x+5=3x-3`을 확인해 보세요.", "generated_math_not_verified"),
            (quote + " 새 식 2x+2=3x-3을 쓰세요.", "generated_math_not_verified"),
            (quote + " 정답은 x=7이에요.", "terminal_answer_removed"),
        ):
            with self.subTest(message=message):
                result = run_turn(PROBLEM, {}, [], inputs, model_client=Model(message))
                self.assertEqual(result["response"]["output_guard"], guard)
                self.assertIn("괄호 앞의 2", result["response"]["message"])
                self.assertFalse(result["state"]["answer_revealed"])

        # 학생이 적은 식이라도 답 형태라면 답 공개 검사에 남긴다.
        model = Model("현재 식 `x=8`을 확인해 보세요.")
        result = run_turn(PROBLEM, {}, [], request("hint", "x=8"), model_client=model)
        self.assertEqual(model.calls, 1)
        self.assertEqual(result["response"]["output_guard"], "terminal_answer_removed")
        self.assertNotIn("x=8", result["response"]["message"])

    def test_correction_problem_continues_from_verified_initial_number(self):
        cases = (
            ("어떤 수에 4를 더해야 할 것을 잘못하여 빼었더니 3이 되었다.", "x-4=3", "x=7", "4만큼 더해서"),
            ("어떤 수에서 4를 빼야 할 것을 잘못하여 더했더니 3이 되었다.", "x+4=3", "x=-1", "4만큼 빼서"),
        )
        for stem, setup, initial, hint in cases:
            with self.subTest(stem=stem):
                problem = dict(PROBLEM, target_text=stem + " 바르게 계산한 답을 구하여라.")
                model = Model()
                result = run_turn(problem, {}, [], request("hint", setup, initial, "3"), model_client=model)
                self.assertEqual(model.calls, 0)
                self.assertIn("처음 수는 맞아요", result["response"]["message"])
                self.assertIn(hint, result["response"]["message"])
                self.assertEqual(result["response"]["verification"]["reason_code"], "word_answer_mismatch")
                self.assertFalse(result["state"]["answer_revealed"])

    def test_latex_reversed_and_prose_answers_are_blocked_without_exposure(self):
        for text in (r"답은 \(x=\frac{7}{1}\)입니다.", "7=x입니다.", "해는 7이에요.", "x의 값은 (7/1)이에요.", "정답=7", "x는 7이에요."):
            with self.subTest(text=text):
                result = run_turn(PROBLEM, initial_state(), [], request("hint"), model_client=Model(text))
                self.assertEqual(result["response"]["output_guard"], "terminal_answer_removed")
                self.assertTrue(result["response"]["answer_exposure_blocked"])
                self.assertFalse(result["state"]["answer_revealed"])

    def test_hint_can_refer_to_a_condition_in_the_confirmed_problem(self):
        text = '그래프에서 세로축 한 칸은 2 cm예요. x=3일 때 점이 원점보다 4칸 높아요. 높이를 구하세요.'
        problem = dict(PROBLEM, target_text=text, target_confirmed=True)
        for hint in (
            '한 칸이 2 cm라면 x=3일 때의 4칸은 몇 cm일까요?',
            r'한 칸이 2 cm예요. \(x = 3\)일 때 4칸을 어떻게 환산할까요?',
            'x=3.0일 때의 4칸은 몇 cm일까요?',
        ):
            with self.subTest(hint=hint):
                result = run_turn(problem, {}, [], request('more_help'), model_client=Model(hint))
                self.assertEqual(result['response']['message'], hint)
                self.assertEqual(result['response']['output_verification']['status'], 'not_verified')
                self.assertFalse(result['state']['answer_revealed'])

        missing = dict(problem, target_text='그래프에서 x=3일 때 점은 4칸 위에 있어요. 세로축 눈금은 읽을 수 없어요.')
        hint = '눈금이 빠져 x=3일 때의 정확한 높이를 구할 수 없어요. 세로축의 한 칸은 얼마인가요?'
        result = run_turn(missing, {}, [], request('more_help'), model_client=Model(hint))
        self.assertEqual(result['response']['message'], hint)

    def test_given_condition_does_not_exempt_an_answer_or_a_new_assignment(self):
        text = '세로축 한 칸은 2 cm예요. x=3일 때 점은 4칸 위에 있어요. 높이를 구하세요.'
        problem = dict(PROBLEM, target_text=text, target_confirmed=True)
        quote = 'x=3일 때의 4칸은 몇 cm인가요?'
        for alternate, hint in (
            (problem, quote + ' 정답은 8 cm예요.'),
            (problem, quote + ' y=4예요.'),
            (problem, quote + ' 높이는 8 cm예요.'),
            (problem, quote + ' 높이는 4 cm예요.'),
            (problem, 'x=3일 때 높이는 8 cm인데, 몇 칸인가요?'),
            (problem, 'x=3일 때 높이는 4 cm입니다. 어떤 식을 쓰면 될까요?'),
            (problem, 'x=-3일 때의 4칸은 몇 cm인가요?'),
            (problem, '정답은 x=3일 때의 높이인 4 cm예요.'),
            (problem, 'x=3이에요.'),
            (dict(problem, target_confirmed=False), quote),
            (dict(problem, target_text='높이를 구하세요. ① x=3일 때의 높이', source_text=text), quote),
            (dict(problem, target_text='높이를 구하세요.', condition_extraction={'text': text}), quote),
        ):
            with self.subTest(hint=hint, target=alternate['target_text']):
                result = run_turn(alternate, {}, [], request('more_help'), model_client=Model(hint))
                self.assertEqual(result['response']['output_guard'], 'terminal_answer_removed')
                self.assertFalse(result['state']['answer_revealed'])

    def test_wrong_generated_answer_or_work_is_replaced_by_calculated_answer(self):
        for text in ("정답은 x=8이에요.", "정답은 7이에요. 전개하면 2x+2=3x-3이에요.", "정답은 8이에요.", "정답은 7이에요. 2+2=5예요.", "y는 7이에요."):
            with self.subTest(text=text):
                response = guarded_answer(PROBLEM, text)
                self.assertEqual(response["source"], "verified_answer")
                self.assertIn("x=7", response["message"])
                self.assertFalse(response["output_verification"]["prose_verified"])
                self.assertEqual(response["output_guard"], "generated_answer_replaced")

    def test_observed_false_expansion_in_natural_language_is_not_published(self):
        message = "2(x+2)를 전개하면 2x+2가 되어야 해요. 왼쪽을 다시 확인해 볼까요?"
        result = run_turn(PROBLEM, initial_state(), [], request("hint", "x+4=3x-3"), model_client=Model(message))
        self.assertEqual(result["response"]["output_guard"], "generated_math_not_verified")
        self.assertNotIn("2x+2", result["response"]["message"])
        self.assertIn("왼쪽", result["response"]["message"])
        self.assertEqual(result["response"]["verification"]["judgement"], "incorrect")

    def test_correct_expansion_relation_is_retained_without_claiming_prose_verification(self):
        message = "2(x+2)를 전개하면 2x+4가 돼요. 왼쪽의 상수항을 비교해 볼까요?"
        result = run_turn(PROBLEM, initial_state(), [], request("hint", "x+4=3x-3"), model_client=Model(message))
        self.assertEqual(result["response"]["message"], message)
        self.assertTrue(result["response"]["output_verification"]["expansions_checked"])
        self.assertFalse(result["response"]["output_verification"]["prose_verified"])

    def test_correct_generated_equations_are_checked_without_verifying_all_prose(self):
        text = r"정답은 \(x=\frac{7}{1}\)이에요. 2x+4=3x-3에서 -x=-7을 얻어요."
        response = guarded_answer(PROBLEM, text)
        self.assertEqual(response["message"], text)
        self.assertEqual(response["output_verification"]["status"], "checked")
        self.assertFalse(response["output_verification"]["prose_verified"])

    def test_bold_math_keeps_valid_equations_and_still_blocks_invalid_claims(self):
        for message in ("**2x + 4 = 3x - 3**", "**현재 식**\n**2x+4=3x-3**"):
            result = run_turn(PROBLEM, {}, [], request("hint"), model_client=Model(message))
            self.assertEqual(result["response"]["message"], message)
            self.assertNotIn("output_guard", result["response"])
        for message, guard in (
            ("**2x+2=3x-3**", "generated_math_not_verified"),
            ("**x=7**", "terminal_answer_removed"),
            ("2**3**2=x", "generated_math_not_verified"),
            ("`2x**2=3x-3`", "generated_math_not_verified"),
        ):
            result = run_turn(PROBLEM, {}, [], request("hint"), model_client=Model(message))
            self.assertEqual(result["response"]["output_guard"], guard)

    def test_correct_equations_in_a_list_keep_the_full_answer(self):
        message = "x = 7\n\n1. 양변을 전개해요.\n   - 2x + 4 = 3x - 3\n   - -x = -7\n- 7 = x"
        response = guarded_answer(PROBLEM, message)
        self.assertEqual(response["message"], message)
        self.assertEqual(response["source"], "model")
        self.assertEqual(response["output_verification"]["status"], "checked")

    def test_negative_equations_keep_their_sign(self):
        for equation in ("-x = -7", "− x = -7", "$$\n- x = -7\n$$",
                         "\\[\n- x = -7\n\\]", "```\n- x = -7\n```"):
            with self.subTest(equation=equation):
                message = f"x = 7\n\n{equation}"
                response = guarded_answer(PROBLEM, message)
                self.assertEqual(response["message"], message)
                self.assertEqual(response["output_verification"]["status"], "checked")

    def test_list_format_does_not_bypass_math_or_answer_exposure_checks(self):
        for equation in ("- 2x + 2 = 3x - 3", "- -x = 7", "$$\n- x = 7\n$$"):
            with self.subTest(equation=equation):
                response = guarded_answer(PROBLEM, f"x = 7\n\n{equation}")
                self.assertEqual(response["output_guard"], "generated_answer_replaced")

        result = run_turn(PROBLEM, {}, [], request("hint"), model_client=Model("- x = 7"))
        self.assertEqual(result["response"]["output_guard"], "terminal_answer_removed")
        self.assertTrue(result["response"]["answer_exposure_blocked"])
        self.assertFalse(result["state"]["answer_revealed"])

    def test_given_root_with_incorrect_substitution_is_replaced_by_checked_work(self):
        cases = (
            ('0.25(2x-7)=(x+5)/6-1.5', 'x=13/4', '양변이 모두', '5/2', '-1/8', '-1/8'),
            ('0.4(3u-1)-1/2=(u+7)/5', 'u=23/10', '양쪽의 값이 모두', '2.3', '1.86', '93/50'),
        )
        for target, answer, sides, wrong, correct, exact in cases:
            with self.subTest(target=target):
                problem = dict(PROBLEM, target_text=target)
                wrong_check = f"정답은 {answer}입니다. 원래 식에 대입하면 {sides} {wrong}입니다."
                response = guarded_answer(problem, wrong_check)
                self.assertEqual(response["output_guard"], "generated_answer_replaced")
                self.assertEqual(response["source"], "verified_answer")
                self.assertIn(f"양변은 모두 {exact}", response["message"])
                actual = run_turn(problem, {}, [], request("answer"))
                self.assertEqual(actual['response']['message'], response['message'])
                self.assertTrue(actual["state"]["answer_revealed"])

                checked = f"정답은 {answer}입니다. 원래 식에 대입하면 {sides} {correct}입니다."
                self.assertEqual(guarded_answer(problem, checked)["message"], checked)

    def test_independent_and_review_submissions_do_not_receive_automatic_help(self):
        for mode in ("independent", "review"):
            for lines, expected in ((["2x+2=3x-3"], "retry"), (["2x+4=3x-3"], "continue"),
                                    (["x=7"], "continue"), (["2x+4=3x-3", "x=7"], "complete")):
                with self.subTest(mode=mode, lines=lines):
                    model = Model()
                    result = run_turn(dict(PROBLEM, attempt_mode=mode), initial_state(), [], request("submit", *lines), model_client=model)
                    self.assertEqual(model.calls, 0)
                    self.assertEqual(result["response"]["action"], expected)
                    self.assertFalse(result["state"]["assisted"])
                    self.assertEqual(result["state"]["independent_verified"], expected == "complete")
                    if expected == "complete":
                        self.assertEqual(result["state"]["learning_status"], mode + "_verified")
                        self.assertFalse(result["state"]["needs_independent_check"])

    def test_correct_final_values_ask_for_the_missing_work_in_assessments(self):
        cases = (
            ('연립방정식 2x+y=8;3x-2y=-2를 대입법으로 풀어라.', ('y=8-2x',), '(2,4)'),
            ('연립방정식 2x+y=4x-2y=8의 해를 구하여라.', ('2x+y=4x-2y', '4x-2y=8'), '(3,2)'),
            ('연립방정식 (x+1):y=2:1;x:(y+1)=3:2을 풀어라.', ('x+1=2y', '2x=3(y+1)'), '(9,5)'),
            ('일차방정식 x-2y+4=0을 y=ax+b의 꼴로 고쳐라.', ('2y=x+4',), 'y=x/2+2'),
            ('일차방정식 5x-2y-6=0의 그래프의 기울기와 y절편을 구하여라.', ('y=(5/2)x-3',), '기울기=5/2, y절편=-3'),
            ('두 직선 x+y=6과 x-y=2의 교점과 점 (0,4)를 지나는 직선의 방정식을 구하여라.', ('교점: (4,2)',), 'y=(-1/2)x+4'),
            ('두 직선 y=2x+1, y=-x+7의 교점이 직선 y=ax-1 위에 있을 때, 상수 a의 값을 구하여라.', ('교점: (2,5)',), 'a=3'),
            ('다음 일차부등식을 풀어보세요.\n-3x+2>8', ('-3x>6 → x<-2',), 'x<-2'),
            ('다음 식을 계산하시오. -3+7-2', ('-3+7-2=4-2=2',), '2'),
            ('다음 식을 간단히 하시오. 4x-2x+6-3', ('4x-2x+6-3=2x+3',), '2x+3'),
            ('x=3일 때 2x+1의 값을 구하여라.', ('2x+1=2*3+1=7',), '7'),
        )
        for mode in ('independent', 'review'):
            for text, work, answer in cases:
                with self.subTest(mode=mode, text=text):
                    model = Model()
                    problem = dict(PROBLEM, target_text=text, attempt_mode=mode)
                    partial = run_turn(problem, {}, [], request('submit', answer), model_client=model)
                    self.assertEqual(partial['response']['action'], 'continue')
                    self.assertEqual(partial['response']['verification']['judgement'], 'correct')
                    self.assertIn('답은 맞아요', partial['response']['message'])
                    self.assertFalse(partial['state']['independent_verified'])
                    complete = run_turn(problem, partial['state'], [], request('submit', *work, answer), model_client=model)
                    self.assertEqual(complete['response']['action'], 'complete')
                    self.assertTrue(complete['state']['independent_verified'])
                    self.assertEqual(model.calls, 0)

    def test_assessment_confirmation_does_not_provide_the_solver_method(self):
        target = '세 변의 길이가 각각 5, 6, 13일 때 삼각형을 만들 수 있는지 판단하여라.'
        problem = dict(PROBLEM, target_text=target, attempt_mode='independent')
        model = Model()
        blocked = run_turn(problem, {}, [], request('submit', '?'), model_client=model)
        response = blocked['response']
        self.assertEqual(response['action'], 'ask_confirmation')
        self.assertEqual(response['verification']['earliest_unresolved_step_id'], 's1')
        self.assertIn('기호와 표기', response['message'])
        self.assertNotIn('짧은 두 변', response['message'])
        self.assertFalse(blocked['state']['assisted'])
        self.assertEqual(model.calls, 0)

    def test_supported_equation_follow_up_withholds_prose_answer_claims(self):
        for claim in ('미지수는 7이에요.', '미지수는 100이에요.', '풀이의 결괏값은 칠이에요.'):
            with self.subTest(claim=claim):
                model = Model(claim)
                payload = dict(request('more_help'), student_text='왜 같은 수로 나누나요?')
                result = run_turn(dict(PROBLEM, attempt_mode='independent'), {}, [], payload, model_client=model)
                self.assertEqual(result['response']['reason'], 'verified_concept_follow_up')
                self.assertIn('0이 아닌 수', result['response']['message'])
                self.assertNotIn(claim, result['response']['message'])
                self.assertEqual(model.calls, 0)
                self.assertTrue(result['state']['assisted'])

    def test_answer_prompt_uses_verified_target_even_if_student_work_cannot_be_read(self):
        for row_state, work_status in (('active', 'unverified'), ('uncertain', 'needs_confirmation')):
            with self.subTest(row_state=row_state):
                problem = dict(PROBLEM, source_text='다른 소문항까지 들어간 원문')
                model = Model('정답은 x=7이에요. 전개하면 2x+4=3x-3이고 정리하면 x=7이에요.')
                payload = dict(request('answer', '확인하지 못한 풀이'), student_text='학생의 미검증 주장')
                payload['steps'][0]['state'] = row_state
                result = run_turn(problem, {}, [], payload, model_client=model)
                self.assertEqual(result['response']['action'], 'answer')
                self.assertEqual(result['response']['verification']['judgement'], 'undetermined')
                self.assertEqual(model.calls, 0)
                self.assertNotIn('미검증', result['response']['message'])
                context = answer_context(problem, payload)
                self.assertEqual(context['verified_solution'], {'variable': 'x', 'value': '7'})
                self.assertEqual(context['problem_evidence'], {'confirmed': True, 'verified_target': True})
                self.assertEqual(context['current_work_status'], work_status)
                self.assertEqual(context['steps'], [])
                self.assertNotIn('verified_work_reference', context)
                system, user = _messages(problem, context, 'answer')
                self.assertIn('verified_solution은 확인한 등식에서 도구로 구한 해', system['content'])
                for omitted in ('다른 소문항', '확인하지 못한 풀이', '학생의 미검증 주장'):
                    self.assertNotIn(omitted, user['content'])
                self.assertTrue(result['state']['answer_revealed'])
                self.assertFalse(result['state']['solved'])

    def test_unconfirmed_target_cannot_be_used_as_answer_or_student_work_proof(self):
        problem = dict(PROBLEM, input_kind='photo', target_confirmed=False)
        model = Model()
        result = run_turn(problem, {}, [], request('answer', 'x=7'), model_client=model)
        self.assertEqual(result['response']['action'], 'ask_confirmation')
        self.assertEqual(result['response']['verification']['judgement'], 'undetermined')
        self.assertFalse(result['state']['answer_revealed'])
        self.assertEqual(model.calls, 0)

    def test_why_question_is_answered_even_with_unconfirmed_student_row(self):
        problem = dict(PROBLEM, target_text='-2x>6', attempt_mode='review')
        model = Model()
        payload = dict(request('more_help', 'x>-3'), student_text='왜 음수로 나누면 부등호가 바뀌나요?')
        payload['steps'][0]['state'] = 'uncertain'
        result = run_turn(problem, {}, [], payload, model_client=model)
        self.assertEqual(result['response']['reason'], 'verified_concept_follow_up')
        self.assertIn('수직선', result['response']['message'])
        self.assertNotIn('x>-3', result['response']['message'])
        self.assertEqual(result['response']['verification']['judgement'], 'undetermined')
        self.assertFalse(result['state']['independent_verified'])
        self.assertEqual(model.calls, 0)

    def test_open_concept_questions_route_to_model_without_labeling_verified(self):
        cases = (
            (PROBLEM, 'more_help', '왜 분모를 없애려고 5를 곱하나요?',
             '분모의 공배수를 곱하면 분모가 정리돼요. 먼저 원래 식에 분모가 있는지 살펴볼까요?'),
            (dict(PROBLEM, target_text='희석 현상을 설명하시오.', subject='science'),
             'hint', '농도와 양은 어떻게 달라요?',
             '농도는 전체 양 가운데 녹아 있는 물질이 차지하는 비율이에요.'),
            (PROBLEM, 'submit', '함수와 방정식은 어떻게 달라요?',
             '함수는 입력에 대응하는 출력을 나타내고, 방정식은 두 식이 같은 값을 가질 조건을 나타내요.'),
        )
        for problem, intent, question, explanation in cases:
            with self.subTest(question=question):
                model = Model(explanation)
                payload = dict(request(intent), student_text=question)
                result = run_turn(problem, {}, [], payload, model_client=model)
                self.assertEqual(result['response']['reason'], 'student_follow_up')
                self.assertEqual(result['response']['message'], explanation)
                self.assertEqual(model.context['current_work_status'], 'not_submitted')
                self.assertNotIn('verified_solution', model.context)
                self.assertEqual(result['state']['attempts'], 0)
                self.assertEqual(result['state']['hint_count'], 1)
                self.assertFalse(result['state']['answer_revealed'])

    def test_next_step_displays_the_server_operation_on_the_verified_current_row(self):
        for generated in ('양변에 0을 곱한 다음 0으로 나누어 볼까요?', '다음은 x=7이에요.'):
            with self.subTest(generated=generated):
                model = Model(generated)
                result = run_turn(PROBLEM, {}, [], request('hint', '2x+4=3x-3'), model_client=model)
                response = result['response']
                self.assertEqual(response['action'], 'next_step')
                self.assertEqual(response['source'], 'verified_next_step')
                self.assertIn('오른쪽 문자항의 계수는 3', response['message'])
                self.assertIn('(3)×x를 빼면', response['message'])
                self.assertNotIn('x=7', response['message'])
                self.assertEqual(model.calls, 0)
                self.assertEqual(result['state']['hint_count'], 1)
                self.assertFalse(result['state']['answer_revealed'])

    def test_wrong_substitution_is_rejected_even_when_it_preserves_the_answer(self):
        problem = dict(PROBLEM, target_text='a=1, b=5일 때 2a+b의 값을 구하여라.', attempt_mode='independent')
        result = run_turn(problem, {}, [], request('submit', '2a+b=2*2+3=7', '7'), model_client=Model())
        self.assertEqual(result['response']['verification']['first_error_step_id'], 's1')
        self.assertFalse(result['state']['independent_verified'])

    def test_explicit_help_prevents_later_independent_success(self):
        problem = dict(PROBLEM, attempt_mode="independent")
        for intent in ("hint", "more_help", "answer"):
            with self.subTest(intent=intent):
                helped = run_turn(problem, initial_state(), [], request(intent), model_client=Model("정답은 x=7이에요."))
                result = run_turn(problem, helped["state"], [], request("submit", "2x+4=3x-3", "x=7"), model_client=Model())
                self.assertTrue(result["state"]["assisted"])
                self.assertFalse(result["state"]["independent_verified"])
                self.assertTrue(result["state"]["needs_independent_check"])

    def test_unsupported_independent_work_stays_undetermined_without_a_model(self):
        model = Model()
        result = run_turn(dict(PROBLEM, attempt_mode="independent"), initial_state(), [], request("submit", "x^2=49"), model_client=model)
        self.assertEqual(result["response"]["action"], "undetermined")
        self.assertEqual(result["response"]["verification"]["judgement"], "undetermined")
        self.assertFalse(result["state"]["independent_verified"])
        self.assertEqual(model.calls, 0)

    def test_repeat_request_snapshot_does_not_add_student_attempt(self):
        body = request("submit", "2x+2=3x-3")
        first = run_turn(PROBLEM, initial_state(), [], body, model_client=Model())
        repeated = run_turn(PROBLEM, first["state"], [], body, model_client=Model())
        self.assertEqual(repeated["state"]["attempts"], 1)
        extra = run_turn(PROBLEM, repeated["state"], [], request("more_help"), model_client=Model())
        self.assertEqual(extra["response"]["action"], "scaffold")
        self.assertEqual(extra["state"]["attempts"], 1)
        self.assertEqual(extra["state"]["help_level"], 2)

    def test_completed_without_recorded_help_is_not_global_mastery(self):
        model = Model()
        result = run_turn(PROBLEM, initial_state(), [], request("submit", "x=7"), model_client=model)
        self.assertEqual(result["state"]["learning_status"], "solved_without_recorded_help")
        self.assertFalse(result["state"]["independent_verified"])
        self.assertEqual(model.calls, 0)

    def test_model_failure_does_not_modify_given_state(self):
        class Broken:
            def generate(self, *args):
                raise TutorModelError("테스트 실패")
        state = initial_state()
        result = run_turn(PROBLEM, state, [], request("hint"), model_client=Broken())
        self.assertEqual(result["response"]["reason"], "model_hint_unavailable")
        self.assertTrue(result["response"]["message"])
        self.assertFalse(result["state"]["answer_revealed"])
        self.assertEqual(state, initial_state())

    def test_private_reasoning_is_not_student_message(self):
        self.assertEqual(_student_message("<think>private</think>힌트입니다."), "힌트입니다.")
        self.assertEqual(_student_message("<think>unfinished private"), "")

    def test_gateway_bounded_hint_and_incomplete_stream_is_not_published(self):
        for reason in ("stop", "length"):
            with self.subTest(reason=reason):
                events = [
                    {"message": {"content": "<think>private</think>왼쪽 괄호를 확인해 볼까요?"}},
                    {"done": True, "done_reason": reason, "model": "test-only", "prompt_eval_count": 20, "eval_count": 12},
                ]
                stream = BytesIO(b"".join(json.dumps(event).encode() + b"\n" for event in events))
                with patch("app.tutor.session_model.urlopen", return_value=stream) as call:
                    if reason == "length":
                        with self.assertRaises(TutorModelError):
                            OllamaTutorClient().generate(PROBLEM, {"error_evidence": {"target_side": "lhs"}}, "error_hint")
                    else:
                        result = OllamaTutorClient().generate(PROBLEM, {"error_evidence": {"target_side": "lhs"}}, "error_hint")
                        self.assertEqual(result["message"], "왼쪽 괄호를 확인해 볼까요?")
                        self.assertEqual(result["usage"]["output_tokens"], 12)
                        self.assertIsNone(result["usage"]["reasoning_tokens"])
                        self.assertEqual(result["usage"]["output_token_semantics"], "ollama_eval_count_reasoning_inclusion_unspecified")
                    payload = json.loads(call.call_args.args[0].data)
                    self.assertEqual(payload["options"]["num_predict"], 480)

    def test_gateway_answer_request_has_distinct_positive_output_instruction(self):
        for action in ("hint", "answer", "scaffold"):
            stream = BytesIO(json.dumps({"message": {"content": "답과 설명입니다."}, "done": True, "done_reason": "stop"}).encode() + b"\n")
            context = {'verified_solution': {'variable': 'x', 'value': '7'}} if action == 'answer' else {}
            with patch("app.tutor.session_model.urlopen", return_value=stream) as call:
                result = OllamaTutorClient().generate(PROBLEM, context, action)
            payload = json.loads(call.call_args.args[0].data)
            system = payload["messages"][0]["content"]
            self.assertEqual("이번 요청은 답·전체 해설 공개" in system, action == "answer")
            self.assertEqual("이번 요청은 추가 도움" in system, action == "scaffold")
            if action == "answer":
                self.assertIn("최종 답을 첫 문장에 반드시 제시", system)
                self.assertIn("verified_solution은 확인한 등식에서 도구로 구한 해", system)
                self.assertEqual(payload["options"]["num_predict"], 900)
            self.assertEqual(result["usage"]["prompt_version"], "didgo-tutor-prompt-v8")

    def test_openai_compatible_stream_has_provider_usage_and_no_forced_thinking_option(self):
        events = [
            {"model": "local-korean-tutor", "choices": [{"delta": {"reasoning_content": "숨긴 추론"}}]},
            {"choices": [{"delta": {"content": "한국어 힌트예요."}}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 31, "completion_tokens": 9,
                                      "completion_tokens_details": {"reasoning_tokens": 4}}},
        ]
        stream = BytesIO(b"".join(b"data: " + json.dumps(event).encode() + b"\n\n" for event in events) + b"data: [DONE]\n")
        settings = {"DIDGO_TUTOR_PROVIDER": "openai-compatible", "DIDGO_TUTOR_URL": "http://127.0.0.1:9000/v1", "DIDGO_TUTOR_MODEL": "local-korean-tutor", "DIDGO_TUTOR_PROFILE": "openai-usage"}
        with patch.dict(os.environ, settings), patch("app.tutor.session_model.urlopen", return_value=stream) as call:
            client = create_tutor_client()
            self.assertIsInstance(client, OpenAICompatibleTutorClient)
            result = client.generate(PROBLEM, {}, "hint")
        payload = json.loads(call.call_args.args[0].data)
        self.assertNotIn("think", payload)
        self.assertEqual(payload["stream_options"], {"include_usage": True})
        self.assertEqual(call.call_args.args[0].full_url, "http://127.0.0.1:9000/v1/chat/completions")
        self.assertEqual(result["message"], "한국어 힌트예요.")
        self.assertEqual(result["usage"]["provider"], "openai-compatible")
        self.assertEqual(result["usage"]["input_tokens"], 31)
        self.assertEqual(result["usage"]["reasoning_tokens"], 4)
        self.assertEqual(result["usage"]["output_tokens"], 9)
        self.assertEqual(result["usage"]["output_token_semantics"], "openai_completion_tokens_including_reasoning")
        self.assertIn("model_request_seconds", result["usage"])
        self.assertNotIn("request_seconds", result["usage"])

    def test_provider_profiles_do_not_send_unsupported_options_implicitly(self):
        event = {"message": {"content": "힌트예요."}, "done": True, "done_reason": "stop"}
        for profile in ("standard", "ollama-no-think"):
            with self.subTest(profile=profile), patch.dict(os.environ, {"DIDGO_TUTOR_PROFILE": profile}), patch("app.tutor.session_model.urlopen", return_value=BytesIO(json.dumps(event).encode() + b"\n")) as call:
                OllamaTutorClient().generate(PROBLEM, {}, "hint")
                self.assertEqual("think" in json.loads(call.call_args.args[0].data), profile == "ollama-no-think")

    def test_openai_truncated_output_is_not_a_success_and_reasoning_profile_is_explicit(self):
        settings = {"DIDGO_TUTOR_PROVIDER": "openai-compatible", "DIDGO_TUTOR_URL": "http://127.0.0.1:9000", "DIDGO_TUTOR_MODEL": "another-tutor", "DIDGO_TUTOR_PROFILE": "openai-reasoning"}
        event = {"choices": [{"delta": {"content": "끝나지 않은 설명"}, "finish_reason": "length"}]}
        stream = BytesIO(b"data: " + json.dumps(event).encode() + b"\n\ndata: [DONE]\n")
        with patch.dict(os.environ, settings), patch("app.tutor.session_model.urlopen", return_value=stream) as call:
            with self.assertRaises(TutorModelError):
                create_tutor_client().generate(PROBLEM, {}, "answer")
        payload = json.loads(call.call_args.args[0].data)
        self.assertIn("max_completion_tokens", payload)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("think", payload)

    def test_guide_prompt_uses_current_work_and_keeps_the_tutor_role(self):
        stream = BytesIO(json.dumps({"message": {"content": "현재 풀이에서 어떤 부분을 확인하고 싶나요?"},
                                    "done": True, "done_reason": "stop"}).encode() + b"\n")
        context = {"steps": [{"id": "s1", "text": "이미 적은 설명", "state": "active"}]}
        with patch("app.tutor.session_model.urlopen", return_value=stream) as call:
            OllamaTutorClient().generate(PROBLEM, context, "guide")
        payload = json.loads(call.call_args.args[0].data)
        self.assertIn("현재 steps와 질문을 먼저 읽으세요", payload["messages"][0]["content"])
        self.assertIn("학생 역할로 말하지 말고", payload["messages"][0]["content"])
        self.assertEqual(json.loads(payload["messages"][1]["content"])["context"]["steps"], context["steps"])


if __name__ == "__main__":
    unittest.main()

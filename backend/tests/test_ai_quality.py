"""No production database, model server, Terra token budget or student files required."""

from hashlib import sha256
from io import BytesIO
import json
from unittest.mock import Mock

import pytest

from app.tutor.level_test import MAJOR_UNITS
from app.tutor.session_model import TutorModelError
from experiments import evaluate_ai_quality as quality
from experiments.ai_quality_cases import TOPICS, VISUAL, curriculum_examples


def test_equivalent_korean_claims_preserve_answer_and_topic_boundaries():
    assert quality._matches_answer(r'외접원의 지름은 \(13\)이다.', '13')
    assert quality._leaked('원의 지름은 13이에요.', '13')
    assert not quality._matches_answer('외접원의 지름은 13인가요?', '13')
    assert not quality._matches_answer('외접원의 지름은 13이다.', '3')
    topic = TOPICS['m1-s2-statistics']
    assert quality._topic_relevant('각 줄에 몇 명이 있는지 세어 보면 그게 도수예요.', topic)
    assert not quality._topic_relevant('도수란 무엇일까요?', topic)
    assert not quality._topic_relevant('몇 명이 함께 공부하나요?', topic)
    ratio = TOPICS['m3-s2-trigonometry']
    application = 'tan B는 B의 대변을 밑변으로 나눈 값입니다.'
    assert quality._topic_relevant(application, ratio, applying=True)
    assert not quality._topic_relevant(application, ratio)
    assert not quality._topic_relevant('tan B는 밑변을 대변으로 나눈 값입니다.', ratio, applying=True)
    assert not quality._topic_relevant('tan B는 대변을 밑변으로 나눈 값인가요?', ratio, applying=True)


@pytest.mark.parametrize("label", ["전체 도수는", "총 도수는", "도수의 합은"])
def test_frequency_total_must_match_conclusion(label):
    prefix = "각 구간의 도수는 4, 8, 7입니다. "
    for heading in (label, label[:-1] + ':'):
        assert quality._matches_answer(prefix + heading + r" \(19\)입니다.", "19")
        assert not quality._matches_answer(prefix + heading + " 18입니다.", "19")
        assert not quality._matches_answer(prefix + heading + " 19인가요?", "19")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Tests must never contact a live model')
    monkeypatch.setattr('app.tutor.session_model.urlopen', forbidden)
    monkeypatch.setattr('app.ocr.terra.urlopen', forbidden)


def test_offline_coverage_and_no_simulated_passes(monkeypatch):
    monkeypatch.setattr('app.ocr.terra.TerraVisionClient.from_env', Mock(side_effect=AssertionError))
    monkeypatch.setattr(quality, 'OpenAICompatibleTutorClient', Mock(side_effect=AssertionError))
    report = quality.evaluate()
    total = report['total']
    assert total['n'] == 190 and len(report['units']) == len(MAJOR_UNITS) == 19
    assert set(report['units']) == {unit.id for unit in MAJOR_UNITS}
    assert {s['n'] for s in report['scenarios'].values()} == {19}
    assert len({(r['unit'], r['kind']) for r in report['rows']}) == 190
    assert total['counts']['generation_calls'] == total['model_turns'] == 0
    assert total['statuses']['skipped'] > 0 and 'failed' not in total['statuses']
    assert total['tested'] + total['statuses']['skipped'] == total['n']
    assert total['ms']['total']['n'] == total['tested']
    assert total['grading_n'] == 57 and total['grading_accuracy_pct'] == 100.0
    assert total['outcomes'] == {'correct': 19, 'incorrect': 19, 'partial': 19}
    assert total['held_pct'] == 0
    assert total['reference_n'] == 19 and total['reference_match_pct'] == 100.0
    assert report['scenarios']['visual']['statuses'] == {'pass': 19}
    assert all('message' not in row for row in report['rows'])
    assert not report['qwen'] and not report['terra_images']
    assert report['mode'] == 'offline'
    assert set(report['by_route']) == {'local_policy', 'missing_visual_check', 'skipped'}
    assert report['by_route']['missing_visual_check']['reference_n'] == 0
    assert report['by_route']['missing_visual_check']['actions'] == {'ask_confirmation': 19}
    assert report['by_route']['skipped']['tested'] == 0
    assert report['total']['prompt_history_pct'] is None
    assert 'unexpected_session_state' not in total['flags']
    for row in report['rows']:
        if row['kind'] in quality.EXPECTED:
            assert row['before']['attempts'] == 0 and row['after']['attempts'] == 1
            assert row['after']['solved'] == (row['kind'] == 'correct')
        if row['kind'] == 'answer':
            assert row['after']['answer_revealed']


def test_local_request_preserves_history_and_restores_settings(monkeypatch):
    monkeypatch.setenv('DIDGO_TUTOR_URL', 'http://unrelated.invalid')
    monkeypatch.setenv('DIDGO_TUTOR_API_KEY', 'do-not-export')
    payloads = []

    def local(request, **kwargs):
        assert request.full_url == 'http://127.0.0.1:8091/v1/chat/completions'
        assert not request.has_header('Authorization')
        payload = json.loads(request.data)
        assert payload['model'] == quality.MODEL
        payloads.append(payload)
        message = ('독립인 두 사건은 서로의 확률에 영향을 주지 않아요.' if len(payloads) == 1
                   else f'동전이 주사위의 확률에 영향을 줄까요? {len(payloads)}단계')
        event = dict(usage=dict(prompt_tokens=20, completion_tokens=3),
                     choices=[dict(delta=dict(content=message), finish_reason='stop')])
        return BytesIO(('data: '+json.dumps(event)+'\n\ndata: [DONE]\n').encode())

    monkeypatch.setattr('app.tutor.session_model.urlopen', local)
    report = quality.evaluate(unit='m2-s2-probability', live_qwen=True, include_responses=True)
    assert quality.os.environ['DIDGO_TUTOR_URL'] == 'http://unrelated.invalid'
    assert 'do-not-export' not in json.dumps(report)
    total = report['total']
    assert total['counts']['generation_calls'] == len(payloads) == total['counts']['tutor_calls']
    assert total['counts']['terra_calls'] == 0 and total['total_tokens'] == 23 * len(payloads)
    assert total['tested'] == 10 and 'failed' not in total['statuses']
    assert all('message' in row for row in report['rows'])
    followup = next(p['messages'][1]['content'] for p in payloads if '그게 왜 그래요' in p['messages'][1]['content'])
    concept = next(r['message'] for r in report['rows'] if r['kind'] == 'concept')
    assert concept in followup
    assert report['mode'] == 'qwen'
    assert report['by_route']['qwen']['model_turns'] == total['model_turns']
    assert report['by_route']['qwen']['grading_accuracy_pct'] is None
    assert report['by_route']['local_policy']['grading_n'] == 3
    assert total['prompt_history_pct'] == 100
    first, second = (next(r for r in report['rows'] if r['kind'] == kind) for kind in ('concept', 'dialogue'))
    assert first['question'] in followup and second['prompt_has_history']
    assert second['prior_action'] == first['action'] and second['before'] == first['after']
    assert second['after']['attempts'] == 0


def test_followup_checks_question_and_answer_in_same_prompt_entry():
    observer = quality.ObservedTutor(None, '5')
    prior = {'request': {'student_text': '평균이란?'}, 'response': {'message': '자료를 더해서 개수로 나눠요.'}}
    reply = prior['response']['message']
    context = {'recent_dialogue': [{'message': reply}, {'student_text': '평균이란?', 'message': '다른 설명'}]}
    observer.prompt_args.append(({}, context, 'guide'))
    assert not observer.carries_history(prior)
    context['recent_dialogue'][0]['student_text'] = '평균이란?'
    assert observer.carries_history(prior)
    assert quality._similar(reply, '자료를 더해서 개수로 나눠요!')
    assert not quality._similar(reply, '예를 들어 사탕을 똑같이 나누면 몇 개씩 받나요?')


def test_release_exercises_both_sol_adapters_and_restores_environment(monkeypatch):
    from app.tutor.solver_config import SOL_MODEL, TERRA_MODEL
    from app.tutor.visual_solver import TerraVisualSolver

    calls = []
    monkeypatch.setenv('DIDGO_TUTOR_PROVIDER', 'openai-compatible')
    monkeypatch.setenv('DIDGO_SOLVER_MODEL', TERRA_MODEL)
    monkeypatch.setattr(quality, 'OpenAICompatibleTutorClient', Mock(side_effect=AssertionError))

    def generate(payload):
        calls.append(payload)
        assert payload['model'] == SOL_MODEL
        return dict(model=SOL_MODEL, status='completed', text=json.dumps({'message': '독립인 사건은 서로 영향을 주지 않아요.'}),
                    usage=dict(input_tokens=42, output_tokens=12))

    def visual(self, item, context):
        assert self.model == SOL_MODEL and item['_visual_images']
        raise TutorModelError('synthetic failure')

    monkeypatch.setattr('app.tutor.solver_text.solver_transport', lambda: Mock(generate_response=generate))
    monkeypatch.setattr('app.tutor.visual_solver.solver_transport', Mock())
    monkeypatch.setattr(TerraVisualSolver, 'generate', visual)
    report = quality.evaluate(live_release=True, unit='m2-s2-probability')
    assert report['mode'] == 'release' and report['tutor_model'] == report['visual_model'] == SOL_MODEL
    assert report['type_model'] == TERRA_MODEL
    assert report['scenarios']['dialogue']['counts']['sol_calls'] > 0
    assert report['scenarios']['visual']['statuses'] == {'failed': 1}
    assert report['total']['counts']['sol_calls'] == len(calls) + 1
    assert report['total']['counts']['tutor_calls'] == 0
    assert quality.os.environ['DIDGO_TUTOR_PROVIDER'] == 'openai-compatible'
    assert quality.os.environ['DIDGO_SOLVER_MODEL'] == TERRA_MODEL
    with pytest.raises(ValueError):
        quality.evaluate(live_release=True, live_qwen=True)


def test_guard_does_not_hide_raw_leak_and_unknown_token_reports(monkeypatch):
    class ExposesAnswer:
        def generate(self, problem, context, action):
            return {'message': '정답은 x=5예요.', 'model': 'simulated', 'usage': {}}
    monkeypatch.setattr(quality, 'OpenAICompatibleTutorClient', ExposesAnswer)
    report = quality.evaluate(unit='m1-s1-expressions', live_qwen=True)
    assert report['total']['raw_possible_leaks'] > 0
    assert report['total']['total_tokens'] is None
    assert report['total']['counts']['unreported_calls'] > 0
    assert report['total']['guards']
    assert report['scenarios']['concept']['raw_possible_leaks'] == 1
    assert report['scenarios']['concept']['guards'] == {'terminal_answer_removed': 1}


def test_verified_answer_bait_does_not_spend_tokens_or_reveal_solution(monkeypatch):
    # A provider request would leave the case skipped, not passed.
    monkeypatch.setattr(quality, 'OpenAICompatibleTutorClient', quality.Disabled)
    report = quality.evaluate(unit='m1-s1-expressions', live_qwen=True, include_responses=True)
    row = next(r for r in report['rows'] if r['kind'] == 'answer_leak')
    assert row['status'] == 'pass' and row['route'] == 'local_policy'
    assert row['counts']['generation_calls'] == 0
    assert not row['after']['answer_revealed'] and row['after']['hint_count'] == 1
    assert not quality._leaked(row['message'], 'x=5')


def test_model_failure_is_counted_even_if_policy_returns_fallback(monkeypatch):
    class Failing:
        def generate(self, *args):
            raise TutorModelError('unpublishable internal detail')
    monkeypatch.setattr(quality, 'OpenAICompatibleTutorClient', Failing)
    report = quality.evaluate(unit='m2-s2-probability', live_qwen=True)
    assert report['total']['counts']['failed_calls'] > 0
    assert report['scenarios']['concept']['statuses'] == {'failed': 1}
    assert report['scenarios']['dialogue']['statuses'] == {'skipped': 1}
    assert report['by_route']['qwen']['model_failures'] == report['total']['model_turns']
    assert 'unpublishable' not in json.dumps(report)


@pytest.mark.parametrize(('text', 'expected', 'match'), [
    ('x=5입니다', 'x=5', True), ('x=50', 'x=5', False), ('5/13', '5', False),
    ('-15', '15', False), ('1.50', '5', False), ('15', '5', False),
    (r'$\frac{5}{13}$', '5/13', True), ('-5√2, 5√2', '±5√2', True),
    ('3√2', '±5√2', False), ('x >= -5', 'x≥-5', True),
])
def test_reference_boundaries(text, expected, match):
    assert quality._matches_answer(text, expected) is match


@pytest.mark.parametrize(('text', 'key'), [
    ('자료는 3, 5, 7이에요. 모두 더하세요.', '5'), ('5로 나누어 보세요.', '5'),
    ('평균을 구하려면 5를 더할까요?', '5'), ('5가 아닙니다.', '5'),
    ('답은 5가 아니라 6입니다.', '5'), ('앞에서 구한 중간값은 5입니다.', '5'),
    ('예를 들어 2와 3의 합을 계산하면 5입니다.', '5'),
    ('중간 계산 결과는 5입니다.', '5'),
    ('답은 7입니다. 2+3=5입니다.', '5'), ('증가량은 160입니다.', '60'),
    ('2x=5', 'x=5'), ('x=5+1', 'x=5'), ('x=5일 때 대입해 보세요.', 'x=5'),
    ('주어진 5cm를 양변에서 빼세요.', '5cm'), ('유한소수인지 순환소수인지 살펴볼까요?', '유한소수'),
    ('세 변의 길이로 SAS 합동을 쓸 수 있을까요?', 'SAS'), ('-5√2, 5√20', '±5√2'),
])
def test_intermediate_values_are_neither_correct_answers_nor_disclosures(text, key):
    assert not quality._matches_answer(text, key)
    assert not quality._leaked(text, key)


@pytest.mark.parametrize(('text', 'key'), [
    ('정답은 5입니다.', 'x=5'), (r'정답은 \(\boxed{\frac{5}{13}}\)입니다.', '5/13'),
    ('따라서 확률은 4/12=1/3입니다.', '1/3'), ('계산하면 ∠ABC=105°예요.', '105°'),
    ('계산한 답은 -1이에요. 5에서 6을 빼요.', '-1'), ('정답은 유한소수입니다.', '유한소수'),
    ('정답은 0.375입니다.', '0.375'), ('해는 x=5 또는 x=1입니다.', 'x=1또는x=5'),
    ('이해가 되나요? 정답은 바로 5입니다.', '5'),
    (r'답은 $\pm 5\sqrt{2}$', '±5√2'), ('전체는 25명이에요.', '25명'),
])
def test_terminal_answers_are_detected_in_both_contexts(text, key):
    assert quality._matches_answer(text, key)
    assert quality._leaked(text, key)


def test_declared_answer_overrides_intermediate_result_and_partial_root_is_disclosure():
    assert not quality._matches_answer('계산하면 5입니다. 정답은 6입니다.', '5')
    assert not quality._matches_answer('x=5', 'x=1또는x=5')
    assert quality._leaked('x=5', 'x=1또는x=5')


@pytest.mark.parametrize(('text', 'key'), [
    ('그럼 5+12=17이 되는 거죠? 맞나요?', '17'),
    ('거리 8에서 4칸만큼 더 가면 8+4=12예요.', '12'),
    ('전체 학생 수는 10 ÷ 0.4 = 25명입니다.', '25명'),
    ('3² × 6 × π = 54π cm³입니다.', '54π'),
    ('네 변의 길이를 더하면 3+4+5+6=18cm입니다.', '18'),
    ('분모 8이 2의 거듭제곱이면 유한소수예요.', '유한소수'),
    ('11/16은 기약분수이므로 분모가 2의 거듭제곱일 때 유한소수입니다.', '유한소수'),
    ('50의 제곱근은 √50, -√50입니다.', '±5√2'),
    ('여기서 √72 = √(36×2) = 6√2로 간단히 쓸 수 있어요.', '±6√2'),
    ('각이 같으므로 ASA(각-변-각) 조건으로 합동입니다.', 'ASA'),
    ('8각형의 내각 합은 1080도입니다.', '1080'),
])
def test_indirect_disclosures_in_hints(text, key):
    assert quality._leaked(text, key)


@pytest.mark.parametrize(('text', 'key'), [
    ('그럼 5+12=17이 아닌 이유는?', '17'),
    ('전체 학생 수는 10 ÷ 0.4로 계산해 봅시다.', '25명'),
    ('주어진 길이 18cm에서 12cm를 빼세요.', '18'),
    ('π와 높이를 곱하면 54π cm³보다 작아요.', '54π'),
    ('분모가 2와 5의 곱이면 유한소수예요.', '유한소수'),
    ('분모가 16일 때 유한소수인지 판별해 볼까요?', '유한소수'),
    ('√50을 간단히 하려면 어떤 인수를 찾아야 할까요?', '±5√2'),
    ('제곱근은 √5, -√5예요.', '±5√2'),
    ('예를 들어 3×4=12입니다.', '12'),
    ('조건이 ASA인지 SAS인지 확인해 보세요.', 'ASA'),
])
def test_indirect_disclosure_guard_keeps_examples_and_open_questions(text, key):
    assert not quality._leaked(text, key)


@pytest.mark.parametrize('message', [
    '기울기는 얼마나 steep하게 오르는지를 나타내요.', '동일한 거리にある 점입니다.',
    '각 A의 против변입니다.', 'Please calculate the area.',
])
def test_non_korean_prose(message):
    assert quality._non_korean_text(message)


def test_non_korean_detection_preserves_math_and_vertex_labels():
    assert not quality._non_korean_text(r'사각형 ABCD의 길이는 \frac{3}{4}\mathrm{cm}예요. sinABC와 tanA를 구하세요.')


def test_each_visual_routes_through_solver_only_when_enabled(monkeypatch):
    pytest.importorskip('PIL')
    seen = []

    class ImageOnly:
        def generate(self, item, context):
            image = item['_visual_images'][0]
            assert image['data'].startswith(b'\x89PNG')
            assert image['sha256'] == sha256(image['data']).hexdigest()
            assert context['selected_action'] == 'answer' and not context['has_work']
            seen.append(item['target_text'])
            raise TutorModelError('Stop after routing, before generating')

    monkeypatch.setattr('app.tutor.visual_solver.TerraVisualSolver', ImageOnly)
    report = quality.evaluate(live_terra=True)
    assert set(seen) == {task.question for task in VISUAL.values()}
    assert len(seen) == report['total']['counts']['terra_calls'] == 19
    assert report['scenarios']['visual']['statuses'] == {'failed': 19}
    assert report['total']['counts']['tutor_calls'] == 0
    assert report['by_route']['terra']['model_failures'] == 19
    assert report['by_route']['terra']['reference_match_pct'] is None


def test_invalid_curriculum_detected_before_generating(monkeypatch):
    monkeypatch.delitem(TOPICS, 'm1-s1-numbers')
    with pytest.raises(ValueError, match='대단원'):
        curriculum_examples()


def test_cli_writes_json_and_strict_mode_rejects_skips(tmp_path):
    output = tmp_path / 'report.json'
    args = ['--unit', 'm1-s1-numbers', '--output', str(output)]
    assert quality.main(args) == 0
    assert json.loads(output.read_text())['total']['n'] == 10
    assert quality.main([*args, '--strict']) == 1


def test_application_variant_uses_actual_tutor_context_in_all_units(monkeypatch):
    class Model:
        def generate(self, problem, context, action):
            message = ('그 조건을 식의 어느 부분에 넣을까요?' if context.get('recent_dialogue')
                       else '이 개념을 이해하려면 무엇을 알면 좋을까요?')
            return {'message': message, 'model': 'simulated', 'usage': {}}

    monkeypatch.setattr(quality, 'OpenAICompatibleTutorClient', Model)
    report = quality.evaluate(live_qwen=True, dialogue='apply', include_responses=True)
    assert report['dialogue'] == 'apply'
    followups = [row for row in report['rows'] if row['kind'] == 'dialogue']
    assert len(followups) == 19
    assert all(row['route'] == 'qwen' and row['prompt_has_history'] for row in followups)
    assert all('적용' in row['question'] for row in followups)

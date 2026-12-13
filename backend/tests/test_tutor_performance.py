"""Exercise the offline suite, concurrency isolation, opt-in events and counter semantics."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from threading import Barrier
from unittest.mock import Mock

import pytest

from app.ocr.llama import LlamaClient
from app.tutor import inference
from app.tutor.inference import ModelBusy, TutorModelError, measure_turn, measured_generate, model_slot
from app.tutor.level_test import MAJOR_UNITS
from app.tutor.session_model import OpenAICompatibleTutorClient
from app.tutor.session_service import run_turn
from app.tutor.telemetry import verdict
from experiments.evaluate_tutor import curriculum, percentiles, summarize, timings
from experiments.tutor_curriculum import reference_work
from test_tutor_api import tutor, start, problem, turn
from test_tutor_policy import Model, request


def test_each_major_unit_exercises_correct_wrong_deleted_and_ambiguous_work(monkeypatch):
    monkeypatch.setattr('app.tutor.session_service.create_tutor_client', Mock(side_effect=AssertionError))
    result = curriculum(1, False, 2)
    assert not result['failures'] and not result['missing_units']
    assert set(result['units']) == {u.id for u in MAJOR_UNITS}
    for unit in result['units'].values():
        assert unit['outcomes'] == {'correct': 2, 'incorrect': 1, 'held': 1}
        assert unit['counts']['generation_calls'] == 0
        assert not unit['false_accepts'] and not unit['unexpected_holds']
    refs = list(reference_work())
    assert len(refs) >= 1000 and len(refs) == len({key for key, _ in refs})


def test_holds_never_equate_a_review_with_independent_confirmation():
    assert verdict({'verification': {'judgement': 'correct'}, 'action': 'continue'}) == ('partial', None)
    assert verdict({'visual_review': {'judgement': 'correct'}, 'action': 'next_step'}) == ('ai_review', None)
    assert verdict({'verification': {'reason_code': 'unsupported_variable'}, 'action': 'undetermined'}) == (
        'held', 'unsupported_variable')
    assert verdict({'verification': {'reason_code': '학생 원문'}, 'action': 'undetermined'}) == ('held', 'unknown')


def test_submission_without_work_does_not_inflate_hold_rate():
    rows = []
    for text in ('', '왜 이항할 때 부호가 바뀌나요?', 'x=3', 'x=asdf'):
        response = run_turn({'target_text': '2x+3=9'}, {}, [],
                            dict(request('submit'), student_text=text), model_client=Model())['response']
        outcome, hold = verdict(response)
        rows.append(dict(outcome=outcome, hold=hold, ms={'total': 1}))
    stats = summarize(rows)
    assert stats['n'] == 4 and stats['ms']['total']['n'] == 4
    assert stats['outcomes'] == {'correct': 1, 'held': 1}
    assert stats['holds'] == {'unsupported_variable': 1} and stats['held_pct'] == 50


def test_same_response_replay_is_measured_separately(tutor, monkeypatch, caplog, tmp_path):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    url = f"/tutor-sessions/{session['id']}/turns"
    body = dict(turn(intent='submit'), student_text='non-public-work')
    monkeypatch.setenv('DIDGO_PERF_LOG', '1')
    response = client.post(url, json=body)
    assert response.status_code == 200
    for stage in ('reserve', 'turn', 'finish', 'snapshot', 'total'):
        assert f'didgo_{stage};dur=' in response.headers['server-timing']
    assert client.post(url, json=body).json() == response.json()
    assert len(runner.calls) == 1
    log = tmp_path / 'performance.log'
    assert 'non-public-work' not in caplog.text and body['request_id'] not in caplog.text
    log.write_text(caplog.text, encoding='utf-8')
    stats = timings([log])['api/submit']
    assert stats['statuses'] == {'ok': 1, 'replay': 1}
    assert stats['ms']['turn']['n'] == 1
    assert stats['ms']['total']['n'] == 2


def test_log_formats_and_ocr_retries(tmp_path, monkeypatch, caplog):
    def remote(*args, **kwargs):
        event = {'usage': {'prompt_tokens': 12, 'completion_tokens': 5},
                 'choices': [{'delta': {'content': 'do-not-record'}, 'finish_reason': 'stop'}]}
        return BytesIO(('data: '+json.dumps(event)+'\n\ndata: [DONE]\n\n').encode())

    monkeypatch.setattr('app.ocr.llama.urlopen', remote)
    model = LlamaClient('http://localhost:8091')
    monkeypatch.delenv('DIDGO_PERF_LOG', raising=False)
    list(model.stream(b'private', 'secret'))
    assert '[didgo.timing]' not in caplog.text
    monkeypatch.setenv('DIDGO_PERF_LOG', '1')
    for _ in range(2):
        list(model.stream(b'private', 'secret'))
    assert all(text not in caplog.text for text in ('do-not-record', 'private', 'secret'))
    log = tmp_path / 'timing.log'
    log.write_text(caplog.text + '\n[didgo.timing] malformed\n' + ''.join(
        f'LOG [didgo.timing] {json.dumps(dict(client=c, flow="ocr", ms=dict(total=ms)))}\n'
        for c in ('web', 'mobile') for ms in range(1, 21)), encoding='utf-8')
    reports = timings([log])
    assert reports['api/ocr-model']['counts']['ocr_calls'] == 2
    assert reports['api/ocr-model']['counts']['reported_input_tokens'] == 24
    assert reports['web/ocr']['ms']['total'] == reports['mobile/ocr']['ms']['total'] == {
        'n': 20, 'p50': 10, 'p95': 19}
    assert percentiles([]) == {'n': 0}


def test_real_graph_counts_model_calls_and_keeps_cache_local():
    response = run_turn({'target_text': '4x+2=5x-1'}, {}, [],
                        dict(request('more_help'), student_text='양팔저울로 비유해 줄 수 있나요?'),
                        model_client=Model())['response']
    assert response['usage']['generation_calls'] == 1
    assert response['usage']['total_tokens'] == 21
    local = run_turn({'target_text': '4x+2=5x-1'}, {}, [], request('answer'), model_client=Model())
    assert local['response']['usage'] == {}


def test_retried_generation_keeps_partial_reports_and_failure_counts():
    client = Mock()
    client.generate.side_effect = [
        {'usage': {'input_tokens': 20, 'output_tokens': 5}},
        {'usage': {'input_tokens': 10, 'output_tokens': 8}},
        TutorModelError('failed'),
    ]

    @measure_turn
    def run(count):
        for _ in range(count):
            measured_generate('terra', client)
        return {'response': {'usage': {}}}

    usage = run(2)['response']['usage']
    assert usage['generation_calls'] == usage['terra_calls'] == 2
    assert usage['total_tokens'] == 43 and usage['reported_input_tokens'] == 30
    with pytest.raises(TutorModelError) as info:
        run(1)
    assert info.value.turn_usage['failed_calls'] == 1
    assert info.value.turn_usage['unreported_calls'] == 1
    assert info.value.turn_usage['total_tokens'] is None


@pytest.mark.parametrize('failure, count_calls, sent', [
    ('disabled', 0, 0), ('tokens', 1, 0), ('budget', 1, 0), ('network', 1, 1),
])
def test_solver_preflight_is_not_a_billed_generation(monkeypatch, tmp_path, failure, count_calls, sent):
    from app.ocr.terra import TerraVisionClient, TerraVisionError
    from app.ocr.terra_budget import TerraBudget
    from app.tutor.solver_config import SOL_MODEL
    from app.tutor.solver_text import SolverTextTutorClient

    calls = []
    budget = TerraBudget(tmp_path / 'budget.sqlite', limit_nanos=0 if failure == 'budget' else 400_000_000)
    monkeypatch.setattr(TerraVisionClient, 'budget', lambda _: budget)

    def request(_self, endpoint, _payload):
        calls.append(endpoint)
        if endpoint == '/responses/input_tokens':
            return {'input_tokens': 20_001 if failure == 'tokens' else 42}
        raise TerraVisionError('connection lost')

    monkeypatch.setattr(TerraVisionClient, '_request', request)
    client = SolverTextTutorClient(
        TerraVisionClient('fixture', enabled=failure != 'disabled', model=SOL_MODEL), model=SOL_MODEL)

    @measure_turn
    def turn():
        return measured_generate('tutor', client, {'target_text': 'x+1=3'}, {}, 'first_hint')

    with pytest.raises(TutorModelError) as error:
        turn()
    counts = error.value.turn_usage
    assert counts['model_attempts'] == 1
    assert counts['input_token_calls'] == calls.count('/responses/input_tokens') == count_calls
    assert counts['preflight_rejections'] == 1 - sent
    assert counts['queue_rejections'] == 0
    assert counts['generation_calls'] == counts['sol_calls'] == calls.count('/responses') == sent
    assert counts['unreported_calls'] == counts['unpriced_calls'] == counts['failed_calls'] == sent
    assert counts['total_tokens'] == (None if sent else 0)
    assert budget.snapshot()['reserved_or_unknown_usd'] == (0.3 if sent else 0)


def test_concurrent_requests_isolate_token_reports():
    together = Barrier(2, timeout=5)

    @measure_turn
    def run(n):
        def call():
            together.wait()
            return {'usage': {'input_tokens': n, 'output_tokens': n+1}}
        client = Mock()
        client.generate.side_effect = call
        return {'response': measured_generate('tutor', client)}

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, [2, 7]))
    assert [r['response']['usage']['total_tokens'] for r in results] == [5, 15]


def test_truncated_generation_retains_actual_usage_without_publishing_response(monkeypatch):
    event = {'choices': [{'delta': {'content': '일부'}, 'finish_reason': 'length'}],
             'usage': {'prompt_tokens': 21, 'completion_tokens': 3}}
    stream = BytesIO(('data: ' + json.dumps(event) + '\n\ndata: [DONE]\n').encode())
    monkeypatch.setattr('app.tutor.session_model.urlopen', Mock(return_value=stream))
    monkeypatch.setenv('DIDGO_TUTOR_URL', 'http://127.0.0.1:8091/v1')
    monkeypatch.setenv('DIDGO_TUTOR_MODEL', 'qwen3vl-4b-base-tutor')
    monkeypatch.setenv('DIDGO_TUTOR_PROFILE', 'standard')

    @measure_turn
    def run():
        measured_generate('tutor', OpenAICompatibleTutorClient(), {'target_text': '2x+3=9'}, {}, 'hint')

    with pytest.raises(TutorModelError) as info:
        run()
    usage = info.value.turn_usage
    assert usage['failed_calls'] == 1 and usage['unreported_calls'] == 0
    assert usage['total_tokens'] == 24


def test_slot_released_on_error_and_no_phantom_calls_when_queue_is_full(monkeypatch):
    slots = Mock()
    slots.acquire.side_effect = [True, False]
    monkeypatch.setattr(inference, '_slots', lambda provider: slots)
    with pytest.raises(ValueError), model_slot('tutor'):
        raise ValueError()
    client = Mock()

    def call():
        with model_slot('tutor'):
            pytest.fail('a saturated provider was invoked')

    client.generate.side_effect = call

    @measure_turn
    def invoke():
        return measured_generate('tutor', client)

    with pytest.raises(ModelBusy) as error:
        invoke()
    assert error.value.turn_usage['queue_rejections'] == 1
    assert error.value.turn_usage['model_attempts'] == 1
    assert error.value.turn_usage['preflight_rejections'] == 0
    assert error.value.turn_usage['generation_calls'] == 0
    slots.release.assert_called_once()


def test_current_review_and_policy_override_raw_model_judgement():
    raw = {'judgement': 'correct', 'current_judgement': 'undetermined'}
    response = {'action': 'request_attempt', 'visual_review': raw,
                'verification': {'reason_code': 'visual_ai_review_only'}, 'reason': 'uncertain_work'}
    assert verdict(response) == ('held', 'uncertain_work')
    assert verdict(dict(response, action='ask_confirmation'))[0] == 'held'

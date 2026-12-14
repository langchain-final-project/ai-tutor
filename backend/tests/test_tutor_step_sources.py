"""Mixed input provenance must survive saving, retries, routing and review."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event

import pytest

from app.ocr.llama import OCRError
from app.tutor.inference import TutorModelError
from app.tutor.session_service import run_turn
from app.tutor.terra_tutor_prompt import build_terra_prompt
from app.tutor.work_photo import WorkPhotoLine, WorkPhotoReads
from app.tutor_api import TutorTurnBody
from test_notebook_tutor import NotebookSolver, decode, page
from test_step_feedback import statuses
from test_tutor_api import problem, start, tutor, turn
from test_tutor_policy import PROBLEM, request
from test_tutor_verdict_guard import CENTER, OppositeReview, center_request, value
from test_verified_tutor_paths import no_inference


def test_mixed_sources_survive_retry_history_and_end(tutor):
    _, _, client, runner, _ = tutor
    snapshot = start(client, problem(client))
    assert snapshot['step_sources'] is True
    endpoint = f"/tutor-sessions/{snapshot['id']}"
    body = dict(turn(intent='submit'), work_input_mode='handwriting', notebook=[page()])
    body['steps'] = [{'id': f's{i}', 'text': line, 'state': 'active', 'source': source}
                     for i, (source, line) in enumerate([
                         ('corrected', '2x+4=3x-3'), ('photo', '4=x-3'),
                         ('keyboard', '7=x'), ('handwriting', 'x=7')])]

    def once(*_):
        if len(runner.calls) == 1:
            raise TimeoutError('timeout')

    runner.hook = once
    assert client.post(endpoint + '/turns', json=body).status_code == 503
    pending = client.get(endpoint).json()['pending_request']
    assert pending['steps'] == body['steps']
    assert pending['work_input_mode'] == body['work_input_mode']
    corrected = deepcopy(body)
    corrected['steps'][1]['source'] = 'corrected'
    assert client.post(endpoint + '/turns', json=corrected).status_code == 409
    submitted = client.post(endpoint + '/turns', json=body)
    assert submitted.status_code == 200, submitted.text
    event = submitted.json()['events'][-1]
    assert event['steps'] == body['steps'] and event['work_input_mode'] == 'handwriting'
    assert client.post(endpoint + '/turns', json=body).json() == submitted.json()
    assert len(runner.calls) == 2
    end = dict(corrected, request_id='end-mixed-steps', expected_revision=1)
    end.pop('intent')
    saved = client.post(endpoint + '/end', json=end)
    assert saved.status_code == 200, saved.text
    assert client.get(endpoint).json()['state']['last_steps'] == corrected['steps']


def test_legacy_payload_still_hashes_without_null_source():
    body = dict(turn(intent='submit'), steps=request('submit', 'x=7')['steps'])
    assert TutorTurnBody.model_validate(body).stored_payload(
        {'notebook', 'notebook_ref', 'notebook_reset', 'work_input_mode', 'schedule_review'}) == body


def test_confirmed_transcript_is_not_a_math_verdict():
    body = dict(request('submit', '2x+4=3x-3', 'x=9'), work_input_mode='handwriting')
    body['steps'][0]['source'] = 'keyboard'
    body['steps'][1]['source'] = 'corrected'
    checked = no_inference(PROBLEM, body)
    assert checked['state']['last_steps'] == body['steps']
    assert statuses(checked['response']) == ['correct', 'first_error']
    assert not checked['state']['solved']
    body['steps'][0].update(state='uncertain', source='photo')
    assert no_inference(PROBLEM, body)['response']['verification']['earliest_unresolved_step_id'] == 's1'


def test_changing_source_only_rechecks_ocr_disagreement_per_line():
    solver = OppositeReview()
    item = value(CENTER)
    body = center_request(9, 'keyboard')
    for step in body['steps']:
        step['source'] = 'corrected'
    body['steps'][3]['source'] = 'handwriting'
    body['steps'][4]['source'] = 'photo'
    first = run_turn(item, {}, [], body, visual_client=solver)
    assert first['response']['reason'] == 'transcription_conflict'
    assert first['response']['text_verification']['ocr_step_ids'] == ['s4', 's5']
    assert statuses(first['response'])[:4] == ['correct'] * 3 + ['uncertain']
    body['steps'][3]['source'] = 'corrected'
    again = run_turn(item, first['state'], [], body, visual_client=solver)
    assert len(solver.contexts) == 2
    assert solver.contexts[-1]['changed_step_ids'] == ['s4']
    assert again['response']['reason'] == 'confirmed_work_conflict'
    assert again['response']['text_verification']['ocr_step_ids'] == ['s5']
    assert statuses(again['response'])[3] == 'first_error'
    instructions, metadata = build_terra_prompt(item, solver.contexts[-1], text_only=False)
    assert 'corrected' in instructions and metadata['steps'][4]['source'] == 'photo'


def test_identical_review_reuses_completion_but_new_confirmation_is_reviewed():
    solver = NotebookSolver(complete=True)
    body = dict(request('submit', 'x=7'), notebook=[page(diagram=True)], work_input_mode='handwriting')
    body['steps'][0]['source'] = 'handwriting'
    first = run_turn(PROBLEM, {}, [], body, visual_client=solver)
    same = run_turn(PROBLEM, first['state'], [], body, visual_client=solver)
    assert len(solver.contexts) == 1
    assert same['state']['attempts'] == first['state']['attempts']
    amended = deepcopy(body)
    amended['steps'][0]['source'] = 'corrected'
    run_turn(PROBLEM, same['state'], [], amended, visual_client=solver)
    assert len(solver.contexts) == 2
    assert solver.contexts[-1]['changed_step_ids'] == ['s1']


@pytest.mark.parametrize('source', ['corrected', 'keyboard', 'photo'])
def test_unrelated_pen_pixels_cannot_override_non_pen_lines(source):
    body = dict(request('submit', 'x=14/(2)'), notebook=[page()], work_input_mode='handwriting')
    body['steps'][0]['source'] = source
    assert no_inference(PROBLEM, body)['response']['tool_supported']


def test_model_cannot_discard_user_correction_as_ocr_candidate():
    class Misread(NotebookSolver):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated['result']['review']['steps'][0].update(role='ocr_candidate', judgement='undetermined')
            return generated

    body = dict(request('submit', '2x+4=3x-3', 'x=7'), notebook=[page(diagram=True)], work_input_mode='handwriting')
    body['steps'][0]['source'] = 'corrected'
    body['steps'][1]['source'] = 'handwriting'
    with pytest.raises(TutorModelError):
        run_turn(PROBLEM, {}, [], body, visual_client=Misread())


def test_visual_read_distinguishes_diagram_only_from_qwen_failure(tutor, monkeypatch):
    _, _, client, _, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}/work-photo"
    upload = {'file': ('diagram.png', decode(page(diagram=True)), 'image/png')}

    def check(*args, **kwargs):
        raise OCRError('simulated')

    for read, status in [(lambda *args, **kwargs: [], 'ok'), (check, 'failed')]:
        monkeypatch.setattr('app.submission_api.read_student_work', read)
        result = client.post(endpoint, data={'visual_work': 'true'}, files=upload)
        assert result.status_code == 200
        assert result.json()['lines'] == []
        assert result.json()['transcription_status'] == status


def test_versioned_photo_retries_scope_by_session_revision_mode_and_digest(tutor, monkeypatch):
    _, _, client, _, _ = tutor
    session = start(client, problem(client))
    other = start(client, problem(client))
    calls = []

    def recognize(_backend, image, visual_work=False):
        calls.append((image, visual_work))
        if len(calls) == 1:
            raise OCRError('timeout')
        return [WorkPhotoLine(text='x=7', state='active')]

    def read(target=session, *, color='navy', diagram=False):
        upload = {'file': ('ink.png', decode(page(color=color)), 'image/png')}
        return client.post(f"/tutor-sessions/{target['id']}/work-photo",
                           params={'expected_revision': target['revision']},
                           data={'visual_work': diagram}, files=upload)

    monkeypatch.setattr('app.submission_api.read_student_work', recognize)
    assert read().status_code == 503
    assert read().json()['transcription_reused'] is False
    assert read().json()['transcription_reused'] is True
    assert read(other).json()['transcription_reused'] is False
    assert read(color='red').json()['transcription_reused'] is False
    assert read(diagram=True).json()['transcription_reused'] is False
    advanced = client.post(f"/tutor-sessions/{session['id']}/turns", json=turn()).json()
    assert read().status_code == 409
    assert read(advanced).json()['transcription_reused'] is False
    assert len(calls) == 6


def test_concurrent_retry_shares_work_and_failed_or_ambiguous_reads_are_retriable(monkeypatch):
    reads = WorkPhotoReads(capacity=1, ttl=10)
    started, release, waiting = Event(), Event(), Event()
    now = 1
    monkeypatch.setattr('app.tutor.work_photo.monotonic', lambda: now)
    ok = [WorkPhotoLine(text='x=7', state='active')]

    def slow():
        started.set()
        assert release.wait(5)
        return ok

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(reads.read, 'a', slow)
        try:
            assert started.wait(5)
            future = reads._pending['a']
            result = future.result

            def joined():
                waiting.set()
                return result()

            monkeypatch.setattr(future, 'result', joined)
            duplicate = pool.submit(reads.read, 'a', lambda: pytest.fail('duplicate OCR'))
            assert waiting.wait(5)
        finally:
            release.set()
        assert first.result() == (ok, False)
        assert duplicate.result() == (ok, True)
    now += 10
    assert reads.read('a', lambda: [WorkPhotoLine(text='?', state='uncertain')])[1] is False
    assert reads.read('a', lambda: [])[1] is False
    assert reads.read('a', lambda: ok)[1] is False
    assert reads.read('b', lambda: ok)[1] is False
    assert reads.read('a', lambda: ok)[1] is False

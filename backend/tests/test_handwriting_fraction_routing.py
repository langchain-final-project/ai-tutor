"""Keep recognition Qwen-only and review fraction pixels in the tutor request."""

from contextlib import contextmanager
from copy import deepcopy
import json

import pytest

from app.ocr.terra import MODEL
from app.tutor.handwriting_math import fraction_page_ids, needs_fraction_review
from app.tutor.notebook_input import notebook_images
from app.tutor.session_service import initial_state, run_turn
from app.tutor.visual_solver import TerraVisualSolver
from app.tutor.work_photo import read_student_work
from test_notebook_tutor import NotebookSolver, decode, page
from test_tutor_api import tutor, problem, start, turn


@pytest.mark.parametrize('expression,expected', [
    (r'\frac{1}{2}=0.5', False), ('1/2=0.5', False),
    (r'\frac{2}{k(k+1)}', True), ('2/k(k+1)', True),
    (r'\frac{2}{k}(k+1)', True), (r'\frac{1}{x^2+1}', True),
    (r'\frac{1}{\frac{2}{3}}', True), ('/2', True),
    ('／2', True), ('14 x 9 /', True), ('x=7', False),
])
def test_fraction_routing_includes_detached_denominators(expression, expected):
    assert needs_fraction_review([{'text': expression, 'state': 'active'}]) is expected
    assert not needs_fraction_review([{'text': expression, 'state': 'deleted'}])


def test_only_the_relevant_page_is_attached_and_unknown_legacy_rows_keep_originals():
    first, second = page(), {**page(color='red'), 'id': 'second'}
    steps = [{'id': 'ink-page-one-ocr', 'text': '/2', 'state': 'active'}]
    assert fraction_page_ids([first, second], steps) == {'page-one'}
    images = notebook_images([first, second], steps)
    assert len(images) == 1 and images[0]['data'] == decode(first)
    assert fraction_page_ids([first, second], [{**steps[0], 'id': 'legacy'}]) == {'page-one', 'second'}
    assert not notebook_images([first, second])
    assert len(notebook_images([first, second], include_all=True)) == 2


def test_photo_problem_ai_review_keeps_simple_handwriting_originals():
    from test_visual_tutor import problem
    from app.tutor.handwriting_math import needs_original_review

    work = {'id': 'ink-page-one-simple', 'text': 'x=7', 'state': 'active'}
    assert not needs_original_review(work)

    class ReadingDifference(NotebookSolver):
        def generate(self, value, context):
            images = {image['id']: image for image in value['_visual_images']}
            assert images['student-page-one']['data'] == decode(page())
            generated = super().generate(value, context)
            for step in generated['result']['review']['steps']:
                if step['step_id'] == work['id']:
                    step.update(role='ocr_candidate', judgement='undetermined')
            return generated

    solver = ReadingDifference()
    result = run_turn(problem(), initial_state(), [], {
        'intent': 'submit', 'student_text': '', 'steps': [work],
        'work_input_mode': 'handwriting', 'notebook': [page()]}, visual_client=solver)
    assert len(solver.contexts) == 1
    assert result['response']['visual_review']['verified'] is False
    assert not result['state']['independent_verified']


class Qwen:
    def __init__(self, lines):
        self.lines, self.calls = lines, []

    @contextmanager
    def connect(self):
        yield self

    def stream(self, image, prompt, *args, **kwargs):
        self.calls.append((image, prompt))
        yield {'type': 'complete', 'finish_reason': 'stop',
               'text': json.dumps({'lines': self.lines}), 'seconds': 0.1}


def test_recognition_never_makes_a_terra_call_even_for_a_fragmented_fraction(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError('OCR must not add another Terra request')
    monkeypatch.setattr('app.ocr.terra.TerraVisionClient.from_env', unexpected)
    lines = [{'text': '14 x 9', 'state': 'active'}, {'text': '/2', 'state': 'active'},
             {'text': '63', 'state': 'active'}]
    qwen = Qwen(lines)
    result = read_student_work(qwen, decode(page()))
    assert [row.model_dump() for row in result] == lines
    assert len(qwen.calls) == 1
    assert 'ONE expression on ONE JSON line' in qwen.calls[0][1]
    assert r'\frac{numerator}{entire denominator}' in qwen.calls[0][1]


def test_work_photo_and_tutor_share_one_terra_review_and_keep_pixels_out_of_metadata(tutor, monkeypatch):
    _, _, client, runner, _ = tutor
    session = start(client, problem(client))
    endpoint = f"/tutor-sessions/{session['id']}"
    notebook = page()
    rows = [{'text': '14 x 9', 'state': 'active'}, {'text': '/2', 'state': 'active'},
            {'text': '63', 'state': 'active'}]
    qwen = Qwen(rows)
    monkeypatch.setattr('app.submission_api.build_qwen_backend', lambda: qwen)
    calls = []

    class Transport:
        def generate_response(self, payload):
            calls.append(payload)
            context = json.loads(payload['input'][0]['content'][0]['text'])
            generated = NotebookSolver().generate({}, context)['result']
            return {'status': 'completed', 'model': MODEL, 'text': json.dumps(generated), 'usage': {}}

    solver = TerraVisualSolver(Transport())
    monkeypatch.setattr(type(runner), '__call__', lambda self, p, s, e, r: run_turn(p, s, e, r, visual_client=solver))
    recognized = client.post(endpoint + '/work-photo', files={
        'file': ('work.png', decode(notebook), 'image/png')})
    assert recognized.status_code == 200, recognized.text
    assert not calls and len(qwen.calls) == 1
    body = {**turn('fraction-layout-review', intent='submit'), 'student_text': '',
            'steps': [{'id': f'ink-page-one-{i}', **row} for i, row in enumerate(recognized.json()['lines'])],
            'notebook': [notebook]}
    reviewed = client.post(endpoint + '/turns', json=body)
    assert reviewed.status_code == 200, reviewed.text
    payload, = calls
    parts = payload['input'][0]['content']
    assert len([part for part in parts if part['type'] == 'input_image']) == 1
    assert all('data:image' not in part['text'] for part in parts if part['type'] == 'input_text')
    context = json.loads(parts[0]['text'])
    assert context['student_notebook'][0]['has_diagram'] is False
    assert context['steps'][-1]['id'] == 'ink-image-page-one'
    assert context['student_text_source'] == 'handwriting'
    assert client.post(endpoint + '/turns', json=body).status_code == 200
    assert len(calls) == 1  # Retried HTTP request is idempotent, not a new hint.


def test_original_changes_invalidate_completion_and_same_original_reuses_completion():
    value = {'target_text': '2(x+2)=3(x-1)', 'target_confirmed': True, 'subject': 'mathematics'}
    solver = NotebookSolver(complete=True)
    request = {'intent': 'submit', 'student_text': '', 'steps': [
        {'id': 'ink-page-one-ocr', 'text': r'\frac{14}{2(x+1)}', 'state': 'active'}],
        'notebook': [page()]}
    original = deepcopy(request)
    first = run_turn(value, initial_state(), [], request, visual_client=solver)
    assert first['state']['visual_tutoring']['status'] == 'completed'
    again = run_turn(value, first['state'], [], request, visual_client=solver)
    assert again['response']['action'] == 'tutor_complete' and len(solver.contexts) == 1
    changed = run_turn(value, first['state'], [], {**request, 'notebook': [page(color='red')]}, visual_client=solver)
    assert len(solver.contexts) == 2
    assert changed['state']['last_work_fingerprint'] != first['state']['last_work_fingerprint']
    assert request == original


def test_keyboard_input_does_not_auto_attach_fraction_pixels():
    value = {'target_text': '2x+3=7', 'target_confirmed': True}
    class NoVision:
        def generate(self, *args):
            raise AssertionError('Manually entered fractions use the text verifier')
    checked = run_turn(value, initial_state(), [], {'intent': 'submit', 'student_text': '',
        'work_input_mode': 'keyboard', 'notebook': [page()],
        'steps': [{'id': 'answer', 'text': 'x=4/2', 'state': 'active'}]}, visual_client=NoVision())
    assert checked['response']['tool_supported']


def test_switching_back_to_simple_work_does_not_keep_the_old_visual_completion():
    from app.tutor.completion import tutoring_status
    from test_tutor_policy import Model
    value = {'target_text': '2(x+2)=3(x-1)', 'target_confirmed': True, 'subject': 'mathematics'}
    first = run_turn(value, initial_state(), [], {'intent': 'submit', 'student_text': '',
        'steps': [{'id': 'ink-page-one-ocr', 'text': '/2', 'state': 'active'}],
        'notebook': [page()]}, visual_client=NotebookSolver(complete=True))
    assert tutoring_status(first['state'])['status'] == 'completed'
    changed = run_turn(value, first['state'], [], {'intent': 'submit', 'student_text': '',
        'steps': [{'id': 'ink-page-one-ocr', 'text': '2x+4=3x+3', 'state': 'active'}],
        'notebook': [page(color='red')]}, model_client=Model())
    assert tutoring_status(changed['state'])['status'] == 'in_progress'

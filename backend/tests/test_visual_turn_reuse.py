"""Session-local reuse must not promote a model review to verified work."""

from copy import deepcopy
from hashlib import sha256
from unittest.mock import Mock

import pytest

from app.tutor import visual_service
from app.tutor.session_model import TutorModelError
from app.tutor.session_service import initial_state, run_turn
from test_terra_text_fallback import TextReview, problem as text_problem
from test_visual_tutor import Solver as BaseSolver, problem, request


class Solver(BaseSolver):
    def generate(self, problem, context):
        generated = super().generate(problem, context)
        generated['result']['review']['request_kind'] = 'help'
        return generated



def submit(text='DM=3'):
    return request('submit', [{'id': 's1', 'state': 'active', 'text': text}], text='help me with the next step')


@pytest.mark.parametrize('work', ['DM=3', '6/2=6'])
def test_identical_submit_keeps_review_and_counts_attempt_and_hint_once(work, monkeypatch):
    classify = Mock(wraps=visual_service.needs_visual_classification)
    monkeypatch.setattr(visual_service, 'needs_visual_classification', classify)
    value, solver = problem(), Solver()
    first = run_turn(value, initial_state(), [], submit(work), visual_client=solver)
    assert classify.call_count == 1
    assert first['state']['hint_count'] == 1
    state = first['state']
    for index in range(2):
        again = run_turn(value, state, [], dict(submit(work), request_id=f'repeat-{index}'), visual_client=solver)
        response, state = again['response'], again['state']
        assert response['source'] == 'saved_visual_turn'
        assert response['usage']['cache_hit'] and response['usage']['total_tokens'] == 0
        assert response['visual_review'] == first['response']['visual_review']
        assert response.get('numeric_checks') == first['response'].get('numeric_checks')
        assert response['action'] == 'request_attempt' and response['guidance']['kind'] == 'notice'
        assert response['verification']['judgement'] == 'undetermined'
        assert 'AB=12' not in str(response)
        assert not state['solved'] and not state['independent_verified'] and not state['answer_revealed']
        for field in ('attempts', 'hint_count', 'consecutive_errors', 'visual_learning', '_help_progress'):
            assert state[field] == first['state'][field]
    assert len(solver.contexts) == 1
    assert 'visual_solution' not in visual_service.public_state(state)


@pytest.mark.parametrize('change', ['step', 'question', 'target', 'pending', 'review_goal', 'mode',
                                    'notebook_reset', 'schema', 'policy', 'assessment', 'image'])
def test_changed_review_inputs_invalidate_submit(change):
    value, solver, payload = problem(), Solver(), submit()
    state = run_turn(value, initial_state(), [], payload, visual_client=solver)['state']
    if change == 'step':
        payload = submit('DM=4')
    elif change == 'question':
        payload['student_text'] = '왜 이렇게 되나요?'
    elif change == 'target':
        value['input_version_number'] += 1
    elif change == 'pending':
        state['visual_learning']['pending_check'] = {'id': 'check', 'concept_id': None, 'question': '왜 그런가요?'}
    elif change == 'review_goal':
        value['learning_context'] = {'review_goal': '중점의 의미'}
    elif change == 'mode':
        payload['work_input_mode'] = 'handwriting'
    elif change == 'notebook_reset':
        payload['notebook_reset'] = True
    elif change in {'schema', 'policy'}:
        state['visual_solution'][f'{change}_version'] = 'old'
    elif change == 'assessment':
        value['attempt_mode'] = 'independent'
    else:
        value['_visual_images'][0].update(data=b'changed', sha256=sha256(b'changed').hexdigest())
    again = run_turn(value, state, [], payload, visual_client=solver)
    assert len(solver.contexts) == 2 and not again['response']['usage'].get('cache_hit')
    if change == 'assessment':
        assert again['response']['action'] == 'undetermined'
        assert not again['response']['visual_review']['steps']


@pytest.mark.parametrize('damage', ['image', 'condition'])
def test_saved_review_still_validates_image_and_evidence(damage):
    value, solver = problem(), Solver()
    state = run_turn(value, initial_state(), [], submit(), visual_client=solver)['state']
    if damage == 'image':
        value['_visual_images'][0]['data'] = b'changed'
    else:
        state['visual_solution']['turn']['review']['steps'][0]['condition_ids'] = ['missing']
    before = deepcopy(state)
    with pytest.raises(TutorModelError):
        run_turn(value, state, [], submit(), visual_client=solver)
    assert state == before and len(solver.contexts) == 1


@pytest.mark.parametrize('issue', ['missing', 'uncertain', 'leak', 'question'])
def test_partial_uncertain_or_blocked_review_can_retry_unchanged_work(issue):
    class RetrySolver(Solver):
        def generate(self, value, context):
            generated = super().generate(value, context)
            result = generated['result']
            if len(self.contexts) == 1:
                if issue == 'missing':
                    result['review']['steps'].clear()
                elif issue == 'uncertain':
                    result['solution']['conditions'][0]['uncertain'] = True
                elif issue == 'leak':
                    result['guidance']['next_step'] = '정답은 AB=12입니다.'
                else:
                    result['review']['steps'][0]['role'] = 'question'
            return generated

    value, solver = problem(), RetrySolver()
    first = run_turn(value, initial_state(), [], submit(), visual_client=solver)
    assert 'AB=12' not in str(first['response'])
    again = run_turn(value, first['state'], [], submit(), visual_client=solver)
    assert len(solver.contexts) == 2
    assert again['response']['action'] == 'next_step'
    assert again['state']['attempts'] == 1


def test_failed_review_preserves_previous_work_and_can_retry():
    value, solver = text_problem(), TextReview()
    state = run_turn(value, initial_state(), [], request(), text_client=solver)['state']
    before = deepcopy(state)
    payload = request('submit', text='합=1-1/66, a=1')
    solver.fail = True
    with pytest.raises(TutorModelError):
        run_turn(value, state, [], payload, text_client=solver)
    assert before == state
    solver.fail = False
    again = run_turn(value, state, [], payload, text_client=solver)
    assert len(solver.contexts) == 3 and again['state']['attempts'] == 1


def test_inline_text_reuses_synthetic_row_but_only_reveals_on_answer_request():
    value, solver = text_problem(), TextReview()
    class HelpTextReview(TextReview):
        def generate(self, problem, context):
            generated = super().generate(problem, context)
            generated['result']['review']['request_kind'] = 'help'
            return generated
    solver = HelpTextReview()
    payload = request('submit', text='1/2')
    first = run_turn(value, initial_state(), [], payload, text_client=solver)
    # An unsolicited model request_kind cannot spend the student's hint.
    assert first['response']['action'] == 'work_confirmation'
    again = run_turn(value, first['state'], [], payload, text_client=solver)
    assert again['response']['source'] == 'saved_text_turn' and again['state']['hint_count'] == 0
    hint = run_turn(value, again['state'], [], request('hint'), text_client=solver)
    assert hint['response']['source'] == 'saved_text_turn' and 'a=1' not in hint['response']['message']
    assert not hint['state']['answer_revealed']
    answer = run_turn(value, hint['state'], [], request('answer'), text_client=solver)
    assert len(solver.contexts) == 1 and answer['response']['source'] == 'saved_text_turn'
    assert answer['response']['message'].startswith('a=1') and answer['state']['answer_revealed']
    run_turn(value, first['state'], [], request('hint', text='왜 이렇게 되나요?'), text_client=solver)
    assert len(solver.contexts) == 2

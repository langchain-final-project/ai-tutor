"""Correct line-by-line submissions must not become implicit hints."""
import pytest
from app.tutor.session_service import run_turn

class NoModel:
    def generate(self,*args,**kwargs):
        raise AssertionError('Correct submissions must not request a model hint')

def request(intent,*lines):
    return {'intent':intent,'student_text':'','steps':[
        {'id':str(i),'text':line,'state':'active'} for i,line in enumerate(lines)]}

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_correct_partial_submission_is_neutral_and_completion_stays_unassisted(mode):
    problem={'id':1,'input_version_number':1,'subject':'mathematics',
        'target_text':'2x+3=17','source_text':'2x+3=17','attempt_mode':mode}
    first=run_turn(problem,{},[],request('submit','2x=14'),model_client=NoModel())
    assert first['response']['action'] == ('work_confirmation' if mode == 'practice' else 'continue')
    assert first['state']['hint_count'] == 0 and not first['state']['assisted']
    assert '2로' not in first['response']['message'] and 'x=7' not in first['response']['message']
    final=run_turn(problem,first['state'],[],request('submit','2x=14','x=7'),model_client=NoModel())
    assert final['state']['solved'] and not final['state']['assisted']
    assert final['state']['hint_count'] == 0
    if mode != 'practice':
        assert final['state']['independent_verified']

@pytest.mark.parametrize('intent,line',[('hint','2x=14'),('more_help','2x=14')])
def test_explicit_help_still_counts(intent,line):
    problem={'id':1,'input_version_number':1,'subject':'mathematics',
        'target_text':'2x+3=17','source_text':'2x+3=17'}
    from test_tutor_policy import Model
    result=run_turn(problem,{},[],request(intent,line),model_client=Model())
    assert result['state']['assisted'] and result['state']['hint_count'] == 1


def test_correcting_a_real_error_does_not_erase_help_history():
    from test_tutor_policy import Model
    problem={'id':1,'input_version_number':1,'subject':'mathematics',
        'target_text':'2x+3=17','source_text':'2x+3=17'}
    wrong=run_turn(problem,{},[],request('hint','2x=20'),model_client=Model())
    corrected=run_turn(problem,wrong['state'],[],request('submit','2x=14'),model_client=NoModel())
    assert corrected['response']['action'] == 'work_confirmation'
    assert corrected['state']['hint_count'] == wrong['state']['hint_count'] == 1
    assert corrected['state']['assisted']

@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_incorrect_submission_marks_line_without_help(mode):
    problem={'id':1,'input_version_number':1,'subject':'mathematics',
        'target_text':'2x+3=17','source_text':'2x+3=17','attempt_mode':mode}
    result=run_turn(problem,{},[],request('submit','2x=20'),model_client=NoModel())
    assert result['response']['action'] == 'retry'
    assert result['response']['verification']['judgement'] == 'incorrect'
    assert result['response']['verification']['first_error_step_id'] == '0'
    assert not result['state']['assisted'] and result['state']['hint_count'] == 0

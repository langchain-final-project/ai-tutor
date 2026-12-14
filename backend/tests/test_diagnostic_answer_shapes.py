"""Answer-only completion checks, with real exam and remediation storage."""
from contextlib import closing
import sqlite3

import pytest

from app.db import diagnostics, level_tests
from app.db.solution_records import solution_connection
from app.tutor import diagnostic, diagnostic_generation as generation, level_test_supply as supply
from app.tutor.unit_type_matcher import DEFAULT_BANK
from test_tutor_api import tutor
from test_level_tests import begin, change
from test_diagnostic_generation import bank, source, _register


@pytest.mark.parametrize('answer', ['-11', '(-11)', '-22/2', r'-\frac{22}{2}', '-11.0'])
def test_final_integer_fraction_and_decimal_remain_equivalent(answer):
    item={'expected_answer':'-11','target_text':'(+5)+(-6)+(-10)','question_text':'calculate'}
    assert supply.judge(item,answer)=='correct'


@pytest.mark.parametrize('answer', ['(+5)+(-6)+(-10)', '(-1)+(-10)', '-11+0', '-11*1', '-22/2+0', '(-22+0)/2'])
def test_copied_or_unfinished_arithmetic_is_incorrect(answer):
    item={'expected_answer':'-11','target_text':'(+5)+(-6)+(-10)','question_text':'calculate'}
    assert supply.judge(item,answer)=='incorrect'
    assert diagnostic.grade(item,answer) is False


@pytest.mark.parametrize('answer', ['1/2','2/4','0.5','.5',r'\frac{1}{2}',r'\dfrac{2}{4}','(+1)/(+2)'])
def test_fraction_and_decimal_notation_remains_valid(answer):
    item={'expected_answer':'1/2','target_text':'1/4+1/4','question_text':'calculate'}
    assert supply.judge(item,answer)=='correct'
    assert diagnostic.grade(item,answer) is True


@pytest.mark.parametrize(('official','answer','expected'), [
    ('x=3','x=6/2','correct'), ('x=3','3.0','correct'),
    ('x=3','x=1+2','incorrect'), ('x=3','(6+0)/2','incorrect'),
    ('(1/2,-3)','(0.5,-6/2)','correct'), ('(1/2,-3)','(1/4+1/4,-3)','incorrect'),
    ('2,3','3,2','correct'), ('2,3','1+1,3','incorrect'),
    ('3개','3개','correct'), ('3개','1+2개','incorrect'),
    ('2x+1','1+2x','correct'),
])
def test_numeric_components_are_final_but_required_symbolic_answers_are_preserved(official,answer,expected):
    item={'expected_answer':official,'target_text':'answer the question','question_text':'find the value'}
    assert supply.judge(item,answer)==expected


@pytest.mark.parametrize('answer',['x=1+2','1+2','6/2+0'])
def test_legacy_equation_diagnostics_also_require_a_final_value(answer):
    assert diagnostic.grade({'target_text':'2x+6=12'},answer) is False


def test_first_exam_submission_records_unfinished_arithmetic_as_incorrect(tutor):
    database,_,client,_,owner=tutor
    initial=begin(client,'final-shape-exam')
    with solution_connection(database) as connection:
        stored=level_tests._owned(connection,owner,initial['id'])
    item=stored['items'][0]
    literal=supply._COUNT.sub('',supply._normalize_answer(item['expected_answer']))
    final_value=supply._number(literal)
    answer=f'({final_value})+0'
    visible=next(value for value in initial['items'] if value['id']==item['id'])
    payload={'request_id':'unfinished-exam-submit','answers':[change(visible,answer)]}
    response=client.post(f"/level-tests/{initial['id']}/submit",json=payload)
    assert response.status_code==200,response.text
    assert response.json()['score']['correct']==0
    with solution_connection(database) as connection:
        result=level_tests._owned(connection,owner,initial['id'])
        assert result['judgements'][item['id']]=='incorrect'
    assert client.post(f"/level-tests/{initial['id']}/submit",json=payload).json()==response.json()


def test_copies_cannot_earn_a_streak_or_a_higher_level_in_generated_practice(bank):
    origin=next(item for item in bank if item['id']=='M1_1_02_00043_00825.png')
    with closing(sqlite3.connect(':memory:')) as connection:
        _register(connection,origin)
        state=diagnostics.snapshot(connection,owner_id='owner',assessment_id='round')
        start=state['types'][0]['level']
        for index,kind in enumerate(('copy','correct','partial')):
            state=diagnostics.next_item(connection,owner_id='owner',assessment_id='round',
                expected_revision=state['revision'],bank_database=DEFAULT_BANK,type_code='7102018')
            item=diagnostics._read(connection,'owner','round')['current']
            answer=(item['target_text'].removeprefix('다음을 계산하시오. ') if kind=='copy' else item['expected_answer'] if kind=='correct'
                    else f"({item['expected_answer']})+0")
            if kind=='copy':
                assert supply.judge(item,answer)=='incorrect'
            state=diagnostics.answer(connection,owner_id='owner',assessment_id='round',
                expected_revision=state['revision'],item_id=item['id'],request_id=f'shape-{index}',answer=answer)
            assert state['types'][0]['streak']==(1 if kind=='correct' else 0)
            assert state['types'][0]['level']==(start+1 if kind=='correct' else max(1,start-1) if index==0 else start)
            assert state['types'][0]['completed'] is False


@pytest.mark.parametrize(('question','official','answer','verdict'),[
    ('2/4','1/2','2/4','incorrect'), ('8/2','4',r'\frac{8}{2}','incorrect'),
    ('8/2','4','4','correct'), ('1/4+1/4','1/2','2/4','correct'),
    ('1/4+1/4','1/2','1÷2','incorrect'), ('1/2','1/2','1/2','correct'),
])
def test_copied_division_is_not_mistaken_for_a_normal_fraction_answer(question,official,answer,verdict):
    item={'target_text':question,'question_text':question,'expected_answer':official}
    assert supply.judge(item,answer)==verdict
    assert diagnostic.grade(item,answer) is (verdict=='correct')


def test_already_final_decimal_is_not_treated_as_a_copied_calculation():
    assert supply.judge({'target_text':'4.0','question_text':'4.0','expected_answer':'4'},'4.0')=='correct'


@pytest.mark.parametrize(('official', 'answer', 'verdict'), [
    ('23', '2³', 'incorrect'), ('22', '2²', 'incorrect'), ('8', '2^3', 'incorrect'),
    ('23', '²³', 'pending'), ('23', '2₃', 'pending'), ('11/2', '1½', 'pending'),
    ('23', r'2\therefore3', 'pending'), ('23', r'\therefore ２３', 'correct'),
    ('1/2', '½', 'correct'), ('x=1/2', 'ｘ＝½', 'correct'),
    ('(1/2,3)', '(1÷2,3)', 'incorrect'), ('x=1/2', r'x=1\div 2', 'incorrect'),
    ('1/2', r'\(\frac{1}{2}\)', 'correct'), ('1/2', '1⁄2', 'correct'),
])
def test_level_test_normalizes_notation_without_concatenating_digits(official, answer, verdict):
    item = {'expected_answer': official, 'target_text': '값을 구하시오.', 'question_text': '값을 구하시오.'}
    assert supply.judge(item, answer) == verdict


def test_remediation_uses_the_same_bounded_notation():
    assert diagnostic.grade({'target_text': '1/4+1/4'}, '½') is True
    assert diagnostic.grade({'target_text': '2x=1'}, 'ｘ＝½') is True
    assert diagnostic.grade({'target_text': '2x=1'}, 'x=1÷2') is False

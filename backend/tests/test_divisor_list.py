import pytest
from app.tutor.number_properties import read_number_property, DIVISORS
from app.tutor.problem_target import prepare_target
from app.tutor.bank_type_matcher import question_focus
from app.tutor.session_service import run_turn
from test_correct_work_without_hint import NoModel, request


@pytest.mark.parametrize('text',['36의 약수를 모두 구하여라.','소인수분해를 이용하여 2^2×3^2의 약수를 모두 구하시오.'])
def test_divisor_list_is_classified_and_checks_exact_set(text):
    parsed=read_number_property(text)
    assert parsed.type_code==DIVISORS
    assert prepare_target(text).learning_type_code==DIVISORS
    assert question_focus(text)[0]==DIVISORS
    for wrong in ('1,2,3,4,6,9,12,18','1,2,3,4,5,6,9,12,18,36','1,1,2,3,4,6,9,12,18,36'):
        assert parsed.check_step(wrong,set())[:2]==(False,False)
    seen=set()
    assert parsed.check_step('36=2^2×3^2',seen,require_reasoning=True)[:2]==(True,False)
    assert parsed.check_step('36,18,12,9,6,4,3,2,1',seen,require_reasoning=True)[:2]==(True,True)


@pytest.mark.parametrize('mode',['practice','independent','review'])
def test_wrong_divisor_line_is_red_evidence_without_automatic_hint(mode):
    problem={'id':1,'input_version_number':1,'target_text':'36의 약수를 모두 구하여라.',
             'source_text':'36의 약수를 모두 구하여라.','attempt_mode':mode}
    result=run_turn(problem,{},[],request('submit','약수=1,2,3,6,36'),model_client=NoModel())
    assert result['response']['verification']['first_error_step_id']=='0'
    assert result['response']['action']=='retry'
    assert not result['state']['assisted'] and result['state']['hint_count']==0


def test_unsupported_divisor_conditions_are_not_mistaken_for_plain_listing():
    for text in ('36의 홀수인 약수를 모두 구하여라.','약수의 개수가 12개인 자연수를 모두 구하여라.',
                 '36의 약수 중 세 번째로 큰 수를 구하여라.'):
        assert read_number_property(text) is None


def test_bank_table_is_not_invented_as_an_answer_and_wrong_list_is_rejected():
    from app.tutor.number_properties import matches_number_property_answer
    problem=read_number_property('24의 약수를 모두 구하여라.')
    table='<table><tr><td>1</td><td>24</td></tr></table>'
    assert not matches_number_property_answer(problem,table)
    assert not matches_number_property_answer(problem,table+'약수:1,2,3,4,6,8,24')
    assert matches_number_property_answer(problem,table+'약수:1,2,3,4,6,8,12,24')


def test_prime_divisor_count_can_be_supported_by_prime_decomposition():
    problem=read_number_property('7의 약수의 개수를 구하여라.')
    seen=set()
    assert problem.check_step('7=7',seen,require_reasoning=True)[:2]==(True,False)
    assert problem.check_step('2',seen,require_reasoning=True)[:2]==(True,True)

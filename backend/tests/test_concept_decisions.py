"""Verify the three concept decisions and their independent learning cycles."""

import json
from collections import Counter
from pathlib import Path

import pytest
from app.db.student_store import bank_connection
from app.tutor.concept_decisions import (
    CONCEPT_DECISION_TYPES,
    FUNCTION_DEFINITION,
    MULTIPLICATION_LAW,
    SYSTEM_SOLUTION_COUNT,
    DistributedValue,
    FunctionDecision,
    LawIdentification,
    curated_concept_decision_target,
    read_concept_decision,
)
from app.tutor.learning_catalog import load_catalog
from app.tutor.unit_type_matcher import DEFAULT_BANK
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import new_tutor, turn
from test_tutor_238_learning_flow import _check_cycle

learner = _learner_fixture

LAW = ('각 단계에 이용된 곱셈의 계산 법칙과 달라진 부분을 말하여라.\n'
       '(가) $2×3×5=2×5×3$\n(나) $2×5×3=(2×5)×3$')
LAW_OPTIONS = ('\n① (가) 교환법칙, (나) 분배법칙\n② (가) 교환법칙, (나) 결합법칙'
               '\n③ (가) 결합법칙, (나) 교환법칙\n④ (가) 결합법칙, (나) 분배법칙'
               '\n⑤ (가) 분배법칙, (나) 교환법칙')
LAW_CHOICE = LAW + LAW_OPTIONS
DISTRIBUTION = '세 유리수 a,b,c에 대하여 a×c=15, a×(b−c)=−10일 때, a×b의 값을 구하여라.'
FUNCTION = ('대응 {(1, 2), (1, 3), (2, 3)}에서 y가 x의 함수인지 판단하고 그 이유를 설명하여라.')
SYSTEM = '다음 연립방정식의 해의 개수를 구하여라. $x+2y=3$, $y=(3-x)/2$.'


def test_multiplication_checks_structure_not_an_equal_result():
    problem = read_concept_decision(LAW)
    assert problem.laws == ('교환', '결합')
    assert problem.check_step('(가) 결합법칙', set())[:2] == (False, False)
    assert problem.check_step('(가) 교환법칙 (나) 결합법칙', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(가) 교환법칙 (나) 결합법칙', set())[:2] == (True, True)
    direct = read_concept_decision('3×(2−1)=3×2−3×1에서 사용한 곱셈의 계산 법칙은?')
    assert direct.laws == ('분배',)
    problem = read_concept_decision(DISTRIBUTION)
    resolved = set()
    assert problem.check_step('45', resolved)[:2] == (False, False)
    assert problem.check_step('5', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('a×b=2+3', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('a×b=15−10', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('a×(b−c)=a×b−a×c', resolved)[:2] == (True, False)
    assert problem.check_step('a×b=−10+15', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('answer', ['2', '2번', '②', '답은 2번', '정답은 2번', '답: ②', '정답은 2번입니다.', '답은 ②번이에요'])
def test_multiplication_law_choice_number_maps_to_confirmed_option(answer):
    problem = read_concept_decision(LAW_CHOICE)
    assert problem.answer_options[1] == ('교환', '결합')
    assert problem.check_step(answer, set())[:2] == (True, True)
    assert problem.explain().startswith('②, (가) 교환법칙, (나) 결합법칙')


def test_law_choice_is_not_hardcoded_and_does_not_bypass_reasoning():
    swapped = LAW_CHOICE.replace('② (가) 교환법칙, (나) 결합법칙', '② (가) 결합법칙, (나) 교환법칙').replace(
        '③ (가) 결합법칙, (나) 교환법칙', '③ (가) 교환법칙, (나) 결합법칙')
    problem = read_concept_decision(swapped)
    assert problem.check_step('답은 2번', set())[:2] == (False, False)
    assert problem.check_step('3번', set())[:2] == (True, True)
    resolved = set()
    assert problem.check_step('③', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(가) 두 인수의 순서를 바꾸었다', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(나) 괄호로 묶는 위치가 바뀌었다', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('answer', ['1번', '③', '4번', '5', '6번'])
def test_wrong_law_choice_is_an_error_not_an_unreadable_line(answer):
    resolved = set()
    result = read_concept_decision(LAW_CHOICE).check_step(answer, resolved)
    assert result[:2] == (False, False)
    assert result[2] in {'multiplication_law_mismatch', 'multiplication_law_choice_range'}
    assert resolved == set()


@pytest.mark.parametrize('text', [LAW, LAW_CHOICE.replace('②', '⑥'), LAW_CHOICE.replace('결합법칙\n③', '판독불가\n③')])
def test_missing_or_unreadable_law_options_are_not_guessed(text):
    problem = read_concept_decision(text)
    assert not problem.answer_options
    with pytest.raises(ValueError):
        problem.check_step('2번', set())


def test_choice_number_works_with_original_latex_calculation_and_student_api(learner):
    _, _, client, _, _ = learner
    text = ('다음 계산 과정 중 (가), (나)에 이용된 곱셈의 계산 법칙을 바르게 나열한 것은?\n'
            r'\(\begin{array}{l}(-2.5)\times(+1.7)\times(-4)\\'
            r'=(-2.5)\times(-4)\times(+1.7)\\'
            r'=\{(-2.5)\times(-4)\}\times(+1.7)\\=10\times(+1.7)=17\end{array}\)'
            + LAW_OPTIONS)
    problem = read_concept_decision(text)
    assert problem.laws == ('교환', '결합')
    source = new_tutor(client, text)
    saved, _ = turn(client, source['id'], lines=['답은 2번'])
    assert saved['events'][-1]['response']['verification']['judgement'] == 'correct'
    assert saved['events'][-1]['response']['verification']['completion'] == 'complete'
    assert saved['state']['solved'] is True


def test_function_counterexample_respects_actual_relation_and_domain():
    problem = read_concept_decision(FUNCTION)
    resolved = set()
    assert problem.check_step('함수이다', resolved)[:2] == (False, False)
    assert problem.check_step('함수가 아니다', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('(2,3),(2,4)', resolved)[:2] == (False, False)
    assert problem.check_step('x=1일 때 y=2와 y=3', resolved)[:2] == (True, False)
    assert problem.check_step('y는 x의 함수가 아니다', resolved, require_reasoning=True)[:2] == (True, True)
    missing = read_concept_decision('정의역: {1,2}. 대응 {(1,2)}에서 y가 x의 함수인지 말하여라.')
    assert missing.check_step('x=2에 대응하는 y가 없다; 함수가 아니다', set(), require_reasoning=True)[:2] == (True, True)
    positive = read_concept_decision('y=4x의 관계에서 y가 x의 함수인지 말하여라.')
    assert positive.check_step('y=5x', set())[:2] == (False, False)
    assert positive.check_step('y=4x; 함수이다', set(), require_reasoning=True)[:2] == (True, True)
    assert read_concept_decision('y가 x의 함수일 때 y=4x의 그래프 위 두 점을 구하여라.') is None


def test_system_count_checks_all_three_and_allows_alternate_work():
    coincide = read_concept_decision(SYSTEM)
    assert coincide.result == 'infinite'
    assert coincide.check_step('해가 두 개다', set())[:2] == (False, False)
    assert coincide.check_step('해가 무수히 많다 (두 직선은 평행하다)', set())[:2] == (False, False)
    assert coincide.check_step('0=0; 해가 무수히 많다', set(), require_reasoning=True)[:2] == (True, False)
    assert coincide.check_step('x+2y=3; 두 직선은 일치한다; 해가 무수히 많다', set(), require_reasoning=True)[:2] == (True, True)
    parallel = read_concept_decision('두 직선 $y=2x+1$, $y=2x+3$을 나타내는 연립방정식의 해의 개수를 구하여라.')
    assert parallel.check_step('0=0', set())[:2] == (False, False)
    assert parallel.check_step('0=7', set())[:2] == (False, False)
    assert parallel.check_step('0=2; 해가 없다', set(), require_reasoning=True)[:2] == (True, True)
    unique = read_concept_decision('연립방정식 $x=2$, $y=2x+1$의 해의 개수를 구하여라.')
    assert unique.check_step('(2, 6)', set())[:2] == (False, False)
    assert unique.check_step('(2, 5); 해가 한 개다', set(), require_reasoning=True)[:2] == (True, True)
    assert unique.check_step('D=1; 해가 한 개다', set(), require_reasoning=True)[:2] == (True, True)
    assert read_concept_decision('연립방정식 $x=2$, $y=2x+1$의 해를 구하여라.') is None


def test_concept_decision_stock_matches_sources_and_has_distinct_items():
    items, error = load_catalog()
    assert error is None
    codes = {MULTIPLICATION_LAW, FUNCTION_DEFINITION, SYSTEM_SOLUTION_COUNT}
    current = [item for item in items if item['type_code'] in codes]
    originals = [item for item in current if item.get('source_kind') != 'authored']
    assert Counter(item['type_code'] for item in originals) == {
        MULTIPLICATION_LAW: 5, FUNCTION_DEFINITION: 6, SYSTEM_SOLUTION_COUNT: 5,
    }
    assert len({item['source_id'] for item in current}) == len(current)
    assert {read_concept_decision(item['target_text']).result for item in originals
            if item['type_code'] == SYSTEM_SOLUTION_COUNT} == {'none', 'one', 'infinite'}
    file = Path(__file__).parents[1] / 'app' / 'tutor' / 'learning_curated_concept_decisions.json'
    with bank_connection(DEFAULT_BANK) as bank:
        entry = json.loads(file.read_text())[0]
        row = bank.execute('SELECT * FROM questions WHERE id=?', (entry['question_id'],)).fetchone()
        assert curated_concept_decision_target(row, entry)
        assert not curated_concept_decision_target(row, {**entry, 'source_answer_sha256': '0' * 64})
        assert not curated_concept_decision_target(row, {**entry, 'target_text': LAW})


def _law_work(problem):
    if isinstance(problem, DistributedValue):
        op = problem.operation
        return f'a×(b{op}c)=a×b{op}a×c', f'a×b={problem.value}'
    assert isinstance(problem, LawIdentification)
    reasons = {'교환': '두 인수의 순서를 바꾸었다', '결합': '괄호로 묶는 위치가 바뀌었다', '분배': '괄호 안의 각 항에 각각 곱했다'}
    return tuple(f'({label}) {law}법칙: {reasons[law]}' for label, law in zip(problem.labels, problem.laws, strict=True))


def _function_work(problem):
    assert isinstance(problem, FunctionDecision)
    if problem.relation == 'line':
        a, b, c = problem.data
        return f'y=({-a / b})x+({c / b})', '함수이다'
    witnesses = {'pairs': '(1,2),(1,3)', 'divisors': '(6,1),(6,2)', 'absolute': '(2,-2),(2,2)',
                 'odd_sum': '(1,2),(1,4)', 'pencil_case': '(1,0),(1,1)'}
    return witnesses[problem.relation], '함수가 아니다'


def _system_work(problem):
    if problem.result == 'one':
        a, b, _ = problem.rows[0]
        d, e, _ = problem.rows[1]
        return f'D={a*e-b*d}', '해가 한 개다'
    relation, count = (('두 직선이 일치한다', '해가 무수히 많다') if problem.result == 'infinite' else
                       ('두 직선이 평행하다', '해가 없다'))
    return *problem.equations, relation, count


@pytest.mark.parametrize(('code', 'prompt', 'wrong', 'work_for'), (
    (MULTIPLICATION_LAW, LAW, '(가) 결합법칙', _law_work),
    (FUNCTION_DEFINITION, FUNCTION, '함수이다', _function_work),
    (SYSTEM_SOLUTION_COUNT, SYSTEM, '해가 없다', _system_work),
))
def test_concept_decisions_reach_independent_and_review(learner, code, prompt, wrong, work_for):
    _, _, client, _, clock = learner
    source = new_tutor(client, prompt)
    assert source['type_match']['selected_type'] == {
        'source_topic_code': code, 'source_topic_name': CONCEPT_DECISION_TYPES[code][1],
    }
    _check_cycle(client, clock, source, code, wrong, work_for(read_concept_decision(prompt)), work_for)

"""확률 검증이 풀이 근거와 새 독립·복습 기록을 연결하는지 확인한다."""

from collections import Counter
from datetime import timedelta
from fractions import Fraction

import pytest

from app.tutor.learning_catalog import load_catalog, problem_key
from app.tutor.probability import (
    BASIC_PROBABILITY, COMPLEMENT, DICE_OUTCOMES, DIGIT_CARD_COUNT, FAVORABLE_COUNT,
    INDEPENDENT_EVENTS, ORDERED_COUNT, PROBABILITY_TYPES,
)
from app.tutor.problem_target import prepare_target
from app.tutor.session_service import run_turn
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn


HOLDOUT = ('공정한 주사위 한 개와 동전 한 개를 던질 때, 동전은 뒷면이 나오고 '
           '주사위에서 4 이상의 눈이 나올 확률을 구하여라.')
REPEATED_COIN = ('동전 한 개를 세 번 던진다. 동전은 공정하고 각 시행은 서로 영향을 주지 않는다. '
                 '앞면이 정확히 두 번 나올 확률을 구하여라.')
BOX_DRAW = ('두 상자 중 하나를 먼저 고른 뒤 그 상자에서 공 한 개를 무작위로 꺼낸다. '
            'A에는 흰 공 2개와 검은 공 1개, B에는 흰 공 1개와 검은 공 5개가 있다. ')
BOX_QUESTION = '흰 공을 꺼낼 확률을 구하여라.'


class NoModel:
    def generate(self, *args):
        raise AssertionError('원문 확인이나 검증 범위 밖 판정에는 모델을 호출하지 않는다.')


def test_five_distinct_bank_problems_for_each_probability_type():
    items, error = load_catalog()
    assert error is None
    items = [item for item in items if item['type_code'] in PROBABILITY_TYPES]
    assert Counter(item['type_code'] for item in items) == dict.fromkeys(PROBABILITY_TYPES, 5)
    assert len({item['source_id'] for item in items}) == len(items)
    assert len({problem_key(item['target_text']) for item in items}) == len(items)
    for item in items:
        target = prepare_target(item['target_text'])
        assert target.learning_type_code == item['type_code']
        problem = target.problem
        resolved = set()
        for line in (f'전체 경우의 수 = {problem.total}', f'조건에 맞는 경우의 수 = {problem.count}'):
            assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, False)
        if problem.type_code in {FAVORABLE_COUNT, DICE_OUTCOMES, ORDERED_COUNT, DIGIT_CARD_COUNT}:
            outcomes = ','.join(f"({','.join(map(str, outcome))})" for outcome in problem.favorable)
            assert problem.check_step(outcomes, resolved, require_reasoning=True)[:2] == (True, False)
        assert problem.check_step(str(problem.answer), resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('prompt', [
    '공정한 동전과 주사위를 던질 때, 조건을 만족할 확률을 구하여라.',
    '편향된 동전과 공정한 주사위를 던질 때, 앞면이 나오고 주사위에서 짝수가 나올 확률을 구하여라.',
    '주사위를 던져 첫 번째 눈이 짝수일 확률을 구하여라. (1) 두 번 (2) 세 번',
    '공정한 동전 두 개를 던질 때, 앞면이 나올 확률을 구하여라.',
    '공정한 주사위 세 개를 던질 때, 두 눈이 서로 다를 확률을 구하여라.',
    '공정한 주사위 세 개를 던질 때, 두 눈의 합이 4일 확률을 구하여라.',
    '1부터 4까지의 수가 적힌 정육면체 주사위를 던질 때, 짝수가 나올 확률을 구하여라.',
    '동전 한 개를 세 번 던진다. 앞면이 나올 확률은 0.7이다. 앞면이 정확히 두 번 나올 확률을 구하여라.',
])
def test_ambiguous_probability_input_requests_confirmation(prompt):
    target = prepare_target(prompt)
    assert target.problem is None and target.clarification


@pytest.mark.parametrize(('intent', 'student_text'), [
    ('hint', ''),
    ('more_help', '공을 무작위로 꺼낸다고 적혀 있으면 A와 B도 똑같은 확률로 고르는 건가요?'),
    ('answer', ''),
    ('submit', '5/12'),
])
def test_random_item_draw_does_not_imply_equal_container_choice(intent, student_text):
    target = BOX_DRAW + BOX_QUESTION
    result = run_turn({'target_text': target, 'attempt_mode': 'independent'}, {}, [],
                      {'intent': intent, 'student_text': student_text, 'steps': []}, model_client=NoModel())
    response, state = result['response'], result['state']
    assert response['action'] == 'ask_confirmation' and not response['tool_supported']
    assert '상자를 고르는 방식' in response['message'] and '1/2' not in response['message']
    assert not state['solved'] and not state['independent_verified']
    assert state['hint_count'] == 0 and not state['assisted'] and not state['answer_revealed']


@pytest.mark.parametrize('prompt', [
    '주머니 A와 B 중 하나를 골라 그 안에서 구슬 하나를 임의로 뽑는다. 빨간 구슬이 나올 확률을 구하여라.',
    '세 봉투 중 하나를 고른 뒤 그 봉투에서 쪽지 하나를 뽑는다. A 봉투를 고를 확률은 1/3이다. '
    '당첨 쪽지를 뽑을 확률을 구하여라.',
    BOX_DRAW + 'A 상자를 고를 확률은 2/3이다. B 상자를 고를 확률은 1/2이다. ' + BOX_QUESTION,
])
def test_two_stage_draw_asks_about_missing_or_inconsistent_weights(prompt):
    target = prepare_target(prompt)
    assert target.problem is None and target.clarification and '고르는 방식' in target.clarification


@pytest.mark.parametrize('prompt', [
    BOX_DRAW.replace('하나를 먼저 고른', '하나를 먼저 무작위로 고른') + BOX_QUESTION,
    BOX_DRAW.replace('두 상자 중 하나를 먼저 고른', '동일한 확률로 두 상자 중 하나를 고른') + BOX_QUESTION.rstrip('.'),
    BOX_DRAW + 'A 상자를 고를 확률은 2/3이다. ' + BOX_QUESTION,
    BOX_DRAW + r'A 상자를 선택할 확률은 \(\frac{2}{3}\)이다. ' + BOX_QUESTION,
    BOX_DRAW + 'A와 B를 고를 확률은 각각 0.25, 0.75이다. ' + BOX_QUESTION.rstrip('.'),
    BOX_DRAW + 'A 상자를 골랐을 때 ' + BOX_QUESTION,
    BOX_DRAW + 'A 상자를 골랐다는 조건에서 ' + BOX_QUESTION.rstrip('.'),
    BOX_DRAW + 'A 상자를 고를 확률을 p라 할 때, 흰 공을 꺼낼 확률을 p에 대한 식으로 나타내어라.',
    '상자 하나에 빨간 공 3개와 흰 공 2개가 있다. 이 상자에서 무작위로 꺼낸 공이 흰 공일 확률을 구하여라.',
])
def test_complete_or_conditioned_container_draw_remains_outside_verifier(prompt):
    prepared = prepare_target(prompt)
    assert prepared.problem is None and prepared.clarification is None
    result = run_turn({'target_text': prompt, 'attempt_mode': 'independent'}, {}, [],
                      {'intent': 'submit', 'student_text': '5/12', 'steps': []}, model_client=NoModel())
    assert result['response']['action'] == 'undetermined' and not result['response']['tool_supported']
    assert not result['state']['independent_verified']


@pytest.mark.parametrize('prompt', [
    '공정한 동전 한 개를 세 번 던질 때, 앞면이 정확히 두 번 이상 나올 확률을 구하여라.',
    '공정한 동전 세 개를 던질 때, 앞면이 정확히 두 개 이상 나올 확률을 구하여라.',
    '공정한 동전 세 개를 던질 때, 앞면이 적어도 두 개 미만 나올 확률을 구하여라.',
])
def test_conflicting_coin_counts_request_a_check_of_the_bound(prompt):
    target = prepare_target(prompt)
    assert target.problem is None and '정확한 횟수' in target.clarification


def test_independent_product_and_ordered_enumeration_both_work():
    problem = prepare_target(HOLDOUT).problem
    assert problem.type_code == INDEPENDENT_EVENTS
    assert problem.answer == Fraction(1, 4)
    assert problem.check_step('1/4', set(), require_reasoning=True)[2] == 'probability_reasoning_required'
    assert problem.check_step('3/6 * 1/2 = 1/4', set(), require_reasoning=True)[:2] == (True, True)
    resolved = set()
    assert problem.check_step('(4,뒤),(5,뒤),(6,앞)', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('(4,뒤),(5,뒤),(6,뒤)', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('전체 경우의 수=6*2', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('1/4', resolved, require_reasoning=True)[:2] == (True, True)


def test_equivalent_complement_requires_the_actual_opposite_event():
    target = prepare_target('공정한 주사위 한 개를 던질 때, 나온 눈이 3의 배수가 아닐 확률을 구하여라.')
    assert target.learning_type_code == COMPLEMENT
    assert target.problem.check_step('1-2/6=2/3', set(), require_reasoning=True)[:2] == (True, True)
    assert target.problem.check_step('1-1/3=2/3', set(), require_reasoning=True)[:2] == (True, False)
    assert target.problem.check_step('여사건의 경우의 수=1', set(), require_reasoning=True)[:2] == (False, False)


def test_short_probability_question_can_request_an_explicit_worked_answer():
    problem = prepare_target('공정한 주사위를 던졌을 때, 짝수인 눈이 나올 확률은 얼마인가?').problem
    assert problem.answer == Fraction(1, 2)
    assert problem.check_step('1/2', set(), require_reasoning=True)[2] == 'probability_reasoning_required'
    assert '3/6 = 1/2' in problem.help(None, 'answer')


def test_repeated_coin_wordings_share_the_same_exact_outcomes():
    target = prepare_target(REPEATED_COIN)
    assert target.clarification is None and target.learning_type_code == BASIC_PROBABILITY
    problem = target.problem
    assert problem.answer == Fraction(3, 8)
    assert problem.favorable == ((0, 1, 1), (1, 0, 1), (1, 1, 0))
    for count in ('두 개', '두 번'):
        joined = f'공정한 동전 한 개를 세 번 던질 때, 앞면이 정확히 {count} 나올 확률을 구하여라.'
        assert prepare_target(joined).problem.key == problem.key
    more = prepare_target('공정한 동전을 세 번 던질 때, 적어도 두 번은 앞면이 나올 확률을 구하여라.')
    assert more.problem.answer == Fraction(1, 2)


@pytest.mark.parametrize('mode', ('independent', 'review'))
def test_probability_requires_counts_that_come_from_the_experiment(mode):
    problem = {'target_text': REPEATED_COIN, 'subject': 'mathematics', 'attempt_mode': mode}

    def submit(*lines):
        steps = [{'id': f'line-{index}', 'text': line, 'state': 'active'} for index, line in enumerate(lines, 1)]
        return run_turn(problem, {}, [], {'intent': 'submit', 'student_text': '', 'steps': steps})

    for work in ('3/8', '(3+0)/8', '3/(8+0)', '(3*1)/(8*1)',
                 '1-(5+0)/8', '1-5/(8+0)', '1-(5*1)/(8*1)'):
        result = submit(work)
        assert result['response']['action'] == 'continue'
        assert not result['state']['independent_verified']
    for lines in (('3/2^3',), ('(1+2)/8',), ('1-5/8',), ('1-5/2^3',),
                  ('1-(3+2)/8',), ('1-(4+1)/8',), ('1-(1+3+1)/8',),
                  ('(뒤,앞,앞),(앞,뒤,앞),(앞,앞,뒤)', '전체 경우의 수=8', '3/8')):
        result = submit(*lines)
        assert result['response']['action'] == 'complete'
        assert result['state']['independent_verified'] and not result['state']['assisted']


def test_formatting_or_repeating_a_bare_answer_does_not_supply_reasoning():
    problem = prepare_target('공정한 주사위를 두 번 던질 때, 첫 번째 눈이 짝수일 확률을 구하여라.').problem
    # This event can be counted in 18/36 ways, and writing a reduced fraction is not a count.
    assert problem.answer == Fraction(1, 2)
    for work in ('(1/2)', r'\frac{1}{2}', '1/2=01/2'):
        assert problem.check_step(work, set(), require_reasoning=True)[2] == 'probability_reasoning_required'
    reduced_in_source = prepare_target('제비 2개 중 당첨 제비가 한 개 있다. 이 중 무작위로 한 개를 뽑을 때, 당첨될 확률을 구하여라.').problem
    for work in ('(1/2)', r'\frac{1}{2}', '1/2=01/2'):
        assert reduced_in_source.check_step(work, set(), require_reasoning=True)[2] == 'probability_reasoning_required'
    with pytest.raises(ValueError):
        problem.check_step('전체 경우의 수 = 3 6', set())


def test_unreduced_probability_uses_explicit_counts_or_grounded_calculation():
    target = prepare_target('공정한 동전을 네 번 던질 때, 앞면이 정확히 한 번 나올 확률을 구하여라.')
    problem = target.problem
    assert (problem.count, problem.total, problem.answer) == (4, 16, Fraction(1, 4))
    for work in ('4/16=1/4', '4/2^4=1/4', '(3+1)/16=1/4'):
        assert problem.check_step(work, set(), require_reasoning=True)[:2] == (True, True)
    for work in ('(4+0)/16', '4/(16+0)', '(4*1)/(16*1)'):
        assert problem.check_step(work, set(), require_reasoning=True)[:3] == (True, False, 'probability_reasoning_required')


@pytest.mark.parametrize('prompt, work', [
    ('공정한 동전 세 개를 던질 때, 전체 경우의 수를 구하여라.', '전체 경우의 수=2^3=8'),
    ('공정한 주사위 한 개를 두 번 던질 때, 첫 번째 눈은 소수이고 두 번째 눈은 4의 배수인 경우의 수를 구하여라.',
     '3*1=3'),
    ('공정한 동전 두 개와 공정한 주사위를 던질 때, 앞면이 정확히 한 개 나오는 경우의 수를 구하여라.', '2*6=12'),
    ('공정한 주사위를 두 번 던질 때, 첫 번째 눈이 두 번째 눈보다 작은 경우의 수를 구하여라.', '5+4+3+2+1=15'),
])
def test_counting_reasons_show_actual_independent_groups_or_exhaustive_cases(prompt, work):
    problem = prepare_target(prompt).problem
    resolved = set()
    assert problem.check_step(f'조건에 맞는 경우의 수={problem.count}', resolved)[:2] == (True, False)
    assert problem.check_step(str(problem.count), resolved, require_reasoning=True)[2] == 'probability_reasoning_required'
    assert problem.check_step(work, set(), require_reasoning=True)[:2] == (True, True)


def test_single_die_faces_may_be_listed_and_parentheses_are_not_a_false_enumeration():
    problem = prepare_target('공정한 주사위를 던질 때, 6의 약수인 눈이 나오는 경우의 수를 구하여라.').problem
    assert problem.check_step('(4)', set())[:2] == (True, True)
    state = set()
    assert problem.check_step('조건에 맞는 경우=1,2,3,6', state, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('4가지', state, require_reasoning=True)[:2] == (True, True)


def test_dice_union_counts_the_intersection_once_and_verifies_each_count():
    target = prepare_target('주사위 한 개를 던질 때, 2의 배수 또는 3의 배수인 눈이 나올 경우의 수를 구하여라.')
    assert target.learning_type_code == DICE_OUTCOMES
    problem = target.problem
    assert problem.favorable == ((2,), (3,), (4,), (6,))
    seen = set()
    assert problem.check_step('4가지', seen, require_reasoning=True)[:3] == (True, False, 'probability_reasoning_required')
    assert problem.check_step('4+1-1=4', seen)[:3] == (False, False, 'probability_union_count')
    assert problem.check_step('3+2=5', seen)[:2] == (False, False)
    assert problem.check_step('3+2-1=4', seen, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('3+1=4', seen, require_reasoning=True)[:2] == (True, True)


def test_parentheses_do_not_hide_the_counts_in_dice_union_work():
    target = prepare_target('주사위 한 개를 던질 때, 2의 배수 또는 3의 배수인 눈이 나올 경우의 수를 구하여라.')
    problem = target.problem
    for line in ('(3+2-1)=4', '(3+1)=4', '(3+2)-1=4', '3+(2-1)=4', '(3-1)+2=4'):
        assert problem.check_step(line, set(), require_reasoning=True)[:2] == (True, True), line
    seen = set()
    assert problem.check_step('2,3,4,6', seen, require_reasoning=True)[:2] == (True, False)
    for line in ('(4+1-1)=4', '4+(1-1)=4', '조건에 맞는 경우의 수=(4+1)-1=4'):
        assert problem.check_step(line, seen, require_reasoning=True)[:3] == (False, False, 'probability_union_count'), line


def test_dice_outcomes_keep_order_for_both_sum_and_absolute_difference():
    target = prepare_target('서로 다른 주사위 두 개를 던질 때, 두 눈의 합이 3 또는 11인 경우의 수를 구하여라.')
    assert target.learning_type_code == DICE_OUTCOMES
    problem = target.problem
    assert problem.favorable == ((1, 2), (2, 1), (5, 6), (6, 5))
    seen = set()
    assert problem.check_step('(1,2),(5,6)', seen)[:2] == (False, False)
    assert problem.check_step('(1,2),(2,1),(5,6),(6,5)', seen)[:2] == (True, False)
    assert problem.check_step('4', seen, require_reasoning=True)[:2] == (True, True)

    target = prepare_target('두 개의 주사위 A, B를 동시에 던질 때, 나오는 두 눈의 차가 4 이상인 경우의 수를 구하여라.')
    assert target.learning_type_code == DICE_OUTCOMES
    assert target.problem.favorable == ((1, 5), (1, 6), (2, 6), (5, 1), (6, 1), (6, 2))


@pytest.mark.parametrize('prompt', [
    '서로 다른 주사위 두 개를 던질 때, 두 눈의 합이 3 또는 몇인지에 맞는 경우의 수를 구하여라.',
    '한 개의 주사위 A, B를 동시에 던질 때, 두 눈의 합이 7일 경우의 수를 구하여라.',
    '각 면에 1부터 4까지의 숫자가 적힌 정육면체 주사위를 던질 때, 홀수 또는 4가 나올 경우의 수를 구하여라.',
])
def test_dice_counting_does_not_infer_missing_or_conflicting_setup(prompt):
    target = prepare_target(prompt)
    assert target.problem is None and target.clarification


def test_independent_event_products_check_projected_group_conditions():
    problem = prepare_target('공정한 동전 두 개와 공정한 주사위를 던질 때, 앞면이 정확히 한 개 나오고 주사위에서 짝수가 나올 확률을 구하여라.').problem
    assert problem.type_code == INDEPENDENT_EVENTS and problem.answer == Fraction(1, 4)
    assert problem.check_step(r'\frac{2}{4}*\frac{3}{6}=\frac{1}{4}', set(), require_reasoning=True)[:2] == (True, True)
    state = {'total', 'favorable'}
    assert problem.check_step('(1/3)*(3/4)=1/4', state)[:3] == (False, False, 'probability_independent_factors')
    irrelevant = prepare_target('공정한 동전과 공정한 주사위를 던질 때, 동전은 앞면이 나올 확률을 구하여라.').problem
    assert irrelevant.type_code == BASIC_PROBABILITY and irrelevant.answer == Fraction(1, 2)


def test_rephrased_or_reordered_device_kinds_share_problem_identity():
    swapped = ('공정한 동전과 주사위 한 개를 함께 던질 때, 주사위에서 4 이상의 눈이 나오고 '
               '동전은 뒷면이 나올 확률을 구하여라.')
    assert problem_key(HOLDOUT) == problem_key(swapped)
    first = '공정한 주사위를 두 번 던질 때, 첫 번째 눈은 소수이고 두 번째 눈은 4의 배수일 확률을 구하여라.'
    second = '공정한 주사위를 두 번 던질 때, 첫 번째 눈은 4의 배수이고 두 번째 눈은 소수일 확률을 구하여라.'
    assert prepare_target(first).problem.answer == prepare_target(second).problem.answer
    assert problem_key(first) != problem_key(second)


def test_zero_winning_tickets_is_a_determinate_probability():
    problem = prepare_target('제비 7개 중 당첨 제비가 0개 있다. 이 중 무작위로 한 개를 뽑을 때, 당첨될 확률을 구하여라.').problem
    assert problem.type_code == BASIC_PROBABILITY and problem.answer == 0
    assert problem.check_step('0/7=0', set(), require_reasoning=True)[:2] == (True, True)


def test_error_retry_fresh_independent_work_and_review(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, HOLDOUT)
    lines = ('전체 경우의 수=8', '1/4')
    wrong, _ = turn(client, source['id'], lines=lines)
    feedback = wrong['events'][-1]['response']
    assert feedback['action'] == 'retry'
    assert feedback['verification']['first_error_step_id'] == 'line-1'
    assert not wrong['state']['solved'] and not wrong['state']['assisted']
    hint, _ = turn(client, source['id'], intent='hint', lines=lines)
    assert hint['events'][-1]['response']['action'] == 'error_hint'
    assert hint['events'][-1]['response']['verification']['first_error_step_id'] == 'line-1'
    assert hint['state']['assisted'] and not hint['state']['solved']
    fixed, _ = turn(client, source['id'], lines=('3/6 × 1/2 = 1/4',))
    assert fixed['state']['solved'] and fixed['state']['assisted']

    path = start(client, source)
    assert path['type']['code'] == INDEPENDENT_EVENTS
    seen = {problem_key(HOLDOUT)}
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path = next_activity(client, path)
        assert path['phase'] == mode and path['history'][-1]['is_new_question']
        session_id = path['active_session_id']
        session = client.get(f'/tutor-sessions/{session_id}').json()
        problem = prepare_target(session['target_text']).problem
        assert problem and problem.key not in seen
        seen.add(problem.key)
        if mode == 'independent':
            bare, _ = turn(client, session_id, lines=(str(problem.answer),))
            assert not bare['state']['independent_verified']
        solved, _ = turn(client, session_id, lines=(
            f'전체 경우의 수 = {problem.total}',
            f'조건에 맞는 경우의 수 = {problem.count}',
            str(problem.answer),
        ))
        assert solved['state']['solved']
        if mode != 'practice':
            assert solved['state']['independent_verified'] and not solved['state']['assisted']
        path = read(client, path)
    assert path['review_count'] == 1
    assert [item['outcome']['code'] for item in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']

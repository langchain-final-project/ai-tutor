"""Exercise the new number, counting, real-triangle and personalization routes."""

from datetime import timedelta

import pytest

from app.tutor.algebra_practice import _spelling
from app.tutor.geometry_circle import CIRCLE_EQUAL_CHORDS
from app.tutor.geometry_exact import spelling
from app.tutor.geometry_solids import PYRAMID_AREA
from app.tutor.geometry_three_parallels import THREE_PARALLELS
from app.tutor.geometry_trig import TRIG_APPLICATION, prepare_trig_application
from app.tutor.learning_catalog import CatalogSelection, concept_cards, load_catalog, problem_key
from app.tutor.number_relations import COPRIME_COUNT, GCD_LCM_PRODUCT
from app.tutor.polynomial_expansion import BINOMIAL_SQUARE
from app.tutor.probability import DIGIT_CARD_COUNT
from app.tutor.problem_target import prepare_target
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner, new_tutor, next_activity, read, start, turn
from test_personalized_learning_flow import record_error
from test_tutor_238_learning_flow import _check_cycle


TRIG_PHOTO = (
    TRIG_APPLICATION, 'M3_2_05_00044_13275.png',
    '다음 그림과 같이 건물에서 100m 떨어진 지점에서 건물 꼭대기를 올려다본 각이 60°일 때, 건물의 높이를 구하여라.',
    '건물과 지면은 수직이다.', 'x=100*sin60°', ('x=100*tan60°=100√3 m',),
)


def _coprime_work(problem):
    if problem.base is None:
        selected = ','.join(f'({a},{b})' for a, b in problem.selected)
        label = '서로소인 쌍'
    else:
        selected = ','.join(map(str, problem.selected))
        label = '서로소인 수'
    return (f'{label}={selected or "없음"}', str(problem.answer))


def _gcd_lcm_work(problem):
    return (f'{problem.operation}={problem.answer}',)


def _digit_cards_work(problem):
    outcomes = ','.join(''.join(map(str, digits)) for digits in problem.favorable)
    return (f'조건에 맞는 경우={{{outcomes}}}', str(problem.answer))


@pytest.mark.parametrize(('code', 'body', 'wrong', 'correct', 'work_for'), (
    (COPRIME_COUNT, '7 이상 14 이하의 자연수 중 10과 서로소인 수의 개수를 구하여라.',
     '5', ('서로소인 수=7,9,11,13', '4'), _coprime_work),
    (GCD_LCM_PRODUCT, '두 자연수의 최대공약수가 12이고 최소공배수가 84일 때, 두 자연수의 곱을 구하여라.',
     '12+84', ('12*84=1008',), _gcd_lcm_work),
    (DIGIT_CARD_COUNT, '0,1,3,6이 적힌 카드에서 서로 다른 2장을 뽑아 2자리의 자연수를 만들 때, 3의 배수의 개수를 구하여라.',
     '8', ('조건에 맞는 경우={30,36,60,63}', '4'), _digit_cards_work),
))
def test_number_and_counting_types_use_the_shared_learning_cycle(learner, code, body, wrong, correct, work_for):
    _, _, client, _, clock = learner
    _check_cycle(client, clock, new_tutor(client, body), code, wrong, correct, work_for)


def test_counting_does_not_accept_leading_zero_or_a_reused_card():
    problem = prepare_target('0,1,3,6이 적힌 카드에서 2장을 뽑아 만들 수 있는 두 자리의 자연수의 개수를 구하여라.').problem
    assert problem.answer == 9
    for row in ('조건에 맞는 경우={01,03,06,13,16,31,36,61,63}', '조건에 맞는 경우={10,11,13,16,30,31,36,61,63}'):
        assert problem.check_step(row, set(), require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('3*3=9', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('9', set(), require_reasoning=True)[2] == 'probability_reasoning_required'


def test_trig_application_rejects_wrong_ratio_even_when_the_values_match():
    body = ('다음 그림과 같이 길이가 3√2m인 사다리를 벽에 걸쳐 놓았다. 사다리와 지면이 이루는 각의 크기가 45°일 때, '
            '지면에서 사다리가 벽에 걸쳐진 곳까지의 높이를 구하여라.')
    assert prepare_trig_application(body)[0] is None
    assert prepare_trig_application(body, '벽이 지면과 수직인지는 확인이 필요하다.')[0] is None
    problem, question = prepare_trig_application(body, '벽과 지면은 수직이다.')
    assert problem and question is None
    assert problem.check_step('x=3√2*cos45°=3m', set())[:3] == (False, False, 'trig_wrong_ratio')
    assert problem.check_step('x=3√2*sin45°=4m', set())[:3] == (False, False, 'trig_wrong_calculation')
    assert problem.check_step('x=3cm', set())[:2] == (False, False)
    assert problem.check_step('x=x', set())[:2] == (True, False)
    assert problem.check_step('x=3√2*sin45°=3m', set(), require_reasoning=True)[:2] == (True, True)


def test_trig_application_photo_requires_confirmed_right_angle_and_reaches_review(learner, approved_visual_type):
    _, app, client, _, clock = learner
    code, filename, body, notes, wrong, correct = TRIG_PHOTO
    endpoint, version = _upload_with_transcription(app, client, filename, body)
    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    attempt, _ = turn(client, incomplete['id'], lines=correct)
    assert attempt['events'][-1]['response']['action'] == 'ask_confirmation'
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, f'{body}\n{VISUAL_CONDITIONS_HEADING}\n{notes}', version)
    _check_cycle(client, clock, source, code, wrong, correct,
                 lambda problem: (f'x={problem.calculation}={spelling(problem.answer)}m',))


def test_repeated_trig_application_ratio_errors_offer_basic_trig_practice(learner, approved_visual_type):
    _, app, client, _, _ = learner
    _, filename, body, notes, wrong, _ = TRIG_PHOTO
    approved_visual_type(TRIG_APPLICATION)
    for distance in ('90', '100'):
        question = body.replace('100', distance)
        endpoint, version = _upload_with_transcription(app, client, filename, question)
        source, _ = _confirm_and_start(client, endpoint, f'{question}\n{VISUAL_CONDITIONS_HEADING}\n{notes}', version)
        suggestion = record_error(client, source, (wrong.replace('100', distance),), step='line-1', reason='trig_wrong_ratio')
        assert bool(suggestion) is (distance == '100')
    path = next_activity(client, start(client, source))
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    assert practice['learning_context']['type_code'] == '9205001'


def test_repeated_polynomial_distribution_returns_to_original_type_then_review(learner):
    _, _, client, _, clock = learner

    def misses(expression, wrong):
        source = new_tutor(client, f'다음 식을 전개하여라. ${expression}$')
        support = record_error(client, source, (wrong,), step='line-1', reason='algebra_distribution_error')
        return source, support

    _, first = misses('(x-3)^2', 'x^2+9')
    _, duplicate = misses('(t-3)^2', 't^2+9')
    assert first is None and duplicate is None
    source, repeat = misses('(2x+5)^2', '4x^2+25')
    assert '각 항에 곱하는' in repeat
    corrected, _ = turn(client, source['id'], lines=('(2x+5)^2=4x^2+20x+25',))
    assert corrected['state']['solved']

    path = next_activity(client, start(client, source))
    practice = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    assert prepare_target(practice['target_text']).learning_type_code == '8102035'
    assert path['phase'] == 'practice'
    for mode in ('practice', 'independent', 'review'):
        if mode == 'review':
            assert path['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        if mode != 'practice':
            path = next_activity(client, path)
        session = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        problem = prepare_target(session['target_text']).problem
        assert path['phase'] == mode and problem.type_code == ('8102035' if mode == 'practice' else BINOMIAL_SQUARE)
        original = session['target_text'].split('$')[1]
        result, _ = turn(client, session['id'], lines=(f'{original}={_spelling(dict(problem.terms))}',))
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] is (mode != 'practice')
        path = read(client, path)
    assert path['history'][-1]['outcome']['code'] == 'review_pass'


def test_all_twelve_types_have_five_distinct_originals_and_four_fresh_alternatives():
    items, error = load_catalog()
    assert error is None
    geometry = {PYRAMID_AREA, CIRCLE_EQUAL_CHORDS, THREE_PARALLELS, TRIG_APPLICATION}
    text_types = {COPRIME_COUNT, GCD_LCM_PRODUCT, DIGIT_CARD_COUNT, '7103040', '8101012', '8103004', '9102047', '9103012'}
    for code in geometry | text_types:
        stock = [item for item in items
                 if item['type_code'] == code and item.get('source_kind') != 'authored']
        assert len(stock) == len({item['source_id'] for item in stock}) == 5, code
        keys = {problem_key(item['target_text']) for item in stock}
        assert len(keys) == 5 and None not in keys and concept_cards(code), code
        if code in geometry:
            assert all(item['geometry_image'] for item in stock)
        for source in stock:
            used = []
            for _ in range(4):
                item, fresh, _ = CatalogSelection(stock, used_ids=used).choose(
                    type_code=code, source_text=source['source_question_text'], source_target=source['target_text'], mode='independent',
                )
                assert fresh and item['source_id'] != source['source_id'], source['source_question_id']
                used.append(item['id'])

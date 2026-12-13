from collections import Counter
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_circle import (
    CIRCLE_CYCLIC_QUADRILATERAL,
    CIRCLE_DIAMETER,
    CIRCLE_SAME_ARC,
    CIRCLE_TANGENT_CHORD,
    matches_catalog_answer,
    prepare_circle,
)
from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_exact import spelling, value
from app.tutor.learning_catalog import _numbered_answer, _source_digest, load_catalog
from app.tutor.problem_target import prepare_session_target
from app.tutor.unit_type_matcher import DEFAULT_BANK
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from test_geometry_learning_flow import _confirm_and_start, _upload_with_transcription
from test_learning_paths import learner, next_activity, read, start, turn


_CYCLIC_BODY = '원에 내접하는 사각형 ABCD에서 ∠ADC의 크기를 구하여라.'
_TANGENT_BODY = '직선 AT는 원 O의 접선이고 점 A는 접점이다. ∠BAT의 크기를 구하여라.'
_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('line', (
    '내접사각형의 대각의 합으로 ∠ADC=180-75',
    '내접사각형의 마주 보는 두 내각의 합은 180°이므로 ∠ADC=180-75',
    '원에 내접하는 사각형의 대각은 서로 보각이므로 ∠ADC=180-75',
    '∠CDA=180-∠CBA',
    '원주각은 호의 절반이므로 ∠ADC=(360-2*∠ABC)/2',
))
def test_cyclic_angle_accepts_opposite_sum_or_complementary_arcs(line):
    body = _CYCLIC_BODY
    notes = '원 위 점 순서: D,C,B,A. ∠ABC=75°.'
    problem, clarification = prepare_circle(body, notes)
    assert clarification is None and problem.type_code == CIRCLE_CYCLIC_QUADRILATERAL
    assert problem.answer == value('105')
    assert problem.check_step('∠ADC=105°', set(), require_reasoning=True)[:3] == (True, False, 'circle_reasoning_required')
    assert problem.check_step('같은 호의 원주각이므로 ∠ADC=105°', set())[:3] == (False, False, 'circle_wrong_relation')
    assert problem.check_step(line, set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('line', (
    '내접사각형의 대각의 합이 90°이므로 ∠ADC=180-75',
    '∠ADC=180-75(원주각은 중심각의 두 배)',
))
def test_cyclic_angle_rejects_false_theorems_even_with_correct_work(line):
    problem, _ = prepare_circle(_CYCLIC_BODY, '∠ABC=75°.')
    assert problem.check_step(line, set(), require_reasoning=True)[:3] == (False, False, 'circle_wrong_relation')


def test_cyclic_angle_preserves_an_exact_decimal_given_angle():
    problem, clarification = prepare_circle(_CYCLIC_BODY, '∠ABC=75.5°.')
    assert clarification is None and problem.answer == value('104.5')
    assert problem.check_step('∠ADC=104.5°', set(), require_reasoning=True)[2] == 'circle_reasoning_required'
    assert problem.check_step('∠ADC=180-75.5°', set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('notes', (
    '∠ABC=75도는 아니다.', '∠ABC=75.5°인지 확인이 필요하다.', '∠ABC=75도로 추정된다.', '∠ABC=75° 또는 80°이다.',
))
def test_cyclic_angle_does_not_treat_a_negated_or_uncertain_angle_as_given(notes):
    problem, clarification = prepare_circle(_CYCLIC_BODY, notes)
    assert problem is None and clarification


@pytest.mark.parametrize('notes', (
    '원 위 점 순서: A,C,B,D. ∠ABC=75°.',
    '원 위 점 순서: A,B,C,D. ∠BAD=80°. ∠ABC=75°. ∠BCD=80°.',
    '원 위 점 순서: A,B,C,D. ∠BAD=95°.',
))
def test_cyclic_angle_does_not_use_conflicting_order_or_an_adjacent_angle(notes):
    problem, clarification = prepare_circle(_CYCLIC_BODY, notes)
    assert problem is None and clarification


def test_cyclic_ratio_accepts_proportional_shares_or_the_sum_and_ratio():
    target = '사각형 ABCD가 원에 내접할 때, ∠A:∠C=3:2이다. ∠A의 크기를 구하여라.'
    problem, clarification = prepare_circle(target)
    assert clarification is None and problem.answer == value('108')
    assert problem.check_step('∠A=180*3/(3+2)', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('∠A=3*(180/(3+2))', set(), require_reasoning=True)[:2] == (True, True)
    resolved = set()
    assert problem.check_step('∠A+∠C=180°', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('∠A=108°', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('2∠A=3∠C', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('∠A=108°', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('side', 'answer', 'proof'), (
    ('서로 다른', '40', '접선과 현의 성질로 ∠BAT=∠ACB'),
    ('같은', '140', '∠BAT=180-∠ACB'),
))
def test_tangent_chord_angle_uses_confirmed_side_and_ray(side, answer, proof):
    notes = f'원 위 점 순서: A,B,C. 현 AB를 기준으로 점 T와 점 C는 {side} 쪽에 있다. ∠ACB=40°.'
    problem, clarification = prepare_circle(_TANGENT_BODY, notes)
    assert clarification is None and problem.type_code == CIRCLE_TANGENT_CHORD
    assert problem.answer == value(answer)
    assert problem.check_step(f'∠BAT={answer}', set(), require_reasoning=True)[:3] == (True, False, 'circle_reasoning_required')
    assert problem.check_step(f'맞꼭지각이므로 ∠BAT={answer}', set())[:3] == (False, False, 'circle_wrong_relation')
    assert problem.check_step(proof, set(), require_reasoning=True)[:2] == (True, True)


def test_tangent_chord_rejects_a_false_perpendicular_claim_for_a_correct_angle():
    notes = '원 위 점 순서: A,B,C. 현 AB를 기준으로 점 T와 점 C는 서로 다른 쪽에 있다. ∠ACB=40°.'
    problem, _ = prepare_circle(_TANGENT_BODY, notes)
    assert problem.check_step('접선과 현은 수직이므로 ∠BAT=∠ACB', set())[:3] == (
        False, False, 'circle_wrong_relation',
    )
    correct = '접선과 현이 이루는 각은 같은 호에 대한 원주각과 같으므로 ∠BAT=∠ACB'
    assert problem.check_step(correct, set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('body', 'notes', 'code', 'answer'), (
    ('원 O에서 AB는 지름이다. 직선 AT는 원 O의 접선이다. ∠ACB의 크기를 구하여라.',
     '원 위 점 순서: A,C,B. 점 A는 접점이다.', CIRCLE_DIAMETER, '90'),
    ('사각형 ABCD가 원에 내접한다. ∠ACB의 크기를 구하여라.',
     '원 위 점 순서: A,B,C,D. ∠ADB=40°.', CIRCLE_SAME_ARC, '40'),
))
def test_incidental_circle_conditions_preserve_the_legacy_angle_solver(body, notes, code, answer):
    problem, clarification = prepare_circle(body, notes)
    assert clarification is None and problem.type_code == code and problem.answer == value(answer)


@pytest.mark.parametrize('notes', (
    '원 위 점 순서: A,C,B,T. 점 A는 접점이다.',
    '원 위 점 순서: A,C,B. 점 A는 접점이다. 점 T는 접점이다.',
))
def test_conflicting_tangent_conditions_are_not_ignored_by_fallback(notes):
    body = '원 O에서 AB는 지름이다. 직선 AT는 원 O의 접선이다. ∠ACB의 크기를 구하여라.'
    problem, clarification = prepare_circle(body, notes)
    assert problem is None and '서로 맞는지' in clarification


@pytest.mark.parametrize('notes', (
    '원 위 점 순서: A,B,C. ∠ACB=40°.',
    '원 위 점 순서: A,B,C. 현 AB를 기준으로 점 U와 점 C는 서로 다른 쪽에 있다. ∠ACB=40°.',
    '원 위 점 순서: A,B,C,T. 현 AB를 기준으로 점 T와 점 C는 서로 다른 쪽에 있다. ∠ACB=40°.',
    '원 위 점 순서: A,B,C. 현 AB를 기준으로 점 T와 점 C는 같은 쪽에 있다. '
    '현 AB를 기준으로 점 T와 점 C는 서로 다른 쪽에 있다. ∠ACB=90°.',
))
def test_tangent_chord_does_not_guess_the_side_or_pick_a_different_tangent_ray(notes):
    problem, clarification = prepare_circle(_TANGENT_BODY, notes)
    assert problem is None and clarification


def test_tangent_chord_can_recover_inscribed_angle_or_use_the_confirmed_central_arc():
    inverse = _TANGENT_BODY.replace('∠BAT의 크기', '∠ACB의 크기')
    notes = '원 위 점 순서: A,B,C. 현 AB를 기준으로 점 T와 점 C는 서로 다른 쪽에 있다. ∠BAT=55°.'
    problem, clarification = prepare_circle(inverse, notes)
    assert clarification is None
    assert problem.check_step('∠ACB=∠BAT=55°', set(), require_reasoning=True)[:2] == (True, True)
    for size, proof in (('작은', '∠BAT=∠AOB/2=70°'), ('큰', '∠BAT=(360-∠AOB)/2=110°')):
        problem, clarification = prepare_circle(_TANGENT_BODY, f'∠BAT의 안쪽 호는 {size} 호 AB이다. ∠AOB=140°.')
        assert clarification is None
        assert problem.check_step(proof, set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('접선과 반지름은 수직이므로 ∠BAT=90+(180-∠AOB)/2', set(), require_reasoning=True)[:2] == (True, True)


def test_circle_expansion_manifest_keeps_five_distinct_verified_originals_per_type():
    manifest = _ROOT / 'backend/app/tutor/geometry_curated_circle_expansion.json'
    assets = _ROOT / 'data/problem_bank/geometry_assets'
    entries = json.loads(manifest.read_text())
    keys, sources = set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in entries:
            ident = entry['question_id']
            assert sha256((assets / ident).read_bytes()).hexdigest() == entry['image_sha256']
            row = bank.execute('''SELECT q.source_id, q.question_text, q.answer FROM questions q
                WHERE id=? AND NOT EXISTS (SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (ident,)).fetchone()
            assert row is not None
            assert _source_digest(row['question_text']) == entry['source_text_sha256']
            assert _source_digest(row['answer']) == entry['source_answer_sha256']
            answer = _numbered_answer(row['answer'], entry['subquestion']) if 'subquestion' in entry else row['answer']
            body, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
            problem, clarification = prepare_circle(body, notes)
            assert clarification is None and problem.type_code == entry['type_code']
            assert matches_catalog_answer(problem, answer)
            assert problem.key not in keys and row['source_id'] not in sources
            keys.add(problem.key)
            sources.add(row['source_id'])
    assert Counter(entry['type_code'] for entry in entries) == {CIRCLE_CYCLIC_QUADRILATERAL: 5, CIRCLE_TANGENT_CHORD: 5}


def _proof_for(problem):
    relation = problem.angle_relation
    if relation.ratio:
        a, b = relation.ratio
        return f'{problem.target}=180*{a}/({a}+{b})'
    expression = {
        'equal': relation.other,
        'sum': f'180-{relation.other}',
        'half': f'{relation.other}/2',
        'major': f'(360-{relation.other})/2',
    }[relation.kind]
    return f'{problem.target}={expression}={spelling(problem.answer)}°'


@pytest.mark.parametrize(('code', 'photo_id', 'wrong'), (
    (CIRCLE_CYCLIC_QUADRILATERAL, 'M3_2_06_00044_13784.png', '맞꼭지각이므로 ∠ADC=105°'),
    (CIRCLE_TANGENT_CHORD, 'M3_2_06_00044_13799.png', '맞꼭지각이므로 ∠BAT=40°'),
))
def test_new_circle_photo_confirms_conditions_checks_proof_and_saves_fresh_review(
        learner, approved_visual_type, code, photo_id, wrong):
    _, app, client, _, clock = learner
    items, error = load_catalog()
    assert error is None
    source_item = next(item for item in items if item['source_question_id'] == photo_id)
    body, _, notes = source_item['target_text'].partition(VISUAL_CONDITIONS_HEADING)
    body = body.strip()
    photo = source_item['geometry_image']
    endpoint, version = _upload_with_transcription(app, client, photo_id, body,
        content=geometry_image(photo_id, photo['sha256']))

    incomplete, version = _confirm_and_start(client, endpoint, body, version)
    response, _ = turn(client, incomplete['id'], lines=(wrong,))
    assert response['events'][-1]['response']['action'] == 'ask_confirmation'
    assert not response['state']['independent_verified']

    confirmed = f'{body}\n\n{VISUAL_CONDITIONS_HEADING}\n{notes.strip()}'
    approved_visual_type(code)
    source, _ = _confirm_and_start(client, endpoint, confirmed, version)
    problem, _ = prepare_circle(body, notes)
    assert problem.type_code == code
    response, _ = turn(client, source['id'], lines=(wrong,))
    proof = response['events'][-1]['response']['verification']
    assert proof['first_error_step_id'] == 'line-1'
    assert proof['steps'][0]['reason_code'] == 'circle_wrong_relation'
    response, _ = turn(client, source['id'], lines=(_proof_for(problem),))
    assert response['state']['solved']

    path = start(client, source)
    assert path['type']['code'] == code
    used = {photo_id}
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert path['review_due_at']
            clock['now'] += timedelta(days=1)
        path = next_activity(client, read(client, path))
        activity = path['history'][-1]
        assert activity['mode'] == phase and activity['is_new_question']
        assert activity['source_question_id'] not in used
        used.add(activity['source_question_id'])
        session = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
        next_problem = prepare_session_target(session).problem
        assert next_problem.type_code == code
        result, _ = turn(client, session['id'], lines=(_proof_for(next_problem),))
        assert result['state']['solved'] and not result['state']['assisted']
        assert result['state']['independent_verified'] == (phase != 'practice')
        path = read(client, path)
    assert path['review_count'] == 1
    assert [activity['outcome']['code'] for activity in path['history']] == ['practice_complete', 'independent_pass', 'review_pass']

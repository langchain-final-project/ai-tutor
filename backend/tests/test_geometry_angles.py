from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_angles import (
    EXTERIOR_ANGLE_TYPE,
    PARALLEL_ANGLE_TYPE,
    PARALLEL_TRIANGLE_ANGLE_TYPE,
    STRAIGHT_RIGHT_ANGLE_TYPE,
    TRIANGLE_ANGLE_TYPE,
    VERTICAL_ANGLE_TYPE,
    matches_catalog_answer,
    prepare_angles,
)
from app.tutor.learning_catalog import _numbered_answer
from app.tutor.problem_target import prepare_session_target
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical


PHOTO_ANGLE = '다음 그림에서 ∠x의 크기를 구하여라.'
MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/geometry_curated_angles.json'
ASSETS = Path(__file__).resolve().parents[2] / 'data/problem_bank/geometry_assets'


def test_photo_without_confirmed_parallel_requests_only_parallel():
    problem, question = prepare_angles(PHOTO_ANGLE, '엇각의 크기가 각각 59°, x°이다.')
    assert problem is None
    assert question == '원본에 두 직선이 평행하다고 표시되어 있는지 확인해 주세요.'

    problem, question = prepare_angles(
        PHOTO_ANGLE, 'l ∥ m이며, 엇각의 크기가 각각 59°, x°이다.'
    )
    assert question is None and problem.type_code == PARALLEL_ANGLE_TYPE
    assert problem.answer == 59
    correct_value_wrong_reason = problem.check_step('x=59 (동위각)', set(), require_reasoning=True)
    assert correct_value_wrong_reason[:3] == (False, False, 'geometry_angle_reason_changed')
    assert problem.check_step('x=59', set(), require_reasoning=True)[:3] == (
        True, False, 'geometry_angle_reasoning_required',
    )
    assert problem.check_step('엇각이므로 x=59', set(), require_reasoning=True)[:2] == (True, True)


def test_conflicting_parallel_confirmation_does_not_produce_answer():
    target = 'l ∥ m일 때 ∠x의 크기를 구하여라.'
    problem, question = prepare_angles(target, '두 직선은 평행하지 않다. 엇각의 크기가 각각 59°, x°이다.')
    assert problem is None
    assert '평행' in question


@pytest.mark.parametrize('facts,expected', (
    ('AB ∥ CD이다. ∠ABD와 ∠CDB는 엇각이 아니다. ∠CDB=59°이다.', '어떤 관계인지'),
    ('EF ∥ GH이다. ∠ABD와 ∠CDB는 엇각이다. ∠CDB=59°이다.', '평행선과 절단선'),
    ('AB ∥ CD이다. ∠ABP와 ∠CDB는 엇각이다. ∠CDB=59°이다.', '평행선과 절단선'),
))
def test_named_photo_angles_need_confirmed_relation_on_the_same_lines(facts, expected):
    target = '다음 그림에서 ∠ABP의 크기를 구하여라.' if '∠ABP' in facts else '다음 그림에서 ∠ABD의 크기를 구하여라.'
    session = {'input_kind': 'photo', 'subject': 'mathematics', 'target_confirmed': True,
               'target_text': target, 'source_text': target, 'visual_context': {'confirmed_conditions': facts}}
    prepared = prepare_session_target(session)
    assert prepared.problem is None
    assert expected in prepared.clarification


def test_named_parallel_angles_are_grounded_by_rays_and_transversal():
    target = '다음 그림에서 ∠ABE의 크기를 구하여라.'
    facts = 'AB ∥ CD이고 B-D-E는 한 일직선 위에 있다. ∠ABE와 ∠CDB는 엇각이다. ∠CDB=59°이다.'
    problem, question = prepare_angles(target, facts)
    assert question is None and problem.type_code == PARALLEL_ANGLE_TYPE
    assert problem.check_step('∠ABE=∠CDB=59°', set(), require_reasoning=True)[:2] == (True, True)


def test_crossing_lines_verify_named_opposite_angles():
    problem, question = prepare_angles(
        '두 직선 AC와 BD가 점 O에서 만난다. ∠COD=72°일 때 ∠AOB의 크기를 구하여라.'
    )
    assert question is None and problem.type_code == VERTICAL_ANGLE_TYPE
    assert problem.check_step('∠AOB=72°', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('∠AOB=∠COD=72°', set(), require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('work', (
    ('x+45+95=180', 'x=40'),
    ('x=180-95-45',),
    ('삼각형의 내각의 합이 180도이므로 x+95+45=180', '답은 40도'),
))
def test_triangle_photo_accepts_valid_alternative_derivations(work):
    problem, question = prepare_angles(PHOTO_ANGLE, '삼각형의 세 내각의 크기가 각각 45°, 95°, x°이다.')
    assert question is None and problem.type_code == TRIANGLE_ANGLE_TYPE
    assert problem.answer == Fraction(40)
    resolved = set()
    for line in work:
        valid, complete, _, _ = problem.check_step(line, resolved, require_reasoning=True)
        assert valid
    assert complete
    assert problem.check_step('엇각이므로 x=40', set(), require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('피타고라스 정리로 x=40', set(), require_reasoning=True)[:2] == (False, False)


def test_triangle_conflicting_cardinal_values_are_not_merged():
    target = '삼각형의 세 내각의 크기가 각각 45°, 95°, x°이다. x의 값을 구하여라.'
    problem, question = prepare_angles(target, '삼각형의 세 내각의 크기가 각각 44°, 95°, x°이다.')
    assert problem is None
    assert '대조' in question


@pytest.mark.parametrize('work', (
    '삼각형의 내각의 합이 180도이므로 x=180-45-95 (피타고라스 정리)',
    '피타고라스와 삼각형의 내각의 합이 180도이므로 x=180-45-95',
    '삼각형의 내각의 합이 180도이므로 x=180-45-95 (도형의 넓이 공식)',
))
def test_supported_reason_does_not_hide_an_incorrect_second_reason(work):
    problem, _ = prepare_angles(PHOTO_ANGLE, '삼각형의 세 내각의 크기가 각각 45°, 95°, x°이다.')
    assert problem.check_step(work, set(), require_reasoning=True)[:3] == (
        False, False, 'geometry_angle_reason_changed',
    )


def test_exterior_allows_remote_sum_or_linear_pair_and_interior_sum():
    body = '삼각형에서 한 외각은 x°이고, 그 외각과 이웃하지 않는 두 내각의 크기는 각각 52°와 63°이다.'
    problem, question = prepare_angles(body + ' x의 값을 구하여라.')
    assert question is None and problem.type_code == EXTERIOR_ANGLE_TYPE
    assert problem.answer == 115
    assert problem.check_step('외각이므로 x=63+52', set(), require_reasoning=True)[:2] == (True, True)
    proof = set()
    assert problem.check_step('52+63+(180-x)=180 (내각의 합)', proof, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=115', proof, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('외각이므로 x=180-52-63', set(), require_reasoning=True)[:2] == (False, False)


def test_curated_angles_have_five_distinct_checked_pngs_per_type():
    entries = json.loads(MANIFEST.read_text())
    sources = set()
    signatures = set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in entries:
            qid = entry['question_id']
            assert sha256((ASSETS / qid).read_bytes()).hexdigest() == entry['image_sha256']
            row = bank.execute('''SELECT q.source_id,q.question_text,q.answer FROM questions q
                WHERE id=? AND NOT EXISTS (SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (qid,)).fetchone()
            assert row is not None
            for actual, expected in (('question_text', 'source_text_sha256'), ('answer', 'source_answer_sha256')):
                assert sha256(canonical(row[actual]).encode()).hexdigest() == entry[expected]
            answer = (_numbered_answer(row['answer'], entry['subquestion'])
                      if 'subquestion' in entry else row['answer'])
            problem, reason = prepare_angles(entry['target_text'])
            assert reason is None
            assert problem.type_code == entry['type_code'] and matches_catalog_answer(problem, answer)
            assert problem.key not in signatures and row['source_id'] not in sources
            signatures.add(problem.key)
            sources.add(row['source_id'])
    assert Counter(entry['type_code'] for entry in entries) == {
        VERTICAL_ANGLE_TYPE: 5, PARALLEL_ANGLE_TYPE: 5, TRIANGLE_ANGLE_TYPE: 5, EXTERIOR_ANGLE_TYPE: 5,
        STRAIGHT_RIGHT_ANGLE_TYPE: 5, PARALLEL_TRIANGLE_ANGLE_TYPE: 5,
    }

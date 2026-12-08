from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_circle import CIRCLE_EQUAL_CHORDS, matches_catalog_answer, prepare_circle
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING


_TUTOR = Path(__file__).resolve().parents[1] / 'app/tutor'
_ENTRIES = json.loads((_TUTOR / 'geometry_curated_equal_chords.json').read_text(encoding='utf-8'))
_WORK = {
    '13705': ('CD=AB=6',),
    '12784': ('AC=AB=7',),
    '13706': ('CD=AB=12', 'CN=CD/2=6'),
    '42740': ('BM=√(8^2-6^2)=2√7', 'AB=2*BM=4√7', 'CD=AB=4√7'),
    '42750': ('CN=√((5√2)^2-5^2)=5', 'CD=2*CN=10', 'AB=CD=10'),
}
_TARGET = '원 O에서 현 CD의 길이를 구하여라.'
_NOTES = '현 AB와 현 CD가 있다. M은 현 AB 위에 있다. N은 현 CD 위에 있다. OM⊥AB. ON⊥CD. OM=ON. AB=6 cm.'


def test_original_equal_chord_problems_have_distinct_verified_assets_and_solutions():
    assert len(_ENTRIES) == 5
    sources, content, signatures = set(), set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in _ENTRIES:
            question_id = entry['question_id']
            row = bank.execute('''SELECT q.source_id,q.source_topic_code,q.question_text,q.answer,q.question_type
                FROM questions q WHERE q.id=? AND NOT EXISTS (
                    SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (question_id,)).fetchone()
            assert row['source_topic_code'] == entry['type_code'] == CIRCLE_EQUAL_CHORDS
            assert row['question_type'] == '단답형'
            assert row['source_id'] not in sources and entry['image_sha256'] not in content
            sources.add(row['source_id'])
            content.add(entry['image_sha256'])
            assert sha256(canonical(row['question_text']).encode()).hexdigest() == entry['source_text_sha256']
            assert sha256(canonical(row['answer']).encode()).hexdigest() == entry['source_answer_sha256']
            assert geometry_image(question_id, entry['image_sha256'])
            target, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
            problem, clarification = prepare_circle(target, notes)
            assert clarification is None and problem.type_code == CIRCLE_EQUAL_CHORDS
            assert problem.key not in signatures
            signatures.add(problem.key)
            assert matches_catalog_answer(problem, row['answer'])
            resolved = set()
            work = _WORK[question_id.rsplit('_', 1)[1].split('.')[0]]
            for index, line in enumerate(work):
                assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, index == len(work) - 1)


@pytest.mark.parametrize(('removed', 'replacement'), (
    ('ON⊥CD.', ''),
    ('N은 현 CD 위에 있다.', ''),
    ('OM=ON.', ''),
    ('OM=ON.', 'OM=ON인지는 모른다.'),
    ('OM=ON.', 'OM=ON. OM=4 cm. ON=5 cm.'),
    ('현 AB와 현 CD가 있다.', '원 P의 현 AB와 원 O의 현 CD가 있다.'),
))
def test_equal_chords_needs_both_feet_and_same_circle_evidence(removed, replacement):
    problem, clarification = prepare_circle(_TARGET, _NOTES.replace(removed, replacement))
    assert problem is None and clarification


def test_independent_equal_chord_check_requires_a_relevant_length_relation():
    problem, clarification = prepare_circle(_TARGET, _NOTES)
    assert clarification is None
    assert problem.check_step('CD=12', set())[:2] == (False, False)
    assert problem.check_step('CD=AB=6°', set())[:2] == (False, False)
    assert problem.check_step('CD=AB=6m', set())[:2] == (False, False)
    assert problem.check_step('내접사각형의 성질로 CD=AB=6', set(), require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('CD=6', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('CD=AB=6', set(), require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('원의 중심에서 같은 거리에 있는 두 현의 길이는 같으므로 CD=AB=6',
                              set(), require_reasoning=True)[:2] == (True, True)


def test_equal_chords_supports_the_reverse_direction_without_guessing_distances():
    target = '원 O에서 ON의 길이를 구하여라.'
    notes = _NOTES.replace('OM=ON. AB=6 cm.', 'AB=4 cm. CD=4 cm. OM=3 cm.')
    problem, clarification = prepare_circle(target, notes)
    assert clarification is None
    assert problem.check_step('ON=OM=3', set(), require_reasoning=True)[:2] == (True, True)
    assert prepare_circle(target, notes.replace('CD=4 cm.', 'CD=5 cm.'))[0] is None

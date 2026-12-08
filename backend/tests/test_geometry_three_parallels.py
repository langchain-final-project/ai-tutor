from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_three_parallels import THREE_PARALLELS, matches_catalog_answer, prepare_three_parallels
from app.tutor.learning_catalog import _numbered_answer
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING


_TUTOR = Path(__file__).resolve().parents[1] / 'app/tutor'
_ENTRIES = json.loads((_TUTOR / 'geometry_curated_three_parallels.json').read_text(encoding='utf-8'))
_PROOFS = {
    '38311': ('AB:BC=DE:EF', 'EF=6*12/10=7.2'),
    '38313': ('4:(x-4)=(7-4):4', '3(x-4)=16', '3x=28', 'x=28/3'),
    '44868': ('AB:BC=DE:EF', 'EF=10*18/15=12'),
    '44869': ('AB:BC=AE:EF', 'EF=8*9/12=6'),
    '44870': ('AB:BC=DB:BF', 'BF=6*3/4=4.5'),
}
_BODY = '직선 l∥m∥n일 때 EF의 길이를 구하여라.'
_NOTES = '평행선 l,m,n과 두 직선의 교점은 각각 A-B-C와 D-E-F이다. AB=4 cm. BC=6 cm. DE=10 cm.'


def test_parallel_line_assets_preserve_numbered_originals_and_their_answers():
    assert len(_ENTRIES) == 5
    sources, images, signatures = set(), set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in _ENTRIES:
            row = bank.execute('''SELECT q.source_id,q.source_topic_code,q.question_text,q.answer,q.question_type
                FROM questions q WHERE q.id=? AND NOT EXISTS (
                    SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (entry['question_id'],)).fetchone()
            assert row['source_topic_code'] == entry['type_code'] == THREE_PARALLELS
            assert row['question_type'] == '단답형'
            assert row['source_id'] not in sources and entry['image_sha256'] not in images
            sources.add(row['source_id'])
            images.add(entry['image_sha256'])
            assert sha256(canonical(row['question_text']).encode()).hexdigest() == entry['source_text_sha256']
            assert sha256(canonical(row['answer']).encode()).hexdigest() == entry['source_answer_sha256']
            assert geometry_image(entry['question_id'], entry['image_sha256'])
            target, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
            problem, clarification = prepare_three_parallels(target, notes)
            assert clarification is None and problem.type_code == THREE_PARALLELS
            assert problem.key not in signatures
            signatures.add(problem.key)
            answer = _numbered_answer(row['answer'], entry['subquestion']) if 'subquestion' in entry else row['answer']
            assert matches_catalog_answer(problem, answer)
            work = _PROOFS[row['source_id'].split('_')[1]]
            resolved = set()
            for index, step in enumerate(work):
                assert problem.check_step(step, resolved, require_reasoning=True)[:2] == (True, index == len(work) - 1)


def test_original_38313_uses_the_total_segment_and_requires_correspondence():
    entry = next(item for item in _ENTRIES if item['question_id'] == 'M2_2_07_00041_38313.png')
    body, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
    problem, clarification = prepare_three_parallels(body, notes)
    assert clarification is None and problem.goal == 'DF'
    assert problem.facts.values['DE'] == 4
    assert problem.facts.values['EF'] == Fraction(16, 3)
    assert problem.facts.values['DF'] == Fraction(28, 3)

    assert problem.check_step('EF=28/3', set())[:2] == (False, False)
    assert problem.check_step('AB:BC=BC:EF', set())[:2] == (False, False)
    assert problem.check_step('BC:(DF-BC)=(AC-BC):DE', set())[:2] == (False, False)
    assert problem.check_step('DE/AB=(DF-DE)/DE', set())[:2] == (False, False)
    assert problem.check_step('28/3+0', set(), require_reasoning=True)[2] == 'parallel_reasoning_required'
    for proportion in (
        'AB:AC=DE:DF', 'DE:(DF-DE)=(AC-BC):BC', '(DF-4):4=4:(7-4)',
        'DE/AB=(DF-DE)/BC', 'AB/DE=BC/(DF-DE)',
    ):
        resolved = set()
        assert problem.check_step(proportion, resolved, require_reasoning=True)[:2] == (True, False)
        assert problem.check_step('DF=28/3', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize(('body', 'notes'), (
    (_BODY.replace('l∥m∥n', 'l∥m'), _NOTES),
    (_BODY, _NOTES.replace('l,m,n', 'l,n,m')),
    (_BODY, _NOTES.replace('D-E-F', 'D-A-F')),
    (_BODY, _NOTES.replace('AB=4 cm.', 'AB=4 cm. AB=5 cm.')),
    (_BODY, _NOTES + ' DF=30 cm.'),
    (_BODY, _NOTES.replace('BC=6 cm.', '')),
))
def test_parallel_line_route_requires_consistent_intersections_and_grounded_lengths(body, notes):
    problem, clarification = prepare_three_parallels(body, notes)
    assert problem is None and clarification


def test_proportion_order_is_checked_even_when_wrong_ratios_happen_to_equal_one():
    problem, clarification = prepare_three_parallels(_BODY, _NOTES.replace('BC=6 cm.', 'BC=4 cm.'))
    assert clarification is None
    assert problem.check_step('AB:BC=EF:DE', set())[:2] == (False, False)
    assert problem.check_step('AB:BC=DE:EF', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('EF=10', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('EF=4*10/4=10', set(), require_reasoning=True)[:2] == (True, True)


def test_length_alias_can_be_confirmed_in_an_out_of_bank_problem():
    body = '세 직선 p∥q∥r에서 x의 값을 구하여라.'
    notes = '평행선 p,q,r과 두 직선의 교점은 각각 P-Q-R과 S-T-U이다. PQ=4 cm. QR=6 cm. ST=10 cm. TU=x.'
    problem, clarification = prepare_three_parallels(body, notes)
    assert clarification is None
    assert problem.check_step('x=QR*ST/PQ=15', set(), require_reasoning=True)[:2] == (True, True)

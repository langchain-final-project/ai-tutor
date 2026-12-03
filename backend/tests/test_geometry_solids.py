from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_exact import spelling
from app.tutor.geometry_solids import (
    CONE_AREA, CONE_VOLUME, CYLINDER_VOLUME, PLATONIC, POLYHEDRON, PRISM_VOLUME,
    SOLID_TYPES, SPHERE_MEASURES, matches_catalog_answer, prepare_solids,
)
from app.tutor.learning_catalog import _numbered_answer
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING


MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/geometry_curated_solids.json'
ENTRIES = json.loads(MANIFEST.read_text(encoding='utf-8'))
WORK = {
    '38206': ('각기둥', '밑면은 칠각형', '칠각기둥'),
    '38208': ('각뿔', '면의 개수=n+1=6', '오각뿔'),
    '44340': ('각기둥', '꼭짓점의 개수=2n=12', '육각기둥'),
    '86731': ('각뿔대', '모서리의 개수=3n=12', '사각뿔대'),
    '94450': ('각뿔', '모서리의 개수=2n=16', '팔각뿔'),
    '86738': ('면의 모양=정삼각형', '한 꼭짓점에 모이는 면의 개수=3', '정사면체'),
    '86300': ('면의 모양=정사각형', '정육면체'),
    '44347': ('한 꼭짓점에 모이는 면의 개수=4', '정팔면체'),
    '44348': ('면의 모양=정오각형', '정십이면체'),
    '95336': ('한 꼭짓점에 모이는 면의 개수=5', '정이십면체'),
    '95023': ('밑넓이=4^2=16', '부피=16*5=80'),
    '12613': ('밑넓이=6*7/2=21', '부피=21*5=105'),
    '12614': ('밑넓이=6*8/2=24', '부피=24*8=192'),
    '12604': ('밑넓이=10*4/2+10*5/2=45', '부피=45*10=450'),
    '12997': ('부피=36*5=180',),
    '87342': ('밑넓이=π*3^2', '부피=밑넓이*10=90π'),
    '94770': ('밑넓이=π*4^2', '부피=밑넓이*10=160π'),
    '95040': ('밑넓이=π*5^2', '부피=밑넓이*10=250π'),
    '95504': ('부피=π*5^2*7=175π',),
    '12658': ('반지름=12π/(2π)=6', '부피=π*6^2*3=108π'),
    '86416': ('겉넓이=π*4^2+π*4*10=56π',),
    '13014': ('겉넓이=π*5^2+π*5*12=85π',),
    '95533': ('겉넓이=π*4^2+π*4*9=52π',),
    '12739': ('옆넓이=65π-25π=40π', '모선=옆넓이/(π*5)=8'),
    '86420': ('반지름=15*120/360=5', '겉넓이=π*5^2+π*5*15=100π'),
    '86429': ('부피=π*5^2*6/3=50π',),
    '94871': ('부피=π*5^2*12/3=100π',),
    '13015': ('부피=π*3^2*4/3=12π',),
    '86827': ('부피=π*6^2*8/3=96π',),
    '12775': ('높이=128π*3/(π*8^2)=6',),
    '86835': ('겉넓이=4π*5^2=100π', '부피=4π*5^3/3=500π/3'),
    '95148': ('겉넓이=4π*6^2=144π', '부피=4π*6^3/3=288π'),
    '86455': ('겉넓이=2π*6^2+π*6^2=108π', '부피=2π*6^3/3=144π'),
    '04187': ('반지름=7.2/2=3.6', '겉넓이=4π*3.6^2=51.84π', '부피=4π*3.6^3/3=62.208π'),
    '95557': ('부피=4π*2.5^3/3=125π/6',),
}


def test_original_solid_questions_match_the_labels_and_image_hashes():
    assert Counter(entry['type_code'] for entry in ENTRIES) == dict.fromkeys(SOLID_TYPES, 5)
    sources, signatures, image_hashes = set(), set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in ENTRIES:
            question_id = entry['question_id']
            row = bank.execute('''SELECT q.source_id,q.source_topic_code,q.question_text,q.answer,q.question_type
                FROM questions q WHERE q.id=? AND NOT EXISTS (
                    SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (question_id,)).fetchone()
            assert row['source_topic_code'] == entry['type_code']
            assert row['question_type'] == '단답형'
            assert row['source_id'] not in sources
            sources.add(row['source_id'])
            assert sha256(canonical(row['question_text']).encode()).hexdigest() == entry['source_text_sha256']
            assert sha256(canonical(row['answer']).encode()).hexdigest() == entry['source_answer_sha256']
            assert entry['image_sha256'] not in image_hashes
            image_hashes.add(entry['image_sha256'])
            assert geometry_image(question_id, entry['image_sha256'])
            target, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
            problem, clarification = prepare_solids(target, notes)
            assert clarification is None and problem.type_code == entry['type_code']
            assert problem.key not in signatures
            signatures.add(problem.key)
            answer = _numbered_answer(row['answer'], entry['subquestion']) if 'subquestion' in entry else row['answer']
            assert matches_catalog_answer(problem, answer)


@pytest.mark.parametrize('entry', ENTRIES, ids=[entry['question_id'] for entry in ENTRIES])
def test_independent_work_for_each_registered_solid_problem(entry):
    target, _, notes = entry['target_text'].partition(VISUAL_CONDITIONS_HEADING)
    problem, _ = prepare_solids(target, notes)
    work = WORK[entry['question_id'].rsplit('_', 1)[1].split('.')[0]]
    resolved = set()
    for index, line in enumerate(work):
        result = problem.check_step(line, resolved, require_reasoning=True)
        assert result[0], (line, result)
        assert result[1] == (index == len(work) - 1), (line, result)


def test_cylinder_photo_requires_confirmed_radius_and_rejects_wrong_work():
    target = '다음 그림과 같은 원기둥의 부피를 구하여라.'
    assert prepare_solids(target)[0] is None
    assert prepare_solids(target, '높이는 13cm이다. 반지름은 잘 안 보인다.')[0] is None
    assert prepare_solids(target, '반지름은 7cm, 지름은 12cm이다. 높이는 13cm이다.')[0] is None
    problem, clarification = prepare_solids(target, '반지름은 7cm이고 높이는 13cm이다.')
    assert not clarification and problem.type_code == CYLINDER_VOLUME
    assert spelling(problem.answer[0]) == '637π'
    assert problem.check_step('부피=π*7*13', set())[:2] == (False, False)
    assert problem.check_step('부피=637π cm²', set())[:2] == (False, False)
    assert problem.check_step('637π cm³', set(), require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('부피=부피+0', set())[:2] == (True, False)
    assert problem.check_step('부피=π*7^2*13=637π', set(), require_reasoning=True)[:2] == (True, True)


def test_sphere_and_cone_use_different_geometric_dimensions():
    cone = '높이가 8cm이고 모선이 10cm인 원뿔의 부피를 구하여라.'
    assert prepare_solids(cone)[0] is None
    assert prepare_solids(cone, '반지름이 5cm이다.')[0] is None
    solid, _ = prepare_solids(cone, '반지름이 6cm이다.')
    assert solid.type_code == CONE_VOLUME
    assert solid.check_step('부피=π*6^2*10/3', set())[:2] == (False, False)
    solid, _ = prepare_solids('반지름이 2cm인 반구의 겉넓이와 부피를 구하여라.')
    assert solid.type_code == SPHERE_MEASURES
    assert solid.check_step('겉넓이=2*π*2^2', set())[:2] == (False, False)
    assert solid.check_step('겉넓이=12π, 부피=16π/3', set(), require_reasoning=True)[:2] == (True, False)
    resolved = set()
    assert solid.check_step('겉넓이=3π*2^2, 부피=4π*2^3', resolved, require_reasoning=True)[:2] == (False, False)
    assert resolved == set()


def test_direct_input_and_unrelated_plane_problem_routing():
    for target, code in (
        ('반지름이 3cm, 높이가 8cm인 원기둥의 부피를 구하시오.', CYLINDER_VOLUME),
        ('밑넓이 20cm², 높이가 4cm인 각기둥의 부피를 구하여라.', PRISM_VOLUME),
        ('반지름의 길이가 3cm이고 모선이 9cm인 원뿔의 겉넓이를 구하세요.', CONE_AREA),
        ('옆면은 모두 직사각형이다. 꼭짓점의 개수는 10개이다. 다면체의 이름을 구하여라.', POLYHEDRON),
        ('정팔면체의 한 꼭짓점에 모이는 면의 개수를 구하여라.', PLATONIC),
    ):
        problem, clarification = prepare_solids(target)
        assert clarification is None and problem.type_code == code
    assert prepare_solids('원에서 현의 수직이등분선 위에 있는 점을 구하여라.') == (None, None)


def test_coincident_numerical_answer_keeps_wrong_cylinder_formula_wrong():
    problem, _ = prepare_solids('반지름이 1cm이고 높이가 13cm인 원기둥의 부피를 구하여라.')
    assert spelling(problem.answer[0]) == '13π'
    assert problem.check_step('부피=π*r*h', set())[:3] == (False, False, 'solid_wrong_formula')
    assert problem.check_step('부피=π*r^2*h=13π', set(), require_reasoning=True)[:2] == (True, True)


def test_inverse_cone_can_use_an_equation_in_its_unknown_height():
    prompt = '밑면의 반지름이 8cm인 원뿔의 부피가 128πcm³일 때, 원뿔의 높이를 구하여라.'
    problem, _ = prepare_solids(prompt)
    resolved = set()
    assert problem.check_step('128π=π*8^2*x/3', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=6 cm', resolved, require_reasoning=True)[:2] == (True, True)


def test_polyhedron_checks_actual_question_and_requires_informative_reason():
    notes = '두 밑면은 평행하다. 옆면은 모두 직사각형이다. 모서리의 개수는 15개이다.'
    problem, _ = prepare_solids('조건을 만족하는 다면체의 이름을 구하여라.', notes)
    resolved = set()
    assert problem.check_step('각기둥', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('5=5', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('오각기둥', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('모서리의 개수=3n=15', resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('오각기둥', resolved, require_reasoning=True)[:2] == (True, True)
    problem, _ = prepare_solids('조건을 만족하는 다면체의 꼭짓점의 개수를 구하여라.', notes)
    assert problem.answer == '10'

"""중2 도형 조건 검증과 검수 문항의 출처를 확인한다."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.db.student_store import bank_connection
from app.tutor.geometry_assets import geometry_image
from app.tutor.geometry_problem import prepare_geometry
from app.tutor.geometry_properties import (
    BISECTING_DIAGONALS, CIRCUMCENTER, INCENTER, ISOSCELES_ANGLES, ISOSCELES_SIDES,
    OPPOSITE_SIDES, PARALLELOGRAM_ANGLES, PARALLELOGRAM_CRITERIA,
    matches_catalog_answer, prepare_properties, select_criterion_answer,
)
from app.tutor.learning_catalog import _numbered_answer
from app.tutor.unit_type_matcher import DEFAULT_BANK, canonical


MANIFEST = Path(__file__).resolve().parents[1] / 'app/tutor/geometry_curated_properties.json'
PROOFS = {
    'M2_2_06_00041_39252.png': ('∠ABC=∠ACB', '∠ABC=72', '∠BDC=72'),
    'M2_2_06_00043_43139.png': ('∠BAC=52', 'BC=AB', 'BC=9'),
    'M2_2_06_00043_43350.png': ('OA=OC', 'OA=OB', '2OB+14=30', 'OB=8'),
    'M2_2_06_00043_43400.png': ('OB=OC', '∠OCB=∠OBC', '∠OCB=35'),
    'M2_2_06_00043_43523.png': ('∠IBC=∠ABI', '∠BIC=90+∠BAC/2', 'x+y=192'),
    'M2_2_06_00041_44570.png': ('2x-4=x+2', 'x=6'),
    'M2_2_06_00041_44572.png': ('∠A+∠D=180', 'x=80'),
    'M2_2_06_00041_44497.png': ('AO=OC', 'BO=OD', 'x+y=25'),
    'M2_2_06_00043_43824.png': ('AB=CD', 'AD=BC', 'AD∥BC'),
    'M2_2_06_00043_43825.png': ('AB=DC', 'AB∥DC', '∥'),
    'M2_2_06_00043_43827.png': ('∠A=∠C', '∠B=∠D', 'AD//BC'),
    'M2_2_06_00043_43877.png': ('AO=OC', 'BO=OD', 'AD'),
    'M2_2_06_00043_43879.png': ('AD=BC', 'AD∥BC', 'CD'),
}


def test_ocr_perimeter_reference_uses_the_named_parallelogram():
    body = (r'다음 그림과 같은 평행사변형 ABCD에서 \(\overline{AD} = 2\overline{AB}\) 이고, '
            r'평행사변형의 둘레의 길이가 \(18\text{cm}\) 일 때, \(\overline{AD}\) 의 길이를 구하여라.')
    problem, clarification = prepare_geometry(body)
    assert clarification is None and problem.type_code == OPPOSITE_SIDES
    assert problem.answer == 6


def test_original_figures_and_selected_bank_answers():
    entries = json.loads(MANIFEST.read_text(encoding='utf-8'))
    codes = Counter(entry['type_code'] for entry in entries)
    assert codes == dict.fromkeys((
        ISOSCELES_ANGLES, ISOSCELES_SIDES, CIRCUMCENTER, INCENTER, OPPOSITE_SIDES,
        PARALLELOGRAM_ANGLES, BISECTING_DIAGONALS, PARALLELOGRAM_CRITERIA,
    ), 5)
    sources, signatures, images = set(), set(), set()
    with bank_connection(DEFAULT_BANK) as bank:
        for entry in entries:
            qid = entry['question_id']
            assert entry['image_sha256'] not in images
            images.add(entry['image_sha256'])
            assert geometry_image(qid, entry['image_sha256'])
            row = bank.execute('''SELECT source_id, source_topic_code, question_text, answer
                FROM questions q WHERE id=? AND NOT EXISTS (
                    SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id)''', (qid,)).fetchone()
            assert row is not None and row['source_topic_code'] == entry['type_code']
            for actual, expected in (('question_text', 'source_text_sha256'), ('answer', 'source_answer_sha256')):
                assert sha256(canonical(row[actual]).encode()).hexdigest() == entry[expected]
            answer = row['answer']
            if 'subquestion' in entry:
                answer = _numbered_answer(answer, entry['subquestion'])
            if 'answer_part' in entry:
                answer = select_criterion_answer(answer, entry['answer_part'])
            problem, clarification = prepare_geometry(entry['target_text'])
            assert clarification is None
            assert problem.type_code == entry['type_code'] and matches_catalog_answer(problem, answer), qid
            assert problem.key not in signatures and row['source_id'] not in sources
            signatures.add(problem.key)
            sources.add(row['source_id'])


@pytest.mark.parametrize('qid', PROOFS)
def test_figure_answers_require_actual_reasoning(qid):
    answers = json.loads(MANIFEST.read_text(encoding='utf-8'))
    target = next(entry['target_text'] for entry in answers if entry['question_id'] == qid)
    problem, clarification = prepare_properties(target)
    assert clarification is None
    *reasoning, answer = PROOFS[qid]
    result = problem.check_step(answer, set(), require_reasoning=True)
    assert result[:2] == (True, False) and result[2].endswith('_reasoning_required')
    seen = set()
    for equation in reasoning:
        assert problem.check_step(equation, seen, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step(answer, seen, require_reasoning=True)[:2] == (True, True)


def test_numeric_match_does_not_validate_wrong_geometry():
    text = '평행사변형 ABCD에서 x의 값을 구하여라.'
    problem, clarification = prepare_properties(text, 'AD=x+4\nBC=13')
    assert clarification is None
    assert problem.answer == 9
    for false_step in ('AB=AD', '대각선이 이등분이므로 AD=BC', 'AB∥AD', 'AB=AD=9'):
        assert problem.check_step(false_step, set(), require_reasoning=True)[:2] == (False, False)
    context = set()
    assert problem.check_step('AB=CD', context, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=9', context, require_reasoning=True)[2] == 'geometry_properties_reasoning_required'
    assert problem.check_step('평행사변형의 두 대변의 길이가 같으므로 AD=BC', context,
                              require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('x=9', context, require_reasoning=True)[:2] == (True, True)


def test_conflicting_or_unconfirmed_figure_needs_confirmation():
    text = '평행사변형 ABCD에서 x의 값을 구하여라.'
    for notes in ('', 'AD=x+4, BC=13, BC=14.', 'AB=x2, CD=3.'):
        problem, clarification = prepare_properties(text, notes)
        assert problem is None and clarification
    incomplete = '사각형 ABCD에서 AB=DC일 때 AD와 BC의 평행 관계를 식으로 나타내어라.'
    problem, clarification = prepare_properties(incomplete)
    assert problem is None and clarification
    wrong_diagonals = '평행사변형 ABCD의 두 대각선 AB와 CD는 점 O에서 만난다. AO=x, CO=7이다. x를 구하여라.'
    problem, clarification = prepare_properties(wrong_diagonals)
    assert problem is None and clarification


def test_proof_does_not_accept_false_equalities_or_congruence_labels():
    text = '사각형 ABCD에서 AB=DC, AD=BC일 때 AD와 BC의 평행 관계를 식으로 나타내어라.'
    problem, clarification = prepare_properties(text)
    assert clarification is None
    for false_step in ('AB=CD+1, AD=BC', '한 쌍의 대변이 평행하기 때문에 AD∥BC', 'SAS', 'AB∥AD'):
        assert problem.check_step(false_step, set(), require_reasoning=True)[:2] == (False, False)


def test_proof_identifies_the_given_quadrilateral():
    text = '사각형 ABCD에서 AB=CD, AD=BC일 때 이 사각형이 평행사변형인지 설명하여라.'
    problem, clarification = prepare_properties(text)
    assert clarification is None
    resolved = set()
    for line in ('AB=CD', 'AD=BC'):
        assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, False)
    assert problem.check_step('사각형 WXYZ는 평행사변형', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('사각형 ACBD는 평행사변형', resolved, require_reasoning=True)[:2] == (False, False)
    assert problem.check_step('사각형 DABC는 평행사변형', resolved, require_reasoning=True)[:2] == (True, True)


@pytest.mark.parametrize('declaration', [None, 'OB=x', 'x=BO'])
def test_circumcenter_work_accepts_student_defined_radius_without_changing_givens(declaration):
    target = next(entry['target_text'] for entry in json.loads(MANIFEST.read_text(encoding='utf-8'))
                  if entry['question_id'] == 'M2_2_06_00043_43350.png')
    problem, clarification = prepare_properties(target)
    assert clarification is None
    original = repr(problem.facts)
    resolved = set()
    if declaration:
        assert problem.check_step(declaration, resolved, require_reasoning=True)[:2] == (True, False)
    for line in ('AO=BO=CO', 'AO+CO+AC=30', 'x+x+14=30'):
        assert problem.check_step(line, resolved, require_reasoning=True)[:2] == (True, False), line
    assert problem.check_step('x=8', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('OB=8cm', resolved, require_reasoning=True)[:2] == (True, True)
    assert problem.check_step('x=9', resolved, require_reasoning=True)[0] is False
    assert problem.check_step('AC=x', resolved, require_reasoning=True)[2] == 'geometry_alias_conflict'
    assert repr(problem.facts) == original


def test_unexplained_geometry_symbol_is_not_a_confirmed_math_error():
    from app.tutor.step_verifier import _ExpressionIssue
    target = next(entry['target_text'] for entry in json.loads(MANIFEST.read_text(encoding='utf-8'))
                  if entry['question_id'] == 'M2_2_06_00043_43350.png')
    problem, _ = prepare_properties(target)
    with pytest.raises(_ExpressionIssue) as raised:
        problem.check_step('x+y=30', set(), require_reasoning=True)
    assert raised.value.code == 'geometry_alias_unresolved'

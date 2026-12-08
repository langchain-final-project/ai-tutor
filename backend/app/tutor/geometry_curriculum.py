"""Registration and source validation for the remaining geometry reasoning tasks."""

import hashlib

from . import geometry_basic_reasoning as basics
from . import geometry_pythagoras_proof as pythagoras
from . import geometry_spatial_relations as spatial
from . import geometry_triangle_reasons as triangles
from .unit_type_matcher import canonical
from .visual_context import VISUAL_CONDITIONS_HEADING

BASIC_GEOMETRY_REASONING_TYPES = {
    basics.REVOLUTION_SECTION: ((1, 2, '07'), '회전체의 단면의 모양', basics.SECTION_HINT),
    basics.CIRCUMCENTER_LOCATION: ((2, 2, '06'), '삼각형의 종류에 따른 외심의 위치', basics.CIRCUMCENTER_HINT),
    basics.INCENTER_DISTANCE: ((2, 2, '06'), '내심에서 세 변까지 거리가 같은 이유', basics.INCENTER_HINT),
}

BASIC_GEOMETRY_REASONING_READERS = (
    basics.prepare_revolution_section,
    basics.prepare_circumcenter_location,
    basics.prepare_incenter_distance,
)

CURRICULUM_GEOMETRY_TYPES = {
    spatial.SPATIAL_RELATIONS: ((1, 2, '05'), '공간에서 직선과 평면의 위치 관계', spatial.SPATIAL_HINT),
    triangles.ISOSCELES_BISECTOR: ((2, 2, '06'), '이등변삼각형의 수직이등분선과 그 근거', triangles.ISOSCELES_HINT),
    triangles.RIGHT_TRIANGLE_CONGRUENCE: ((2, 2, '06'), '직각삼각형의 합동 조건', triangles.RIGHT_CONGRUENCE_HINT),
    pythagoras.PYTHAGORAS_PROOF: ((2, 2, '08'), '넓이를 이용해 피타고라스 정리 설명하기', pythagoras.PYTHAGORAS_PROOF_HINT),
}

CURRICULUM_GEOMETRY_READERS = {
    spatial.SPATIAL_RELATIONS: spatial.prepare_spatial,
    triangles.ISOSCELES_BISECTOR: triangles.prepare_isosceles,
    triangles.RIGHT_TRIANGLE_CONGRUENCE: triangles.prepare_right_congruence,
    pythagoras.PYTHAGORAS_PROOF: pythagoras.prepare_pythagoras_proof,
}


def matches_catalog_answer(problem, answer):
    if problem.type_code not in CURRICULUM_GEOMETRY_TYPES and problem.type_code not in BASIC_GEOMETRY_REASONING_TYPES:
        return False
    if isinstance(problem, spatial.SpatialProblem):
        return spatial.matches_catalog_answer(problem, answer)
    try:
        correct, complete, *_ = problem.check_step(answer, set())
    except (ArithmeticError, ValueError):
        return False
    return correct and complete


def _digest(text):
    return hashlib.sha256(canonical(text).encode()).hexdigest()


def curated_curriculum_geometry_target(row, entry):
    """Bind a curated proof to its native question and accepted worksheet answer."""
    code, target = entry['type_code'], entry['target_text']
    reader = CURRICULUM_GEOMETRY_READERS.get(code)
    if (reader is None or code != row['source_topic_code'] or row['id'] != entry.get('question_id')
            or _digest(row['question_text']) != entry.get('source_text_sha256')
            or _digest(row['answer'] or '') != entry.get('source_answer_sha256')
            or _digest(row['answer_text'] or '') != entry.get('source_explanation_sha256')):
        return None
    work = entry.get('verified_work')
    if not isinstance(work, list) or not 1 <= len(work) <= 8 or not all(isinstance(line, str) and line for line in work):
        return None
    body, _, observed = target.partition(VISUAL_CONDITIONS_HEADING)
    problem, _ = reader(body.strip(), observed.strip())
    if problem is None or problem.type_code != code:
        return None
    resolved = set()
    try:
        for line in work:
            correct, complete, *_ = problem.check_step(line, resolved, require_reasoning=True)
            if not correct:
                return None
    except (ArithmeticError, ValueError):
        return None
    return target if complete else None

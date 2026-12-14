"""확인된 그림 조건을 유형별 도형 검증기로 연결한다."""

import re
from typing import Protocol

from . import (
    geometry_angles,
    geometry_centroid,
    geometry_circle,
    geometry_curriculum,
    geometry_diagonals,
    geometry_intersections,
    geometry_plane,
    geometry_properties,
    geometry_pythagorean,
    geometry_rotation,
    geometry_review_exercises,
    geometry_similarity_measures,
    geometry_solids,
    geometry_tangent_lengths,
    geometry_three_parallels,
    geometry_triangle_sides,
    geometry_triangles,
    geometry_trig,
)
from .step_verifier import _ExpressionIssue
from .visual_context import VISUAL_CONDITIONS_HEADING

GEOMETRY_TYPES = {
    **geometry_review_exercises.REVIEW_TYPES,
    **geometry_curriculum.CURRICULUM_GEOMETRY_TYPES,
    **geometry_curriculum.BASIC_GEOMETRY_REASONING_TYPES,
    **geometry_solids.SOLID_TYPES,
    geometry_intersections.INTERSECTIONS: ((1, 2, '05'), '입체도형에서 교점과 교선 찾기',
                                           geometry_intersections.INTERSECTIONS_HINT),
    geometry_diagonals.QUADRILATERAL_DIAGONALS: ((2, 2, '06'), '여러 사각형의 대각선 성질',
                                                  geometry_diagonals.DIAGONALS_HINT),
    geometry_similarity_measures.SIMILAR_AREA: ((2, 2, '07'), '닮은 삼각형의 넓이의 비',
                                                geometry_similarity_measures.SIMILAR_AREA_HINT),
    geometry_similarity_measures.SIMILAR_CONE_VOLUME: ((2, 2, '07'), '닮은 원뿔과 원뿔대의 부피',
                                                       geometry_similarity_measures.SIMILAR_CONE_HINT),
    geometry_tangent_lengths.TANGENT_LENGTHS: ((3, 2, '06'), '한 점에서 그은 두 접선의 길이',
                                               geometry_tangent_lengths.TANGENT_LENGTHS_HINT),
    **geometry_plane.PLANE_EXPANSION_TYPES,
    **geometry_triangles.SIMILAR_LENGTH_TYPES,
    geometry_centroid.TRIANGLE_CENTROID: ((2, 2, '07'), '삼각형의 무게중심과 중선의 길이',
                                         geometry_centroid.TRIANGLE_CENTROID_HINT),
    geometry_rotation.ROTATION_SOLID: ((1, 2, '07'), '회전체와 회전축 찾기', geometry_rotation.ROTATION_SOLID_HINT),
    geometry_three_parallels.THREE_PARALLELS: ((2, 2, '07'), '세 평행선이 자른 선분의 비',
                                               geometry_three_parallels.THREE_PARALLELS_HINT),
    geometry_angles.STRAIGHT_RIGHT_ANGLE_TYPE: ((1, 2, '05'), '평각과 직각으로 각의 크기 구하기',
                                               geometry_angles.STRAIGHT_RIGHT_ANGLE_HINT),
    geometry_angles.PARALLEL_TRIANGLE_ANGLE_TYPE: ((1, 2, '05'), '평행선과 삼각형의 각',
                                                    geometry_angles.PARALLEL_TRIANGLE_ANGLE_HINT),
    '7205016': ((1, 2, '05'), '맞꼭지각', '두 직선이 만나는 점을 확인하고 마주 보는 각을 짝지어요.'),
    '7205037': ((1, 2, '05'), '평행선의 동위각과 엇각', '두 직선의 평행 조건과 한 직선이 두 선을 가르는 위치를 확인해요.'),
    geometry_triangle_sides.TRIANGLE_SIDES: ((1, 2, '05'), '삼각형의 세 변의 길이 사이의 관계',
                                            geometry_triangle_sides.TRIANGLE_GUIDE),
    '7206009': ((1, 2, '06'), '삼각형의 내각의 합', '삼각형의 세 꼭짓점에서 안쪽에 있는 각을 확인하고 합을 구해요.'),
    '7206010': ((1, 2, '06'), '삼각형의 외각', '어느 변을 연장했는지 확인하고 외각에 이웃하지 않는 두 내각을 찾아요.'),
    '7205071': ((1, 2, '05'), '합동인 도형의 대응 관계', '합동식에서 같은 위치에 적힌 꼭짓점을 짝지어요.'),
    '7205074': ((1, 2, '05'), '삼각형의 합동 조건', '같은 길이와 각의 표시를 대응 순서에 맞춰 정리해요.'),
    '8207002': ((2, 2, '07'), '닮은 도형의 대응 관계', '닮음식에서 같은 위치에 적힌 꼭짓점을 짝지어요.'),
    '8207005': ((2, 2, '07'), '평면도형에서 닮음의 성질', '서로 대응하는 각의 크기와 변의 길이의 비를 확인해요.'),
    '8207009': ((2, 2, '07'), '삼각형의 닮음 조건', '확인한 각과 변의 비를 대응 순서에 맞춰 정리해요.'),
    '8208001': ((2, 2, '08'), '직각삼각형의 변의 길이', '직각 맞은편의 변을 찾아 빗변으로 두고 나머지 두 변을 확인해요.'),
    geometry_pythagorean.RIGHT_TRIANGLE_CHOICES: ((2, 2, '08'), '세 변의 길이로 직각삼각형 찾기',
                                                 geometry_pythagorean.RIGHT_TRIANGLE_CHOICES_HINT),
    '8208015': ((2, 2, '08'), '직각삼각형이 되게 하는 미지수', '정해진 직각의 맞은편이나 가장 긴 변을 빗변으로 두어요.'),
    '8208019': ((2, 2, '08'), '세 변의 길이로 삼각형 종류 판별', '가장 긴 변의 제곱과 나머지 두 변의 제곱의 합을 비교해요.'),
    geometry_pythagorean.RECTANGLE_DISTANCE: ((2, 2, '08'), '직사각형의 내부 점과 네 꼭짓점 사이의 거리',
                                             geometry_pythagorean.RECTANGLE_DISTANCE_HINT),
    geometry_plane.POLYGON_DIAGONALS: ((1, 2, '06'), '다각형의 대각선 수',
                                      '한 꼭짓점에서 그을 수 있는 대각선을 센 뒤 중복을 없애요.'),
    '7206017': ((1, 2, '06'), '다각형의 내각의 합', '꼭짓점에서 삼각형으로 나누어 삼각형이 몇 개 생기는지 확인해요.'),
    '7206019': ((1, 2, '06'), '다각형의 한 내각', '전체 내각의 합과 그림에서 주어진 각을 식으로 연결해요.'),
    '7206020': ((1, 2, '06'), '다각형의 외각의 합', '각 꼭짓점에서 방향이 같은 외각을 하나씩 고르고 한 바퀴 돈 각을 확인해요.'),
    '7206024': ((1, 2, '06'), '정다각형의 한 내각', '정다각형에서 내각의 크기가 모두 같은 점을 이용해요.'),
    '7206043': ((1, 2, '06'), '부채꼴의 호의 길이', '원 둘레에 중심각이 360도에서 차지하는 비를 곱해요.'),
    '7206044': ((1, 2, '06'), '중심각과 반지름으로 부채꼴 넓이 구하기', '원 전체의 넓이와 중심각이 차지하는 비를 확인해요.'),
    '8206001': ((2, 2, '06'), '이등변삼각형의 두 밑각', '길이가 같은 두 변을 찾고, 각각의 맞은편 각을 비교해요.'),
    '8206003': ((2, 2, '06'), '이등변삼각형이 되는 조건', '크기가 같은 두 각을 찾고 각의 맞은편 변을 연결해요.'),
    '8206015': ((2, 2, '06'), '삼각형의 외심', '외심에서 세 꼭짓점까지의 거리가 각각 어떤 관계인지 확인해요.'),
    '8206026': ((2, 2, '06'), '삼각형의 내심을 이용해 각 구하기', '내심으로 이어지는 선이 어떤 각을 이등분하는지 찾으세요.'),
    '8206035': ((2, 2, '06'), '평행사변형의 대변', '꼭짓점의 순서대로 대변을 짝지어 길이를 비교해요.'),
    '8206036': ((2, 2, '06'), '평행사변형의 대각', '마주 보는 각과 이웃한 각을 구분하고 어떤 관계인지 확인해요.'),
    '8206038': ((2, 2, '06'), '평행사변형의 대각선', '두 대각선의 교점에서 같은 길이를 이루는 선분을 짝지어요.'),
    '8206041': ((2, 2, '06'), '평행사변형이 되는 조건', '주어진 대변·대각·대각선과 평행 조건 중 무엇을 확인했는지 적어 보세요.'),
    '9205001': ((3, 2, '05'), '직각삼각형의 삼각비', '기준각을 정하고 대변·밑변·빗변을 구분해요.'),
    '9205003': ((3, 2, '05'), '삼각비로 변의 길이 구하기', '기준각에 대한 삼각비와 주어진 변을 비례식으로 연결해요.'),
    geometry_trig.TRIG_FROM_RATIO: ((3, 2, '05'), '한 삼각비로 다른 삼각비 구하기', geometry_trig.TRIG_FROM_RATIO_HINT),
    '9205010': ((3, 2, '05'), '특수각의 삼각비', '30도·45도·60도 직각삼각형에서 대응하는 두 변의 비를 찾아요.'),
    geometry_trig.TRIG_AXIS_VALUES: ((3, 2, '05'), '0°와 90°의 삼각비', geometry_trig.AXIS_TRIG_HINT),
    geometry_trig.TRIG_APPLICATION: ((3, 2, '05'), '삼각비로 실제 길이 구하기', geometry_trig.TRIG_APPLICATION_HINT),
    '9205012': ((3, 2, '05'), '특수각의 삼각비로 길이 구하기', '주어진 변과 구할 변이 기준각에서 어떤 변인지 확인해요.'),
    '9206001': ((3, 2, '06'), '원의 중심과 현의 수직이등분선', '중심에서 현에 내린 수선이 현을 어떻게 나누는지 확인해요.'),
    '9206007': ((3, 2, '06'), '원에 접하는 직선과 반지름이 이루는 각', '접점을 확인하고 접점까지의 반지름과 접선의 관계를 살펴봐요.'),
    geometry_circle.CIRCLE_EQUAL_CHORDS: ((3, 2, '06'), '중심에서 두 현까지의 거리와 현의 길이',
                                        '중심에서 두 현에 내린 수선과 현의 길이를 비교해요.'),
    '9206020': ((3, 2, '06'), '원주각과 중심각', '중심각과 원주각이 바라보는 호가 같은지 비교해요.'),
    '9206022': ((3, 2, '06'), '한 호에 대한 원주각', '두 각의 꼭짓점과 양 끝점이 같은 호를 가리키는지 확인해요.'),
    '9206023': ((3, 2, '06'), '반원에 대한 원주각', '원의 중심을 지나는 지름과 그 양 끝점을 바라보는 원주각을 찾아요.'),
    geometry_circle.CIRCLE_CYCLIC_QUADRILATERAL: ((3, 2, '06'), '원에 내접하는 사각형에서 대각의 합',
                                                  geometry_circle.CYCLIC_QUADRILATERAL_HINT),
    geometry_circle.CIRCLE_CYCLIC_EXTERIOR: ((3, 2, '06'), '내접사각형의 외각과 맞은편 내각',
                                             geometry_circle.CYCLIC_EXTERIOR_HINT),
    geometry_circle.CIRCLE_TANGENT_CHORD: ((3, 2, '06'), '접선과 현이 이루는 각', geometry_circle.TANGENT_CHORD_HINT),
}

_GEOMETRY_WORD = re.compile(
    r'공간|평면\s*[A-Z]|가필드|삼각형|사각형|다각형|대각선|평행사변형|평행선|평각|직각|맞꼭지각|엇각|동위각|내각|외각|합동|닮음|피타고라스|빗변|'
    r'(?:이웃|인접)(?:한|하는)\s*각|'
    r'반지름|부채꼴|중심각|원주각|반원|접선|수직이등분선|삼각비|외심|내심|원의\s*(?:둘레|넓이)|'
    r'기둥|각뿔|원뿔|반구|다면체|입체도형|직육면체|정육면체|사면체|교선|선분\s*[A-Z]{2}|'
    r'겉넓이|부피|사다리|올려다본|그림자의\s*길이|회전|무게중심|'
    r'∠|△|∼|∽|≡|⊥|∥|\\angle|\\triangle|원\s*[A-Z]|(?:현|호)\s*[A-Z]{2}|\b(?:sin|cos|tan)(?=\s|[A-Zxθ0-9(²³^\\])'
)
_NUMBERED_PART = re.compile(r'(?<![\w\^])(?:\(([1-9][0-9]?)\)|([⑴-⒇]))(?=\s|[$∠△□가-힣])')
_VERIFIERS = (
    (geometry_review_exercises.prepare_review_exercise, geometry_review_exercises.matches_review_answer),
    *((reader, geometry_curriculum.matches_catalog_answer)
      for reader in geometry_curriculum.BASIC_GEOMETRY_REASONING_READERS),
    *((reader, geometry_curriculum.matches_catalog_answer)
      for reader in geometry_curriculum.CURRICULUM_GEOMETRY_READERS.values()),
    (geometry_intersections.prepare_intersections, geometry_intersections.matches_catalog_answer),
    (geometry_diagonals.prepare_diagonals, geometry_diagonals.matches_catalog_answer),
    (geometry_similarity_measures.prepare_similar_areas, geometry_similarity_measures.matches_catalog_answer),
    (geometry_similarity_measures.prepare_similar_cones, geometry_similarity_measures.matches_catalog_answer),
    (geometry_tangent_lengths.prepare_tangent_lengths, geometry_tangent_lengths.matches_catalog_answer),
    (geometry_rotation.prepare_rotation, geometry_rotation.matches_catalog_answer),
    (geometry_solids.prepare_solids, geometry_solids.matches_catalog_answer),
    (geometry_trig.prepare_trig_application, geometry_trig.matches_catalog_answer),
    (geometry_trig.prepare_trig, geometry_trig.matches_catalog_answer),
    (geometry_circle.prepare_circle, geometry_circle.matches_catalog_answer),
    (geometry_properties.prepare_properties, geometry_properties.matches_catalog_answer),
    (geometry_three_parallels.prepare_three_parallels, geometry_three_parallels.matches_catalog_answer),
    (geometry_centroid.prepare_centroid, geometry_centroid.matches_catalog_answer),
    (geometry_triangles.prepare_triangles, geometry_triangles.matches_catalog_answer),
    (geometry_plane.prepare_plane, geometry_plane.matches_catalog_answer),
    (geometry_triangle_sides.prepare_triangle_sides, geometry_triangle_sides.matches_catalog_answer),
    (geometry_pythagorean.prepare_pythagorean, geometry_pythagorean.matches_catalog_answer),
    (geometry_angles.prepare_angles, geometry_angles.matches_catalog_answer),
)


class GeometryProblem(Protocol):
    type_code: str
    key: tuple
    instruction: str
    unreadable_step: str

    def is_work(self, text: str) -> bool: ...

    def check_step(self, text: str, resolved: set, *, require_reasoning: bool = False) -> tuple[bool, bool, str, str]: ...

    def help(self, verification: dict, action: str) -> str: ...


def prepare_geometry(target: str, notes: str = '', *, catalog_answer: str | None = None) -> tuple[GeometryProblem | None, str | None]:
    """각 검증기에는 문제 본문과 원본에서 확인된 조건만 넘긴다."""
    if len(target) + len(notes) > 5000 or not (_GEOMETRY_WORD.search(target) or _GEOMETRY_WORD.search(notes)):
        return None, None
    parts = [int(index) if index else ord(mark) - ord('⑴') + 1 for index, mark in _NUMBERED_PART.findall(target)]
    if len(parts) >= 2 and parts == list(range(parts[0], parts[0] + len(parts))):
        return None, '여러 소문항이 있어요. 이번에 풀 도형 소문항 하나와 그 그림만 골라 확인해 주세요.'
    clarification = None
    for reader, matches_answer in _VERIFIERS:
        try:
            problem, question = reader(target, notes)
        except _ExpressionIssue as error:
            return None, str(error)
        if problem is not None:
            if catalog_answer is not None and not matches_answer(problem, catalog_answer):
                return None, None
            return problem, None
        if clarification is None:
            clarification = question
    return None, clarification


def read_geometry(text: str, *, catalog_answer: str | None = None) -> GeometryProblem | None:
    target, _, notes = text.partition(VISUAL_CONDITIONS_HEADING)
    return prepare_geometry(target.strip(), notes.strip(), catalog_answer=catalog_answer)[0]

"""검수한 문항과 같은 단원의 개념 카드를 학생 학습에 연결한다."""

import hashlib
import json
import logging
import os
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from .m1_unit2 import UNIT2_TYPES, matches_unit2_answer
from .m2_functions import EXTENSION_TYPES as M2_FUNCTION_EXTENSION_TYPES, SUPPORTED as M2_FUNCTION_ADAPTIVE_TYPES, FunctionTask, FunctionLineDrawing, FunctionAxisDrawing, matches_function_authored
from .m2_systems import EXTENSION_TYPES as M2_SYSTEM_EXTENSION_TYPES, SUPPORTED as M2_SYSTEM_ADAPTIVE_TYPES, SystemTask, matches_system_authored
from .m2_inequalities import EXTENSION_TYPES as M2_INEQUALITY_EXTENSION_TYPES, SUPPORTED as M2_INEQUALITY_ADAPTIVE_TYPES, InequalityTask, LinearInequality, RayDrawing, matches_inequality_authored
from .m1_proportions import EXTENSION_TYPES as PROPORTION_EXTENSION_TYPES, SUPPORTED as PROPORTION_ADAPTIVE_TYPES, matches_proportion_authored
from .m1_coordinates import EXTENSION_TYPES as COORDINATE_EXTENSION_TYPES, SUPPORTED as COORDINATE_ADAPTIVE_TYPES, matches_coordinate_authored
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from threading import Lock

from scripts.lookup_problem_concepts import DEFAULT_CONCEPTS, load_index

from app.db.student_store import bank_connection, is_postgres

from .algebra_practice import ALGEBRA_TYPES, POWER_PRODUCT, matches_algebra_answer
from .basic_text_extensions import BASIC_TEXT_TYPES, matches_basic_text_answer
from .candidate_substitution import CANDIDATE_SUBSTITUTION_TYPES
from .concept_decisions import (
    CONCEPT_DECISION_TYPES,
    curated_concept_decision_target,
    matches_concept_decision_answer,
)
from .coordinate_problem import COORDINATE_HELP, COORDINATE_TYPES, COORDINATE_UNIT
from .core_207_text import (
    CORE_207_TEXT_TYPES,
    EQUATION_KIND,
    matches_core_207_text_answer,
)
from .core_m1 import CORE_M1_TYPES, matches_core_m1_answer
from .core_m2 import CORE_M2_TYPES, INEQUALITY_PROPERTY, matches_core_m2_answer
from .data_investigations import (
    BOX_COMPARISON,
    BOX_PLOT,
    DATA_INVESTIGATION_TYPES,
    EXPERIMENTAL_PROBABILITY,
    SCATTER_NO_ASSOCIATION,
    SCATTER_PLOT,
    SITUATION_GRAPH,
    matches_data_investigation_answer,
)
from .expression_recovery import (
    BLANK_EXPRESSION,
    CORRECTED_EXPRESSION,
    RECOVERY_TYPES,
    read_expression_recovery,
)
from .frequency_percentage import (
    FREQUENCY_PERCENTAGE_TYPE,
    FrequencyTablePercentage,
    read_frequency_percentage,
)
from .frequency_problem import (
    FREQUENCY_TOTAL_TYPE,
    FrequencyTableTotal,
    read_frequency_total,
)
from .frequency_relative import (
    RELATIVE_FREQUENCY_REMEDIATION,
    RELATIVE_FREQUENCY_TYPE,
    read_relative_frequency,
)
from . import geometry_assets
from .geometry_assets import geometry_image
from .geometry_basic_reasoning import CIRCUMCENTER_LOCATION, INCENTER_DISTANCE, REVOLUTION_SECTION
from .geometry_circle import CIRCLE_CYCLIC_EXTERIOR
from .geometry_circle import matches_catalog_answer as matches_circle_answer
from .geometry_curriculum import (
    BASIC_GEOMETRY_REASONING_TYPES,
    CURRICULUM_GEOMETRY_TYPES,
    curated_curriculum_geometry_target,
)
from .geometry_curriculum import matches_catalog_answer as matches_curriculum_geometry_answer
from .geometry_diagonals import QUADRILATERAL_DIAGONALS
from .geometry_diagonals import matches_catalog_answer as matches_diagonal_answer
from .geometry_plane import PLANE_EXPANSION_TYPES, POLYGON_DIAGONALS
from .geometry_plane import matches_catalog_answer as matches_plane_answer
from .geometry_problem import GEOMETRY_TYPES, read_geometry
from .geometry_pythagorean import RIGHT_TRIANGLE_CHOICES
from .geometry_pythagorean import matches_catalog_answer as matches_pythagorean_answer
from .geometry_triangle_sides import TRIANGLE_SIDES
from .geometry_triangle_sides import (
    matches_catalog_answer as matches_triangle_sides_answer,
)
from .geometry_triangles import SIMILAR_LENGTH_TYPES
from .geometry_triangles import matches_catalog_answer as matches_triangle_answer
from .geometry_trig import TRIG_AXIS_VALUES, TRIG_FROM_RATIO
from .geometry_trig import matches_catalog_answer as matches_trig_answer
from .graph_curves import CURVE_TYPES, PARABOLA_TRANSLATED_DRAWING, curated_curve_target
from .graph_drawing import (
    AXIS_PARALLEL_LINE,
    DRAWING_TYPES,
    matches_graph_drawing_answer,
)
from .grouped_factorization import (
    GROUPED_FACTORIZATION_TYPES,
    matches_grouped_factorization_answer,
)
from .guided_feedback import _sides
from .line_reasoning import ExtendedLineProblem, is_extended_line_bank_answer
from .linear_context import LINEAR_CONTEXT_TYPES
from .linear_function import (
    GRAPH_REMEDIATION,
    GRAPH_TYPES,
    LINEAR_FUNCTION_TYPE,
    LINEAR_FUNCTION_UNIT,
    check_graph_step,
    graph_choice_stem,
    read_graph_problem,
    read_linear_function,
)
from .linear_inequality import (
    INEQUALITY_TYPES,
    INEQUALITY_UNIT,
    check_stored_inequality_answer,
    read_linear_inequality,
)
from .linear_system import (
    ISOLATE_THEN_SUBSTITUTE_SYSTEM,
    LINE_INTERSECTION,
    SUBSTITUTION_SYSTEM,
    SYSTEM_REMEDIATION,
    SYSTEM_TYPES,
    SYSTEM_UNIT,
    LinearSystem,
    check_stored_system_answer,
)
from .linear_transform import (
    INEQUALITY_COEFFICIENT_TYPE,
    INEQUALITY_CONSTANT_TYPE,
    NEW_TRANSFORM_TYPES,
    PARAMETER_TYPE,
    PROPORTION_TYPE,
    PROPORTIONAL_POINT_TYPE,
    SHARED_RANGE_TYPE,
    SHARED_ROOT_TYPE,
    TRANSFORM_INSTRUCTIONS,
    TRANSFORM_TYPES,
    TRANSPOSITION_TYPE,
    read_linear_transform,
)
from .number_problem import BLANK_TYPE, CORRECTION_TYPE, NUMBER_PROBLEM_TYPES
from .number_properties import (
    LEAST_COMMON_MULTIPLE,
    NUMBER_PROPERTY_TYPES,
    matches_number_property_answer,
)
from .number_relations import NUMBER_RELATION_TYPES, matches_number_relation_answer
from .number_theory import (
    GREATEST_COMMON_DIVISOR,
    NUMBER_THEORY_TYPES,
    PRIME_FACTORIZATION,
    read_number_theory,
)
from .polynomial_classification import POLYNOMIAL_CLASSIFICATION_TYPES
from .polynomial_expansion import (
    BINOMIAL_SQUARE,
    CONJUGATE_PRODUCT,
    LINEAR_PRODUCT,
    POLYNOMIAL_EXPANSION_TYPES,
    matches_polynomial_expansion_answer,
)
from .probability import PROBABILITY_TYPES, matches_probability_answer
from .problem_target import (
    _MARKER,
    ARITHMETIC_CODES,
    EQUALITY_PROPERTY_TYPE,
    INTEGER_TYPES,
    PRODUCT_TYPES,
    RATIONAL_TYPES,
    analyze_number_problem,
    analyze_target,
    arithmetic_operation,
    normalize_expression,
    prepare_target,
    read_structured_reasoning,
)
from .proportion_context import (
    DIRECT_PROPORTION,
    INVERSE_PROPORTION,
    PROPORTION_CONTEXT_TYPES,
    matches_proportion_context_answer,
)
from .quadratic import QUADRATIC_FACTOR_TYPE, QUADRATIC_SOLVE_TYPE, QUADRATIC_TYPES
from .quadratic_double_root import (
    QUADRATIC_DOUBLE_ROOT_TYPES,
    matches_quadratic_double_root_answer,
)
from .quadratic_function_practice import (
    QUADRATIC_FUNCTION_TYPES,
    matches_quadratic_function_answer,
)
from .quadratic_kind import (
    QUADRATIC_KIND,
    QUADRATIC_KIND_TYPES,
    matches_quadratic_kind_answer,
)
from .quadratic_methods import (
    QUADRATIC_FORMULA_TYPE,
    QUADRATIC_METHOD_TYPES,
    matches_quadratic_method_answer,
)
from .radical_position import (
    RADICAL_POSITION_TYPES,
    matches_radical_position_answer,
    read_radical_position,
)
from .radical_practice import RADICAL_TYPES, matches_radical_answer
from .rational_order import (
    ABSOLUTE_COUNT_TYPE,
    NUMBER_ORDER_HELP,
    NUMERIC_ORDER_TYPES,
    ORDER_TYPES,
    PAIR_TYPE,
    RANGE_COUNT_TYPE,
    RANGE_TYPE,
    RELATIVE_NUMBER_TYPE,
    SORT_TYPE,
    read_order_problem,
)
from .reciprocal_problem import (
    RECIPROCAL_POINT_TYPE,
    RECIPROCAL_REMEDIATION,
    ReciprocalPointProblem,
)
from .recurring_decimal import (
    RECURRING_DECIMAL_GUIDE,
    RECURRING_DECIMAL_TYPE,
    RECURRING_DIGIT_TYPES,
    RECURRING_NOTATION_TYPES,
)
from .statistical_inquiry import INQUIRY_TYPES, STATISTICAL_INQUIRY, matches_statistical_inquiry_answer
from .statistics_drawing import (
    POLYGON_CREATE,
    RELATIVE_GRAPH_CREATE,
    RELATIVE_TABLE_CREATE,
    STATISTICS_DRAWING_TYPES,
    checked_statistics_drawing_target,
    matches_statistics_drawing_answer,
)
from .statistics_practice import REPRESENTATIVE_VALUE, STATISTICS_TYPES
from .statistics_practice import matches_catalog_answer as matches_statistics_answer
from .statistics_visual import (
    STATISTICS_VISUAL_TYPES,
    matches_statistics_visual_answer,
    read_statistics_visual,
)
from .step_verifier import (
    _equation,
    _tokens,
    expression_value,
    is_simplified_expression,
    normalize_math_text,
)
from .substitution_problem import (
    MIDDLE_2_SUBSTITUTION_TYPE,
    SUBSTITUTION_TYPES,
    Substitution,
    read_substitution,
)
from .system_setup_problem import (
    SYSTEM_SETUP_REMEDIATION,
    SYSTEM_SETUP_TYPE,
    SystemSetupProblem,
    check_stored_setup_answer,
)
from .triangle_construction import (
    ASA_CONSTRUCTION,
    CONSTRUCTION_TYPES,
    SAS_CONSTRUCTION,
    TRIANGLE_CONSTRUCTION,
    matches_triangle_construction_answer,
)
from .unit_type_matcher import DEFAULT_BANK, canonical
from .geometry_review_exercises import REVIEW_TYPES, matches_review_answer
from .weighted_count_problem import (
    PURCHASE_TOTAL_TYPE,
    WEIGHTED_COUNT_REMEDIATION,
    WEIGHTED_COUNT_TYPES,
    WEIGHTED_COUNT_UNIT,
    WeightedCountProblem,
    check_stored_weighted_answer,
)
from .word_problem import (
    CONSECUTIVE_TYPE,
    WORD_PROBLEM_TYPE,
    WORD_PROBLEM_TYPES,
    ConsecutiveSum,
    analyze_word_problem,
    integer_answer,
)

POLICY_VERSION = 'didgo-learning-cycle-v24'


def _matches_completed_step(problem, answer):
    try:
        return problem.check_step(answer, set())[:2] == (True, True)
    except (ArithmeticError, ValueError):
        return False


@dataclass(frozen=True)
class _AuthoredFamily:
    types: dict
    check_answer: Callable[[object, object], bool]
    manifest: str
    authored_codes: frozenset[str] | None = None
    concept_ids: tuple[tuple[str, tuple[str, ...]], ...] = ()


_AUTHORED_FAMILIES = (
    _AuthoredFamily(REVIEW_TYPES, matches_review_answer, 'scheduled_geometry_reviews'),
    _AuthoredFamily(COORDINATE_EXTENSION_TYPES, matches_coordinate_authored, 'm1_coordinates', authored_codes=COORDINATE_ADAPTIVE_TYPES),
    _AuthoredFamily(UNIT2_TYPES, matches_unit2_answer, 'm1_unit2'),
    _AuthoredFamily(CURVE_TYPES, matches_graph_drawing_answer, 'curves', concept_ids=(
        (PARABOLA_TRANSLATED_DRAWING, ('m3.s1.u04.c008', 'm3.s1.u04.c009')),
    )),
    _AuthoredFamily(STATISTICS_DRAWING_TYPES, matches_statistics_drawing_answer, 'statistics_drawing',
                    authored_codes=frozenset({POLYGON_CREATE, RELATIVE_GRAPH_CREATE, RELATIVE_TABLE_CREATE}), concept_ids=(
        (RELATIVE_TABLE_CREATE, ('m1.s2.u08.c007',)),
        (RELATIVE_GRAPH_CREATE, ('m1.s2.u08.c007',)),
    )),
    _AuthoredFamily(DATA_INVESTIGATION_TYPES, matches_data_investigation_answer, 'data_investigations', concept_ids=(
        (BOX_COMPARISON, ('m3.s2.u07.c011',)),
        (SCATTER_NO_ASSOCIATION, ('m3.s2.u07.c016',)),
    )),
    _AuthoredFamily(CONSTRUCTION_TYPES, matches_triangle_construction_answer, 'triangle_construction', concept_ids=(
        (TRIANGLE_CONSTRUCTION, ('m1.s2.u05.c025',)),
        (SAS_CONSTRUCTION, ('m1.s2.u05.c026',)),
        (ASA_CONSTRUCTION, ('m1.s2.u05.c027',)),
    )),
    _AuthoredFamily(RADICAL_POSITION_TYPES, matches_radical_position_answer, 'radical_position'),
    _AuthoredFamily(INQUIRY_TYPES, matches_statistical_inquiry_answer, 'statistical_inquiry', concept_ids=(
        (STATISTICAL_INQUIRY, ('m1.s2.u08.c001',)),
    )),
    _AuthoredFamily(PROPORTION_CONTEXT_TYPES, matches_proportion_context_answer, 'proportion_context', concept_ids=(
        (DIRECT_PROPORTION, ('m1.s1.u04.c007', 'm1.s1.u04.c008')),
        (INVERSE_PROPORTION, ('m1.s1.u04.c011', 'm1.s1.u04.c012')),
    )),
    _AuthoredFamily(BASIC_GEOMETRY_REASONING_TYPES, matches_curriculum_geometry_answer, 'geometry_basics', concept_ids=(
        (REVOLUTION_SECTION, ('m1.s2.u07.c007',)),
        (CIRCUMCENTER_LOCATION, ('m2.s2.u06.c007',)),
        (INCENTER_DISTANCE, ('m2.s2.u06.c010',)),
    )),
    _AuthoredFamily(PROPORTION_EXTENSION_TYPES, matches_proportion_authored, 'm1_proportions', authored_codes=PROPORTION_ADAPTIVE_TYPES),
    _AuthoredFamily(M2_INEQUALITY_EXTENSION_TYPES, matches_inequality_authored, 'm2_inequalities', authored_codes=M2_INEQUALITY_ADAPTIVE_TYPES),
    _AuthoredFamily(M2_SYSTEM_EXTENSION_TYPES, matches_system_authored, 'm2_systems', authored_codes=M2_SYSTEM_ADAPTIVE_TYPES),
    _AuthoredFamily(M2_FUNCTION_EXTENSION_TYPES, matches_function_authored, 'm2_functions', authored_codes=M2_FUNCTION_ADAPTIVE_TYPES),
)
_NEW_TEXT_TYPES = {
    **ALGEBRA_TYPES, **NUMBER_PROPERTY_TYPES, **RECURRING_NOTATION_TYPES, **QUADRATIC_METHOD_TYPES,
    **CORE_M1_TYPES, **CORE_M2_TYPES, **CORE_207_TEXT_TYPES, **DRAWING_TYPES, **QUADRATIC_KIND_TYPES,
    **POLYNOMIAL_CLASSIFICATION_TYPES, **POLYNOMIAL_EXPANSION_TYPES, **NUMBER_RELATION_TYPES,
    **CANDIDATE_SUBSTITUTION_TYPES, **RECURRING_DIGIT_TYPES, **GROUPED_FACTORIZATION_TYPES, **QUADRATIC_DOUBLE_ROOT_TYPES,
    **LINEAR_CONTEXT_TYPES, **BASIC_TEXT_TYPES, **CONCEPT_DECISION_TYPES,
    **{code: description for family in _AUTHORED_FAMILIES for code, description in family.types.items()},
}
_VERIFIED_SOURCE_ANSWERS = {
    **dict.fromkeys(PROBABILITY_TYPES, matches_probability_answer),
    **dict.fromkeys(RADICAL_TYPES, matches_radical_answer),
    **dict.fromkeys(QUADRATIC_FUNCTION_TYPES, matches_quadratic_function_answer),
    **dict.fromkeys(STATISTICS_TYPES, matches_statistics_answer),
    **dict.fromkeys(ALGEBRA_TYPES, matches_algebra_answer),
    **dict.fromkeys(NUMBER_PROPERTY_TYPES, matches_number_property_answer),
    **dict.fromkeys(QUADRATIC_METHOD_TYPES, matches_quadratic_method_answer),
    **dict.fromkeys(CORE_M1_TYPES, matches_core_m1_answer),
    **dict.fromkeys(CORE_M2_TYPES, matches_core_m2_answer),
    **dict.fromkeys(CORE_207_TEXT_TYPES, matches_core_207_text_answer),
    **dict.fromkeys(DRAWING_TYPES, matches_graph_drawing_answer),
    **dict.fromkeys(BASIC_TEXT_TYPES, matches_basic_text_answer),
    **{code: family.check_answer for family in _AUTHORED_FAMILIES for code in family.types},
    **dict.fromkeys(CONCEPT_DECISION_TYPES, matches_concept_decision_answer),
    **dict.fromkeys((*CANDIDATE_SUBSTITUTION_TYPES, *LINEAR_CONTEXT_TYPES, *POLYNOMIAL_CLASSIFICATION_TYPES,
                     *RECURRING_DIGIT_TYPES, *RECURRING_NOTATION_TYPES), _matches_completed_step),
    **dict.fromkeys(POLYNOMIAL_EXPANSION_TYPES, matches_polynomial_expansion_answer),
    **dict.fromkeys(NUMBER_RELATION_TYPES, matches_number_relation_answer),
    **dict.fromkeys(GROUPED_FACTORIZATION_TYPES, matches_grouped_factorization_answer),
    **dict.fromkeys(QUADRATIC_DOUBLE_ROOT_TYPES, matches_quadratic_double_root_answer),
    **dict.fromkeys(PLANE_EXPANSION_TYPES, matches_plane_answer),
    **dict.fromkeys(SIMILAR_LENGTH_TYPES, matches_triangle_answer),
    POLYGON_DIAGONALS: matches_plane_answer,
    RIGHT_TRIANGLE_CHOICES: matches_pythagorean_answer,
    QUADRILATERAL_DIAGONALS: matches_diagonal_answer,
    TRIANGLE_SIDES: matches_triangle_sides_answer,
    TRIG_AXIS_VALUES: matches_trig_answer,
    TRIG_FROM_RATIO: matches_trig_answer,
    CIRCLE_CYCLIC_EXTERIOR: matches_circle_answer,
    QUADRATIC_KIND: matches_quadratic_kind_answer,
}
_TEXT_CHOICE_TYPES = {POWER_PRODUCT, POLYGON_DIAGONALS, EQUATION_KIND, *PLANE_EXPANSION_TYPES, *RECURRING_DIGIT_TYPES}
STRUCTURED_REASONING_TYPES = (QUADRATIC_TYPES | {RECURRING_DECIMAL_TYPE} | GEOMETRY_TYPES.keys()
                              | STATISTICS_VISUAL_TYPES.keys() | _VERIFIED_SOURCE_ANSWERS.keys())
EXPRESSION_TYPES = {'7103024', '7103025', '7103028', '7103029', '7103030'}
_NUMBER_UNIT = (1, 1, '02')
_LINEAR_UNIT = (1, 1, '03')
CURATED_DATA = Path(__file__).with_name('learning_curated.json')
AUTHORED_DATA = Path(__file__).with_name('learning_authored.json')
AUTHORED_EXPANSIONS = tuple(Path(__file__).with_name(f'learning_authored_{family.manifest}.json')
                            for family in _AUTHORED_FAMILIES)
TEXT_CURATED_DATA = tuple(Path(__file__).with_name(f'learning_curated_{family}.json')
                          for family in ('probability', 'radical', 'quadratic_function', 'statistics',
                                         'algebra', 'number_properties', 'recurring_notation',
                                         'quadratic_methods', 'quadratic_formula', 'reinforcement',
                                         'core_m1', 'core_geometry', 'core_m2', 'core_m3',
                                         'graph_drawing', 'core_207_text', 'core_207_m3',
                                         'core_222_algebra', 'core_222_number_line', 'core_222_radical',
                                         'core_222_geometry', 'trig_from_ratio', 'factors_dice', 'representative_value',
                                         'number_relations_cards', 'solution_digit', 'grouping_double_root',
                                         'linear_context', 'axis_parallel', 'extrema_spread',
                                         'curves', 'statistics_drawing', 'basic_text_extensions', 'quadrilateral_diagonals',
                                         'concept_decisions', 'geometry_curriculum_reasoning'))
FIGURE_CURATED_DATA = (
    *(Path(__file__).with_name(f'geometry_curated_{family}.json')
      for family in ('angles', 'triangles', 'midpoint_parallel', 'three_parallels', 'centroid', 'pythagorean', 'rectangle', 'plane', 'properties',
                     'trig', 'trig_application', 'circle', 'circle_expansion', 'cyclic_exterior', 'equal_chords',
                     'solids', 'solids_expansion', 'pyramid_area', 'rotation', 'reinforcement', 'intersections',
                     'proportions_diagonals', 'radical_position', 'curriculum_reasoning')),
    Path(__file__).with_name('visual_curated_statistics.json'),
)
logger = logging.getLogger(__name__)
_ELIGIBLE = '''SELECT q.* FROM questions q
    WHERE NOT EXISTS (SELECT 1 FROM benchmark_items b WHERE b.question_id=q.id) '''
_TEXT_SCOPE = _ELIGIBLE + "AND coalesce(trim(q.figure_text),'')='' "
_BANK_BATCH = 300


def type_options(bank_database, *, grade=None, semester=None, unit_code=None, topic_code=None):
    """팀 문제은행에서 학년·학기·단원과 유형 코드가 일치하는 목록을 읽는다."""
    with bank_connection(bank_database) as connection:
        return [dict(row) for row in connection.execute('''
            SELECT grade, semester, unit_code, unit_name, source_topic_code, source_topic_name
            FROM problem_topic_catalog
            WHERE substr(source_topic_code, 1, 4) = CAST(grade + 6 AS TEXT) || CAST(semester AS TEXT) || unit_code
              AND (? IS NULL OR grade=?) AND (? IS NULL OR semester=?)
              AND (? IS NULL OR unit_code=?) AND (? IS NULL OR source_topic_code=?)
            ORDER BY grade, semester, unit_code, source_topic_code''',
            (grade, grade, semester, semester, unit_code, unit_code, topic_code, topic_code))]


@dataclass(frozen=True)
class LearningType:
    unit: tuple[int, int, str]
    name: str
    remediation: str


GRAPH_CHECKED_TYPES = GRAPH_TYPES.keys() | COORDINATE_TYPES.keys() | SYSTEM_TYPES.keys() | {RECIPROCAL_POINT_TYPE}
CHECKED_WORD_TYPES = {FREQUENCY_TOTAL_TYPE, FREQUENCY_PERCENTAGE_TYPE, RELATIVE_FREQUENCY_TYPE,
                      SYSTEM_SETUP_TYPE, *WEIGHTED_COUNT_TYPES}
_ADDITIONAL_ANSWER_TYPES = NEW_TRANSFORM_TYPES | NUMERIC_ORDER_TYPES | {
    EQUALITY_PROPERTY_TYPE, MIDDLE_2_SUBSTITUTION_TYPE, SHARED_ROOT_TYPE,
}
_SOURCE_ANSWER_HASH_TYPES = STRUCTURED_REASONING_TYPES | NUMBER_THEORY_TYPES | CHECKED_WORD_TYPES | _ADDITIONAL_ANSWER_TYPES
_AUTHORED_TYPES = {RATIONAL_TYPES['unsigned'], PRODUCT_TYPES['/'], WORD_PROBLEM_TYPE,
                   LEAST_COMMON_MULTIPLE, QUADRATIC_FORMULA_TYPE, QUADRATIC_KIND, *DRAWING_TYPES,
                   CIRCLE_CYCLIC_EXTERIOR, *SIMILAR_LENGTH_TYPES, *POLYNOMIAL_EXPANSION_TYPES,
                   INEQUALITY_PROPERTY,
                   *(code for family in _AUTHORED_FAMILIES for code in
                     (family.authored_codes if family.authored_codes is not None else family.types))}
_FIRST_ANSWER_FORMULA = re.compile(r'\s*(?:\$([^$]+)\$|\\\[(.+?)\\\])\s+[가-힣]', re.S)


TYPES = {
    **{code: LearningType(*definition) for code, definition in GEOMETRY_TYPES.items()},
    **{code: LearningType(*definition) for code, definition in RADICAL_TYPES.items()},
    **{code: LearningType(*definition) for code, definition in QUADRATIC_FUNCTION_TYPES.items()},
    **{code: LearningType(*definition) for code, definition in STATISTICS_TYPES.items()},
    **{code: LearningType(*definition) for code, definition in STATISTICS_VISUAL_TYPES.items()},
    **{code: LearningType(*definition) for code, definition in _NEW_TEXT_TYPES.items()},
    **{code: LearningType((2, 2, '09'), *definition) for code, definition in PROBABILITY_TYPES.items()},
    PRIME_FACTORIZATION: LearningType((1, 1, '01'), '소인수분해하기', '작은 소수로 나누어떨어지는지 확인하고, 곱에 소수만 남을 때까지 나누어요.'),
    GREATEST_COMMON_DIVISOR: LearningType((1, 1, '01'), '최대공약수 구하기', '각 수를 소인수분해한 뒤 공통 소인수의 지수 중 작은 것만 골라 곱해 보세요.'),
    RECURRING_DECIMAL_TYPE: LearningType((2, 1, '01'), '순환소수를 분수로 나타내기', RECURRING_DECIMAL_GUIDE),
    QUADRATIC_FACTOR_TYPE: LearningType((3, 1, '02'), '이차식을 일차식의 곱으로 인수분해하기',
                                       '상수항을 만드는 두 수의 곱을 찾고, 두 수의 합이 일차항의 계수인지 확인해 보세요.'),
    QUADRATIC_SOLVE_TYPE: LearningType((3, 1, '03'), '인수분해로 이차방정식 풀기',
                                       '한쪽을 0으로 정리한 다음 인수분해하고, 각 인수가 0이 되는 해를 확인해 보세요.'),
    ABSOLUTE_COUNT_TYPE: LearningType(_NUMBER_UNIT, '절댓값에 대한 조건을 만족하는 미지수 구하기', NUMBER_ORDER_HELP[ABSOLUTE_COUNT_TYPE]),
    RANGE_COUNT_TYPE: LearningType(_NUMBER_UNIT, '주어진 범위에 속하는 수', NUMBER_ORDER_HELP[RANGE_COUNT_TYPE]),
    RELATIVE_NUMBER_TYPE: LearningType(_NUMBER_UNIT, '어떤 수보다 ~만큼 큰(작은) 수', NUMBER_ORDER_HELP[RELATIVE_NUMBER_TYPE]),
    TRANSPOSITION_TYPE: LearningType(_LINEAR_UNIT, '이항하기', TRANSFORM_INSTRUCTIONS[TRANSPOSITION_TYPE]),
    PROPORTIONAL_POINT_TYPE: LearningType(COORDINATE_UNIT, 'y=ax의 그래프 위의 점', TRANSFORM_INSTRUCTIONS[PROPORTIONAL_POINT_TYPE]),
    INEQUALITY_CONSTANT_TYPE: LearningType(INEQUALITY_UNIT, '해가 주어진 부등식에서 미지수의 값 구하기(1)-상수가 미지수', TRANSFORM_INSTRUCTIONS[INEQUALITY_CONSTANT_TYPE]),
    INEQUALITY_COEFFICIENT_TYPE: LearningType(INEQUALITY_UNIT, '해가 주어진 부등식에서 미지수의 값 구하기(2)-x의 계수가 미지수', TRANSFORM_INSTRUCTIONS[INEQUALITY_COEFFICIENT_TYPE]),
    SHARED_RANGE_TYPE: LearningType(INEQUALITY_UNIT, '해가 서로 같은 두 일차부등식에서 미지수의 값 구하기', TRANSFORM_INSTRUCTIONS[SHARED_RANGE_TYPE]),
    PAIR_TYPE: LearningType(_NUMBER_UNIT, '두 유리수의 대소 관계', '서로 부호가 다르면 양수가 더 커요. 두 수가 모두 음수이면 절댓값이 큰 수가 더 작아요.'),
    SORT_TYPE: LearningType(_NUMBER_UNIT, '세 개 이상의 유리수의 대소 관계', '음수, 0, 양수로 나눈 뒤 같은 부호의 수끼리 비교해요. 문제에서 요구한 방향으로 이웃한 수를 한 쌍씩 확인해요.'),
    RANGE_TYPE: LearningType(_NUMBER_UNIT, '부등호를 사용한 대소 관계', '이상과 이하는 경계값을 포함해요. 초과와 미만은 경계값을 포함하지 않아요. 두 경계를 따로 적은 뒤 하나의 부등식으로 이어요.'),
    SUBSTITUTION_TYPES[0]: LearningType(_LINEAR_UNIT, '간단한 식의 값 구하기', '문자가 나오는 자리에 주어진 수를 넣어요. 음수를 괄호로 묶고 계산 순서를 확인해요.'),
    SUBSTITUTION_TYPES[1]: LearningType(_LINEAR_UNIT, '문자가 2개 이상인 식의 값 구하기', '각 문자에 어떤 값이 주어졌는지 먼저 짝지어요. 같은 문자가 나올 때마다 그 값을 넣고 계산해요.'),
    SUBSTITUTION_TYPES[2]: LearningType(_LINEAR_UNIT, '주어진 값이 분수일 때 식의 값 구하기', '분수 값을 괄호로 묶어 대입해요. 괄호와 곱셈·나눗셈을 먼저 계산하고, 필요한 곳에서 통분해요.'),
    MIDDLE_2_SUBSTITUTION_TYPE: LearningType((2, 1, '02'), '수를 대입하여 식의 값 구하기', '문자가 들어 있는 모든 자리에 주어진 수를 넣어요. 괄호를 계산한 뒤 곱셈과 뺄셈의 순서를 확인해요.'),
    PRODUCT_TYPES['*']: LearningType(_NUMBER_UNIT, '분수, 소수가 있는 복잡한 곱셈', '음수인 인수가 짝수 개면 양수, 홀수 개면 음수예요. 분수는 약분한 뒤 분자끼리, 분모끼리 곱해요.'),
    PRODUCT_TYPES['/']: LearningType(_NUMBER_UNIT, '곱셈과 나눗셈의 혼합 계산', '나누는 수가 0인지 확인하고, 그 수의 역수를 곱해요. 곱셈과 나눗셈은 같은 순위이므로 왼쪽부터 계산해요.'),
    '7103024': LearningType(_LINEAR_UNIT, '일차식과 수와의 곱셈', '일차식에 수를 곱할 때는 문자항과 상수항 각각에 그 수를 곱해요.'),
    '7103025': LearningType(_LINEAR_UNIT, '일차식과 수와의 나눗셈', '0이 아닌 수로 나눌 때는 그 수의 역수를 일차식의 각 항에 곱해요.'),
    '7103028': LearningType(_LINEAR_UNIT, '간단한 일차식의 덧셈, 뺄셈', '같은 문자가 들어 있는 항끼리 모으고, 숫자만 있는 항은 따로 계산해요.'),
    '7103029': LearningType(_LINEAR_UNIT, '계수가 분수인 일차식의 덧셈, 뺄셈', '문자항의 계수를 통분해 계산하고, 상수항은 따로 계산해요. 괄호 앞이 빼기라면 안의 각 항의 부호를 바꿔요.'),
    '7103030': LearningType(_LINEAR_UNIT, '복잡한 괄호가 포함된 일차식의 덧셈, 뺄셈', '안쪽 괄호부터 정리하고, 괄호 앞의 수와 부호가 안쪽의 각 항에 적용되는지 확인해요.'),
    '7103047': LearningType(_LINEAR_UNIT, '간단한 일차방정식의 풀이', '양변에 같은 계산을 해도 해가 유지되는지 확인해 보세요. 문자가 있는 항과 상수항을 정리한 다음 원래 등식에 대입해 확인해요.'),
    EQUALITY_PROPERTY_TYPE: LearningType(_LINEAR_UNIT, '등식의 성질을 이용한 방정식의 풀이', '양변에 같은 수를 더하거나 빼고, 0이 아닌 같은 수를 곱하거나 나눠 해를 구해요.'),
    '7103048': LearningType(_LINEAR_UNIT, '괄호가 있는 일차방정식의 풀이', '괄호 앞의 수를 괄호 안의 각 항에 곱해 보세요. 부호를 확인하고 양변에 같은 계산을 하며 문자를 혼자 남겨요.'),
    '7103049': LearningType(_LINEAR_UNIT, '계수에 소수가 있는 일차방정식의 풀이', '소수 자릿수를 확인한 뒤 양변에 10이나 100 같은 같은 수를 곱해 정수로 바꿔 보세요.'),
    '7103050': LearningType(_LINEAR_UNIT, '계수에 분수가 있는 일차방정식의 풀이', '양변에 분모의 최소공배수를 곱해 분수를 없앤 뒤 식을 정리해 보세요.'),
    '7103051': LearningType(_LINEAR_UNIT, '계수에 소수와 분수가 혼합된 일차방정식의 풀이', '소수를 분수로 바꾼 뒤, 양변의 모든 항에 분모의 공배수를 곱해 정수로 바꿔 보세요.'),
    WORD_PROBLEM_TYPE: LearningType(_LINEAR_UNIT, '어떤 수에 대한 문제', '어떤 수를 문자 하나로 놓고, 비교하는 두 값을 각각 식으로 적어 보세요. ‘보다’ 앞의 값을 기준으로 얼마만큼 더하거나 빼야 하는지 확인한 뒤 등식으로 연결해요.'),
    CONSECUTIVE_TYPE: LearningType(_LINEAR_UNIT, '연속하는 둘 이상의 수에 대한 문제', '연속한 자연수의 간격은 1이고, 연속한 홀수나 짝수끼리는 2만큼 차이 나요. 수 하나를 문자로 두고 나머지 수를 나타낸 뒤 합의 등식을 세워요. 끝으로 문제에서 묻는 수를 확인해요.'),
    FREQUENCY_TOTAL_TYPE: LearningType(
        (1, 2, '08'), '도수와 상대도수로 전체 도수 구하기',
        '해당 계급의 도수는 전체 도수에 상대도수를 곱한 값이에요. 전체를 x로 두고 그 관계를 식으로 나타내 보세요.',
    ),
    FREQUENCY_PERCENTAGE_TYPE: LearningType(
        (1, 2, '08'), '도수분포표에서 구간 비율 구하기',
        '묻는 구간에 속하는 행의 도수를 더한 뒤 전체 도수로 나누고, 백분율로 나타내요.',
    ),
    RELATIVE_FREQUENCY_TYPE: LearningType((1, 2, '08'), '상대도수 구하기', RELATIVE_FREQUENCY_REMEDIATION),
    RECIPROCAL_POINT_TYPE: LearningType(COORDINATE_UNIT, '반비례 그래프의 상수와 미지 좌표', RECIPROCAL_REMEDIATION),
    SYSTEM_SETUP_TYPE: LearningType(
        SYSTEM_UNIT, '문장에서 연립방정식 세우기', SYSTEM_SETUP_REMEDIATION,
    ),
    **{code: LearningType(WEIGHTED_COUNT_UNIT, name, WEIGHTED_COUNT_REMEDIATION)
       for code, name in WEIGHTED_COUNT_TYPES.items()},
    INTEGER_TYPES['+']: LearningType(_NUMBER_UNIT, '정수끼리의 덧셈', '부호가 같은 두 수는 절댓값을 더해 같은 부호를 붙여요. 부호가 다르면 절댓값의 차에 절댓값이 큰 수의 부호를 붙여요.'),
    INTEGER_TYPES['-']: LearningType(_NUMBER_UNIT, '정수끼리의 뺄셈', '빼는 수를 반대 부호로 바꿔 더해요. 빼는 수가 음수라면 더하는 수는 양수가 돼요.'),
    RATIONAL_TYPES['+']: LearningType(_NUMBER_UNIT, '분수, 소수의 덧셈', '분수는 분모를 같게 바꾸고, 소수는 소수점의 자리를 맞춰요. 두 수의 부호를 확인해 더해요.'),
    RATIONAL_TYPES['-']: LearningType(_NUMBER_UNIT, '분수, 소수의 뺄셈', '빼는 수의 부호를 바꿔 덧셈으로 고쳐요. 분수끼리는 통분하고, 소수끼리는 소수점의 자리를 맞춰요.'),
    RATIONAL_TYPES['signed']: LearningType(_NUMBER_UNIT, '덧셈과 뺄셈의 혼합 계산 - 부호가 있는 경우', '빼는 수의 부호를 바꿔 모두 덧셈으로 쓴 뒤, 부호나 분모가 같은 항을 모아 계산해요.'),
    RATIONAL_TYPES['unsigned']: LearningType(_NUMBER_UNIT, '덧셈과 뺄셈의 혼합 계산 - 부호가 없는 경우', '생략된 양수의 부호를 떠올려 보세요. 겹친 부호를 정리하고, 부호나 분모가 같은 항끼리 모아요.'),
    BLANK_TYPE: LearningType(_NUMBER_UNIT, '덧셈과 뺄셈 사이의 관계(□ 안의 수 구하기)', '빈칸을 문자로 두고, 양변에 같은 연산을 해서 문자를 혼자 남겨요. 마지막으로 구한 수를 원래 빈칸에 넣어 보세요.'),
    CORRECTION_TYPE: LearningType(_NUMBER_UNIT, '바르게 계산한 답 구하기 - 덧셈과 뺄셈', '잘못 계산한 식으로 처음 수를 구해요. 처음 수를 다시 출발점으로 삼아 문제에서 원래 요구한 연산을 적용해요.'),
    BLANK_EXPRESSION: LearningType(_LINEAR_UNIT, '□ 안에 알맞은 식 구하기', '빈칸과 함께 있는 식을 반대 연산으로 없애요. 얻은 식을 빈칸에 넣어서 양쪽의 문자항과 상수항이 같은지 확인해요.'),
    CORRECTED_EXPRESSION: LearningType(_LINEAR_UNIT, '바르게 계산한 식 구하기', '실제로 한 연산을 되돌려 빠진 식을 구해요. 그 식으로 원래 요구한 계산을 한 뒤 문자항과 상수항을 각각 정리해요.'),
    PARAMETER_TYPE: LearningType(_LINEAR_UNIT, '해가 주어지고 미지수 구하기', '주어진 해를 그 문자가 들어 있는 모든 자리에 넣어요. 남은 미지수에 대한 등식을 풀어요.'),
    PROPORTION_TYPE: LearningType(_LINEAR_UNIT, '비례식으로 주어진 일차방정식의 풀이', '양쪽 비에서 나누는 수가 0이 될 수 없어요. 내항끼리 곱한 식과 외항끼리 곱한 식을 등호로 이어 보세요.'),
    SHARED_ROOT_TYPE: LearningType(_LINEAR_UNIT, '두 방정식의 해가 같을 때 미지수 구하기', '미지수가 하나인 식에서 공통 해를 구하고 그 해를 다른 식에 대입해 남은 문자를 구해요.'),
    LINEAR_FUNCTION_TYPE: LearningType(LINEAR_FUNCTION_UNIT, '일차함수의 함숫값 구하기',
                                      '입력값이 주어지면 함수식에 대입해요. 함숫값이 주어지면 그 값과 함수식을 등호로 잇고 입력값을 구해요.'),
    **{code: LearningType(LINEAR_FUNCTION_UNIT, name, GRAPH_REMEDIATION[code])
       for code, name in GRAPH_TYPES.items()},
    **{code: LearningType(COORDINATE_UNIT, name, COORDINATE_HELP[code]) for code, name in COORDINATE_TYPES.items()},
    **{code: LearningType(LINEAR_FUNCTION_UNIT if code == LINE_INTERSECTION else SYSTEM_UNIT, name, SYSTEM_REMEDIATION)
       for code, name in SYSTEM_TYPES.items()},
    **{code: LearningType(INEQUALITY_UNIT, name, '문자를 한쪽에 모은 뒤 계수로 나눠요. 음수로 나눌 때 부등호 방향을 바꾸고, 경계값이 해에 포함되는지 확인해요.')
       for code, name in INEQUALITY_TYPES.items()},
}


def _item(row, target, subquestion=None, source_choice=None):
    source_level = row['source_difficulty'] if 'source_difficulty' in row.keys() else None
    expression = row['source_topic_code'] in EXPRESSION_TYPES
    word_problem = row['source_topic_code'] in (
        WORD_PROBLEM_TYPES | CHECKED_WORD_TYPES | NUMBER_PROBLEM_TYPES | RECOVERY_TYPES | TRANSFORM_TYPES
    )
    instruction = '다음 식을 간단히 하세요.' if expression else '다음 일차방정식을 풀어보세요.'
    kind = 'word' if word_problem else 'expression' if expression else 'equation'
    if row['source_topic_code'] in ARITHMETIC_CODES:
        instruction = '다음을 계산해 보세요.'
        kind = f'calculation-{subquestion}' if subquestion is not None else 'calculation'
        if source_choice is not None:
            instruction = f'원문 보기 {source_choice}번에서 가져온 계산식을 계산해 보세요.'
            kind = f'calculation-choice-{source_choice}'
    substitution = row['source_topic_code'] in (*SUBSTITUTION_TYPES, MIDDLE_2_SUBSTITUTION_TYPE)
    if substitution:
        kind = f'substitution-{subquestion}' if subquestion is not None else 'substitution'
    if row['source_topic_code'] == EQUALITY_PROPERTY_TYPE:
        instruction = '등식의 성질을 이용하여 다음 방정식을 풀어라.'
        if subquestion is not None:
            kind = f'equation-{subquestion}'
    order = row['source_topic_code'] in ORDER_TYPES
    if order:
        kind = f'rational-order-{subquestion}' if subquestion is not None else 'rational-order'
    inequality = row['source_topic_code'] in INEQUALITY_TYPES
    if inequality:
        kind = f'linear-inequality-{subquestion}' if subquestion is not None else 'linear-inequality'
    function = row['source_topic_code'] == LINEAR_FUNCTION_TYPE or row['source_topic_code'] in GRAPH_CHECKED_TYPES
    if function:
        kind = 'linear-function' if row['source_topic_code'] == LINEAR_FUNCTION_TYPE else 'linear-graph'
        if subquestion is not None:
            kind = f'{kind}-{subquestion}'
    code = row['source_topic_code']
    structured = code in STRUCTURED_REASONING_TYPES
    if structured:
        kind = f'structured-{subquestion}' if subquestion is not None else 'structured'
    return {
        'id': row['id'] + ':' + kind, 'source_question_id': row['id'],
        'source_id': row['source_id'], 'question_filename': row['question_filename'],
        **({'source_difficulty': source_level} if type(source_level) is int and source_level in (1, 2, 3) else {}),
        'source_question_text': row['question_text'], 'type_code': code,
        'type_name': TYPES[code].name if code in CONCEPT_DECISION_TYPES else row['source_topic_name'], 'target_text': target,
        'question_text': target if (word_problem or substitution or order or inequality or function or structured
                                    or row['source_topic_code'] in NUMBER_THEORY_TYPES) else instruction + '\n' + target,
        'unit': TYPES[row['source_topic_code']].unit,
    }


def _verified_equation(row):
    parsed = analyze_target(row['equation_latex'])
    equation = parsed['normalized_text']
    answer = re.fullmatch(r'\s*(?:([A-Za-z])\s*=\s*)?([+-]?\d+(?:/\d+|\.\d+)?)\s*', row['answer'] or '')
    if parsed['status'] != 'single_equation' or not equation or answer is None:
        return None
    variable = re.search(r'[A-Za-z]', equation).group()
    if answer[1] is not None and answer[1] != variable:
        return None
    try:
        return equation if _equation(equation, variable)['root'] == Fraction(answer[2]) else None
    except (ValueError, ZeroDivisionError):
        return None


def _selected_target(text, subquestion):
    if subquestion is None:
        return analyze_target(text)['normalized_text']
    from .problem_target import catalog_subquestion_target
    return catalog_subquestion_target(text, subquestion)


def _numbered_answer(answer, number):
    answer = answer.translate(str.maketrans({chr(0x2474 + i): f'({i + 1})' for i in range(20)}))
    markers = list(_MARKER.finditer(answer))
    if [int(marker[1]) for marker in markers] != list(range(1, len(markers) + 1)) or not 1 <= number <= len(markers):
        return None
    end = markers[number].start() if number < len(markers) else len(answer)
    return answer[markers[number - 1].end():end]


def _first_numbered_answer(answer, number):
    """뒤에 같은 번호의 해설이 붙은 원자료에서는 앞쪽의 순서대로 답을 고른다."""
    if not 1 <= number <= 20:
        return None
    answer = re.sub(r'^\s*(?:\(해답(?:\)|(?=\s*\$))|\\\[)\s*', '', answer)
    answer = answer.translate(str.maketrans({chr(0x2474 + i): f'({i + 1})' for i in range(20)}))
    markers = list(re.finditer(r'\(\s*\$?([1-9][0-9]?)\$?\s*\)', answer))
    if not markers or not re.fullmatch(r'[\s$]*', answer[:markers[0].start()]):
        return None
    for index, marker in enumerate(markers):
        if int(marker[1]) != index + 1:
            return None
        if index + 1 == number:
            end = markers[index + 1].start() if index + 1 < len(markers) else len(answer)
            return answer[marker.end():end].strip()
    return None


def _question_answer(row, subquestion=None, *, source_choice=None):
    target, answer = row['question_text'], row['answer'] or ''
    if row['subquestion_number'] is not None:
        return None
    if row['question_type'] == '선택형':
        options = re.split(r'[①-⑳]', target)
        marked = normalize_math_text(answer).strip(' \\')
        choice = ord(marked) - ord('①') + 1 if re.fullmatch(r'[①-⑳]', marked) else 0
        if not 1 <= choice < len(options) or (source_choice is not None and choice != source_choice):
            return None
        target, answer = options[0].strip(), options[choice]
    elif row['question_type'] == '단답형':
        if subquestion is not None:
            if row['source_topic_code'] in SYSTEM_TYPES:
                # 연립방정식의 풀이 방법은 소문항 앞의 공통 지시문에 있다.
                part = _numbered_answer(target, subquestion)
                marker = _MARKER.search(target)
                target = target[:marker.start()] + part if marker and part else None
            else:
                target = _selected_target(target, subquestion)
            answer = _numbered_answer(answer, subquestion)
    else:
        return None
    return (target, answer) if target and answer else None


def _checked_graph_target(row, entry, *, checked_pair=None):
    pair = checked_pair or _question_answer(row, entry.get('subquestion'))
    if not pair:
        return None
    target, answer = pair
    if checked_pair is None and row['question_type'] == '선택형':
        target = graph_choice_stem(target)
    prepared = prepare_target(target)
    type_pair = entry['type_code'], prepared.learning_type_code
    if type_pair[0] != type_pair[1] and type_pair != (SUBSTITUTION_SYSTEM, ISOLATE_THEN_SUBSTITUTE_SYSTEM):
        return None
    try:
        if isinstance(prepared.problem, LinearSystem):
            return target if check_stored_system_answer(prepared.problem, answer) else None
        if isinstance(prepared.problem, ExtendedLineProblem):
            return target if is_extended_line_bank_answer(prepared.problem, answer) else None
        if isinstance(prepared.problem, ReciprocalPointProblem):
            return target if prepared.problem.matches_answer(answer) else None
        matches, complete, _, _ = check_graph_step(prepared.problem, answer.strip().rstrip('\\').rstrip(), set())
    except ValueError:
        return None
    return target if matches and complete else None


def _checked_word_target(row, entry, *, checked_pair=None):
    pair = checked_pair or _question_answer(row)
    if pair is None:
        return None
    target, answer = pair
    prepared = prepare_target(target)
    if prepared.learning_type_code != entry['type_code']:
        return None
    problem = prepared.problem
    if isinstance(problem, FrequencyTablePercentage) and problem.matches_answer(answer):
        return problem.recommendation_text
    if isinstance(problem, FrequencyTableTotal) and problem.matches_answer(answer):
        return target
    if isinstance(problem, SystemSetupProblem) and check_stored_setup_answer(problem, answer):
        return target
    if isinstance(problem, WeightedCountProblem) and check_stored_weighted_answer(problem, answer):
        return target
    return None


def _checked_additional_target(row, entry, *, checked_pair=None):
    pair = checked_pair or _question_answer(row, entry.get('subquestion'))
    if not pair:
        return None
    target, answer = pair
    code = entry['type_code']
    prepared = prepare_target(target)
    try:
        if code == EQUALITY_PROPERTY_TYPE:
            target = prepared.analysis['normalized_text']
            if prepared.analysis['status'] != 'single_equation' or not target:
                return None
            variable = re.search(r'[A-Za-z]', target)[0]
            expected = _equation(target, variable)['root']
        elif code == MIDDLE_2_SUBSTITUTION_TYPE and prepared.learning_type_code in SUBSTITUTION_TYPES:
            variable, expected = None, prepared.problem.answer
        elif code in NEW_TRANSFORM_TYPES | NUMERIC_ORDER_TYPES | {SHARED_ROOT_TYPE} and prepared.learning_type_code == code:
            variable, expected = prepared.problem.variable, prepared.problem.answer
            if code in NUMERIC_ORDER_TYPES:
                answer = re.sub(r'개(?:이다)?[.。]?\s*$', '', answer.strip())
        else:
            return None
        # 수식 뒤에 해설이 붙은 원문은 첫 답 수식만 분리하여 대조한다.
        answer = answer.strip()
        if formula := re.match(r'(?:\$([^$]+)\$|\\\[(.+?)\\\])\s+[가-힣\\$]', answer, re.S):
            answer = formula[1] or formula[2]
        value = normalize_math_text(answer).strip(' \\')
        if variable:
            value = re.sub(rf'^{re.escape(variable)}\s*=\s*', '', value)
        return target if expected is not None and expression_value(value, '') == (0, expected) else None
    except ValueError:
        return None


def _checked_inequality_target(code, target, answer):
    prepared = prepare_target(target)
    if prepared.learning_type_code == code and check_stored_inequality_answer(prepared.problem, answer):
        return target
    return None


def _curated_transcription(row, entry):
    """원본을 대조해 보기·구분자·해설을 정리한 문항도 같은 풀이 도구로 검산한다."""
    if not _matches_source_answer(row, entry):
        return None
    code = entry['type_code']
    pair = _question_answer(row)
    if pair is None:
        return None
    _, answer = pair
    if (part := entry.get('subquestion')) is not None:
        if type(part) is not int or not 1 <= part <= 20 or row['question_type'] != '단답형':
            return None
        answer = _first_numbered_answer(answer, part)
    if not answer:
        return None
    target = entry['target_text']
    if code in GRAPH_CHECKED_TYPES:
        if row['question_type'] == '단답형' and (formula := _FIRST_ANSWER_FORMULA.match(answer)):
            answer = formula[1] or formula[2]
        answer = re.sub(r'절편\s*(?:은|이)\s*', '절편: ', answer)
        if code == LINE_INTERSECTION:
            # 답에 붙은 점 이름은 좌표의 값과 따로 확인한다.
            answer = re.sub(r'^(\s*\$?\s*)[A-Z]\s*(?=(?:\\left\s*)?\()', r'\1', answer)
        return _checked_graph_target(row, entry, checked_pair=(target, answer))
    if code in NUMERIC_ORDER_TYPES:
        return _checked_additional_target(row, entry, checked_pair=(target, answer))
    if code in {FREQUENCY_TOTAL_TYPE, RELATIVE_FREQUENCY_TYPE}:
        return _checked_word_target(row, entry, checked_pair=(target, answer))
    if code in INEQUALITY_TYPES:
        return _checked_inequality_target(code, target, answer)
    return None


def _curated_arithmetic(row, entry):
    if row['subquestion_number'] is not None:
        return None
    target = entry['target_text']
    code = entry['type_code']
    expected = Fraction(entry['expected_answer'])
    subquestion = entry.get('subquestion')
    normalization = entry.get('source_normalization')
    if choice_number := entry.get('source_choice'):
        if (row['question_type'] != '선택형' or code not in PRODUCT_TYPES.values()
                or type(choice_number) is not int or subquestion is not None or normalization is not None):
            return None
        parts = re.split(r'[①-⑳]', row['question_text'])
        if not 1 <= choice_number < len(parts):
            return None
        excerpt, equal, rhs = parts[choice_number].partition('=')
        if code == PRODUCT_TYPES['*']:
            # 곱셈은 원문에서 정답으로 표시한 보기의 수식과 우변을 다시 대조한다.
            mark = normalize_math_text(row['answer'] or '').strip(' \\')
            given_answer = normalize_math_text(rhs).strip(' \\')
            if not equal or mark != chr(ord('①') + choice_number - 1) or expression_value(given_answer, '') != (0, expected):
                return None
        extracted = analyze_target(excerpt.strip().strip('$').strip())['normalized_text']
    elif row['question_type'] != '단답형':
        return None
    else:
        extracted = _selected_target(row['question_text'], subquestion)
        if normalization is not None:
            number = r'\d+(?:\.\d+)?'
            if (normalization != 'subtract_negative_literal' or code != RATIONAL_TYPES['unsigned']
                    or subquestion is not None or not extracted
                    or not re.fullmatch(rf'-?{number}(?:[+-]{number})*-\(-{number}\)(?:[+-]{number})*', extracted)
                    or expression_value(normalize_math_text(row['answer'] or '').strip(' \\'), '') != (0, expected)):
                return None
            # 원문의 한 음수 상수를 빼는 연산만 양수 상수를 더하는 꼴로 옮긴다.
            extracted = re.sub(rf'-\(-({number})\)', r'+\1', extracted)
    if (extracted == target and prepare_target(target).learning_type_code == code
            and expression_value(target, 'x')[1] == expected):
        return target
    return None


def _curated_target(row, entry):
    code = entry['type_code']
    if code in CURRICULUM_GEOMETRY_TYPES:
        return curated_curriculum_geometry_target(row, entry)
    if code in CONCEPT_DECISION_TYPES:
        return curated_concept_decision_target(row, entry)
    if code in CURVE_TYPES:
        return curated_curve_target(row, entry)
    if code in STATISTICS_DRAWING_TYPES:
        return checked_statistics_drawing_target(row, entry)
    if entry.get('verified_transcription') is True:
        return _curated_transcription(row, entry)
    if code in _SOURCE_ANSWER_HASH_TYPES and not _matches_source_answer(row, entry):
        return None
    if 'verified_model_answer' in entry:
        # 직선 그림 자리표시자는 원본 모범답안과 대조해 읽은 좌표식으로 검증한다.
        target = entry['target_text']
        if (code != AXIS_PARALLEL_LINE or row['question_type'] != '단답형' or row['subquestion_number'] is not None
                or entry.get('source_choice') is not None or entry.get('subquestion') is not None
                or target != row['question_text']
                or entry.get('source_model_answer_filename') != f'{Path(row["id"]).stem}_A.json'
                or not re.fullmatch(r'[a-f0-9]{64}', entry.get('source_model_answer_sha256', ''))):
            return None
        problem = read_structured_reasoning(target)
        if problem and problem.type_code == code and matches_graph_drawing_answer(problem, entry['verified_model_answer']):
            return target
        return None
    if matches_answer := _VERIFIED_SOURCE_ANSWERS.get(code):
        choice = entry.get('source_choice')
        if row['question_type'] == '선택형' and code in {RIGHT_TRIANGLE_CHOICES, QUADRILATERAL_DIAGONALS}:
            if choice is not None or row['subquestion_number'] is not None:
                return None
            answer = row['answer']
        else:
            if row['question_type'] == '선택형':
                if code not in _TEXT_CHOICE_TYPES or type(choice) is not int:
                    return None
            elif row['question_type'] != '단답형' or choice is not None:
                return None
            if not (pair := _question_answer(row, source_choice=choice)):
                return None
            _, answer = pair
        part = entry.get('subquestion')
        if part is not None:
            if type(part) is not int or not 1 <= part <= 20 or row['question_type'] != '단답형':
                return None
            answer_with_explanation = (
                code in RADICAL_TYPES or code in QUADRATIC_FUNCTION_TYPES or code in _NEW_TEXT_TYPES
                or code in PLANE_EXPANSION_TYPES
            )
            select_answer = _first_numbered_answer if answer_with_explanation else _numbered_answer
            answer = select_answer(answer, part)
        target = entry['target_text']
        problem = read_structured_reasoning(target)
        if answer and problem and problem.type_code == code and matches_answer(problem, answer):
            return target
        return None
    if code in STRUCTURED_REASONING_TYPES:
        if (source_choice := entry.get('source_choice')) and code in QUADRATIC_TYPES:
            from .quadratic import quadratic_bank_choice

            pair = quadratic_bank_choice(row['question_text'], row['answer'], code, source_choice)
        elif row['question_type'] == '단답형':
            pair = _question_answer(row, entry.get('subquestion'))
        else:
            return None
        if pair:
            target, answer = pair
            problem = read_structured_reasoning(target)
            if problem and problem.type_code == code:
                candidates = [answer]
                if first_formula := _FIRST_ANSWER_FORMULA.match(answer):
                    candidates.append(first_formula[1] or first_formula[2])
                for candidate in candidates:
                    try:
                        if code in QUADRATIC_TYPES:
                            matched = problem.matches_answer(candidate)
                        else:
                            matched = problem.check_step(candidate, set())[:2] == (True, True)
                        if matched:
                            return target
                    except ValueError:
                        continue
        return None
    if code in NUMBER_THEORY_TYPES:
        pair = _question_answer(row, entry.get('subquestion'))
        if not pair:
            return None
        target, answer = pair
        if code == PRIME_FACTORIZATION and row['question_type'] == '선택형':
            stem = canonical(target)
            if not re.fullmatch(r'다음중(?:(?:자연수)?[0-9]+(?:을|를))?(?:바르게)?소인수분해(?:가바르게)?(?:한|된)것(?:은|으로옳은것은)\??', stem):
                return None
            if number := re.search(r'[0-9]+', stem):
                target = f'다음 수를 소인수분해하여라. {number[0]}'
            elif number := re.match(r'\s*\$?\s*([0-9]+)\s*=', answer):
                target = f'다음 수를 소인수분해하여라. {number[1]}'
        if problem := read_number_theory(target):
            if problem.type_code == code and problem.check_step(answer, set())[:2] == (True, True):
                return target
        return None
    if code in CHECKED_WORD_TYPES:
        return _checked_word_target(row, entry)
    if code in _ADDITIONAL_ANSWER_TYPES:
        return _checked_additional_target(row, entry)
    comparison_types = ORDER_TYPES | set(SUBSTITUTION_TYPES)
    short_answer_types = comparison_types | NUMBER_PROBLEM_TYPES | RECOVERY_TYPES | TRANSFORM_TYPES | WORD_PROBLEM_TYPES | INEQUALITY_TYPES.keys() | {LINEAR_FUNCTION_TYPE}
    if code in short_answer_types - {WORD_PROBLEM_TYPE} and (row['question_type'] != '단답형' or row['subquestion_number'] is not None):
        return None
    # 예전 일차방정식 항목과 두 문장제 유형은 기존의 원문·정답 검증 규칙을 사용한다.
    needs_answer_hash = (code in (short_answer_types - WORD_PROBLEM_TYPES) | ARITHMETIC_CODES | EXPRESSION_TYPES
                         or code in GRAPH_CHECKED_TYPES or (code not in WORD_PROBLEM_TYPES and 'expected_answer' in entry))
    if needs_answer_hash and not _matches_source_answer(row, entry):
        return None

    if code in GRAPH_CHECKED_TYPES:
        return _checked_graph_target(row, entry)
    if code == LINEAR_FUNCTION_TYPE:
        subquestion = entry.get('subquestion')
        target, answer = row['question_text'], row['answer']
        if subquestion is not None:
            target = _selected_target(target, subquestion)
            answer = _numbered_answer(answer, subquestion)
            if not target or not answer:
                return None
        prepared = prepare_target(target)
        if prepared.learning_type_code == code:
            try:
                value = normalize_math_text(answer).strip(' \\')
                if expression_value(value, '') == (0, prepared.problem.answer):
                    return target
            except ValueError:
                pass
        return None
    if code in INEQUALITY_TYPES:
        pair = _question_answer(row, entry.get('subquestion'))
        return _checked_inequality_target(code, *pair) if pair else None
    if code in RECOVERY_TYPES | TRANSFORM_TYPES:
        prepared = prepare_target(row['question_text'])
        problem = prepared.problem
        if prepared.learning_type_code == code:
            try:
                answer = normalize_math_text(row['answer'])
                expected = problem.answer
                if code in TRANSFORM_TYPES:
                    answer = answer.strip(' \\')
                    expected = (0, expected)
                if expression_value(answer, problem.variable) == expected:
                    return row['question_text']
            except ValueError:
                pass
        return None
    if code in ARITHMETIC_CODES:
        return _curated_arithmetic(row, entry)
    if code in comparison_types:
        if entry.get('subquestion') is None:
            prepared = prepare_target(row['question_text'])
            target = prepared.analysis['normalized_text']
        else:
            target = _selected_target(row['question_text'], entry['subquestion'])
            prepared = prepare_target(target)
        if (target == entry['target_text'] and prepared.learning_type_code == code
                and str(prepared.problem.answer) == entry['expected_answer']):
            return target
        return None
    if code in NUMBER_PROBLEM_TYPES:
        problem = analyze_number_problem(row['question_text'])
        if problem and problem.type_code == code and str(problem.answer) == entry['expected_answer']:
            return row['question_text']
        return None
    if code == CONSECUTIVE_TYPE:
        problem = analyze_word_problem(row['question_text'])
        if (isinstance(problem, ConsecutiveSum)
                and problem.answer == tuple(entry['expected_answer'])
                and integer_answer(canonical(row['answer'] or '').removesuffix(r'\\')) == problem.answer):
            # 앱에서는 풀이 줄을 사용하므로 문제은행 끝의 빈 답칸과 여분의 구두점만 정리한다.
            display_text = re.sub(r'\s*\$\s*\\square(?:\s*[,，]\s*\\square)*\s*\$\s*$', '', row['question_text'])
            return display_text.rstrip(' \t\r\n.,。，') + '.'
        return None
    target = entry['target_text']
    if code == WORD_PROBLEM_TYPE:
        # 문제은행 원문과 답을 다시 대조하고, 학생에게는 식 대신 원문만 전달한다.
        answer = entry['expected_answer']
        pair = _question_answer(row)
        if not pair:
            return None
        body, stored_answer = pair
        comparison = analyze_word_problem(body)
        if (comparison is not None and comparison.type_code == WORD_PROBLEM_TYPE
                and comparison.equation == target and canonical(stored_answer) == answer
                and _equation(target, 'x')['root'] == Fraction(answer)):
            return body
        return None
    if code not in EXPRESSION_TYPES and 'expected_answer' not in entry:
        return target if canonical(target) in canonical(row['question_text']) and _equation_key(target) else None
    if code not in EXPRESSION_TYPES or entry.get('subquestion') is not None:
        if (row['question_type'] != '단답형' or row['subquestion_number'] is not None
                or _selected_target(row['question_text'], entry.get('subquestion')) != target):
            return None
    if code not in EXPRESSION_TYPES:
        variable = re.search(r'[A-Za-z]', target)
        return target if variable and _equation(target, variable[0])['root'] == Fraction(entry['expected_answer']) else None
    source = entry['source_expression']
    answer = entry['expected_answer']
    if canonical(source) not in canonical(row['question_text']) or normalize_expression(source) != target:
        return None
    variable = re.search(r'[A-Za-z]', target)[0]
    return target if is_simplified_expression(answer, variable) and expression_value(target, variable) == expression_value(answer, variable) else None


def _source_digest(text):
    return hashlib.sha256(canonical(text).encode()).hexdigest()


def _matches_source_answer(row, entry):
    return _source_digest(row['answer'] or '') == entry.get('source_answer_sha256')


def _read_manifest(path):
    entries = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(entries, list):
        raise ValueError('Invalid curated catalog')
    return [(path.name, index, entry) for index, entry in enumerate(entries, 1)]


def _optional_manifests(paths):
    for path in paths:
        try:
            yield from _read_manifest(path)
        except (OSError, ValueError):
            logger.warning('추천 검수 목록을 읽지 못했습니다. %s', path.name)


@lru_cache(maxsize=1)
def reviewed_photo_hashes():
    """Recognize eligible file hashes before opening the question bank."""
    return frozenset(entry["image_sha256"] for _, _, entry in _optional_manifests(FIGURE_CURATED_DATA)
                     if isinstance(entry, dict) and isinstance(entry.get("image_sha256"), str))


def _bank_rows(connection, entries):
    """원본은 묶어 조회하고, 출제 순서는 검수 목록으로 정한다."""
    ids = list(dict.fromkeys(
        question_id for _, _, entry in entries if isinstance(entry, dict)
        and isinstance(question_id := entry.get('question_id'), str) and question_id.strip()
    ))
    found = {}
    for start in range(0, len(ids), _BANK_BATCH):
        batch = ids[start:start + _BANK_BATCH]
        placeholders = ','.join('?' for _ in batch)
        with closing(connection.execute(_ELIGIBLE + f'AND q.id IN ({placeholders})', batch)) as rows:
            found.update((row['id'], row) for row in rows)
    return found


def _matched_bank_row(rows, entry):
    row = rows.get(entry['question_id'])
    code = entry['type_code']
    if (row is not None and row['source_topic_code'] == code
            and (row['grade'], row['semester'], row['unit_code']) == TYPES[code].unit
            and _source_digest(row['question_text']) == entry['source_text_sha256']):
        return row
    return None


def _figure_item(row, entry):
    code = entry['type_code']
    scoped_proof = code in CURRICULUM_GEOMETRY_TYPES
    if (code not in GEOMETRY_TYPES and code not in STATISTICS_VISUAL_TYPES and code not in RADICAL_POSITION_TYPES
            or (not scoped_proof and row['question_type'] != '단답형') or not _matches_source_answer(row, entry)):
        return None
    part = entry.get('subquestion')
    if part is not None and (type(part) is not int or not 1 <= part <= 20):
        raise ValueError('Invalid figure subquestion')
    answer = row['answer'] if part is None else _numbered_answer(row['answer'], part)
    if part is not None and answer:
        answer = answer.rstrip(' \t\r\n,，')
    if code == '8206041' and 'answer_part' in entry and answer:
        from .geometry_properties import select_criterion_answer

        answer = select_criterion_answer(answer, entry['answer_part'])
    target = entry['target_text']
    problem = None
    if scoped_proof:
        if curated_curriculum_geometry_target(row, entry) == target:
            problem = read_geometry(target)
    elif answer:
        if code in STATISTICS_VISUAL_TYPES:
            chart = read_statistics_visual(target)
            if chart is not None and matches_statistics_visual_answer(chart, answer):
                problem = chart
        elif code in RADICAL_POSITION_TYPES:
            drawing = read_radical_position(target)
            if drawing is not None and matches_radical_position_answer(drawing, answer):
                problem = drawing
        else:
            problem = read_geometry(target, catalog_answer=answer)
    if problem is None or problem.type_code != code:
        logger.warning('그림 조건 또는 정답이 맞지 않는 문항을 제외했습니다. %s', row['id'])
        return None
    image = {'question_id': row['id'], 'sha256': entry['image_sha256'], 'subquestion': part}
    geometry_image(image['question_id'], image['sha256'])
    return dict(_item(row, target, subquestion=part), geometry_image=image)


def _curated_items(entries, rows, *, figure=False):
    used = set()
    for filename, index, entry in entries:
        try:
            row = _matched_bank_row(rows, entry)
            if row is None:
                continue
            if figure:
                identity = row['source_topic_code'], row['source_id']
                if identity in used or (item := _figure_item(row, entry)) is None:
                    continue
            else:
                if (row['figure_text'] or '').strip(' ') or not (target := _curated_target(row, entry)):
                    continue
                item = _item(row, target, entry.get('subquestion'), entry.get('source_choice'))
                identity = item['id']
                if identity in used:
                    continue
            used.add(identity)
            yield item
        except (OSError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError):
            logger.warning('추천 검수 목록의 문항을 제외했습니다. %s:%s', filename, index)


def _authored_items(entries, registered):
    """문제은행에 원본이 부족한 경우 별도 작성한 문항도 같은 검증기로 확인한다."""
    sources = {item['source_id'] for item in registered}
    # 풀이 방법이 달라도 같은 이차방정식이면 독립 풀이에 다시 쓰지 않는다.
    comparable_types = _AUTHORED_TYPES | QUADRATIC_TYPES | QUADRATIC_METHOD_TYPES.keys()
    keys = {_catalog_problem_key(item['target_text']) for item in registered
            if item['type_code'] in comparable_types}
    function_keys = {}
    for item in registered:
        if item['type_code'] in M2_FUNCTION_ADAPTIVE_TYPES:
            function_keys.setdefault(item['type_code'],set()).add(_catalog_problem_key(item['target_text']))
    for filename, index, entry in entries:
        try:
            code, source, target = entry['type_code'], entry['id'], entry['target_text']
            if (code not in _AUTHORED_TYPES or source in sources
                    or not re.fullmatch(rf'didgo-authored-{code}-[0-9]{{2}}', source)):
                continue
            prepared = prepare_target(target)
            if prepared.learning_type_code != code:
                continue
            expected = entry['expected_answer']
            if code in M2_FUNCTION_ADAPTIVE_TYPES and isinstance(prepared.problem,(FunctionTask,FunctionLineDrawing,FunctionAxisDrawing)):
                correct = matches_function_authored(prepared.problem, expected)
            elif code in M2_SYSTEM_ADAPTIVE_TYPES and isinstance(prepared.problem,SystemTask):
                correct = matches_system_authored(prepared.problem, expected)
            elif code in M2_INEQUALITY_ADAPTIVE_TYPES and isinstance(prepared.problem,(InequalityTask,LinearInequality,RayDrawing)):
                correct = matches_inequality_authored(prepared.problem, expected)
            elif code in PROPORTION_ADAPTIVE_TYPES:
                correct = matches_proportion_authored(prepared.problem, expected)
            elif code in COORDINATE_ADAPTIVE_TYPES:
                correct = matches_coordinate_authored(prepared.problem, expected)
            elif matches_answer := _VERIFIED_SOURCE_ANSWERS.get(code):
                correct = matches_answer(prepared.problem, expected)
            else:
                if code == WORD_PROBLEM_TYPE:
                    computed = _equation(prepared.problem.equation, 'x')['root']
                else:
                    _, computed = expression_value(prepared.analysis['normalized_text'], 'x')
                correct = computed == Fraction(expected)
            key = _catalog_problem_key(target)
            # Keep each new function type represented even when its geometric
            # answer matches another curriculum task. Selection still uses the
            # shared semantic key to prevent repeating a previously drawn line.
            function_entry = code in M2_FUNCTION_ADAPTIVE_TYPES and isinstance(prepared.problem,(FunctionTask,FunctionLineDrawing,FunctionAxisDrawing))
            existing_keys = function_keys.setdefault(code,set()) if function_entry else keys
            if key is None or key in existing_keys or not correct:
                continue
            if function_entry:existing_keys.add(key)
            keys.add(key)
            sources.add(source)
            row = {'id': source, 'source_id': source, 'question_filename': None, 'question_text': target,
                   'source_topic_code': code, 'source_topic_name': TYPES[code].name}
            yield dict(_item(row, target), source_kind='authored')
        except (ArithmeticError, ValueError, KeyError, TypeError, AttributeError):
            logger.warning('별도 작성 문항을 제외했습니다. %s:%s', filename, index)


def _validated_authored_options(paths, codes):
    """Return metadata only for types with an independently checked catalog item."""
    entries = (entry for entry in _optional_manifests(paths)
               if isinstance(entry[2], dict) and entry[2].get('type_code') in codes)
    available = {item['type_code'] for item in _authored_items(entries, ())}
    return tuple((code, TYPES[code].name, TYPES[code].unit) for code in sorted(available))


@lru_cache(maxsize=64)
def _authored_type_option(code, generation):
    paths = tuple(path for path, _ in generation)
    return next(iter(_validated_authored_options(paths, {code})), None)


def authored_type_option(code):
    """Check only a parser-identified type missing from the imported bank."""
    if code not in _AUTHORED_TYPES:
        return None
    generation = tuple(map(_file_generation, (AUTHORED_DATA, *AUTHORED_EXPANSIONS)))
    return _authored_type_option(code, generation)


@lru_cache(maxsize=4)
def _scatterplot_type_options(path, generation):
    return _validated_authored_options((path,), {SCATTER_PLOT, SCATTER_NO_ASSOCIATION})


def scatterplot_type_options():
    """Return existing, validated scatterplot types missing from the imported bank."""
    path = Path(__file__).with_name('learning_authored_data_investigations.json')
    return _scatterplot_type_options(path, _file_generation(path))


def load_catalog(bank_database=DEFAULT_BANK):
    """기존 검수 목록을 보존하고 식과 답이 일치하는 검수 문항을 이어 붙인다."""
    items = []
    try:
        curated = _read_manifest(CURATED_DATA)
        curated.extend(_optional_manifests(TEXT_CURATED_DATA))
        figures = list(_optional_manifests(FIGURE_CURATED_DATA))
        with bank_connection(bank_database) as connection:
            rows = _bank_rows(connection, (*curated, *figures))
            items.extend(_curated_items(curated, rows))
            items.extend(_curated_items(figures, rows, figure=True))
            used_ids = {item['source_question_id'] for item in items}
            signatures = {_equation_problem_key(item['target_text']) for item in items}
            equation_types = (TYPES.keys() - EXPRESSION_TYPES - WORD_PROBLEM_TYPES - CHECKED_WORD_TYPES - STRUCTURED_REASONING_TYPES
                              - ARITHMETIC_CODES - NUMBER_PROBLEM_TYPES - NUMBER_THEORY_TYPES - set(SUBSTITUTION_TYPES) - ORDER_TYPES - RECOVERY_TYPES - TRANSFORM_TYPES
                              - INEQUALITY_TYPES.keys() - GRAPH_CHECKED_TYPES
                              - {LINEAR_FUNCTION_TYPE, MIDDLE_2_SUBSTITUTION_TYPE, EQUALITY_PROPERTY_TYPE})
            placeholders = ','.join('(?,?,?,?)' for _ in equation_types)
            scopes = tuple(value for code in sorted(equation_types) for value in (*TYPES[code].unit, code))
            rows = connection.execute(_TEXT_SCOPE + f"""AND (q.grade,q.semester,q.unit_code,q.source_topic_code) IN (VALUES {placeholders})
                AND q.review_status='verified' AND q.question_type='단답형'
                AND q.subquestion_number IS NULL ORDER BY q.id""", scopes)
            for row in rows:
                if row['id'] in used_ids:
                    continue
                equation = _verified_equation(row)
                if equation is not None:
                    signature = _equation_problem_key(equation)
                    if signature is not None and signature not in signatures:
                        items.append(_item(row, equation))
                        signatures.add(signature)
        authored = list(_authored_items(_optional_manifests((AUTHORED_DATA, *AUTHORED_EXPANSIONS)), items))
        items.extend(authored)
    except (sqlite3.Error, OSError, KeyError, ValueError):
        return [], '문제은행을 읽지 못했어요. 학습 기록은 보존했으니 문제은행 설정을 확인한 뒤 다시 시도해 주세요.'
    return items, None

@lru_cache(maxsize=4)
def _concept_index(root):
    return load_index(root)


_ADDITIONAL_CONCEPT_IDS = {
    BINOMIAL_SQUARE: 'm3.s1.u02.c002',
    CONJUGATE_PRODUCT: 'm3.s1.u02.c003',
    LINEAR_PRODUCT: 'm3.s1.u02.c004',
    REPRESENTATIVE_VALUE: 'm1.s2.u08.c001',
    SITUATION_GRAPH: 'm1.s1.u04.c005',
    EXPERIMENTAL_PROBABILITY: 'm2.s2.u09.c012',
    BOX_PLOT: 'm3.s2.u07.c011',
    SCATTER_PLOT: 'm3.s2.u07.c012',
}
_CONCEPT_IDS_OVERRIDE = dict(pair for family in _AUTHORED_FAMILIES for pair in family.concept_ids)


def concept_cards(type_code, *, prerequisite_ids=()):
    root = Path(os.getenv('DIDGO_CONCEPT_BANK_DIR', str(DEFAULT_CONCEPTS))).resolve()
    try:
        _, by_id, mapping, _ = _concept_index(root)
        match = mapping.get((*TYPES[type_code].unit, type_code), {})
        linked = _CONCEPT_IDS_OVERRIDE.get(type_code, match.get('concept_ids', ()))
        identifiers = dict.fromkeys((*prerequisite_ids, *linked))
        if (ident := _ADDITIONAL_CONCEPT_IDS.get(type_code)) in by_id:
            identifiers[ident] = None
        cards = [by_id[ident][1] for ident in identifiers]
    except (OSError, KeyError, TypeError, ValueError):
        return []
    # 연습에 앞서 필요한 정의와 규칙부터 보여준다. 문제은행의 답과 해설은 전달하지 않는다.
    return [{key: card[key] for key in ('concept_id', 'title', 'definition', 'rules') if key in card}
            for card in cards]


def _equation_key(text):
    letters = set(re.findall(r'[A-Za-z]', text))
    try:
        return _sides(text, next(iter(letters))) if len(letters) == 1 else None
    except ValueError:
        return None


def _equation_problem_key(text):
    sides = _equation_key(text)
    return ('equation', frozenset(sides)) if sides is not None else None


def _weighted_money_problem_key(problem):
    (_, _, count), (first_weight, second_weight, total) = problem.rows
    # 항목 이름이나 순서를 바꿔도, 가격별 수량과 무엇을 물었는지가 같으면 같은 문제다.
    roles = frozenset(
        (weight, index == problem.asked)
        for index, weight in enumerate((first_weight, second_weight))
    )
    return problem.type_code, problem.unit, problem.total_label, count, total, roles


def problem_key(text):
    if structured := read_structured_reasoning(text):
        return structured.key
    if number_theory := read_number_theory(text):
        return number_theory.key
    if graph := read_graph_problem(text):
        if isinstance(graph, WeightedCountProblem) and graph.type_code == PURCHASE_TOTAL_TYPE:
            return _weighted_money_problem_key(graph)
        return graph.key
    if relative := read_relative_frequency(text):
        return relative.key
    if percentage := read_frequency_percentage(text):
        return percentage.key
    if frequency := read_frequency_total(text):
        return _equation_problem_key(frequency.target)
    if function := read_linear_function(text):
        # 같은 함수에서 같은 입력·출력 쌍을 뒤집어 묻는 경우도 이미 본 대응으로 센다.
        if isinstance(function, Substitution):
            return 'linear_function', expression_value(function.expression, 'x'), function.values['x']
        return 'linear_function', function.setup_sides[1], function.answer
    if inequality := read_linear_inequality(text):
        step = inequality.original
        return 'linear_inequality', step.solution, abs(step.coefficient)
    if transform := read_linear_transform(text):
        return ('linear_transform', transform.type_code, frozenset(transform.setup_sides),
                frozenset(expression_value(divisor, transform.variable) for divisor in transform.divisors))
    if recovery := read_expression_recovery(text):
        return ('expression_recovery', recovery.type_code, canonical(recovery.equation.replace(recovery.variable, 'x')))
    if order := read_order_problem(text):
        return order.key
    if substitution := read_substitution(text):
        return 'substitution', tuple(substitution.values.get(token, token) for token in substitution.tokens)
    if operation := arithmetic_operation(text):
        _, operators, _, operands = operation
        if operators[0] in PRODUCT_TYPES:
            factors = (operands[0], *(value if op == '*' else 1 / value for op, value in zip(operators, operands[1:])))
            return 'product', tuple(sorted(factors))
        # 소수·분수 표기와 항의 순서만 바뀐 식은 같은 연습 문항으로 본다.
        addends = (operands[0], *(value if op == '+' else -value for op, value in zip(operators, operands[1:])))
        return 'arithmetic', tuple(sorted(addends))
    if problem := analyze_number_problem(text):
        sides = _sides(problem.equation, 'x')
        return problem.type_code, min(sides, sides[::-1]), problem.adjustment
    word_problem = analyze_word_problem(text)
    if isinstance(word_problem, ConsecutiveSum):
        # 묻는 수의 순서만 다른 문제도 같은 조건을 푼 기록으로 센다.
        return 'consecutive_sum', word_problem.kind, len(word_problem.numbers), word_problem.total
    if comparison := word_problem:
        left, right = _equation_key(comparison.left + '=' + comparison.baseline)
        difference = comparison.difference
        return 'word_problem', min((left, right, difference), (right, left, -difference))
    if equation := _equation_problem_key(text):
        return equation
    expression = normalize_expression(text)
    if expression is not None:
        variable = re.search(r'[A-Za-z]', expression)[0]
        tokens = tuple('variable' if token.value == variable else token.value for token in _tokens(expression, variable))
        return 'expression', tokens
    return None


def _problem_key_or_none(text):
    try:
        return problem_key(text)
    except ValueError:
        # Some reviewed bank notation has no safe equivalence key. Exact ID and body matching still apply.
        return None


# Keep the reviewed inventory and its signatures between requests.
@lru_cache(maxsize=8192)
def _catalog_problem_key(text):
    return _problem_key_or_none(text)


@dataclass(frozen=True)
class _Candidate:
    item: dict
    signature: tuple | None


class CatalogIndex:
    """학생 이력 없이 검수 문항으로 만드는 읽기 전용 인덱스."""

    def __init__(self, items):
        self.keys = {}
        self.by_image_sha = defaultdict(list)
        candidates = []
        self.by_body, self.by_target = defaultdict(set), defaultdict(set)
        self.by_signature, self.by_type = defaultdict(set), defaultdict(list)
        self.by_id = {}
        for index, item in enumerate(items):
            target = item['target_text']
            if target not in self.keys:
                self.keys[target] = _catalog_problem_key(target)
            signature = self.keys[target]
            candidate = _Candidate(item, signature)
            candidates.append(candidate)
            self.by_id[item['id']] = candidate
            diagram = item.get("geometry_image") or {}
            if digest := diagram.get("sha256"):
                self.by_image_sha[digest].append(candidate)
            self.by_body[canonical(item['source_question_text'])].add(index)
            self.by_target[canonical(target)].add(index)
            self.by_type[item['type_code']].append(index)
            if signature is not None:
                self.by_signature[signature].add(index)
        self.candidates = tuple(candidates)


_catalog_index_lock = Lock()


def _file_generation(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return path, None
    return path, (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _catalog_generation(database):
    assets = geometry_assets.GEOMETRY_ASSETS
    paths = (database, database.with_name(database.name + '-wal'), CURATED_DATA, AUTHORED_DATA,
             *AUTHORED_EXPANSIONS, *TEXT_CURATED_DATA, *FIGURE_CURATED_DATA, assets, *sorted(assets.glob('*.png')))
    return tuple(map(_file_generation, paths))


@lru_cache(maxsize=4)
def _cached_catalog_index(database, generation, loader):
    items, error = loader(database)
    if error:
        raise OSError(error)
    return CatalogIndex(items)


def recommendation_index(bank_database=DEFAULT_BANK):
    """로컬 은행과 검수 파일이 바뀌면 다음 요청에서 검증을 다시 한다."""
    if not is_postgres(bank_database):
        database = Path(bank_database).resolve()
        try:
            generation = _catalog_generation(database)
        except OSError:
            pass
        else:
            try:
                with _catalog_index_lock:
                    return _cached_catalog_index(database, generation, load_catalog), None
            except OSError as error:
                return None, str(error)
    items, error = load_catalog(bank_database)
    return (None, error) if error else (CatalogIndex(items), None)


def warm_recommendation_index(bank_database):
    if not is_postgres(bank_database):
        recommendation_index(bank_database)


def _public_item(item):
    # 학생 활동에 필요한 필드는 복사해 캐시된 문항을 변경할 수 없게 한다.
    copy = dict(item)
    if image := copy.get('geometry_image'):
        copy['geometry_image'] = dict(image)
    return copy


class CatalogSelection:
    """공용 검수 인덱스에서 한 계정에 아직 제시하지 않은 문항을 찾는다."""

    def __init__(self, items, *, used_ids, seen_questions=()):
        self._index = items if isinstance(items, CatalogIndex) else CatalogIndex(items)
        self._history_keys = {}
        # 계정의 세션 순서와 같은 세션에 대응하는 검수 문항 순서를 모두 보존한다.
        used_ids = list(used_ids)
        for seen in seen_questions:
            indices = self._matching_indices(seen['source_text'], seen['target_text'], from_history=True)
            used_ids.extend(self._index.candidates[index].item['id'] for index in sorted(indices))
        self._last_used = {ident: index for index, ident in enumerate(used_ids)}
        used = [self._index.by_id[ident] for ident in self._last_used if ident in self._index.by_id]
        self._used_families = {candidate.item['source_id'] for candidate in used}
        self._used_keys = {candidate.signature for candidate in used if candidate.signature is not None}

    def _matching_indices(self, source_text, target_text, *, from_history=False):
        index = self._index
        if target_text in index.keys:
            signature = index.keys[target_text]
        else:
            if target_text not in self._history_keys:
                self._history_keys[target_text] = _problem_key_or_none(target_text)
            signature = self._history_keys[target_text]
        matched = set(index.by_target.get(canonical(target_text), ()))
        matched.update(index.by_signature.get(signature, ()))
        body_matches = index.by_body.get(canonical(source_text), ())
        figures = {i for i in body_matches if index.candidates[i].item.get('geometry_image')
                   and index.candidates[i].signature is not None}
        confirmed_figure = signature is not None and (
            any(index.candidates[i].item.get('geometry_image') for i in matched)
            or bool(figures and (read_geometry(target_text) or read_statistics_visual(target_text)))
        )
        ambiguous_history = (from_history and signature is None
                             and len({index.candidates[i].signature for i in figures}) > 1)
        if confirmed_figure or ambiguous_history:
            # 조건을 확인한 그림만 연결하고, 어느 그림인지 확정할 수 없는 과거 기록은 다른 그림까지 제외하지 않는다.
            body_matches = set(body_matches) - figures
        return matched.union(body_matches)

    def choose(self, *, type_code, source_text, source_target, mode, related_types=(), concept_error=None,
               eligible=None):
        """계정 전체에서 새 문항을 고르며 복습만 지연 후 기존 문항을 허용한다."""
        source_families = {self._index.candidates[index].item['source_id']
                           for index in self._matching_indices(source_text, source_target)}
        indices = sorted(index for code in {type_code, *related_types} for index in self._index.by_type.get(code, ()))
        candidates = [self._index.candidates[index] for index in indices
                      if self._index.candidates[index].item['source_id'] not in source_families]
        if type_code == LINEAR_FUNCTION_TYPE:
            direction = type(read_linear_function(source_target))
            candidates = [candidate for candidate in candidates
                          if type(read_linear_function(candidate.item['target_text'])) is direction]
        # 직접 입력한 식도 원본에 연결된 뒤에는 같은 원본의 다른 소문항을 독립 문항으로 쓰지 않는다.
        fresh = [candidate.item for candidate in candidates if candidate.item['source_id'] not in self._used_families
                 and candidate.signature not in self._used_keys]
        if eligible is not None:
            # Replacement must be fresh and supported by the requested verifier.
            # Probe lazily instead of re-parsing the whole bank on every preview.
            chosen = next((item for item in fresh if item['type_code'] == type_code and eligible(item)), None)
            if chosen:
                return _public_item(chosen), True, '같은 유형에서 자동 검산을 지원하는 새 문제를 골랐어요.'
            return None, False, '같은 유형에서 자동 검산할 수 있는 새 문제가 없어요. 현재 풀이를 수정해 다시 제출할 수 있어요.'
        if type_code in INEQUALITY_TYPES and concept_error and mode == 'independent':
            for item in fresh:
                if item['type_code'] in related_types:
                    step = read_linear_inequality(item['target_text']).original
                    if concept_error != 'inequality_direction' or step.coefficient < 0:
                        return _public_item(item), True, '같은 개념을 다른 형태의 새 일차부등식에서도 적용할 수 있는지 확인해요.'
        elif related := next((item for item in fresh if item['type_code'] in related_types), None):
            return _public_item(related), True, '같은 역산을 다른 형태의 새 문제에서도 적용할 수 있는지 확인해요.'
        if same_type := next((item for item in fresh if item['type_code'] == type_code), None):
            return _public_item(same_type), True, '확인한 원문과 이 계정의 이전 튜터·학습 기록에서 사용하지 않은 같은 유형의 문항이에요.'
        if mode == 'review' and candidates:
            item = min(candidates, key=lambda candidate: self._last_used.get(candidate.item['id'], -1)).item
            return _public_item(item), False, '새 문항 후보가 없어 이전 문항을 지연 복습해요. 새로운 문항의 독립 수행 평가와 구분해 기록해요.'
        return None, False, '확인한 원문과 이전 시도를 제외하면 검수된 새 문항이 부족해요. 기록은 보존하고 문항 추가 검수 전까지 다음 학습을 보류해요.'


def choose(items, *, type_code, source_text, source_target, used_ids, mode, seen_questions=(), related_types=(), concept_error=None):
    return CatalogSelection(items, used_ids=used_ids, seen_questions=seen_questions).choose(
        type_code=type_code, source_text=source_text, source_target=source_target, mode=mode,
        related_types=related_types, concept_error=concept_error)

"""Resolve one learning type from the confirmed session for recommendations and evidence."""

from dataclasses import dataclass
import re

from . import learning_catalog as catalog
from .problem_target import EQUALITY_PROPERTY_HEADER, EQUALITY_PROPERTY_TYPE, expression_type, prepare_session_target
from .step_verifier import _equation
from .substitution_problem import MIDDLE_2_SUBSTITUTION_TYPE, SUBSTITUTION_TYPES
from .unit_type_matcher import equation_focus
from .visual_classification import classification_blocked


@dataclass(frozen=True)
class LearningProfile:
    type_code: str
    source: str


def resolve_learning_profile(problem: dict) -> LearningProfile:
    """An optional reference cannot replace the verified shape of a problem."""
    no_path = '이 문제에서 이어서 풀 수 있는 학습 경로를 찾지 못했어요.'
    if classification_blocked(problem):
        # Preserve actionable input checks even when classification also failed.
        clarification = prepare_session_target(problem).clarification if problem.get('target_text') else None
        message = '문제의 시각 유형이 아직 확인되지 않아 같은 유형의 추가 학습 연결을 보류했어요.'
        raise ValueError(f'{clarification} {message}' if clarification else message)
    if problem.get('subject', 'mathematics') != 'mathematics' or not problem.get('target_confirmed', True):
        raise ValueError(no_path)

    assigned_type = (problem.get('learning_context') or {}).get('type_code')
    if assigned_type in catalog.TYPES:
        return LearningProfile(assigned_type, 'assigned_catalog')

    prepared = prepare_session_target(problem)
    if prepared.clarification:
        raise ValueError(prepared.clarification)
    reference = problem.get('type_match') or {}
    selected_type = (reference.get('selected_type') or {}).get('source_topic_code')
    manual = reference.get('method') == 'manual'
    trusted_type = (selected_type if not manual and (
        reference.get('is_provisional') is False or reference.get('status') == 'curated_reference'
    ) else None)

    if prepared.learning_type_code in SUBSTITUTION_TYPES:
        if trusted_type == MIDDLE_2_SUBSTITUTION_TYPE:
            return LearningProfile(trusted_type, 'trusted_reference')
        # 같은 대입 문제를 이미 지원하는 중2 과정으로 명시적으로 골라 연습할 수 있다.
        # 이 선택은 문제에서 검증한 개념으로 승격하지 않는다.
        scope = reference.get('scope') or {}
        if (manual and selected_type == MIDDLE_2_SUBSTITUTION_TYPE
                and (scope.get('grade'), scope.get('semester'), scope.get('unit_code'))
                == catalog.TYPES[MIDDLE_2_SUBSTITUTION_TYPE].unit):
            return LearningProfile(selected_type, 'practice_focus')
    if (code := prepared.learning_type_code) in catalog.TYPES:
        return LearningProfile(code, 'confirmed_problem')

    target = problem['target_text']
    analysis = prepared.analysis
    normalized = analysis['normalized_text']
    if analysis['status'] == 'linear_expression':
        if code := expression_type(normalized):
            return LearningProfile(code, 'confirmed_problem')
        if trusted_type in catalog.EXPRESSION_TYPES:
            return LearningProfile(trusted_type, 'trusted_reference')
        raise ValueError(no_path)

    if (analysis['status'] == 'single_equation'
            and EQUALITY_PROPERTY_HEADER.match(problem.get('source_text') or target)):
        return LearningProfile(EQUALITY_PROPERTY_TYPE, 'confirmed_problem')

    equation = (normalized or target) if analysis['status'] == 'single_equation' else target
    letters = set(re.findall(r'[A-Za-z]', equation))
    if len(letters) != 1:
        raise ValueError(no_path)
    try:
        if _equation(equation, next(iter(letters)))['root'] is None:
            raise ValueError
    except ValueError:
        raise ValueError('검수한 유일해 일차방정식에서만 학습 경로를 시작할 수 있어요.') from None
    # (x+1)/2처럼 분자가 묶인 평문도 수 분모가 있는 방정식이다.
    code = equation_focus('방정식 ' + equation + ' 풀어라')[0]
    if '/' in equation:
        code = '7103051' if code in {'7103049', '7103051'} else '7103050'
    if code in catalog.TYPES:
        return LearningProfile(code, 'confirmed_problem')
    if trusted_type in catalog.TYPES:
        return LearningProfile(trusted_type, 'trusted_reference')
    raise ValueError('이 풀이 유형의 추가 학습 문항은 아직 준비되지 않았어요.')

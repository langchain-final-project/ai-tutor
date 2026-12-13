"""확인된 조건과 검증 결과로 원본 또는 추가 모델 검토가 필요한지 결정한다."""

import re


_VISUAL_SOURCE = re.compile(r'그림|도형|그래프|수직선|작도|도표|산점도|도수분포표|표에서|표의|표를|아래\s*표|다음\s*표')
_FORMULA_TARGETS = {'single_equation', 'linear_expression', 'integer_arithmetic', 'rational_arithmetic'}


def _same_target(source, target, status):
    """줄바꿈·연산자 주변 공백만 무시한다. 수의 경계나 표·그림의 위치는 바꾸지 않는다."""
    if source == target:
        return True
    if status not in _FORMULA_TARGETS | {'linear_inequality'}:
        return False
    operators = r'[=＝+＋\-−×÷*/<>≤≥]'
    spacing = rf'(?<={operators})\s+|(?<!\s)\s+(?={operators})'
    return re.sub(spacing, '', source) == re.sub(spacing, '', target)


def _verified_normalized_target(problem, observation):
    """세션 생성 시 발문·수식 표기를 정리한 경우, 확인 원문에서 같은 단일 식이 다시 나와야 한다."""
    from .problem_target import analyze_target
    from .visual_classification import matches_review

    status = observation['target_analysis']['status']
    verification = observation['verification']
    if (status not in _FORMULA_TARGETS | {'substitution', 'rational_order'}
            or not observation['tool_supported'] or verification['action'] != 'continue'
            or verification['judgement'] not in {'correct', 'incorrect'}
            or not verification.get('steps') or verification.get('earliest_unresolved_step_id')
            or any(step['state'] == 'uncertain' for step in observation['steps'])):
        return False

    source = problem['source_text'].strip()
    if (not problem.get('target_confirmed') or problem.get('target_choice_id')
            or problem.get('target_input_text') != source or _VISUAL_SOURCE.search(source)
            or (problem.get('visual_selection') or {}).get('choices')
            or (problem.get('visual_context') or {}).get('confirmed_conditions')
            or problem['visual_problem_package'].get('input_version_number') is None):
        return False
    reference = problem.get('type_match') or {}
    check = reference.get('crosscheck') or {}
    if check and (not matches_review(problem, reference)
                  or check.get('status') not in {'agreed', 'corrected'}
                  or (check.get('observation') or {}).get('representation') != 'text'):
        return False
    parsed = analyze_target(source)
    return parsed['status'] == status and parsed['normalized_text'] == problem['target_text']


def confirmed_photo_data(problem, parsed):
    """Only data checked against the same confirmed input can replace a visual lookup."""
    from .data_investigations import DataPlot
    from .frequency_problem import FrequencyTableTotal
    from .frequency_percentage import FrequencyTablePercentage
    from .visual_context import VISUAL_CONDITIONS_HEADING

    if (not isinstance(parsed, (DataPlot, FrequencyTableTotal, FrequencyTablePercentage))
            or not (problem.get('visual_context') or {}).get('confirmed_conditions')
            or not problem.get('target_confirmed') or problem.get('needs_confirmation')):
        return False
    original = (problem.get('source_text') or '').partition(VISUAL_CONDITIONS_HEADING)[0].strip()
    return bool(original and original == problem['target_text'].partition(VISUAL_CONDITIONS_HEADING)[0].strip())


def can_verify_without_image(problem, observation, *, is_submission=False):
    """Allow only problems whose required givens come from confirmed text."""
    from .visual_context import VISUAL_CONDITIONS_HEADING

    if (not observation['problem_confirmed'] or not observation['problem_supported']
            or observation['visual_question'] or problem.get('input_kind') != 'photo'):
        return False
    target = problem['target_text'].partition(VISUAL_CONDITIONS_HEADING)[0].strip()
    original = (problem.get('source_text') or '').partition(VISUAL_CONDITIONS_HEADING)[0].strip()
    if not target or not original:
        return False
    if _VISUAL_SOURCE.search(observation['student_text']) or re.search(r'사진|표시', observation['student_text']):
        return False
    package = problem['visual_problem_package']
    if (package.get('input_version_number') is not None
            and str(package['input_version_number']) != str(problem.get('input_version_number'))):
        return False
    if ((problem.get('type_match') or {}).get('crosscheck') or {}).get('status') == 'conflict':
        return False
    if confirmed_photo_data(problem, observation['table'] or observation['structured_reasoning']):
        return True
    assessment = package.get('visual_content_assessment') or {}
    if (package.get('visual_conditions') or assessment.get('visual_facts')
            or (package.get('visual_routing') or {}).get('groups')):
        return False
    if (not _same_target(original, target, observation['target_analysis']['status'])
            and (not is_submission or assessment.get('content_type') in {'visual', 'mixed'}
                 or not _verified_normalized_target(problem, observation))):
        return False
    if (assessment.get('content_type') == 'text_only'
            and assessment.get('vision_input_required') is False
            and package.get('vision_input_required') is False and not package.get('visuals')):
        return True
    # A layout box alone is not a missing premise. The parser must already
    # have established a complete, self-contained target before this point.
    if (observation['table'] or observation['target_analysis'].get('drawing')
            or (problem.get('visual_context') or {}).get('confirmed_conditions')
            or (assessment.get('vision_input_required') and assessment.get('content_type') != 'uncertain')):
        return False
    return not _VISUAL_SOURCE.search(target)


def configured_terra_timeout():
    from app.ocr.terra import TerraVisionError
    from .solver_config import solver_transport

    try:
        transport = solver_transport()
    except (TerraVisionError, ValueError):
        return None
    return transport.timeout if transport.enabled and transport.api_key else None


def needs_terra_text(problem, observation):
    if problem.get('subject', 'mathematics') != 'mathematics':
        return False
    if not observation.get('problem_confirmed'):
        return False
    if observation.get('target_analysis', {}).get('status') == 'selection_required':
        return False
    unresolved_alias = any(row.get('reason_code') == 'geometry_alias_unresolved'
                           for row in observation.get('verification', {}).get('steps', []))
    if not unresolved_alias and (observation.get('problem_supported') or observation.get('tool_supported')):
        return False
    if observation.get('visual_question'):
        return False
    visual = problem.get('visual_context')
    if visual and not visual.get('confirmed_conditions'):
        return False  # A missing diagram must not become a text-only guess.
    return unresolved_alias or observation.get('verification', {}).get('action') == 'unsupported'


def select_route(problem, observation, *, student_images, assessment_submission,
                 allow_text_fallback, text_client_available, configured=None, is_submission=False):
    """한 번 확인한 근거를 바탕으로 입력 확인, 원본 검토, 텍스트 검토를 구분한다."""
    from .visual_classification import needs_visual_classification

    if observation['target_analysis']['status'] == 'selection_required':
        return 'local'
    if student_images or (problem.get('geometry_image') and needs_visual_classification(problem)):
        return 'visual'
    if (problem.get('visual_problem_package')
            and not can_verify_without_image(problem, observation, is_submission=is_submission)):
        return 'visual'
    if not assessment_submission and allow_text_fallback and needs_terra_text(problem, observation):
        if configured is None and not text_client_available:
            configured = configured_terra_timeout() is not None
        if text_client_available or configured:
            return 'text'
    return 'local'

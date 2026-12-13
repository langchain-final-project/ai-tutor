"""Choose Terra only when the confirmed problem needs additional evidence."""

import re


def _same_target(source, target, status):
    """줄바꿈·연산자 주변 공백만 무시한다. 수의 경계나 표·그림의 위치는 바꾸지 않는다."""
    if source == target:
        return True
    if status not in {'single_equation', 'linear_expression', 'linear_inequality',
                      'integer_arithmetic', 'rational_arithmetic'}:
        return False
    operators = r'[=＝+＋\-−×÷*/<>≤≥]'
    spacing = rf'(?<={operators})\s+|(?<!\s)\s+(?={operators})'
    return re.sub(spacing, '', source) == re.sub(spacing, '', target)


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


def can_verify_without_image(problem, observation):
    """Allow only problems whose required givens come from confirmed text."""
    from .visual_context import VISUAL_CONDITIONS_HEADING

    if (not observation['problem_confirmed'] or not observation['problem_supported']
            or observation['visual_question'] or problem.get('input_kind') != 'photo'):
        return False
    target = problem['target_text'].partition(VISUAL_CONDITIONS_HEADING)[0].strip()
    original = problem.get('source_text') or ''
    if not target or not _same_target(original.partition(VISUAL_CONDITIONS_HEADING)[0].strip(),
                                      target, observation['target_analysis']['status']):
        return False
    if re.search(r'사진|그림|도형|그래프|도표|표에서|표를|표의|표시', observation['student_text']):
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
    return not re.search(r'그림|도형|그래프|수직선|작도|도표|산점도|도수분포표|표에서|표의|표를|아래\s*표|다음\s*표', target)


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
                 allow_text_fallback, text_client_available, configured=None):
    """한 번 확인한 근거를 바탕으로 입력 확인, 원본 검토, 텍스트 검토를 구분한다."""
    from .visual_classification import needs_visual_classification

    if observation['target_analysis']['status'] == 'selection_required':
        return 'local'
    if student_images or (problem.get('geometry_image') and needs_visual_classification(problem)):
        return 'visual'
    if problem.get('visual_problem_package') and not can_verify_without_image(problem, observation):
        return 'visual'
    if not assessment_submission and allow_text_fallback and needs_terra_text(problem, observation):
        if configured is None and not text_client_available:
            configured = configured_terra_timeout() is not None
        if text_client_available or configured:
            return 'text'
    return 'local'

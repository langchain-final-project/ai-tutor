"""Route confirmed math outside tool coverage to Terra, without inventing proof."""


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

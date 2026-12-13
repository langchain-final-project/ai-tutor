"""Safe, comparable metrics for the live API and offline curriculum evaluation."""

import re

from app.performance import StageTimer, emit

_METRICS = ('model_attempts', 'input_token_calls', 'preflight_rejections', 'generation_calls',
            'ocr_calls', 'tutor_calls', 'terra_calls', 'sol_calls', 'failed_calls', 'queue_rejections',
            'unreported_calls', 'estimated_api_cost_nanos', 'unpriced_calls', 'reported_input_tokens', 'reported_output_tokens')
_CODE = re.compile('[a-z][a-z0-9_]{0,79}')


def verdict(response):
    """Separate unresolved submissions from valid partial work and AI-only reviews."""
    check = response.get('verification') or {}
    action = response.get('action')
    review = response.get('visual_review') or {}
    if action not in {'ask_confirmation', 'undetermined', 'select_target'}:
        if review.get('current_judgement', review.get('judgement')) in {'correct', 'incorrect'}:
            return 'ai_review', None
        if check.get('first_error_step_id') and check.get('judgement') == 'incorrect':
            return 'incorrect', None
        if check.get('judgement') == 'correct':
            return ('correct' if action == 'complete' else 'partial'), None
        # A student can send a concept question through the submission control.
        # Measure its latency and usage, but there is no work to grade.
        if check.get('completion') == 'no_work' or response.get('reason') in {
            'student_follow_up', 'verified_concept_follow_up',
        }:
            return None, None
    unresolved = check.get('earliest_unresolved_step_id')
    row = next((s for s in check.get('steps', []) if unresolved and s.get('step_id') == unresolved), {})
    reason = row.get('reason_code') or check.get('reason_code')
    if reason in {None, 'verified_observed_steps', 'observed_error', 'visual_ai_review_only', 'text_ai_review_only'}:
        reason = response.get('reason')
    return 'held', reason if isinstance(reason, str) and _CODE.fullmatch(reason) else 'unknown'


def counters(usage):
    # Unknown tokens are never imputed. Use the number of missing reports
    # alongside the measured subtotal, including unsuccessful generations.
    return {key: usage[key] if type(usage.get(key)) is int and usage[key] >= 0 else 0
            for key in _METRICS}


class TurnTimer(StageTimer):
    """Capture server stage durations independently of client upload and rendering."""

    def finish(self, http_response, *, result=None, status='ok', usage=None):
        sample = self.sample(status)
        http_response.headers['Server-Timing'] = ', '.join(
            f'didgo_{key};dur={value}' for key, value in sample['ms'].items())
        if result is not None and self.flow == 'submit':
            sample['outcome'], sample['hold'] = verdict(result)
        usage = usage or (result or {}).get('usage') or {}
        sample['counts'] = counters(usage)
        for name in ('model_request', 'model_queue', 'first_token'):
            seconds = usage.get(name + '_seconds')
            if type(seconds) in (int, float) and 0 <= seconds < 86400:
                sample['ms'][name] = round(seconds * 1000, 2)
        emit(sample)

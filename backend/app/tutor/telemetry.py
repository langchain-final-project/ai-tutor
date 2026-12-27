# 실시간 API와 오프라인 교육과정 평가의 공통 비교 지표

import re

from app.performance import StageTimer, emit

_METRICS = ('model_attempts', 'input_token_calls', 'preflight_rejections', 'generation_calls',
            'ocr_calls', 'tutor_calls', 'terra_calls', 'sol_calls', 'failed_calls', 'queue_rejections',
            'unreported_calls', 'estimated_api_cost_nanos', 'unpriced_calls', 'reported_input_tokens', 'reported_output_tokens')
_CODE = re.compile('[a-z][a-z0-9_]{0,79}')


def verdict(response):
    # 미해결 제출·유효한 부분 풀이·AI 단독 검토 구분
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
        # 제출 버튼으로 개념 질문을 보낸 경우도 고려
        # 채점할 풀이가 없어도 대기 시간과 사용량은 측정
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
    # 누락된 토큰 수의 임의 추정 금지
    # 실패한 생성을 포함해 측정한 소계와 사용량 보고 누락 횟수 병기
    return {key: usage[key] if type(usage.get(key)) is int and usage[key] >= 0 else 0
            for key in _METRICS}


class TurnTimer(StageTimer):
    # 클라이언트 업로드·렌더링 시간과 분리해 서버 단계별 소요 시간 측정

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

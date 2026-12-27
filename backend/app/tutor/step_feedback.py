# 학습 성취와 도움 사용 여부를 유지하는 연습 풀이의 줄별 표시 정책

from collections import defaultdict

from .step_source import is_ocr_step

STEP_FEEDBACK_POLICY = 'math-and-ai-review-v4'


def _by_step(rows):
    indexed = {}
    for row in rows or ():
        if key := row.get('step_id'):
            # 중복된 판정에서 마지막 한 건의 임의 채택 방지
            indexed[key] = row if key not in indexed else {'judgement': 'undetermined'}
    return indexed


def _item_groups(review):
    # 여러 소문항에 걸친 줄은 관련된 모든 소문항에 반영
    groups = defaultdict(set)
    for index, item in enumerate(review.get('item_reviews') or ()):
        for key in item.get('step_ids') or ():
            groups[key].add(index)
    return groups


def _numeric_results(response):
    # 한 줄에 여러 등식이 있으면 앞선 반례가 마지막 계산에 가려지지 않도록 보존
    results = defaultdict(set)
    for check in response.get('numeric_checks') or ():
        if (check.get('verified') is True and check.get('scope') == 'numeric_equality_only'
                and check.get('step_id')):
            ocr = check.get('ignored_as_ocr_mismatch') or check.get('input_source') == 'ocr_transcription'
            results[check['step_id']].add('unconfirmed' if ocr else check['judgement'])
    return results


def _line(step, proof, row, review, calculations, *, blocked, scope, unconfirmed, handwriting,
          ai_review, review_complete):
    key = step['id']
    if step['state'] != 'active' or review.get('role') == 'ocr_candidate' or 'unconfirmed' in calculations:
        return 'uncertain', '인식 내용 확인 필요'
    if review.get('superseded_by_step_id'):
        return 'unreviewed', '수정 전 기록'
    if review.get('role') == 'question':
        return 'unreviewed', '질문'
    if unconfirmed:
        return 'uncertain', '문제 조건 확인 필요'
    if scope == 'ocr_transcription_only':
        return 'uncertain', '인식한 식 확인 필요'
    if blocked:
        return 'review', '앞줄 확인 후 재검토'
    if row and (row.get('text') != step['text'] or row.get('state') != 'active' or row.get('skipped')):
        return 'uncertain', '풀이 내용 확인 필요'
    verdict = row.get('judgement')
    if key == proof.get('earliest_unresolved_step_id'):
        return 'uncertain', '풀이 확인 필요'
    if 'incorrect' in calculations and not handwriting:
        if verdict == 'correct':
            return 'uncertain', '계산과 조건 확인 필요'
        return 'first_error', '처음 틀린 줄 · 계산 확인'
    if verdict == 'incorrect' and key == proof.get('first_error_step_id'):
        return 'first_error', '처음 틀린 줄'
    if verdict == 'correct' and key != proof.get('first_error_step_id'):
        # 그림의 추가 조건 누락 가능성이 있어 모델 의견만으로 오답 확정 보류
        if scope and review.get('judgement') in {'undetermined', 'incorrect'}:
            return 'uncertain', '식은 맞음 · 조건 확인 필요'
        return 'correct', '확인한 식은 맞음' if scope else '여기까지 맞음'
    has_opinion = ai_review and review.get('role') in {'work', 'final_answer'}
    if 'correct' in calculations and not handwriting:
        # 검산만으로 문제와 식의 일치 여부 확인 불가
        # 완료된 현재 풀이의 같은 줄에 긍정 의견이 있어도 검토 표시(✓)만 유지하고 검증 정답(O) 승격 제외
        if not (review_complete and has_opinion and review.get('judgement') == 'correct'
                and calculations == {'correct'} and not row and key != proof.get('first_error_step_id')):
            return 'uncertain', '계산은 맞음 · 조건 확인 필요'
    if has_opinion:
        if review.get('judgement') == 'correct':
            return 'ai_correct', 'AI 검토: 맞음'
        if review.get('judgement') == 'incorrect':
            return 'ai_incorrect', 'AI 검토: 수정 필요'
    return 'uncertain', '풀이 확인 필요'


def attach_step_feedback(response, steps, *, mode=None):
    # 수학적 검증 근거를 제출 순서대로 표시하고 모델의 긍정 판정은 증명에서 제외
    proof = response.get('verification') or {}
    scope = None
    if proof.get('action') == 'unsupported' or not proof.get('steps'):
        text = response.get('text_verification') or {}
        if text.get('scope') in {'confirmed_text_only', 'ocr_transcription_only'}:
            proof, scope = text, text['scope']
        elif proof.get('reason_code') != 'unsupported_observation':
            proof = {}
    rows = _by_step(proof.get('steps'))
    review = response.get('visual_review') or {}
    opinions = _by_step(review.get('steps'))
    # 현재 풀이에 저장한 의견을 수학적 증명과 구분해 표시
    ai_review = (review.get('verified') is False and response.get('action') != 'ask_confirmation'
                 and (response.get('verification') or {}).get('action') == 'unsupported'
                 and not (response.get('verification') or {}).get('steps')
                 and response.get('reason') not in {'transcription_conflict', 'calculation_scope_conflict'})
    # 교정 이전 오답이 포함된 검토에서는 현재 적용되는 판정 우선
    review_complete = (response.get('action') == 'tutor_complete'
                       and response.get('reason') == 'visual_tutoring_complete'
                       and review.get('current_judgement', review.get('judgement')) == 'correct'
                       and review.get('current_completion', review.get('completion')) == 'complete'
                       and not review.get('current_first_error_step_id', review.get('first_error_step_id')))
    groups = _item_groups(review)
    numeric = _numeric_results(response)
    # unconfirmed_input은 문제 자체의 불확실성과 특정 줄의 모호함에 공통 사용
    unconfirmed = (response.get('reason') in {'visual_input_uncertain', 'visual_conditions_missing'}
                   or response.get('reason') == 'unconfirmed_input' and not proof.get('earliest_unresolved_step_id'))
    blocked = set()
    feedback = []
    for step in steps:
        key = step['id']
        if (step['state'] == 'deleted' or key.startswith('ink-image-')
                or not step['text'].strip() and step['state'] != 'uncertain'):
            continue
        group = groups.get(key) or {None}
        ocr = is_ocr_step(step, mode)
        line_scope = scope
        if scope and step.get('source'):
            line_scope = 'ocr_transcription_only' if ocr else 'confirmed_text_only'
        status, label = _line(step, proof, rows.get(key, {}), opinions.get(key, {}), numeric.get(key, ()),
                              blocked=bool(group & blocked), scope=line_scope, unconfirmed=unconfirmed,
                              handwriting=ocr, ai_review=ai_review, review_complete=review_complete)
        if status in {'first_error', 'ai_incorrect', 'uncertain', 'review'}:
            blocked.update(group)
        feedback.append({'step_id': key, 'status': status, 'label': label})
    if feedback:
        response['step_feedback'] = feedback
        response['step_feedback_policy_version'] = STEP_FEEDBACK_POLICY

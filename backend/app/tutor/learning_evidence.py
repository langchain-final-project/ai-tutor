# 서버에 저장된 튜터 기록을 읽기 전용 learning_evidence.v1 형식으로 변환
# 클라이언트가 선언한 성공 여부·풀이 원문·답안·숙달 추정치 제외
# DB 변경·모델 호출·현재 시각 의존 없이 결과 구성
from copy import deepcopy
from .learning_state import HINT_ACTIONS, has_received_help
from .student_request import submit_requests_help
from .visual_classification import METHOD as VISUAL_TYPE_METHOD

SCHEMA_VERSION = 'learning_evidence.v1'
PERFORMANCE_VALUES = frozenset({'unknown','answer_seen','assisted','independent','self_corrected','repeated_error'})


def verified_submission(intent, state, response):
    check = response.get('verification') or {}
    return (intent == 'submit' and state.get('solved') is True and response.get('tool_supported') is True
            and check.get('judgement') == 'correct' and check.get('completion') == 'complete'
            and not check.get('first_error_step_id') and not check.get('earliest_unresolved_step_id'))


def independent_credit(mode, intent, state, response):
    # 독립 풀이로 인정하지 않아도 완료한 활동은 일정 진행 가능
    return (mode in {'independent', 'review'} and state.get('independent_verified') is True
            and not has_received_help(state) and not state.get('photo_explanations_viewed')
            and response.get('action') not in HINT_ACTIONS | {'answer'}
            and verified_submission(intent, state, response))


def needs_alternative_practice(state, events):
    # AI 단독 검토로 다음 문항은 추천 가능하나 현재 풀이의 입증은 보류
    if state.get('solved') or state.get('session_end') or not events:
        return False
    last = events[-1]
    response = last.get('response') or {}
    if last.get('intent') != 'submit' or response.get('tool_supported') is not False:
        return False
    if response.get('action') == 'tutor_complete':
        return (state.get('visual_tutoring') or {}).get('status') == 'completed'
    # 숨겨진 AI 판정이 대체 버튼에 드러나지 않도록 검토된 제출에 같은 선택지 제공
    return (response.get('reason') == 'visual_assessment_ai_review' and bool(response.get('visual_review'))
            and (response.get('verification') or {}).get('completion') != 'no_work')


def _events(session):
    # DB 기록은 완료한 대화만 포함하므로 명시된 대기·실패 행도 제외
    # 상태가 빠진 경우 일반 DB 기록 형식으로 처리
    return [e for e in session.get('events', []) if isinstance(e,dict)
            and e.get('status','completed') == 'completed' and isinstance(e.get('response'),dict)]


def _count(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and value >= 0 else None


def difficulty_mapping(context):
    # 출제 시 확정한 라벨만 사용하고 맞춤 출제 조건에 수치 순위 부여 금지
    level = context.get('source_difficulty')
    if type(level) is int and level in (1, 2, 3):
        return {'difficulty': level, 'difficulty_basis': 'bank_source_level'}
    if context.get('adaptive'):
        return {'difficulty': None, 'difficulty_basis': 'adaptive_profile'}
    return {'difficulty': None}


def _mapping(session, type_code, concept_ids, mapping_source):
    context = session.get('learning_context') or {}
    adaptive = context.get('adaptive') or {}
    reference = session.get('type_match') or {}
    if (reference.get('method') == VISUAL_TYPE_METHOD
            and (reference.get('crosscheck') or {}).get('status') not in {'agreed', 'corrected'}):
        return {'type_code': None, 'concept_ids': [], 'status': 'unknown',
                'source': 'visual_type_pending', 'recorded_is_provisional': True}
    selected = reference.get('selected_type') or {}
    code = type_code or context.get('type_code') or selected.get('source_topic_code')
    if concept_ids is not None:
        ids = list(dict.fromkeys(concept_ids))
        source = mapping_source or 'server_context'
    elif adaptive.get('concept_ids'):
        ids = list(dict.fromkeys(adaptive['concept_ids']))
        source = 'saved_adaptive_graph'
    else:
        ids = []
        source = 'saved_learning_context' if context.get('type_code') else 'saved_type_match' if code else None
    # 저장된 분류 후보를 확정 개념으로 승격하는 오류 방지
    confirmed = bool(code and ids and source in {'validated_adaptive_graph', 'saved_adaptive_graph', 'level_test_review'})
    return {'type_code':code,'concept_ids':ids,'status':'confirmed' if confirmed else 'provisional' if code else 'unknown',
            **difficulty_mapping(context),
            'source':source,'recorded_is_provisional':reference.get('is_provisional')}


def _error_records(session, submitted):
    errors=[]
    seen_attempts = set()
    seen_work = set()
    for event in submitted:
        response=event['response'];verification=response.get('verification') or {}
        if verification.get('judgement') != 'incorrect':
            continue
        # 요청 ID는 전달 식별용이므로 별도 수학 풀이 시도 집계에서 제외
        # 그래프 내보내기와 동일하게 모든 대화를 event_ids에 유지
        attempt = _count((event.get('state_after') or {}).get('attempts'))
        work = tuple(' '.join(step['text'].split()) for step in event.get('steps') or ()
                     if step.get('state', 'active') == 'active' and step.get('text', '').strip())
        fingerprint = verification.get('input_fingerprint')
        if not work and isinstance(fingerprint, str) and len(fingerprint) == 64:
            work = fingerprint
        repeated = (attempt and attempt in seen_attempts) or (work and work in seen_work)
        if attempt:
            seen_attempts.add(attempt)
        if work:
            seen_work.add(work)
        if repeated:  # 같은 풀이의 재전송으로 오류 횟수가 늘어나는 현상 방지
            continue
        first=verification.get('first_error_step_id')
        row=next((r for r in verification.get('steps',[]) if r.get('step_id')==first),{})
        supported=response.get('tool_supported') is True
        grounded=supported and first is not None and verification.get('earliest_unresolved_step_id') is None
        concept_ids=[]
        # 기존 지식 그래프 호출부와 같은 제한적 검증 규칙 유지
        # 일반 오류 코드만으로 문항에 연결된 모든 개념의 오류 단정 불가
        if grounded:
            from .guided_feedback import negative_distribution_error
            try:
                if negative_distribution_error(session.get('target_text',''),response):concept_ids=['m1.s1.u03.c007']
            except (ValueError,KeyError,TypeError,ArithmeticError):
                pass
        errors.append({'event_id':event.get('id'),'step_id':first,
                       'reason_code':row.get('reason_code') or verification.get('reason_code'),
                       'concept_error':(response.get('evidence') or {}).get('concept_error'),
                       'tool_supported':response.get('tool_supported'),
                       'grounded':grounded,'earliest_unresolved_step_id':verification.get('earliest_unresolved_step_id'),
                       'concept_ids':concept_ids,'attribution_status':'confirmed' if concept_ids else 'unknown',
                       'verifier_version':verification.get('verifier_version'),
                       'input_fingerprint':verification.get('input_fingerprint')})
    return errors


def performance_from_evidence(evidence):
    # 부분 정답을 포함한 기존 맞춤 출제 정책 유지
    # 도움 요청과 실제 도움 제공을 구분해 단순 확인·입력 판독 질문의 과대 집계 방지
    if evidence.get('schema_version') != SCHEMA_VERSION:
        raise ValueError('Unsupported learning evidence version')
    history=evidence['history'];helped=evidence['help'];outcome=evidence['outcome'];check=evidence['verification']
    if not history['submit_count']:return 'unknown'
    if helped['answer_revealed']:return 'answer_seen'
    if helped['assistance_recorded'] or helped['hint_response_count']:
        return 'assisted'
    if (outcome['solved'] is True and check['tool_supported'] is True
            and check['judgement']=='correct' and check['completion']=='complete'
            and not check.get('first_error_step_id') and not check.get('earliest_unresolved_step_id')):
        return 'self_corrected' if history['incorrect_submit_count'] else 'independent'
    return 'repeated_error' if history['incorrect_submit_count']>=2 else 'unknown'


def build_learning_evidence(session, *, owner_id=None, type_code=None, concept_ids=None,
                            mapping_source=None, review_round=None):
    # 서버가 인증한 계정과 검증된 그래프·유형 정보로 DB 기록 변환
    # 요청 본문의 계정 ID는 제외하고 미확인·미측정 값은 null 유지
    # 추가 개념 조회와 원본 기록 변경 없이 처리
    session=session or {};state=session.get('state') or {};context=session.get('learning_context') or {}
    if review_round is None and (session.get('attempt_mode') or context.get('mode')) == 'review':
        saved_round=(context.get('adaptive') or {}).get('review_round')
        review_round=saved_round if isinstance(saved_round,int) and not isinstance(saved_round,bool) and 1<=saved_round<=3 else None
    events=_events(session);submitted=[e for e in events if e.get('intent')=='submit']
    last=submitted[-1] if submitted else {};response=last.get('response') or {};check=response.get('verification') or {}
    errors=_error_records(session,submitted);first_check=(submitted[0]['response'].get('verification') or {}) if submitted else {}
    hint_requests=sum(e.get('intent')=='hint' for e in events)
    more_requests=sum(e.get('intent')=='more_help' for e in events)
    answer_requests=sum(e.get('intent')=='answer' for e in events)
    text_requests=sum(submit_requests_help(e, (events[index-1].get('state_after') or {}) if index else {})
                      for index, e in enumerate(events))
    hint_responses=sum(e['response'].get('action') in HINT_ACTIONS for e in events)
    answer_response=any(e['response'].get('action')=='answer' for e in events)
    recorded_hints=_count(state.get('hint_count'))
    revealed=bool(state.get('answer_revealed') or answer_response)
    assisted=bool(state.get('assisted') or revealed or recorded_hints or hint_responses
                  or state.get('photo_explanations_viewed'))
    independent=state.get('independent_verified')
    if independent:
        independent = not assisted and independent_credit(session.get('attempt_mode') or context.get('mode'),
                                                          last.get('intent'), state, response)
    evidence={
        'schema_version':SCHEMA_VERSION,
        'event_id':events[-1].get('id') if events else None,
        'event_ids':[e['id'] for e in events if e.get('id') is not None],
        'identity':{'student_id':owner_id,'session_id':session.get('id'),'submission_id':session.get('submission_id')},
        'problem':{'input_version_number':session.get('input_version_number'),'revision':session.get('revision'),
                   'catalog_item_id':context.get('catalog_item_id'),'input_kind':session.get('input_kind'),
                   'geometry_subquestion':(session.get('geometry_image') or {}).get('subquestion')},
        'mapping':_mapping(session,type_code,concept_ids,mapping_source),
        'activity':{'path_id':context.get('path_id'),'activity_id':context.get('activity_id'),
                    'mode':session.get('attempt_mode') or context.get('mode'),'review_round':review_round},
        'validity':{'is_current':session.get('is_current'),'can_submit':session.get('can_submit')},
        'verification':{'event_id':last.get('id'),'tool_supported':response.get('tool_supported'),
                        'judgement':check.get('judgement'),'completion':check.get('completion'),
                        'first_error_step_id':check.get('first_error_step_id'),
                        'earliest_unresolved_step_id':check.get('earliest_unresolved_step_id'),
                        'reason_code':check.get('reason_code'),'verifier_version':check.get('verifier_version'),
                        'input_fingerprint':check.get('input_fingerprint')},
        'history':{'completed_event_count':len(events),'submit_count':len(submitted),
                   'recorded_attempt_count':_count(state.get('attempts')),
                   'incorrect_submit_count':len(errors),
                   'verified_incorrect_submit_count':sum(e['tool_supported'] is True for e in errors),
                   'undetermined_submit_count':sum((e['response'].get('verification') or {}).get('judgement')=='undetermined' for e in submitted),
                   'first_submit_judgement':first_check.get('judgement'),
                   'first_submit_completion':first_check.get('completion'),'errors':errors},
        'help':{'hint_request_count':hint_requests,'more_help_request_count':more_requests,'answer_request_count':answer_requests,
                'hint_response_count':hint_responses,'recorded_hint_count':recorded_hints,
                'text_help_request_count':text_requests,
                'help_requested':bool(hint_requests or more_requests or answer_requests or text_requests),
                'assistance_recorded':assisted,'answer_revealed':revealed,
                'hint_display_count':None},
        'outcome':{'solved':state.get('solved'),'independent_verified':independent,
                   'learning_status':state.get('learning_status')},
        'focus_concept_ids':list(dict.fromkeys(c for e in errors for c in e['concept_ids'])),
        'active_solve_seconds':None,
    }
    evidence['outcome']['performance']=performance_from_evidence(evidence)
    return deepcopy(evidence)

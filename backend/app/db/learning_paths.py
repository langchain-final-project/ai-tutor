"""원본 튜터와 새 문항의 연습·독립 풀이·지연 복습 시도를 따로 보관한다."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from app.db import tutor_sessions
from app.db.solution_records import ConflictError
from app.db.student_store import query_all, query_one
from app.db.submissions import confirm_input_version, create_text_submission
from app.tutor import learning_catalog as catalog
from app.tutor.expression_recovery import RECOVERY_TYPES
from app.tutor.geometry_problem import read_geometry
from app.tutor.geometry_trig import TRIG_APPLICATION, TRIG_FROM_RATIO, TRIG_GIVEN_RATIO, TRIG_RATIO, TRIG_SPECIAL_LENGTH
from app.tutor.guided_feedback import negative_distribution_error
from app.tutor.learning_profile import resolve_learning_profile
from app.tutor.learning_state import has_received_help
from app.tutor.learning_evidence import independent_credit, verified_submission
from app.tutor.linear_function import SLOPE_TYPE
from app.tutor.linear_inequality import INEQUALITY_TYPES
from app.tutor.linear_system import ELIMINATION_SYSTEM
from app.tutor.probability import (
    BASIC_PROBABILITY,
    COMPLEMENT,
    INDEPENDENT_EVENTS,
    ORDERED_COUNT,
)
from app.tutor.problem_target import prepare_session_target
from app.tutor.quadratic import (
    QUADRATIC_FACTOR_ERROR,
    QUADRATIC_FACTOR_TYPE,
    QUADRATIC_SOLVE_TYPE,
)
from app.tutor.radical_practice import ROOTS
from app.tutor.review_planner import POLICY as HELP_POLICY
from app.tutor.system_setup_problem import SYSTEM_SETUP_TYPE
from app.tutor.unit_type_matcher import DEFAULT_BANK
from app.tutor.visual_classification import classification_blocked, matches_review
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING

REVIEW_INTERVALS = (1, 3, 7)
PREVIOUS_CYCLE = 'didgo-learning-cycle-v23'
POLICY_PENDING = '복습 일정 이전이 필요한 경로예요. 이전 기록은 보관되어 있어요. 관리자에게 문의해 주세요.'

_REPEATED_REMEDIATION = {
    'negative_distribution': {
        'prompt': '서로 다른 문제에서 음수끼리 곱한 항의 부호를 놓쳤어요. 음수 곱셈과 분배법칙을 함께 복습해 볼까요?',
        'title': '음수 곱셈과 분배법칙 다시 보기',
        'text': '음수끼리 곱하면 양수가 돼요. 괄호 앞의 음수를 안쪽 각 항에 곱하고, 상수항의 부호를 하나씩 확인해 보세요.',
        'concept_ids': ('m1.s1.u02.c015', 'm1.s1.u02.c019', 'm1.s1.u03.c007'),
    },
    'slope_point_order': {
        'prompt': '서로 다른 문제에서 두 점을 빼는 순서를 섞었어요. 기울기를 구하는 방법을 다시 볼까요?',
        'title': '기울기의 변화량 순서 다시 보기',
        'text': '분자에서 두 번째 점의 y값에서 첫 번째 점의 y값을 뺐다면, 분모에서도 같은 점 순서로 x값을 빼요.',
        'concept_ids': ('m2.s1.u05.c006',),
    },
    'weighted_setup': {
        'prompt': '서로 다른 문제에서 문장의 조건을 식으로 옮기는 데 어려움이 있었어요. 식 세우기만 먼저 연습해 볼까요?',
        'title': '문장의 두 조건을 각각 식으로 옮기기',
        'text': '무엇을 x, y로 둘지 정해요. 전체 개수에 관한 식과 각 개수에 하나당 값을 곱해 더한 식을 한 줄씩 세워 보세요.',
        'concept_ids': ('m2.s1.u04.c007',),
        'practice_type': SYSTEM_SETUP_TYPE,
        'practice_reason': '서로 다른 문제에서 조건을 식으로 옮기는 부분이 막혀, 식 세우기에 집중하는 새 문제를 골랐어요.',
        'assessment_reason': '최근 확인한 풀이에서 조건을 식으로 옮기는 부분이 막혀, 식 세우기에 집중하는 새 문제를 골랐어요.',
    },
    'weighted_calculation': {
        'prompt': '서로 다른 문제에서 식은 맞게 세웠지만 그 뒤 계산이 어려웠어요. 연립방정식의 계산부터 연습해 볼까요?',
        'title': '세운 두 식에서 한 문자 소거하기',
        'text': '이미 세운 두 식에서 없앨 문자를 골라요. 그 문자의 계수를 맞춘 뒤, 양변을 각각 더하거나 빼서 어떤 식이 남는지 확인해 보세요.',
        'concept_ids': ('m2.s1.u04.c003',),
        'practice_type': ELIMINATION_SYSTEM,
        'practice_reason': '조건을 식으로 옮기는 단계는 확인됐어요. 두 식에서 한 문자를 없애는 계산에 집중할 새 문제를 골랐어요.',
        'assessment_reason': '최근 확인한 풀이에서는 두 식을 맞게 세웠어요. 그다음 계산이 막혀, 가감법을 연습할 새 문제를 골랐어요.',
    },
    'probability_total': {
        'prompt': '서로 다른 확률 문제에서 전체 경우를 세는 단계가 어려웠어요. 가능한 결과를 먼저 짝지어 볼까요?',
        'title': '전체 경우의 수부터 세기',
        'text': '시행마다 가능한 결과를 나누어 쓰고, 차례로 가능한 결과를 빠짐없이 짝지어요.',
        'concept_ids': ('m2.s2.u09.c004',),
        'practice_type': ORDERED_COUNT,
        'practice_reason': '서로 다른 확률 문제에서 전체 경우를 세는 부분이 막혀, 경우의 수를 먼저 세는 새 문제를 골랐어요.',
    },
    'trig_wrong_ratio': {
        'prompt': '서로 다른 삼각비 활용 문제에서 기준각과 변의 관계가 어려웠어요. 먼저 세 변을 구분해 볼까요?',
        'title': '기준각과 세 변의 관계 확인하기',
        'text': '먼저 기준각을 정해요. 직각의 맞은편이 빗변이에요. 그다음 기준각의 맞은편 변과 나머지 변을 찾아요.',
        'concept_ids': ('m3.s2.u05.c001',),
        'practice_type': TRIG_RATIO,
        'practice_reason': '서로 다른 삼각비 활용 문제에서 기준각에 맞는 변을 고르는 부분이 막혀, 기본 삼각비 문제를 골랐어요.',
    },
    'algebra_distribution_error': {
        'prompt': '서로 다른 식에서 괄호 안의 항이나 부호를 빠뜨렸어요. 각 항에 곱하는 것부터 연습해 볼까요?',
        'title': '괄호 안의 모든 항에 분배하기',
        'text': '괄호 밖의 항을 괄호 안의 각 항에 한 번씩 곱해요. 그다음 각 곱의 부호를 확인해요.',
        'concept_ids': ('m2.s1.u02.c010',),
        'practice_type': '8102035',
        'practice_reason': '서로 다른 식에서 분배하는 단계가 막혀, 단항식을 각 항에 곱하는 새 문제를 골랐어요.',
    },
    'quadratic_method_missing_root': {
        'prompt': '서로 다른 이차방정식에서 해를 하나씩 빠뜨렸어요. 제곱근의 부호를 먼저 연습해 볼까요?',
        'title': '제곱해서 같은 수가 되는 값 찾기',
        'text': '양수를 제곱해도 그 반대 부호의 수를 제곱해도 같은 값이 나와요. 제곱한 값이 양수일 때 두 경우를 적어 보세요.',
        'concept_ids': ('m3.s1.u01.c001', 'm3.s1.u01.c002'),
        'practice_type': ROOTS,
        'practice_reason': '서로 다른 이차방정식에서 한쪽 부호의 해를 빠뜨려, 두 제곱근을 모두 찾는 새 문제를 골랐어요.',
    },
    'parallel_angle_reason': {
        'prompt': '서로 다른 평행선 문제에서 각의 성질을 고르는 부분이 어려웠어요. 두 각의 위치부터 확인해 볼까요?',
        'title': '평행선에서 동위각과 엇각 찾기',
        'text': '두 직선을 가르는 선을 찾아요. 각이 두 교점에서 같은 위치인지, 두 직선 안쪽의 서로 반대편인지 확인해 보세요.',
        'concept_ids': ('m1.s2.u05.c015',),
        'practice_type': '7205037',
        'practice_reason': '평행선에서 동위각과 엇각을 구별하는 새 문제를 골랐어요.',
    },
    'congruent_vertex_order': {
        'prompt': '서로 다른 합동 문제에서 대응하는 꼭짓점 순서가 어려웠어요. 꼭짓점을 한 쌍씩 연결해 볼까요?',
        'title': '합동인 도형의 대응 관계 확인하기',
        'text': '길이와 각의 크기가 같은 위치를 찾아요. 합동식의 같은 자리에 대응하는 꼭짓점을 하나씩 적어 보세요.',
        'concept_ids': ('m1.s2.u05.c032',),
        'practice_type': '7205071',
        'practice_reason': '합동인 도형에서 대응하는 꼭짓점과 변을 찾는 새 문제를 골랐어요.',
    },
    'similar_vertex_order': {
        'prompt': '서로 다른 닮음 문제에서 대응하는 꼭짓점 순서가 어려웠어요. 같게 표시된 각부터 확인해 볼까요?',
        'title': '닮은 도형의 대응 관계 확인하기',
        'text': '크기가 같은 각을 쌍으로 짝지어요. 닮음식에서 같은 위치에 적은 꼭짓점을 기준으로 대응변을 골라 보세요.',
        'concept_ids': ('m2.s2.u07.c001',),
        'practice_type': '8207002',
        'practice_reason': '닮은 도형에서 대응하는 꼭짓점과 변을 찾는 새 문제를 골랐어요.',
    },
}
_REPEATED_STRUCTURED_TYPES = {
    'probability_total': {BASIC_PROBABILITY, COMPLEMENT, INDEPENDENT_EVENTS},
    'trig_wrong_ratio': {TRIG_APPLICATION, TRIG_FROM_RATIO, TRIG_GIVEN_RATIO, TRIG_SPECIAL_LENGTH},
    'algebra_distribution_error': {'algebra', 'polynomial_expansion'},
    'quadratic_method_missing_root': {'quadratic'},
}
_WEIGHTED_ERRORS = {
    'weighted_setup_count': 'weighted_setup',
    'weighted_setup_total': 'weighted_setup',
    'weighted_calculation': 'weighted_calculation',
}
_GEOMETRY_ERRORS = {
    'geometry_angle_reason_changed': dict.fromkeys(('7205037', '7205038'), 'parallel_angle_reason'),
    'geometry_triangle_order': {
        **dict.fromkeys(('7205071', '7205074'), 'congruent_vertex_order'),
        **dict.fromkeys(('8207002', '8207005', '8207009', '8207011', '8207021'), 'similar_vertex_order'),
    },
}
_GEOMETRY_EVIDENCE_CODES = {rule: (code,) for code, types in _GEOMETRY_ERRORS.items() for rule in types.values()}
_REPEATED_EVIDENCE_CODES = {
    **{code: (code,) for code in _REPEATED_STRUCTURED_TYPES},
    **_GEOMETRY_EVIDENCE_CODES,
    'negative_distribution': ('one_side_expression_changed', 'linear_expression_changed'),
    'slope_point_order': ('slope_point_order',),
    'weighted_setup': tuple(code for code, reason in _WEIGHTED_ERRORS.items() if reason == 'weighted_setup'),
    'weighted_calculation': ('weighted_calculation',),
}
_QUADRATIC_SUPPORT = {
    'prompt': '인수분해한 식을 전개했을 때 원래 식과 달라졌어요. 인수분해부터 연습해 볼까요?',
    'title': '이차방정식을 풀기 전에 인수분해 연습하기',
    'text': '두 수의 합이 일차항의 계수, 곱이 상수항이 되는지 살펴보고 두 괄호를 다시 전개해 확인해 보세요.',
    'concept_ids': ('m3.s1.u02.c018',),
    'practice_type': QUADRATIC_FACTOR_TYPE,
    'practice_reason': '확인한 풀이에서 인수분해한 식이 원래 식과 달라져, 인수분해를 연습할 새 문제를 골랐어요.',
}
_RECOVERY_CARDS = {'recovery_inverse': ('m1.s1.u03.c012',), 'recovery_apply': ('m1.s1.u03.c011', 'm1.s1.u03.c010')}
_INEQUALITY_CARDS = {
    'inequality_direction': ('m2.s1.u03.c003',),
    'inequality_boundary': ('m2.s1.u03.c002',),
    'inequality_inclusion': ('m2.s1.u03.c002',),
}


def _now(now=None):
    return (now or datetime.now(UTC)).astimezone(UTC)


def _stamp(value):
    return value.isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def _time(value):
    return datetime.fromisoformat(value)


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _owned(connection, path_id, owner_id):
    row = query_one(connection, '''SELECT p.* FROM learning_paths p
        JOIN tutor_sessions t ON t.id=p.source_session_id
        JOIN problem_submissions s ON s.id=t.submission_id WHERE p.id=? AND s.owner_id=?''',
        (path_id, owner_id))
    if row is None:
        raise LookupError('학습 경로가 없거나 접근 권한이 없습니다.')
    return row


def _activities(connection, path_id):
    return query_all(connection, 'SELECT * FROM learning_activities WHERE path_id=? ORDER BY id', (path_id,))


def _source(connection, path, owner_id):
    return tutor_sessions.snapshot(connection, session_id=path['source_session_id'], owner_id=owner_id,
                                   include_diagnostics=True)


def _next_mode(path, active):
    if path['phase'] == 'remediation':
        return 'practice'
    if path['phase'] == 'practice' and active and active['status'] == 'completed':
        return 'independent'
    if path['phase'] == 'review_due':
        return 'review'
    return None


def _concept_cards_by_error(type_code):
    if type_code in RECOVERY_TYPES:
        return _RECOVERY_CARDS
    if type_code in INEQUALITY_TYPES:
        return _INEQUALITY_CARDS
    if type_code == SLOPE_TYPE:
        return {'slope_point_order': _REPEATED_REMEDIATION['slope_point_order']['concept_ids']}
    return {}


def _concept_error(cards, *sessions):
    if not cards:
        return None
    return next((code for session in sessions if session for event in reversed(session['events'])
                 if event['intent'] == 'submit' and (code := event['response'].get('evidence', {}).get('concept_error')) in cards), None)


def _verified_learning_target(text, problem):
    if problem.get('input_kind') == 'photo' or VISUAL_CONDITIONS_HEADING in text:
        return (prepare_session_target(problem).verification_target
                or text.partition(VISUAL_CONDITIONS_HEADING)[0])
    return text


def _selection_context(connection, bank_database, owner_id):
    index, error = catalog.recommendation_index(bank_database)
    if error:
        return None, {}, error
    used = connection.execute('''SELECT a.catalog_item_id FROM learning_activities a
        JOIN learning_paths p ON p.id=a.path_id JOIN tutor_sessions t ON t.id=p.source_session_id
        JOIN problem_submissions s ON s.id=t.submission_id WHERE s.owner_id=? ORDER BY a.id''', (owner_id,)).fetchall()
    previous = connection.execute('''SELECT t.id,t.target_text,t.problem_json FROM tutor_sessions t
        JOIN problem_submissions s ON s.id=t.submission_id WHERE s.owner_id=? ORDER BY t.id''', (owner_id,)).fetchall()
    targets, seen_questions = {}, []
    for session_id, target_text, problem_json in previous:
        problem = json.loads(problem_json)
        # 같은 사진 내용을 식으로 다시 입력해도 새로운 독립 시도로 추천하지 않는다.
        target_text = _verified_learning_target(target_text, problem)
        targets[session_id] = target_text
        seen_questions.append({'target_text': target_text, 'source_text': problem.get('source_text', '')})
    selection = catalog.CatalogSelection(index, used_ids=[row[0] for row in used], seen_questions=seen_questions)
    return selection, targets, None



def _adaptive_history(connection, owner_id):
    history = query_all(connection, '''SELECT t.target_text,t.problem_json FROM tutor_sessions t
        JOIN problem_submissions s ON s.id=t.submission_id WHERE s.owner_id=? ORDER BY t.id''', (owner_id,))
    return [_verified_learning_target(row['target_text'], json.loads(row['problem_json'])) for row in history]


def _adaptive_candidate(connection, path, source, mode, owner_id, practice, adaptive_context=None):
    """Preview is deterministic and read-only; the actual item is saved by advance."""
    code = path['type_code']
    info = catalog.TYPES.get(code)
    if str(code).startswith('72') or info and info.unit[:2] == (1, 2):
        return None  # 중1-2는 도형 생성 대신 기존 검수 DB 선택 경로를 유지한다.
    from app.tutor import adaptive_linear, adaptive_number_theory, adaptive_m1_foundations, adaptive_coordinates, adaptive_proportions, adaptive_inequalities, adaptive_systems, adaptive_functions
    adaptive = (adaptive_functions if code in adaptive_functions.SUPPORTED else
                adaptive_systems if code in adaptive_systems.SUPPORTED else
                adaptive_inequalities if code in adaptive_inequalities.SUPPORTED else
                adaptive_proportions if code in adaptive_proportions.SUPPORTED else
                adaptive_coordinates if code in adaptive_coordinates.SUPPORTED else
                adaptive_number_theory if code in adaptive_number_theory.SUPPORTED else
                adaptive_linear if code in adaptive_linear.SUPPORTED else adaptive_m1_foundations)
    if code not in adaptive.SUPPORTED:
        return None
    problem = tutor_sessions.saved_problem(connection, session_id=source['id'], owner_id=owner_id)
    target = _verified_learning_target(source['target_text'], problem)
    origin = adaptive.profile(target, code)
    if origin is None:
        return None
    seen = [target, *(adaptive_context() if adaptive_context else _adaptive_history(connection, owner_id))]
    previous_meta = ((practice or {}).get('learning_context') or {}).get('adaptive') or {}
    previous = previous_meta.get('profile') or (adaptive.profile(practice['target_text'], code) if practice else None)
    from app.tutor.learning_evidence import build_learning_evidence, performance_from_evidence
    attempt = practice or source
    attempt_code = (attempt.get('learning_context') or {}).get('type_code', code)
    try:
        graph = adaptive.load_graph()
    except (OSError, ValueError, KeyError, ArithmeticError):
        return None
    concepts = graph['types'].get(attempt_code, {}).get('concept_ids', [])
    evidence = build_learning_evidence(attempt, owner_id=owner_id, type_code=attempt_code,
        concept_ids=concepts, mapping_source='validated_adaptive_graph')
    result = performance_from_evidence(evidence)
    focus = evidence['focus_concept_ids']
    review_round = path.get('review_count', 0) + 1
    seed = f"{adaptive.VERSION}:{owner_id}:{path.get('id', 'source-' + str(source['id']))}:{path.get('revision', source['revision'])}:{mode}:{review_round}"
    try:
        generated = adaptive.generate(code=code, origin=origin, previous=previous, result=result, mode=mode,
            review_round=review_round, seen=seen, seed=seed, focus=focus)
        if generated is not None:
            # Already-hidden server metadata; never add this DTO to public responses.
            generated['adaptive']['learning_evidence'] = evidence
        return generated
    except (OSError, ValueError, KeyError, ArithmeticError):
        # Missing/invalid graph or unrepresentable candidates use the reviewed DB selector.
        return None


def _supports_verification(item, mode):
    """Use the same problem-level capability check as the tutor, without any model calls."""
    from app.tutor.session_evidence import collect_evidence
    target = item['target_text']
    return collect_evidence({
        'problem': {'target_text': target, 'source_text': target, 'attempt_mode': mode, 'target_confirmed': True},
        'state': {}, 'request': {'intent': 'submit', 'steps': [], 'student_text': ''},
    })['problem_supported']


def _candidate(connection, path, source, mode, bank_database, owner_id, *, practice=None, support=None,
               prefer_prerequisite=False, require_fresh=False, selection_context=None, adaptive_context=None,
               require_verifier=False):
    eligible = (lambda item: _supports_verification(item, mode)) if require_verifier else None
    # Preserve explicit prerequisite remediation; generate only verified same-type work.
    if not ((mode == 'practice' or prefer_prerequisite) and support and support.get('practice_type')):
        generated = _adaptive_candidate(connection, path, source, mode, owner_id, practice, adaptive_context)
        if generated is not None and (not eligible or eligible(generated)):
            from app.tutor.adaptive_linear import REASONS
            reason = generated['adaptive'].get('reason') or REASONS[generated['adaptive']['decision']]
            return generated, True, reason, mode, None
    selection, targets, error = (selection_context() if selection_context else
                                 _selection_context(connection, bank_database, owner_id))
    if error:
        return None, False, error, mode, None
    code = path['type_code']
    target = targets.get(source['id'], source['target_text'])
    if (mode == 'practice' or prefer_prerequisite) and support and (practice_type := support.get('practice_type')):
        item, fresh, _ = selection.choose(type_code=practice_type, source_text=source['source_text'],
                                          source_target=target, mode='practice', eligible=eligible)
        if item is not None:
            return item, fresh, support['practice_reason'], 'practice', practice_type
    focus = _concept_error(_concept_cards_by_error(code), practice, source)
    related_types = ()
    if mode == 'independent':
        if code in RECOVERY_TYPES and focus != 'recovery_apply':
            related_types = RECOVERY_TYPES - {code}
        elif code in INEQUALITY_TYPES and focus:
            related_types = INEQUALITY_TYPES.keys() - {code}
    # 교체용 복습 문항도 이미 사용한 문항을 다시 고르지 않는다.
    selection_mode = 'practice' if require_fresh and mode == 'review' else mode
    item, fresh, reason = selection.choose(type_code=code, source_text=source['source_text'], related_types=related_types,
                                           source_target=target, concept_error=focus, mode=selection_mode, eligible=eligible)
    return item, fresh, reason, mode, None


def _remediation_error(target, response, *, problem_key=None):
    evidence = response.get('evidence') or {}
    verification = response.get('verification') or {}
    if (response.get('tool_supported') is True and verification.get('judgement') == 'incorrect'
            and verification.get('first_error_step_id') and not verification.get('earliest_unresolved_step_id')):
        concept = evidence.get('concept_error')
        if concept == 'slope_point_order':
            return concept
        if concept in _WEIGHTED_ERRORS:
            return _WEIGHTED_ERRORS[concept]
        if concept in _REPEATED_STRUCTURED_TYPES:
            key = problem_key or catalog.problem_key(target)
            if key is not None and key[0] in _REPEATED_STRUCTURED_TYPES[concept]:
                return concept
        if concept in _GEOMETRY_ERRORS and (problem := read_geometry(target)) is not None:
            return _GEOMETRY_ERRORS[concept].get(problem.type_code)
        if evidence.get('reason_code') == QUADRATIC_FACTOR_ERROR:
            return QUADRATIC_FACTOR_ERROR
    if negative_distribution_error(target, response):
        return 'negative_distribution'
    return None


def _observed_error(connection, source, owner_id):
    submits = [event for event in source['events'] if event['intent'] == 'submit'
               and (event['response'].get('verification') or {}).get('judgement') == 'incorrect']
    if not submits:
        return None
    target = source['target_text']
    if source.get('input_kind') == 'photo' or VISUAL_CONDITIONS_HEADING in target:
        problem = tutor_sessions.saved_problem(connection, session_id=source['id'], owner_id=owner_id)
        target = _verified_learning_target(target, problem)
    # 확인되지 않은 재시도나 오답 수정 뒤에도 이 문제에서 가장 최근에 확인한 막힘을 보존한다.
    for event in reversed(submits):
        if error := _remediation_error(target, event['response']):
            return error, event, target
    return None


def _repeated_concept(connection, source, owner_id, observed):
    if observed is None:
        return None
    error, event, target = observed
    evidence_codes = _REPEATED_EVIDENCE_CODES.get(error)
    if evidence_codes is None or (current_key := catalog.problem_key(target)) is None:
        return None
    # 해당 오개념의 현재 입력 버전만 보고, 같은 식의 재업로드는 한 문제로 센다.
    if completed_at := event.get('created_at'):
        timestamp = 'coalesce(r.completed_at,r.created_at)'
        chronology = f'({timestamp}<? OR ({timestamp}=? AND r.id<?))'
        earlier = (completed_at, completed_at, event['id'])
    else:
        chronology = 'r.id<?'
        earlier = (event['id'],)
    placeholders = ','.join('?' for _ in evidence_codes)
    with closing(connection.execute(f'''SELECT t.target_text, t.problem_json, r.response_json
        FROM problem_submissions s JOIN tutor_sessions t ON t.submission_id=s.id
        JOIN tutor_turns r ON r.session_id=t.id
        WHERE s.owner_id=? AND t.id<>? AND {chronology} AND t.subject='mathematics' AND r.status='completed'
          AND json_extract(r.request_json,'$.intent')='submit'
          AND json_extract(r.response_json,'$.verification.judgement')='incorrect'
          AND json_extract(r.response_json,'$.evidence.reason_code') IN ({placeholders})
          AND t.input_version_id=(SELECT i.id FROM problem_input_versions i
              WHERE i.submission_id=s.id ORDER BY i.version_number DESC LIMIT 1)
        ''', (owner_id, source['id'], *earlier, *evidence_codes))) as rows:
        for target, problem, response in rows:
            target = _verified_learning_target(target, json.loads(problem))
            key = catalog.problem_key(target)
            if key is not None and key != current_key and _remediation_error(target, json.loads(response), problem_key=key) == error:
                return _REPEATED_REMEDIATION[error]
    return None


def _source_support(connection, source, owner_id, code):
    if source['attempt_mode'] != 'practice':
        return None
    observed = _observed_error(connection, source, owner_id)
    if code == QUADRATIC_SOLVE_TYPE and observed and observed[0] == QUADRATIC_FACTOR_ERROR:
        return _QUADRATIC_SUPPORT
    return _repeated_concept(connection, source, owner_id, observed)


def _path_support(connection, path, source, active, active_session, owner_id):
    if not source['is_current'] or (active_session and not active_session['is_current']):
        return None
    if path['phase'] == 'remediation':
        if active and active['mode'] in {'independent', 'review'}:
            # 도움을 받아 마친 평가에서는 그 문제의 막힌 단계부터 다시 연습한다.
            observed = _observed_error(connection, active_session, owner_id)
            error = observed[0] if observed else None
            if path['type_code'] == QUADRATIC_SOLVE_TYPE and error == QUADRATIC_FACTOR_ERROR:
                return _QUADRATIC_SUPPORT
            if error in _REPEATED_STRUCTURED_TYPES or error in _GEOMETRY_EVIDENCE_CODES:
                return _repeated_concept(connection, active_session, owner_id, observed)
            rule = _REPEATED_REMEDIATION.get(error)
            if rule and 'assessment_reason' in rule:
                return dict(rule, practice_reason=rule['assessment_reason'])
            return rule
        return _source_support(connection, source, owner_id, path['type_code'])
    if path['phase'] == 'practice' and active_session:
        return _source_support(connection, active_session, owner_id, path['type_code'])
    return None


def _prerequisite_type(session):
    return ((session or {}).get('learning_context') or {}).get('prerequisite_type')


def _next_activity(connection, path, source, active, active_session, bank_database, owner_id, now, *, support=None, selection_context=None, adaptive_context=None):
    if path['policy_version'] != catalog.POLICY_VERSION:
        return 'unavailable', {'label': '복습 일정 이전 필요', 'available': False, 'reason': POLICY_PENDING}, None
    if classification_blocked({}, source.get('type_match')):
        return 'needs_type', {'label': '유형 확인 중', 'available': False,
            'reason': '문제의 시각 유형을 확인한 뒤 같은 유형의 다음 학습을 연결해요.'}, None
    mode = _next_mode(path, active)
    next_action = {'label': '현재 문제 계속 풀기', 'reason': '현재 문항의 풀이와 확인을 마친 뒤 다음 학습으로 이어가요.', 'available': False}
    status = 'in_progress'
    choice = None
    alternative = bool(active_session and active['status'] == 'active' and active_session.get('alternative_practice'))
    replacing = active_session and (alternative or not active_session['can_submit']) and active['status'] == 'active'
    if not source['is_current']:
        status = 'source_changed'
        next_action['reason'] = '원본 문제가 수정되었어요. 최신 문제에서 새 튜터와 학습 경로를 시작해 주세요.'
    elif path['review_count'] >= len(REVIEW_INTERVALS):
        status = 'completed'
        next_action.update(label='복습 완료', reason='세 번의 복습을 모두 마쳤어요.')
    elif path['phase'] == 'review_due' and path['review_due_at'] and _now(now) < _time(path['review_due_at']):
        status = 'review_scheduled'
        next_action.update(label='복습 예약됨', reason='간격을 두고 도움 없이 다시 풀어볼 시간이에요. 예약 시각부터 복습을 시작할 수 있어요.',
                           available_at=path['review_due_at'])
    elif mode or replacing:
        if replacing:
            mode = active['mode']
            if prerequisite := _prerequisite_type(active_session):
                support = {'practice_type': prerequisite, 'practice_reason': active['selection_reason']}
        prefer_prerequisite = mode == 'independent' and not alternative and not _prerequisite_type(active_session)
        item, fresh, reason, mode, prerequisite = _candidate(
            connection, path, source, mode, bank_database, owner_id, practice=None if replacing else active_session,
            support=support, prefer_prerequisite=prefer_prerequisite, require_fresh=replacing,
            selection_context=selection_context, adaptive_context=adaptive_context,
            require_verifier=alternative or bool(not active and source.get('alternative_practice')))
        labels = {'practice': '보충 확인 후 유사 문제 풀기', 'independent': '새 문제 도움 없이 풀기', 'review': '예약한 복습 시작'}
        label = '새 문항으로 같은 단계 다시 풀기' if replacing else labels[mode]
        next_action.update(label=label, reason=reason, available=item is not None)
        if alternative:
            next_action.update(alternative_practice=True, label='같은 단계의 새 문제로 검산하기',
                reason='이번 풀이의 AI 검토는 독립 성공이나 복습 완료로 세지 않아요. ' + reason)
        if item is not None:
            choice = (mode, item, fresh, prerequisite)
        if alternative:
            # The existing activity stays resumable until the student explicitly
            # requests a new one. Clients archive 'activity_changed' sessions.
            status = 'in_progress'
        elif replacing:
            status = 'activity_changed'
        elif item is None:
            status = 'unavailable'
    return status, next_action, choice


def snapshot(connection, *, path_id, owner_id, bank_database=DEFAULT_BANK, now=None, selection_context=None, adaptive_context=None):
    path = _owned(connection, path_id, owner_id)
    activities = _activities(connection, path_id)
    return _path_snapshot(connection, path, activities, owner_id, bank_database, now=now,
                          selection_context=selection_context, adaptive_context=adaptive_context)


def _path_snapshot(connection, path, activities, owner_id, bank_database, *, now=None,
                   selection_context=None, adaptive_context=None, sessions=None):
    def internal(session_id):
        if sessions is not None:
            return sessions.snapshot(session_id, include_diagnostics=True)
        return tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)

    source = internal(path['source_session_id'])
    active = next((item for item in activities if item['id'] == path['current_activity_id']), None)
    active_session = internal(active['session_id']) if active and source['is_current'] else None
    support = _path_support(connection, path, source, active, active_session, owner_id)
    status, next_action, _ = _next_activity(
        connection, path, source, active, active_session, bank_database, owner_id, now, support=support,
        selection_context=selection_context, adaptive_context=adaptive_context)
    history = [{
        'activity_id': item['id'], 'session_id': item['session_id'], 'mode': item['mode'],
        'status': item['status'], 'question_text': item['question_text'], 'target_text': item['target_text'],
        'source_question_id': item['source_question_id'], 'catalog_item_id': item['catalog_item_id'],
        'is_new_question': bool(item['is_new_question']), 'selection_reason': item['selection_reason'],
        'outcome': json.loads(item['outcome_json']), 'created_at': item['created_at'], 'completed_at': item['completed_at'],
    } for item in activities]
    remediation = None
    if path['phase'] == 'remediation' or support:
        cards = _concept_cards_by_error(path['type_code'])
        focus = _concept_error(cards, active_session, source)
        remediation = {
            'title': support['title'] if support else path['type_name'] + ' 다시 보기',
            'text': support['text'] if support else (catalog.TYPES[path['type_code']].remediation if path['type_code'] in catalog.TYPES else '같은 유형의 새 문제로 연습해요.'),
            'concept_cards': catalog.concept_cards(path['type_code'], prerequisite_ids=(
                support['concept_ids'] if support else cards.get(focus, ()))),
        }
    from app.db.mobile_reviews import view
    mobile_review = view(path, history)
    return {
        'id': path['id'], 'revision': path['revision'], 'source_session_id': path['source_session_id'],
        'type': {'code': path['type_code'], 'name': path['type_name']},
        'phase': path['phase'], 'status': status, 'next_action': next_action,
        'active_session_id': (active['session_id'] if path['policy_version'] == catalog.POLICY_VERSION
                              and active_session and active_session['can_submit']
                              and path['phase'] in {'practice', 'independent', 'review'} else None),
        'history': history, 'remediation': remediation,
        'review_due_at': mobile_review['due_at'], 'review_count': path['review_count'], 'mobile_review': mobile_review,
        'policy_version': path['policy_version'], 'mastery_claim': False,
        'created_at': path['created_at'], 'updated_at': path['updated_at'],
    }


def _concept_links(code):
    # Navigation only. Don't expose solutions or promote provisional bank labels.
    return [{'concept_id': card['concept_id'], 'title': card['title']}
            for card in catalog.concept_cards(code)[:3]]


def get_for_session(connection, *, session_id, owner_id, bank_database=DEFAULT_BANK, now=None,
                    include_availability=False):
    # 활동 세션에서 다시 열어도 같은 원본 학습 경로를 반환한다.
    row = query_one(connection, '''SELECT p.id FROM learning_paths p
        JOIN tutor_sessions t ON t.id=p.source_session_id JOIN problem_submissions s ON s.id=t.submission_id
        WHERE s.owner_id=? AND (p.source_session_id=? OR EXISTS (
            SELECT 1 FROM learning_activities a WHERE a.path_id=p.id AND a.session_id=?))''',
        (owner_id, session_id, session_id))
    if row is None:
        if include_availability:
            # Availability checks ownership too. This never creates a path.
            return {'path': None, 'availability': availability(
                connection, session_id=session_id, owner_id=owner_id, bank_database=bank_database,
                include_concepts=True)}
        raise LookupError('학습 경로가 없거나 접근 권한이 없습니다.')
    path = snapshot(connection, path_id=row['id'], owner_id=owner_id, bank_database=bank_database, now=now)
    if include_availability:
        path['concept_links'] = _concept_links(path['type']['code'])
        return {'path': path, 'availability': None}
    return path


def _new_path_type(connection, source, owner_id):
    if not source['is_current']:
        raise ConflictError('확인한 최신 문제에서 학습 경로를 시작해 주세요.')
    problem = tutor_sessions.saved_problem(connection, session_id=source['id'], owner_id=owner_id)
    try:
        return resolve_learning_profile(problem).type_code
    except ValueError:
        # An agreed same-version type can guide selection of a *new* verified
        # exercise without upgrading the AI review into a confirmed KG mapping.
        reference = problem.get('type_match') or {}
        code = (reference.get('selected_type') or {}).get('source_topic_code')
        if (source.get('alternative_practice') and problem.get('subject') == 'mathematics'
                and code in catalog.TYPES and matches_review(problem, reference)
                and not classification_blocked(problem, reference)
                and not prepare_session_target(problem).clarification):
            return code
        raise


def availability(connection, *, session_id, owner_id, bank_database=DEFAULT_BANK, include_concepts=False):
    source = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id,
                                     include_diagnostics=True, bank_database=bank_database)
    if (source['state'].get('session_end') or {}).get('reason') == 'student':
        from app.tutor.bank_recommendations import recommendations
        problem = tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id)
        suggestions = recommendations(connection, source, problem, owner_id, bank_database)
        return {'available': False,
                'reason': '같은 유형의 새 문제를 풀어볼 수 있어요.' if suggestions and suggestions['items']
                          else '지금은 추천할 수 있는 같은 유형의 문제가 없어요. 새 문제를 질문해 주세요.',
                **({'bank_recommendations': suggestions} if suggestions and suggestions['items'] else {})}
    try:
        code = _new_path_type(connection, source, owner_id)
    except (ValueError, ConflictError) as error:
        from app.tutor.bank_recommendations import recommendations
        problem = tutor_sessions.saved_problem(connection, session_id=source['id'], owner_id=owner_id)
        fallback = recommendations(connection, source, problem, owner_id, bank_database)
        if fallback and fallback['items']:
            return {'available': False, 'reason': '같은 유형의 문제은행 문항으로 연습을 이어갈 수 있어요.',
                    'bank_recommendations': fallback}
        return {'available': False, 'reason': str(error)}
    support = _source_support(connection, source, owner_id, code)
    item, _, reason, _, _ = _candidate(
        connection, {'type_code': code}, source, 'practice', bank_database, owner_id, support=support,
        require_verifier=bool(source.get('alternative_practice')))
    result = {'available': item is not None, 'reason': reason}
    if include_concepts:
        result['concept_links'] = _concept_links(code)
    if item is None:
        from app.tutor.bank_recommendations import recommendations
        problem = tutor_sessions.saved_problem(connection, session_id=source['id'], owner_id=owner_id)
        fallback = recommendations(connection, source, problem, owner_id, bank_database)
        if fallback and fallback['items']:
            result.update(reason='같은 유형의 문제은행 문항으로 연습을 이어갈 수 있어요.', bank_recommendations=fallback)
    if support:
        result['remediation_suggestion'] = support['prompt']
    return result


def create(connection, *, source_session_id, owner_id, bank_database=DEFAULT_BANK, now=None):
    source = tutor_sessions.snapshot(connection, session_id=source_session_id, owner_id=owner_id)
    try:
        return get_for_session(connection, session_id=source_session_id, owner_id=owner_id,
                               bank_database=bank_database, now=now)
    except LookupError:
        pass
    code = _new_path_type(connection, source, owner_id)
    cursor = connection.execute('''INSERT INTO learning_paths(source_session_id,type_code,type_name,policy_version)
        VALUES(?,?,?,?)''', (source_session_id, code, catalog.TYPES[code].name, catalog.POLICY_VERSION))
    return snapshot(connection, path_id=cursor.lastrowid, owner_id=owner_id, bank_database=bank_database, now=now)


def page_context(connection, bank_database, owner_id):
    # 다음 추천이 필요한 경로가 있을 때만 이 조회에서 한 번 준비한다.
    @lru_cache(maxsize=1)
    def selection_context():
        return _selection_context(connection, bank_database, owner_id)

    @lru_cache(maxsize=1)
    def adaptive_context():
        return _adaptive_history(connection, owner_id)

    return {'selection_context': selection_context, 'adaptive_context': adaptive_context}


def list_paths(connection, *, owner_id, bank_database=DEFAULT_BANK, limit=50, now=None):
    ids = connection.execute('''SELECT p.id FROM learning_paths p JOIN tutor_sessions t ON t.id=p.source_session_id
        JOIN problem_submissions s ON s.id=t.submission_id WHERE s.owner_id=?
        ORDER BY p.updated_at DESC,p.id DESC LIMIT ?''', (owner_id, limit)).fetchall()
    context = page_context(connection, bank_database, owner_id)
    return [snapshot(connection, path_id=row[0], owner_id=owner_id, bank_database=bank_database, now=now,
                     **context) for row in ids]


def advance(connection, *, path_id, owner_id, expected_revision, bank_database=DEFAULT_BANK, now=None):
    path = _owned(connection, path_id, owner_id)
    if path['revision'] != expected_revision:
        raise ConflictError('학습 경로가 바뀌었어요. 최신 기록을 확인한 뒤 다시 진행해 주세요.')
    source = _source(connection, path, owner_id)
    active = query_one(connection, 'SELECT * FROM learning_activities WHERE id=? AND path_id=?',
                  (path['current_activity_id'], path_id))
    active_session = (tutor_sessions.snapshot(connection, session_id=active['session_id'], owner_id=owner_id,
                                              include_diagnostics=True)
                      if active and source['is_current'] else None)
    support = _path_support(connection, path, source, active, active_session, owner_id)
    status, next_action, choice = _next_activity(
        connection, path, source, active, active_session, bank_database, owner_id, now, support=support)
    if choice is None:
        raise ConflictError(next_action['reason'])
    mode, item, fresh, prerequisite = choice
    reason = next_action['reason']
    if status == 'activity_changed' or next_action.get('alternative_practice'):
        outcome = json.loads(active['outcome_json'])
        outcome['code'] = 'activity_changed'
        if next_action.get('alternative_practice'):
            outcome['replacement_reason'] = 'ai_review_only'
        connection.execute('''UPDATE learning_activities SET status='needs_support',outcome_json=?,completed_at=?
            WHERE id=?''', (_json(outcome), _stamp(_now(now)), active['id']))
    cursor = connection.execute('''INSERT INTO learning_activities
        (path_id,catalog_item_id,source_question_id,question_text,target_text,mode,is_new_question,selection_reason,outcome_json)
        VALUES(?,?,?,?,?,?,?,?,?)''', (path_id, item['id'], item['source_question_id'], item['question_text'],
        item['target_text'], mode, int(fresh), reason, _json({'code': 'pending'})))
    activity_id = cursor.lastrowid
    # 각 시도는 새 제출·세션으로 만들고 원본의 답 공개·힌트 이력을 복사하지 않는다.
    submitted = create_text_submission(connection, owner_id=owner_id, content_text=item['target_text'])
    confirm_input_version(connection, submission_id=submitted['submission_id'], owner_id=owner_id, expected_version_number=1)
    learning_context = {'path_id': path_id, 'activity_id': activity_id, 'mode': mode, 'catalog_item_id': item['id'],
                        'type_code': item['type_code'], 'type_name': item['type_name']}
    if item.get('adaptive'):
        learning_context['adaptive'] = item['adaptive']
    elif item.get('source_difficulty'):
        # Freeze the issued bank label. A later edit of the bank entry must not
        # change historical evidence, and this is not a generated stage number.
        learning_context['source_difficulty'] = item['source_difficulty']
    if prerequisite:
        learning_context['prerequisite_type'] = prerequisite
    session = tutor_sessions.create(connection, owner_id=owner_id, submission_id=submitted['submission_id'],
        expected_input_version_number=1, target_text=item['target_text'], geometry_image=item.get('geometry_image'),
        learning_context=learning_context)
    connection.execute('UPDATE learning_activities SET session_id=? WHERE id=?', (session['id'], activity_id))
    connection.execute('''UPDATE learning_paths SET phase=?,current_activity_id=?,revision=revision+1,
        updated_at=? WHERE id=?''', (mode, activity_id, _stamp(_now(now)), path_id))
    return snapshot(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database, now=now)


def require_active_attempt(connection, *, owner_id, session_id):
    activity = query_one(connection, 'SELECT * FROM learning_activities WHERE session_id=?', (session_id,))
    if activity is None:
        return
    path = _owned(connection, activity['path_id'], owner_id)
    if path['policy_version'] != catalog.POLICY_VERSION:
        raise ConflictError(POLICY_PENDING)
    if (path['current_activity_id'] != activity['id'] or activity['status'] != 'active'
            or path['phase'] != activity['mode']):
        raise ConflictError('이미 종료되었거나 이전 단계의 학습 시도예요. 현재 학습 경로에서 이어가 주세요.')
    if not _source(connection, path, owner_id)['is_current']:
        raise ConflictError('원본 문제가 변경되어 이전 학습 시도를 계속할 수 없어요.')
    if not tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id)['can_submit']:
        raise ConflictError('학습 문항을 다시 배정해야 해요. 현재 학습 경로에서 새 문항을 시작해 주세요.')
    return activity, path


def record_tutor_result(connection, *, owner_id, session_id, intent, result, now=None, type_pending=False):
    """튜터 응답 저장과 같은 트랜잭션에서 실제 검산·도움 이력으로만 전이한다."""
    attempt = require_active_attempt(connection, owner_id=owner_id, session_id=session_id)
    if attempt is None or type_pending:
        return
    activity, path = attempt
    state, response = result['state'], result['response']
    verification = response.get('verification') or {}
    complete = verified_submission(intent, state, response)
    # Preserve completion of an already-open legacy visual review without
    # representing the AI review as a mathematical proof or independent success.
    tutoring_complete = False
    if intent == 'submit' and activity['mode'] == 'review' and response.get('action') == 'tutor_complete':
        problem = tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id)
        if (problem.get('learning_context') or {}).get('review_policy') == HELP_POLICY:
            from app.tutor.bank_recommendations import completed_visual_source
            tutoring_complete = completed_visual_source(
                {'is_current': True, 'subject': problem.get('subject', 'mathematics'), 'state': state}, problem)
    assisted = has_received_help(state)
    independent = independent_credit(activity['mode'], intent, state, response)
    code = 'incorrect' if verification.get('judgement') == 'incorrect' else 'undetermined' if verification.get('judgement') == 'undetermined' else 'in_progress'
    outcome = {'code': code, 'verified_complete': complete, 'assisted': assisted,
               'independent_verified': independent, 'mastery_claim': False, 'tutoring_complete': tutoring_complete}
    persist_outcome(connection, activity, path, outcome, now=now)


def persist_outcome(connection, activity, path, outcome, *, now=None):
    status, phase, due, reviews = 'active', path['phase'], path['review_due_at'], path['review_count']
    instant = _now(now)
    stamp = _stamp(instant)
    code = outcome['code']
    completed = outcome['verified_complete'] or outcome.get('tutoring_complete') is True
    if completed:
        if activity['mode'] == 'practice':
            code, status = 'practice_complete', 'completed'
        elif activity['mode'] in {'review', 'independent'}:
            code, status, phase = (('review_pass' if outcome['independent_verified'] else 'review_assisted_complete')
                                   if activity['mode'] == 'review' else ('independent_pass' if outcome['independent_verified'] else 'independent_assisted_complete')), 'completed', 'review_due'
            reviews += int(activity['mode'] == 'review')
            due = (_stamp(instant + timedelta(days=REVIEW_INTERVALS[reviews]))
                   if reviews < len(REVIEW_INTERVALS) else None)
        else:
            code, status, phase, due = 'assisted_complete', 'needs_support', 'remediation', None
    if completed and not outcome['verified_complete']:
        code = 'review_tutoring_complete'
    # Old reviews stay in history, but cannot bypass the newly unified practice cycle.
    if completed and activity['mode'] == 'review' and reviews < len(REVIEW_INTERVALS):
        gate = query_one(connection, "SELECT id FROM learning_activities WHERE path_id=? AND mode='independent' AND status='completed' LIMIT 1", (path['id'],))
        # An operator may explicitly retain a previously scheduled review.
        # This admits the review cycle; it does not invent an independent pass.
        source = query_one(connection, 'SELECT state_json FROM tutor_sessions WHERE id=?', (path['source_session_id'],))
        entry = json.loads(source['state_json']).get('scheduled_review_enrollment', {}) if source else {}
        enrolled = (entry.get('path_id') == path['id'] and entry.get('policy_version') == catalog.POLICY_VERSION
                    and entry.get('kind') == 'preserved_reservation')
        if gate is None and not enrolled:
            phase, due = 'remediation', None
    connection.execute('''UPDATE learning_activities SET status=?,outcome_json=?,completed_at=? WHERE id=?''',
        (status, _json(dict(outcome, code=code)), stamp if status != 'active' else None, activity['id']))
    connection.execute('''UPDATE learning_paths SET phase=?,review_due_at=?,review_count=?,revision=revision+1,
        updated_at=? WHERE id=?''', (phase, due, reviews, stamp, path['id']))


def review_policy_counts(connection):
    """Only documented predecessors may migrate. Never guess a future version's semantics."""
    if not connection.execute('PRAGMA table_info(learning_paths)').fetchone():
        return {}
    counts = dict(connection.execute('SELECT policy_version, COUNT(*) FROM learning_paths GROUP BY policy_version'))
    if set(counts) - {HELP_POLICY, PREVIOUS_CYCLE, catalog.POLICY_VERSION}:
        raise RuntimeError('지원하지 않는 복습 정책이 있습니다. 현재 DB와 호환되는 API 버전과 REVIEW_POLICY.md를 확인하세요.')
    return counts


def adopt_scheduled_reviews(connection, *, owner_id, path_ids, bank_database=DEFAULT_BANK, now=None):
    """Explicitly retain existing reservations after validating new exercises.

    Scoped to named owned paths. No completed attempts or learner credit are
    created. Ordinary migration and automatic review enrollment stay unchanged.
    """
    if (not path_ids or len(path_ids) > 100
            or any(type(ident) is not int or ident <= 0 for ident in path_ids)
            or len(set(path_ids)) != len(path_ids)):
        raise ValueError('복습 경로 번호를 중복 없이 지정해 주세요.')
    stamp = _stamp(_now(now))
    prepared = []
    for ident in path_ids:
        path = _owned(connection, ident, owner_id)
        if path['policy_version'] not in {HELP_POLICY, PREVIOUS_CYCLE, catalog.POLICY_VERSION}:
            raise ConflictError('현재 서버와 호환되는 복습 정책인지 확인해 주세요.')
        source = _source(connection, path, owner_id)
        # Snapshots redact private work and model caches; retain the stored state.
        state = json.loads(query_one(connection, 'SELECT state_json FROM tutor_sessions WHERE id=?',
                                     (path['source_session_id'],))['state_json'])
        entry = state.get('scheduled_review_enrollment', {})
        if (path['policy_version'] == catalog.POLICY_VERSION and entry.get('path_id') == ident
                and entry.get('policy_version') == catalog.POLICY_VERSION
                and entry.get('kind') == 'preserved_reservation'):
            continue
        if (not source['is_current'] or path['phase'] != 'review_due' or not path['review_due_at']
                or path['review_count'] >= len(REVIEW_INTERVALS)):
            raise ConflictError('아직 시작하지 않은 유효한 복습 예약만 유지할 수 있어요.')
        active = next((a for a in _activities(connection, ident) if a['id'] == path['current_activity_id']), None)
        if active and active['status'] == 'active':
            raise ConflictError('진행 중인 복습은 현재 문제를 먼저 확인해 주세요.')
        pending = source.get('pending_request') or {}
        if pending.get('status') == 'running' and pending.get('lease_expires_at', 0) > _now(now).timestamp():
            raise ConflictError('현재 풀이 확인이 끝난 뒤 복습 예약을 옮겨 주세요.')
        hypothetical = {**path, 'policy_version': catalog.POLICY_VERSION}
        # Check the actual candidate even for a reservation whose time is future.
        _, action, choice = _next_activity(connection, hypothetical, source, active, None,
            bank_database, owner_id, _time(path['review_due_at']))
        if choice is None:
            raise ConflictError(action['reason'])
        prepared.append((path, state))
    for path, state in prepared:
        state['scheduled_review_enrollment'] = {
            'path_id': path['id'], 'policy_version': catalog.POLICY_VERSION, 'kind': 'preserved_reservation',
            'enrolled_at': stamp, 'previous_policy': path['policy_version'],
            'previous_due_at': path['review_due_at'], 'review_count_preserved': path['review_count'],
            'previous_review_plan': state.get('review_plan'),
        }
        state['review_plan'] = {'policy_version': catalog.POLICY_VERSION, 'status': 'managed_by_learning_path',
                                'path_id': path['id']}
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?',
                           (_json(state), path['source_session_id']))
        changed = connection.execute('''UPDATE learning_paths SET policy_version=?,revision=revision+1,updated_at=?
            WHERE id=? AND revision=?''', (catalog.POLICY_VERSION, stamp, path['id'], path['revision']))
        if changed.rowcount != 1:
            raise ConflictError('복습 예약이 변경되어 전환을 취소했어요.')
    return [path['id'] for path, _ in prepared]


def unify_review_policy(connection):
    """One-time, transactional conversion; never delete attempts or reset review counts.

    An active legacy review remains resumable. After it finishes, missing practice
    stages are required before another review can be scheduled. Completed three-
    round cycles remain completed. The prior schedule is archived on the root.
    """
    counts = review_policy_counts(connection)
    pending = counts.get(HELP_POLICY, 0) + counts.get(PREVIOUS_CYCLE, 0)
    if not pending:
        return 0
    legacy = query_all(connection, "SELECT * FROM learning_paths WHERE policy_version=?", (HELP_POLICY,))
    for path in legacy:
        root = query_one(connection, 'SELECT state_json FROM tutor_sessions WHERE id=?', (path['source_session_id'],))
        state = json.loads(root['state_json'])
        state['review_policy_migration'] = {
            'from_policy': path['policy_version'], 'to_policy': catalog.POLICY_VERSION,
            'previous_phase': path['phase'], 'previous_due_at': path['review_due_at'],
            'previous_review_plan': state.get('review_plan'),
            'review_count_preserved': path['review_count'], 'migrated_at': _stamp(_now()),
        }
        state['review_plan'] = {'policy_version': catalog.POLICY_VERSION, 'status': 'managed_by_learning_path', 'path_id': path['id']}
        connection.execute('UPDATE tutor_sessions SET state_json=? WHERE id=?', (_json(state), path['source_session_id']))
        active = query_one(connection, 'SELECT * FROM learning_activities WHERE id=? AND path_id=?', (path['current_activity_id'], path['id']))
        independent = query_one(connection, "SELECT id FROM learning_activities WHERE path_id=? AND mode='independent' AND status='completed' LIMIT 1", (path['id'],))
        phase, due, current = path['phase'], path['review_due_at'], path['current_activity_id']
        if path['review_count'] >= len(REVIEW_INTERVALS):
            phase, due = 'review_due', None
        elif not independent and not (active and active['status'] == 'active'):
            phase, due, current = 'remediation', None, None
        connection.execute('UPDATE learning_paths SET policy_version=?,phase=?,review_due_at=?,current_activity_id=?,revision=revision+1,updated_at=? WHERE id=?',
            (catalog.POLICY_VERSION, phase, due, current, _stamp(_now()), path['id']))
    # Previously completed assisted independent attempts used to return to practice.
    # Recover only the current terminal attempt, never overwrite later work.
    assisted = query_all(connection, """SELECT p.id AS path_id,p.review_count,a.* FROM learning_paths p
        JOIN learning_activities a ON a.id=p.current_activity_id AND a.path_id=p.id
        WHERE a.mode='independent' AND a.status='needs_support' AND p.phase='remediation'
        AND p.policy_version=?""", (PREVIOUS_CYCLE,))
    for row in assisted:
        outcome = json.loads(row['outcome_json'])
        if outcome.get('verified_complete') is not True or not row['completed_at']:
            continue
        outcome['code'] = 'independent_assisted_complete'
        count = row['review_count']
        due = (_stamp(_time(row['completed_at']) + timedelta(days=REVIEW_INTERVALS[count]))
               if count < len(REVIEW_INTERVALS) else None)
        connection.execute("UPDATE learning_activities SET status='completed',outcome_json=? WHERE id=?", (_json(outcome), row['id']))
        connection.execute("UPDATE learning_paths SET phase='review_due',review_due_at=? WHERE id=?", (due, row['path_id']))
    changed = connection.execute('''UPDATE learning_paths SET policy_version=?,revision=revision+1,updated_at=?
                                    WHERE policy_version=?''', (catalog.POLICY_VERSION, _stamp(_now()), PREVIOUS_CYCLE))
    if len(legacy) + changed.rowcount != pending:
        raise RuntimeError('전환 대상 경로 수가 바뀌었습니다. 전체 전환을 취소합니다.')
    return pending

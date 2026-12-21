# 최종 답안만 평가하는 진단 정책으로 튜터 대화·복습 일정 생성 제외
from copy import deepcopy
import hashlib
import re
from . import learning_catalog as catalog
from .problem_target import prepare_target
from .step_verifier import _equation, expression_value, normalize_math_text
from .diagnostic_answers import answer_notation, is_final_number, copied_numeric_notation
from .linear_inequality import LinearInequality, check_stored_inequality_answer
from .linear_system import LinearSystem, check_stored_system_answer

VERSION = 'diagnostic-remediation-v1'


def next_state(level, streak, correct):
    if type(correct) is not bool:
        raise ValueError('채점 결과가 필요합니다.')
    streak = streak + 1 if correct else 0  # 오답으로 연속 정답 기록 초기화, 세 번 연속 정답이면 완료
    return {'level': level + 1 if correct else max(1, level - 1),
            'streak': streak, 'completed': streak >= 3}


def record_attempt(node, difficulty, correct):
    # 요청한 난이도 대신 실제 출제한 단계에서 다음 난이도 결정
    effective = difficulty.get('effective_level')
    rated = type(effective) is int and effective > 0
    progress = next_state(effective if rated else node['level'], node['streak'], correct)
    if not rated and 'effective_level' in difficulty:
        # 문제은행 대체 문항은 난이도 순위 없이 연속 정답 기록에만 반영
        progress['level'] = node['level']
    elif rated:
        ceiling = difficulty.get('max_level')
        if type(ceiling) is int and ceiling >= effective:
            progress['level'] = min(progress['level'], ceiling)
        elif difficulty.get('at_ceiling') or (difficulty.get('requested_level') or 0) > effective:
            progress['level'] = min(progress['level'], effective)
    node.update(progress, answered=node['answered'] + 1,
                last_effective_level=effective if rated else None)


def grade(item, answer):
    # 최종 답안만 채점하고 미지원 입력은 오답 집계에서 제외
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 1000:
        raise ValueError('답을 1~1000자로 입력해 주세요.')
    # 문장제도 단답이 가능하므로 유형별 완료 검사 전에 수치 답안 확인
    try:
        answer = answer_notation(answer)
        numeric = normalize_math_text(answer)
    except (ValueError, ArithmeticError, TypeError):
        return False
    if match := re.fullmatch(r'\s*(?:[A-Za-z]|□)\s*=\s*(.+)', numeric):
        numeric = match[1]
    try:
        expression_value(numeric, '')
    except (ValueError, ArithmeticError, TypeError):
        pass
    else:
        if not is_final_number(numeric) or re.search(r'÷|\\div\b', answer):
            return False
    text = item['target_text']
    prepared = prepare_target(text)
    if prepared.clarification:
        raise ValueError('자동 채점할 수 없는 문항입니다.')
    try:
        if prepared.analysis.get('status') in {'integer_arithmetic', 'rational_arithmetic'}:
            expected = expression_value(prepared.analysis['normalized_text'], '')
            normalized = normalize_math_text(answer)
            if re.search(r'÷|\\div\b', answer):
                return False
            if copied_numeric_notation(normalized, prepared.analysis['normalized_text'], str(expected[1])):
                return False
            return is_final_number(normalized) and expression_value(normalized, '') == expected
        if prepared.problem is not None:
            problem = prepared.problem
            if isinstance(problem, LinearInequality):
                return check_stored_inequality_answer(problem, answer)
            if isinstance(problem, LinearSystem):
                return check_stored_system_answer(problem, answer)
            if hasattr(problem, 'matches_answer'):
                return bool(problem.matches_answer(answer))
            if hasattr(problem, 'check_step'):
                correct, complete, *_ = problem.check_step(answer, set())
                return bool(correct and complete)
            return None
        # 기존 일차방정식 검증기도 단독 수치 답 허용
        variable = next(iter(set(re.findall(r'[A-Za-z]', text))), None)
        if prepared.analysis.get('status') == 'single_equation' and variable:
            expected = _equation(text, variable)['root']
            if expected is None:
                return None
            value = answer.strip()
            if '=' in value:
                left, value = value.split('=', 1)
                if left.strip() != variable:
                    return False
            value = normalize_math_text(value)
            if not is_final_number(value):
                return False
            coefficient, constant = expression_value(value, variable)
            return coefficient == 0 and constant == expected
    except (ValueError, ArithmeticError, TypeError):
        return False
    return None


def supported(item):
    prepared = prepare_target(item['target_text'])
    return not prepared.clarification and (prepared.analysis.get('status') in {'single_equation', 'integer_arithmetic', 'rational_arithmetic'}
        or isinstance(prepared.problem, (LinearInequality, LinearSystem))
        or prepared.problem is not None and (hasattr(prepared.problem, 'check_step')
                                             or hasattr(prepared.problem, 'matches_answer')))


def module_for(code):
    from . import (adaptive_linear, adaptive_number_theory, adaptive_m1_foundations,
                   adaptive_coordinates, adaptive_proportions, adaptive_inequalities,
                   adaptive_systems, adaptive_functions)
    if code.startswith('72'):
        return None
    return next((m for m in (adaptive_functions, adaptive_systems, adaptive_inequalities,
        adaptive_proportions, adaptive_coordinates, adaptive_number_theory,
        adaptive_linear, adaptive_m1_foundations) if code in m.SUPPORTED), None)


def fingerprint(item):
    key = catalog._catalog_problem_key(item['target_text'])
    return hashlib.sha256(repr(key if key is not None else
        re.sub(r'\s+', '', item['target_text'])).encode()).hexdigest()


def supply(origin, level, used, seed, bank_database, *, allow_bank_fallback=True):
    # 공통 정책 변경 없이 진단 기준 단계에서 양방향 난이도 조절
    code = origin['type_code']
    module = module_for(code)
    if module:
        try:
            baseline = module.profile(origin['target_text'], code)
            if baseline:
                graph = module.load_graph()  # 개념·유형 연결 검증
                chosen = deepcopy(baseline)
                effective = 1
                for rung in range(level - 1):
                    raised, _ = module.policy(baseline, chosen, 'independent', 'practice', 0)
                    if raised == chosen:
                        break
                    # 검증한 미리 보기의 답 형식·부호·범위를 난이도 단계에 반영
                    # 미리 보기 문항은 실제 출제·학생 답안 집계에서 제외
                    preview = module.generate(code=code, origin=baseline, previous=chosen,
                        result='independent', mode='practice', review_round=0,
                        seen=[origin['target_text']],
                        seed=f"diagnostic-ladder:{module.VERSION}:{fingerprint(origin)}:{rung}")
                    if preview is None:
                        raise ValueError('Cannot validate this difficulty rung')
                    chosen = deepcopy(preview['adaptive']['profile'])
                    effective += 1
                item = module.generate(code=code, origin=baseline, previous=chosen,
                    result='unknown', mode='practice', review_round=0,
                    seen=[i['target_text'] for i in used], seed=seed)
                if item and item['type_code'] == code and supported(item):
                    item = deepcopy(item)
                    item['diagnostic_difficulty'] = {'requested_level': level,
                        'effective_level': effective, 'basis': 'validated_template_profile'}
                    item['concept_ids'] = graph['types'][code]['concept_ids']
                    if fingerprint(item) not in {fingerprint(i) for i in used}:
                        return item
        except (OSError, ValueError, ArithmeticError, KeyError, TypeError):
            pass
    if not allow_bank_fallback:
        return None
    index, error = catalog.recommendation_index(bank_database)
    if error:
        return None
    selection = catalog.CatalogSelection(index, used_ids=[i['id'] for i in used],
        seen_questions=[{'target_text': i['target_text'], 'source_text': i.get('source_question_text', '')} for i in used])
    item, fresh, _ = selection.choose(type_code=code, source_text=origin.get('source_question_text', ''),
        source_target=origin['target_text'], mode='practice')
    if item and fresh and supported(item) and fingerprint(item) not in {fingerprint(i) for i in used}:
        item = deepcopy(item)
        # 보정된 문제은행 순위가 없어 달성 난이도 추정 제외
        item['diagnostic_difficulty'] = {'requested_level': level, 'effective_level': None,
                                        'basis': 'same_type_bank_unrated'}
        item['concept_ids'] = [c['concept_id'] for c in catalog.concept_cards(code)]
        return item
    return None


def answer_evidence(*, assessment_id, owner_id, item, correct, event_id, mode, mapping_source=None,
                    answer_version=VERSION):
    # 공통 형식을 유지하되 단답 결과와 검증된 독립 풀이 구분
    from .learning_evidence import build_learning_evidence
    evidence = build_learning_evidence({'id': None, 'events': [], 'state': {},
        'learning_context': {'type_code': item['type_code']}}, owner_id=owner_id,
        concept_ids=item.get('concept_ids', []),
        mapping_source=mapping_source or ('validated_adaptive_graph' if item.get('adaptive') else 'diagnostic_catalog'))
    evidence.update({'event_id': event_id, 'event_ids': [event_id],
        'assessment': {'id': assessment_id, 'item_id': item['id'], 'mode': mode},
        'evaluation_kind': 'answer_only',
        'answer_check': {'judgement': 'correct' if correct else 'incorrect', 'version': answer_version}})
    evidence['outcome']['performance'] = 'unknown'
    if difficulty := item.get('diagnostic_difficulty'):
        evidence['assessment']['difficulty'] = {
            key: difficulty[key] for key in ('requested_level', 'effective_level', 'basis', 'max_level',
                                              'template_id', 'progression_version') if key in difficulty
        }
    elif source := item.get('difficulty'):
        # 레벨 테스트 문제은행과 생성 문항의 난이도 척도 분리
        # 실제 출제한 문제은행 라벨을 생성 단계로 환산하지 않고 보존
        evidence['assessment']['difficulty'] = {
            'basis': source.get('basis'), 'source_level': source.get('level'), 'effective_level': None,
        }
    return evidence

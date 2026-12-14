"""Owned, revisioned diagnostic aggregates; separate from tutor and review tables."""
from contextlib import closing
from copy import deepcopy
import json
from app.db.solution_records import ConflictError
from app.db.student_store import query_one, query_all
from app.tutor import diagnostic as policy, learning_catalog as catalog

SCHEMA = """CREATE TABLE IF NOT EXISTS diagnostic_assessments (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, revision INTEGER NOT NULL,
    state_json TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS diagnostic_owner_idx ON diagnostic_assessments(owner_id);"""


def migrate(connection):
    for statement in SCHEMA.split(';'):
        if statement.strip():
            connection.execute(statement)


def _completion_state(state):
    """Project saved progress using type streaks; retain concept observations.

    Old concept-based completion flags are not the completion authority anymore.
    Read projection does not rewrite historical answers or reset their counters.
    """
    if 'level_test_id' not in state:
        return state
    for node in state['types'].values():
        node['completed'] = node.get('streak', 0) >= 3
    current = state.get('current')
    if current and state['types'].get(current['type_code'], {}).get('completed'):
        state['current'] = None
    state['phase'] = 'completed' if all(node['completed'] for node in state['types'].values()) else 'remediation'
    if state['phase'] == 'completed':
        state['blocked_reason'] = None
    return state


def _read(connection, owner_id, assessment_id):
    row = query_one(connection, 'SELECT * FROM diagnostic_assessments WHERE id=? AND owner_id=?',
                    (assessment_id, owner_id))
    if row is None:
        raise LookupError()
    return _completion_state(json.loads(row['state_json']))


def _save(connection, owner_id, state, previous):
    state['revision'] = previous + 1
    cursor = connection.execute('UPDATE diagnostic_assessments SET revision=?,state_json=? WHERE id=? AND owner_id=? AND revision=?',
        (state['revision'], json.dumps(state, ensure_ascii=True), state['id'], owner_id, previous))
    if cursor.rowcount != 1:
        raise ConflictError('다른 요청으로 진행 상태가 바뀌었습니다. 새로 조회해 주세요.')


def _public(state):
    current = state.get('current')
    allowed = ('id', 'type_code', 'type_name', 'question_text', 'geometry_image', 'diagnostic_difficulty')
    if 'level_test_id' in state:
        allowed += ('concept_ids',)
    result = {'id': state['id'], 'revision': state['revision'], 'phase': state['phase'],
        'grade': state['grade'], 'semester': state['semester'],
        'diagnostic_total': len(state['diagnostic']), 'diagnostic_answered': state['diagnostic_answered'],
        'coverage': state['coverage'], 'blocked_reason': state.get('blocked_reason'),
        'current': {k: deepcopy(current[k]) for k in allowed if k in current} if current else None,
        'types': [{k: deepcopy(v) for k, v in node.items() if k not in ('origin', 'concept_progress')}
                  for node in state['types'].values()],
        'last_result': deepcopy(state.get('last_result')), 'mastery_claim': False}
    if 'level_test_id' in state:
        result['remediation'] = _remediation(state)
    return result


def _owner_assessments(connection, owner_id):
    rows = query_all(connection, 'SELECT state_json FROM diagnostic_assessments WHERE owner_id=? ORDER BY id', (owner_id,))
    return [_completion_state(json.loads(row['state_json'])) for row in rows]


def listing(connection, *, owner_id, **_):
    return [_public(state) for state in _owner_assessments(connection, owner_id)
            if 'level_test_id' not in state or state['weak_concepts']]


def snapshot(connection, *, owner_id, assessment_id, **_):
    return _public(_read(connection, owner_id, assessment_id))


def register_results(connection, *, owner_id, assessment_id, grade, semester, results, bank_database=None):
    """Trusted SERVER integration hook, called after the teammate's grading commits.

    Never expose this function as a student-facing JSON endpoint. Each result:
    {item: {id,type_code,type_name,target_text,question_text,unit,...}, correct: bool}.
    Keep the same assessment UUID for retries; corrected results require a new ID.
    """
    from uuid import UUID
    ident = str(UUID(str(assessment_id)))
    if type(grade) is not int or grade not in (1,2,3) or type(semester) is not int or semester not in (1,2):
        raise ValueError('학년과 학기를 확인해 주세요.')
    if not isinstance(results, list) or not results or len(results) > 200:
        raise ValueError('서버에서 채점한 문항 결과가 필요합니다.')
    items, types, skipped = [], {}, []
    for result in results:
        if type(result.get('correct')) is not bool:
            raise ValueError('서버 채점 결과는 정답 또는 오답이어야 합니다.')
        item = deepcopy(result['item'])
        code = item['type_code']
        if (code not in catalog.TYPES or tuple(item['unit'][:2]) != (grade, semester)
                or tuple(item['unit']) != tuple(catalog.TYPES[code].unit)):
            raise ValueError('개념 연결표의 유형과 학기 범위를 확인해 주세요.')
        if not all(isinstance(item.get(k), str) and item[k].strip()
                   for k in ('id','type_code','type_name','target_text','question_text')):
            raise ValueError('유형과 확인된 문제 본문이 필요합니다.')
        item['concept_ids'] = [c['concept_id'] for c in catalog.concept_cards(code)]
        items.append(item)
        if not result['correct']:
            if not policy.supported(item):
                skipped.append({'type_code':code,'reason':'현재 답 자동 채점 미지원'})
                continue
            types.setdefault(code, {'code': code, 'name': item['type_name'], 'level':1,
                'streak':0, 'completed':False, 'answered':0, 'origin':deepcopy(item)})
    payload = json.loads(json.dumps({'grade':grade,'semester':semester,'results':results}, ensure_ascii=True))
    existing = query_one(connection, 'SELECT owner_id,state_json FROM diagnostic_assessments WHERE id=?', (ident,))
    if existing:
        state = json.loads(existing['state_json'])
        if existing['owner_id'] != owner_id or state['source_payload'] != payload:
            raise ConflictError('이미 다른 채점 결과로 등록된 진단평가입니다.')
        return _public(state)
    state = {'id':ident, 'revision':0, 'grade':grade, 'semester':semester,
        'phase':'remediation' if types else 'unsupported' if skipped else 'completed',
        'diagnostic':items, 'diagnostic_answered':len(items), 'current':None,
        'types':types, 'used':deepcopy(items), 'events':[], 'source_payload':deepcopy(payload),
        'coverage':{'selected_types':list(dict.fromkeys(i['type_code'] for i in items)),
                    'source':'external_server_graded_diagnostic','unsupported_types':skipped}}
    _insert(connection, owner_id, state)
    return _public(state)


def _insert(connection, owner_id, state):
    with closing(connection.execute('INSERT INTO diagnostic_assessments(id,owner_id,revision,state_json) VALUES(?,?,?,?)',
                                   (state['id'], owner_id, state['revision'], json.dumps(state, ensure_ascii=True)))):
        pass


def register_level_test(connection, *, owner_id, round_state):
    """Persist the already-graded round as answer-only evidence in the same transaction."""
    from app.tutor.level_test_supply import ANSWER_VERSION
    from app.tutor.diagnostic_generation import attach

    ident = round_state['id']
    events, types, issues = [], {}, {}
    for source in round_state['items']:
        judgement = round_state['judgements'][source['id']]
        if judgement == 'pending':
            continue
        item = attach({**source, 'concept_ids': [card['concept_id'] for card in source['concepts']]})
        event_id = f"level-test:{ident}:{item['id']}"
        evidence = policy.answer_evidence(assessment_id=ident, owner_id=owner_id, item=item,
            correct=judgement == 'correct', event_id=event_id, mode='level_test',
            mapping_source='level_test_review', answer_version=ANSWER_VERSION)
        evidence['assessment'].update(judgement=judgement, item_version=item['version'],
            submitted_at=round_state['submitted_at'], policy_version=round_state['policy_version'])
        events.append({'evidence': evidence, 'request_id': event_id})
        if judgement == 'correct':
            continue
        code = item['type_code']
        node = types.setdefault(code, {'code': code, 'name': item['type_name'],
                             'level': item.get('generation_binding', {}).get('starting_level', 1), 'streak': 0,
                             'completed': False, 'answered': 0, 'origin': item, 'concept_progress': {}})
        for card in item['concepts']:
            concept_id = card['concept_id']
            node['concept_progress'].setdefault(concept_id, {'answered': 0, 'streak': 0, 'level': 1, 'completed': False})
            concept = issues.setdefault(concept_id, {'concept_id': concept_id,
                'title': card['title'], 'type_codes': []})
            if code not in concept['type_codes']:
                concept['type_codes'].append(code)

    grade, semester, _ = round_state['scope']['current_units'][0]
    state = {'id': ident, 'level_test_id': ident, 'revision': 0, 'grade': grade, 'semester': semester,
        'phase': 'remediation' if types else 'completed', 'diagnostic': [item['id'] for item in round_state['items']],
        'diagnostic_answered': sum(event['evidence']['assessment']['judgement'] != 'unanswered' for event in events),
        'weak_concepts': list(issues.values()), 'current': None, 'types': types, 'used': [], 'events': events,
        'coverage': {'selected_types': list(types), 'source': 'level_test', 'unsupported_types': []}}
    _insert(connection, owner_id, state)
    return _remediation(state)


def _blocked_by_type(state):
    """A shared concept can still have questions from another type."""
    if 'blocked_by_type' in state:
        return {code: set(ids) for code, ids in state['blocked_by_type'].items()}
    legacy = set(state.get('blocked_concepts', ()))
    return {code: legacy.intersection(node.get('concept_progress', {}))
            for code, node in state['types'].items()}


def _remediation(state):
    if 'level_test_id' not in state or not state['weak_concepts']:
        return None
    concepts = []
    blocked = _blocked_by_type(state)
    for concept in state['weak_concepts']:
        types = [state['types'][code] for code in concept['type_codes']]
        completed = sum(node['completed'] for node in types)
        status = 'practiced' if completed == len(types) else 'needs_practice'
        if status == 'needs_practice' and all(
                concept['concept_id'] in blocked.get(node['code'], ())
                for node in types if not node['completed']):
            status = 'unavailable'
        concepts.append({**concept, 'status': status,
            'answered': sum(node['concept_progress'][concept['concept_id']]['answered'] for node in types),
            'completed_type_count': completed})
    return {'assessment_id': state['id'], 'phase': state['phase'],
            'answered': sum(node['answered'] for node in state['types'].values()), 'concepts': concepts,
            'types': [{**{key: node.get(key) for key in ('code', 'name', 'level', 'last_effective_level', 'streak', 'completed', 'answered')},
                       'unavailable': not node['completed'] and bool(node.get('concept_progress'))
                         and set(node['concept_progress']).issubset(blocked.get(node['code'], ()))}
                      for node in state['types'].values()]}


def level_test_remediation(connection, owner_id, assessment_id):
    try:
        return _remediation(_read(connection, owner_id, assessment_id))
    except LookupError:
        return None


def level_test_remediations(connection, owner_id):
    return {state['id']: _remediation(state) for state in _owner_assessments(connection, owner_id)
            if 'level_test_id' in state}


def answer(connection, *, owner_id, assessment_id, expected_revision, item_id, answer,
           request_id, bank_database=None):
    state = _read(connection, owner_id, assessment_id)
    payload = {'item_id': item_id, 'answer': answer, 'expected_revision': expected_revision}
    replay = next((e for e in state['events'] if e['request_id'] == str(request_id)), None)
    if replay:
        if replay['payload'] != payload:
            raise ConflictError('같은 요청 ID에 다른 답을 사용할 수 없습니다.')
        return _public(state)
    if state['revision'] != expected_revision:
        raise ConflictError('진행 상태가 바뀌었습니다. 새로 조회해 주세요.')
    item = state.get('current')
    if not item or item['id'] != item_id:
        raise ConflictError('현재 출제된 문제에만 답을 제출할 수 있습니다.')
    evidence_options = {}
    if 'level_test_id' in state and (item.get('level_test_bank') or item.get('level_test_generated')):
        from app.tutor.level_test_supply import ANSWER_VERSION, judge
        result = judge(item, answer)
        correct = result == 'correct' if result in ('correct', 'incorrect') else None
        evidence_options = {'mapping_source': 'validated_adaptive_graph' if item.get('level_test_generated') else 'level_test_review',
                            'answer_version': ANSWER_VERSION}
    else:
        correct = policy.grade(item, answer)
    if correct is None:
        raise ValueError('이 답을 자동으로 채점하지 못했어요. 답을 확인하고 다시 입력해 주세요. 연습 기록은 그대로예요.')
    mode = state['phase']
    code = item['type_code']
    evidence = policy.answer_evidence(assessment_id=assessment_id, owner_id=owner_id,
        item=item, correct=correct, event_id=str(request_id), mode=mode, **evidence_options)
    state['events'].append({'request_id': str(request_id), 'payload': payload, 'evidence': evidence})
    state['current'] = None
    correct = evidence['answer_check']['judgement'] == 'correct'
    node = state['types'][code]
    difficulty = evidence['assessment'].get('difficulty', {})
    policy.record_attempt(node, difficulty, correct)
    if progress := node.get('concept_progress'):
        for concept_id in item.get('concept_ids', ()):
            if (concept := progress.get(concept_id)) and not concept['completed']:
                policy.record_attempt(concept, difficulty, correct)
    state['last_result'] = {'correct': correct, 'type_code': code,
        'streak': node['streak'], 'next_level': node['level'], 'effective_level': node['last_effective_level'],
        'type_completed': node['completed']}
    if all(n['completed'] for n in state['types'].values()):
        state['phase'] = 'completed'
    _save(connection, owner_id, state, expected_revision)
    return _public(state)


def next_item(connection, *, owner_id, assessment_id, expected_revision, bank_database, concept_id=None, type_code=None, **_):
    state = _read(connection, owner_id, assessment_id)
    if state['revision'] != expected_revision:
        raise ConflictError('진행 상태가 바뀌었습니다. 새로 조회해 주세요.')
    if state['phase'] != 'remediation':
        return _public(state)
    focus = next((concept for concept in state.get('weak_concepts', ()) if concept['concept_id'] == concept_id), None)
    if concept_id and focus is None:
        raise ValueError('이 보충 학습의 개념을 선택해 주세요.')
    if type_code and (type_code not in state['types'] or
                      focus and type_code not in focus['type_codes']):
        raise ValueError('이 보충 학습에 등록된 유형을 선택해 주세요.')
    if type_code and state['types'][type_code]['completed']:
        raise ConflictError('이 유형은 보충 학습을 마쳤어요. 테스트 결과에서 다른 유형을 선택해 주세요.')

    def matches(item):
        return ((not type_code or item['type_code'] == type_code)
                and (not focus or concept_id in item.get('concept_ids', ())
                     or not item.get('concept_ids') and item['type_code'] in focus['type_codes']))

    current = state.get('current')
    if current and matches(current):
        return _public(state)
    pending = state.setdefault('pending_items', {})
    if current:
        pending[current['id']] = current
        state['current'] = None
    candidates = sorted((node for node in state['types'].values() if not node['completed']
                         and (not type_code or node['code'] == type_code)),
                        key=lambda node: node['answered'])
    if focus:
        candidates = [node for node in candidates if node['code'] in focus['type_codes']]
        if not candidates:
            return _public(state)
    from app.db.level_tests import exposed_items
    other = query_all(connection, 'SELECT state_json FROM diagnostic_assessments WHERE owner_id=? AND id<>?',
                      (owner_id, assessment_id))
    used = state['used'] + [i for row in other for i in json.loads(row['state_json'])['used']]
    used += exposed_items(connection, owner_id)
    practice_bank = None
    blocked = _blocked_by_type(state)
    attempted = {}
    for node in candidates:
        depleted = blocked.setdefault(node['code'], set())
        saved = next((item for item in pending.values()
                      if item['type_code'] == node['code'] and matches(item)), None)
        if saved:
            state['current'] = pending.pop(saved['id'])
            state['blocked_reason'] = None
            depleted.difference_update(saved.get('concept_ids') or node.get('concept_progress', {}))
            break
        needed = {key: progress for key, progress in node.get('concept_progress', {}).items()
                  if concept_id is None or key == concept_id}
        if 'level_test_id' in state and not needed:
            continue
        level = node['level']
        try:
            provider = policy.supply
            if 'level_test_id' in state:
                from app.tutor import diagnostic_generation
                # Backfill only exact reviewed bindings. Keep all saved progress,
                # including an already-issued problem, scores and answer evidence.
                previous_binding = node['origin'].get('generation_binding', {})
                node['origin'] = diagnostic_generation.attach(node['origin'])
                current_binding = node['origin'].get('generation_binding', {})
                if (current_binding.get('schema_version') == diagnostic_generation.VERSION
                        and previous_binding.get('schema_version') != diagnostic_generation.VERSION):
                    # Keep earned progress/streaks, moving its offset to the reviewed
                    # question-specific start. Never rewrite past answers or scores.
                    node['level'] = max(1, current_binding['starting_level'] +
                        node['level'] - previous_binding.get('starting_level', 1))
                    level = node['level']
                provider = diagnostic_generation.supply
            item = provider(node['origin'], level, used,
                f"{assessment_id}:{node['code']}:{node['answered']}", bank_database)
            if item is None and 'level_test_id' in state:
                item = diagnostic_generation.bank_fallback(node['origin'], level, used,
                    f"{assessment_id}:{node['code']}:{node['answered']}", bank_database)
        except (OSError, ValueError, ArithmeticError, KeyError, TypeError):
            if not needed:
                raise
            item = None
        if needed and (item is None or not needed.keys() & set(item.get('concept_ids', ()))):
            from app.tutor.level_test_supply import practice_bank_item, practice_bank_items
            if practice_bank is None:
                practice_bank = practice_bank_items(bank_database)
            item = practice_bank_item(practice_bank, node['origin'], level, used, needed.keys())
        if item:
            state['current'] = item
            state['used'].append(deepcopy(item))
            state['blocked_reason'] = None
            depleted.difference_update(item.get('concept_ids', ()))
            break
        attempted[node['code']] = needed.keys()
    else:
        # A candidate skipped in favor of another type is not proof of
        # depletion. Only record a failed request for the selected scope.
        for code, ids in attempted.items():
            blocked[code].update(ids)
        state['blocked_reason'] = '학습 기록은 그대로 남아 있어요. 나중에 새 문제를 다시 확인해 주세요.'
    if 'level_test_id' in state:
        state['blocked_by_type'] = {code: sorted(ids) for code, ids in blocked.items() if ids}
        state.pop('blocked_concepts', None)
    _save(connection, owner_id, state, expected_revision)
    return _public(state)


def current_image(connection, *, owner_id, assessment_id, **_):
    from app.tutor.geometry_assets import geometry_image
    state = _read(connection, owner_id, assessment_id)
    image = (state.get('current') or {}).get('geometry_image')
    if not image:
        raise LookupError()
    return geometry_image(image['question_id'], image['sha256'])

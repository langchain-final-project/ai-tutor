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


def _read(connection, owner_id, assessment_id):
    row = query_one(connection, 'SELECT * FROM diagnostic_assessments WHERE id=? AND owner_id=?',
                    (assessment_id, owner_id))
    if row is None:
        raise LookupError()
    return json.loads(row['state_json'])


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
    return [json.loads(row['state_json']) for row in rows]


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

    ident = round_state['id']
    events, types, issues = [], {}, {}
    for source in round_state['items']:
        judgement = round_state['judgements'][source['id']]
        if judgement == 'pending':
            continue
        item = {**source, 'concept_ids': [card['concept_id'] for card in source['concepts']]}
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
        node = types.setdefault(code, {'code': code, 'name': item['type_name'], 'level': 1, 'streak': 0,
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


def _remediation(state):
    if 'level_test_id' not in state or not state['weak_concepts']:
        return None
    concepts = []
    blocked = set(state.get('blocked_concepts', ()))
    for concept in state['weak_concepts']:
        types = [state['types'][code]['concept_progress'][concept['concept_id']] for code in concept['type_codes']]
        completed = sum(node['completed'] for node in types)
        status = 'practiced' if completed == len(types) else 'needs_practice'
        if status == 'needs_practice' and concept['concept_id'] in blocked:
            status = 'unavailable'
        concepts.append({**concept, 'status': status,
            'answered': sum(node['answered'] for node in types), 'completed_type_count': completed})
    return {'assessment_id': state['id'], 'phase': state['phase'],
            'answered': sum(node['answered'] for node in state['types'].values()), 'concepts': concepts}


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
    if item.get('level_test_bank'):
        from app.tutor.level_test_supply import ANSWER_VERSION, judge
        result = judge(item, answer)
        correct = result == 'correct' if result in ('correct', 'incorrect') else None
        evidence_options = {'mapping_source': 'level_test_review', 'answer_version': ANSWER_VERSION}
    else:
        correct = policy.grade(item, answer)
    if correct is None:
        raise ValueError('이 답은 현재 자동 채점 범위를 벗어납니다. 진행 기록은 바꾸지 않았습니다.')
    mode = state['phase']
    code = item['type_code']
    evidence = policy.answer_evidence(assessment_id=assessment_id, owner_id=owner_id,
        item=item, correct=correct, event_id=str(request_id), mode=mode, **evidence_options)
    state['events'].append({'request_id': str(request_id), 'payload': payload, 'evidence': evidence})
    state['current'] = None
    correct = evidence['answer_check']['judgement'] == 'correct'
    node = state['types'][code]
    node.update(policy.next_state(node['level'], node['streak'], correct))
    node['answered'] += 1
    if progress := node.get('concept_progress'):
        for concept_id in item.get('concept_ids', ()):
            if (concept := progress.get(concept_id)) and not concept['completed']:
                concept.update(policy.next_state(concept['level'], concept['streak'], correct))
                concept['answered'] += 1
        node['completed'] = all(concept['completed'] for concept in progress.values())
    state['last_result'] = {'correct': correct, 'type_code': code,
        'streak': node['streak'], 'next_level': node['level'], 'type_completed': node['completed']}
    if all(n['completed'] for n in state['types'].values()):
        state['phase'] = 'completed'
    _save(connection, owner_id, state, expected_revision)
    return _public(state)


def next_item(connection, *, owner_id, assessment_id, expected_revision, bank_database, concept_id=None, **_):
    state = _read(connection, owner_id, assessment_id)
    if state['revision'] != expected_revision:
        raise ConflictError('진행 상태가 바뀌었습니다. 새로 조회해 주세요.')
    if state.get('current') or state['phase'] != 'remediation':
        return _public(state)
    focus = next((concept for concept in state.get('weak_concepts', ()) if concept['concept_id'] == concept_id), None)
    if concept_id and focus is None:
        raise ValueError('이 보충 학습의 개념을 선택해 주세요.')
    candidates = sorted((node for node in state['types'].values() if not node['completed']),
                        key=lambda node: node['answered'])
    if focus:
        candidates = [node for node in candidates if node['code'] in focus['type_codes']
                      and not node['concept_progress'][concept_id]['completed']]
        if not candidates:
            return _public(state)
    from app.db.level_tests import exposed_items
    other = query_all(connection, 'SELECT state_json FROM diagnostic_assessments WHERE owner_id=? AND id<>?',
                      (owner_id, assessment_id))
    used = state['used'] + [i for row in other for i in json.loads(row['state_json'])['used']]
    used += exposed_items(connection, owner_id)
    practice_bank = None
    blocked = set(state.get('blocked_concepts', ()))
    attempted = set()
    for node in candidates:
        needed = {key: progress for key, progress in node.get('concept_progress', {}).items()
                  if not progress['completed'] and (concept_id is None or key == concept_id)}
        if 'level_test_id' in state and not needed:
            continue
        attempted.update(needed)
        level = min((concept['level'] for concept in needed.values()), default=node['level'])
        try:
            item = policy.supply(node['origin'], level, used,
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
            blocked.difference_update(item.get('concept_ids', ()))
            break
    else:
        state['blocked_reason'] = '같은 유형의 새 자동 채점 문항이 부족합니다. 기록을 보존하고 문항이 추가되면 다시 시도할 수 있어요.'
        blocked.update(attempted)
    if 'level_test_id' in state:
        state['blocked_concepts'] = sorted(blocked)
    _save(connection, owner_id, state, expected_revision)
    return _public(state)


def current_image(connection, *, owner_id, assessment_id, **_):
    from app.tutor.geometry_assets import geometry_image
    state = _read(connection, owner_id, assessment_id)
    image = (state.get('current') or {}).get('geometry_image')
    if not image:
        raise LookupError()
    return geometry_image(image['question_id'], image['sha256'])

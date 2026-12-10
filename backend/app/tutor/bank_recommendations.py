"""Same-type bank practice after visual tutoring, without mastery or scheduled-review claims."""

from difflib import SequenceMatcher
import re

from app.db.student_store import bank_connection, query_all, query_one
from .bank_assets import QUESTION_ID, question_asset
from .unit_type_matcher import canonical, stem
from .visual_solver import input_key


def _body(text):
    return canonical(stem(text or ''))


def completed_visual_source(source, problem):
    completion = source['state'].get('visual_tutoring') or {}
    return bool(source.get('is_current') and source.get('subject') == 'mathematics'
                and problem.get('visual_problem_package') and completion.get('work_fingerprint')
                and completion.get('status') == 'completed' and completion.get('input_key') == input_key(problem)
                and completion.get('work_fingerprint') == source['state'].get('last_work_fingerprint'))


def recommendations(connection, source, problem, owner_id, bank_database, *, limit=1):
    if not completed_visual_source(source, problem):
        return None
    reference = source.get('type_match') or {}
    selected = reference.get('selected_type') or {}
    code = selected.get('source_topic_code')
    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{7}', code):
        return None
    with bank_connection(bank_database) as bank:
        rows = bank.execute('''SELECT id,grade,semester,unit_code,source_topic_code,source_topic_name,
            question_text,question_filename FROM questions WHERE source_topic_code=? ORDER BY id LIMIT 300''', (code,)).fetchall()
        rows = [dict(row) for row in rows]
    seen = {_body(source['source_text']), _body(source['target_text'])}
    for row in query_all(connection, '''SELECT v.content_text FROM problem_submissions s
        JOIN problem_input_versions v ON v.submission_id=s.id WHERE s.owner_id=?''', (owner_id,)):
        seen.add(_body(row['content_text']))
    original = _body(source['source_text'])
    def similarity(row):
        return SequenceMatcher(None, original, _body(row['question_text']), autojunk=False).ratio()
    items, selected_bodies = [], set()
    for row in sorted(rows, key=lambda row: (-similarity(row), row['id'])):
        text, ident = row['question_text'], row['id']
        body = _body(text)
        if (not body or body in seen or body in selected_bodies or not QUESTION_ID.fullmatch(ident)
                or SequenceMatcher(None, body, original, autojunk=False).ratio() > .97
                or question_asset(ident) is None):
            continue
        items.append({'question_id': ident, 'question_text': text, 'type_code': code,
                      'type_name': row['source_topic_name'], 'selection_reason': '같은 유형으로 분류된 문제은행에서 이전에 연습하지 않은 문항을 골랐어요.'})
        selected_bodies.add(body)
        if len(items) >= limit:
            break
    return {'type_code': code, 'type_name': selected.get('source_topic_name', ''), 'items': items,
            'source': 'problem_bank', 'type_is_provisional': bool(reference.get('is_provisional')),
            'mastery_claim': False, 'requires_input_confirmation': True}


def prior_opening(connection, owner_id, source_session_id, question_id):
    return query_one(connection, '''SELECT s.id AS submission_id FROM problem_submissions s
        JOIN uploaded_problems u ON u.id=s.uploaded_problem_id
        WHERE s.owner_id=? AND u.original_filename=? ORDER BY s.id LIMIT 1''',
        (owner_id, filename(source_session_id, question_id)))


def filename(source_session_id, question_id):
    return f'bank-recommendation-{source_session_id}-{question_id}'

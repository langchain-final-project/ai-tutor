"""Same-type bank practice after visual tutoring, without mastery or scheduled-review claims."""

from difflib import SequenceMatcher
import re

from app.db.student_store import bank_connection, query_all, query_one
from .bank_assets import QUESTION_ID, question_asset
from .unit_type_matcher import canonical, stem
from .visual_solver import input_key
from .visual_classification import classification_blocked


def _body(text):
    return canonical(stem(text or ''))


def completed_visual_source(source, problem):
    completion = source['state'].get('visual_tutoring') or {}
    return bool(source.get('is_current') and source.get('subject') == 'mathematics'
                and problem.get('visual_problem_package') and completion.get('work_fingerprint')
                and completion.get('status') == 'completed' and completion.get('input_key') == input_key(problem)
                and completion.get('work_fingerprint') == source['state'].get('last_work_fingerprint'))


def completed_source(source, problem):
    from .completion import tutoring_status
    return bool(source.get('is_current') and source.get('subject') == 'mathematics' and (
        tutoring_status(source['state'], source.get('events', []))['status'] == 'completed'
        or completed_visual_source(source, problem)))


def recommendations(connection, source, problem, owner_id, bank_database, *, limit=1):
    if classification_blocked(problem, source.get('type_match') or problem.get('type_match')):
        return None
    if not completed_source(source, problem):
        return None
    reference = source.get('type_match') or problem.get('type_match') or {}
    selected = reference.get('selected_type') or {}
    code = selected.get('source_topic_code')
    if not code:
        from .learning_profile import resolve_learning_profile
        from .learning_catalog import TYPES
        try:
            code = resolve_learning_profile(problem).type_code
            selected = {'source_topic_code': code, 'source_topic_name': TYPES[code].name}
        except (ValueError, KeyError):
            return None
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


def start_opened_practice(connection, *, owner_id, source_session_id, question_id, submission_id, bank_database):
    """Accept a stored bank item and bind its original image to a new tutor; no OCR/model call."""
    from app.db import tutor_sessions
    from app.db.submissions import confirm_input_version, get_submission
    from .problem_target import analyze_target

    source = get_submission(connection, submission_id=submission_id, owner_id=owner_id)
    package = source.get('problem_package') or {}
    reference = package.get('bank_reference') or {}
    if (package.get('origin') != 'problem_bank' or reference.get('source_session_id') != source_session_id
            or reference.get('question_id') != question_id):
        raise ValueError('추천 문제의 출처를 확인할 수 없습니다.')
    latest = source.get('latest_input')
    if not latest:
        raise ValueError('추천 문제의 본문을 확인할 수 없습니다.')
    # User edits still require review. A bank page containing several questions
    # must retain the existing target picker instead of choosing one silently.
    if ((latest['origin'] != 'ocr' and not latest['confirmed_at'])
            or analyze_target(latest['content_text'])['status'] == 'selection_required'):
        return {'submission_id': submission_id, 'review_required': True}
    confirm_input_version(connection, submission_id=submission_id, owner_id=owner_id,
                          expected_version_number=latest['version_number'])
    session = tutor_sessions.create(connection, owner_id=owner_id, submission_id=submission_id,
        expected_input_version_number=latest['version_number'], target_text=latest['content_text'],
        bank_database=bank_database, bank_practice=True)
    return {'submission_id': submission_id, 'session_id': session['id'], 'review_required': False}


def filename(source_session_id, question_id):
    return f'bank-recommendation-{source_session_id}-{question_id}'

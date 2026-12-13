"""Bank-only administration. Never writes student submissions or tutor sessions."""

from contextlib import contextmanager
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sqlite3

from app.db.student_store import DEFAULT_BANK, PostgresStore, is_postgres


DIFFICULTIES = {'low': 1, 'medium': 2, 'high': 3}
CONTENT_FIELDS = {'question_text', 'equation_latex', 'answer', 'answer_text'}


class ProblemConflict(Exception):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def token(row):
    return hashlib.sha256(encode(row).encode()).hexdigest()


@contextmanager
def edit_connection(database):
    """An explicit write path; existing tutor bank connections remain read-only."""
    if is_postgres(database):
        connection = PostgresStore(database, schema='public')
        connection.row_factory = sqlite3.Row
        try:
            connection.raw.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            connection.raw.execute("SELECT pg_advisory_xact_lock(hashtext('didgo.admin.bank.write'))")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
    else:
        if DEFAULT_BANK.exists() and DEFAULT_BANK.samefile(database):
            raise ProblemConflict('배포용 원본 문제은행은 읽기 전용입니다. 편집할 문제은행 사본을 설정해 주세요.')
        connection = sqlite3.connect(Path(database).resolve().as_uri() + '?mode=rw', uri=True)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA foreign_keys=ON')
            with connection:
                connection.execute('BEGIN IMMEDIATE')
                yield connection
        finally:
            connection.close()


def has_changes(connection):
    if isinstance(connection, PostgresStore):
        return connection.execute("SELECT to_regclass('public.admin_problem_changes')").fetchone()[0] is not None
    return connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_problem_changes'").fetchone() is not None


def prepare_changes(connection):
    # Additive, lazy migration: merely viewing the bank never changes its schema.
    # A failed save rolls this DDL back along with the question update.
    connection.execute('''CREATE TABLE IF NOT EXISTS admin_problem_changes (
        problem_id TEXT NOT NULL REFERENCES questions(id),
        version INTEGER NOT NULL CHECK(version > 1),
        before_json TEXT NOT NULL,
        after_json TEXT NOT NULL,
        changed_by TEXT NOT NULL,
        changed_at TEXT NOT NULL,
        PRIMARY KEY(problem_id,version)
    )''')


def version(connection, problem_id):
    if not has_changes(connection):
        return 1
    return connection.execute('SELECT COALESCE(MAX(version),1) FROM admin_problem_changes WHERE problem_id=?', (problem_id,)).fetchone()[0]


def is_benchmark(connection, problem_id):
    return connection.execute('SELECT 1 FROM benchmark_items WHERE question_id=?', (problem_id,)).fetchone() is not None


def summary(row):
    return {
        'problem_id': row['id'], 'question_text': row['question_text'],
        'equation': row['equation_latex'], 'answer': row['answer'],
        'unit_id': f"{row['grade']}:{row['semester']}:{row['unit_code']}",
        'grade': row['grade'], 'semester': row['semester'], 'unit_name': row['unit_name'],
        'topic_code': row['source_topic_code'], 'topic_name': row['source_topic_name'],
        'difficulty': next(key for key, value in DIFFICULTIES.items() if value == row['source_difficulty']),
        'question_type': row['question_type'], 'review_status': row['review_status'],
    }


def detail(connection, problem_id):
    row = connection.execute('SELECT * FROM questions WHERE id=?', (problem_id,)).fetchone()
    if row is None:
        raise LookupError('문제를 찾을 수 없습니다.')
    row = dict(row)
    return {**summary(row), 'answer_text': row['answer_text'], 'figure_text': row['figure_text'],
            'version': version(connection, problem_id), 'content_token': token(row),
            'editable': not is_benchmark(connection, problem_id)}


def options(connection):
    units = [dict(row) for row in connection.execute('SELECT * FROM units ORDER BY grade,semester,unit_code')]
    topics_by_unit = {}
    for row in connection.execute('''SELECT DISTINCT grade,semester,unit_code,
            source_topic_code AS topic_code,source_topic_name AS topic_name
            FROM questions ORDER BY grade,semester,unit_code,source_topic_code'''):
        topics_by_unit.setdefault((row['grade'], row['semester'], row['unit_code']), []).append(
            {'topic_code': row['topic_code'], 'topic_name': row['topic_name']})
    for unit in units:
        unit['unit_id'] = f"{unit['grade']}:{unit['semester']}:{unit['unit_code']}"
        unit['topics'] = topics_by_unit.get((unit['grade'], unit['semester'], unit['unit_code']), [])
    return {'units': units, 'difficulties': [
        {'value': key, 'label': label} for key, label in zip(DIFFICULTIES, ('하', '중', '상'))]}


def list_problems(connection, *, q, unit_id, difficulty, topic_code, after, page_size):
    clauses, params = [], []
    if q:
        escaped = q.lower().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        clauses.append("(lower(q.id) LIKE ? ESCAPE '\\' OR lower(q.question_text) LIKE ? ESCAPE '\\' OR lower(COALESCE(q.equation_latex,'')) LIKE ? ESCAPE '\\')")
        params += ['%' + escaped + '%'] * 3
    if unit_id:
        units = options_unit(connection, unit_id)
        clauses.append('(q.grade=? AND q.semester=? AND q.unit_code=?)')
        params += list(units)
    if difficulty:
        clauses.append('q.source_difficulty=?')
        params.append(DIFFICULTIES[difficulty])
    if topic_code:
        clauses.append('q.source_topic_code=?')
        params.append(topic_code)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    total = connection.execute('SELECT COUNT(*) FROM questions q' + where, tuple(params)).fetchone()[0]
    if after:
        where += (' AND ' if clauses else ' WHERE ') + 'q.id>?'
        params.append(after)
    rows = connection.execute('SELECT q.* FROM questions q' + where + ' ORDER BY q.id LIMIT ?', (*params, page_size + 1)).fetchall()
    return {'items': [summary(row) for row in rows[:page_size]], 'total': total,
            'after': rows[page_size - 1]['id'] if len(rows) > page_size else None}


def options_unit(connection, unit_id):
    parts = unit_id.split(':')
    if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError('단원 선택을 확인해 주세요.')
    key = (int(parts[0]), int(parts[1]), parts[2])
    if connection.execute('SELECT 1 FROM units WHERE grade=? AND semester=? AND unit_code=?', key).fetchone() is None:
        raise ValueError('존재하지 않는 단원입니다.')
    return key


def save_problem(connection, problem_id, updates, *, expected_version, expected_token, reviewer_id):
    current = detail(connection, problem_id)
    if not current['editable']:
        raise ProblemConflict('공통 OCR 평가 문항은 원본 비교를 위해 조회만 가능합니다.')
    if current['version'] != expected_version or (expected_token and expected_token != current['content_token']):
        raise ProblemConflict('다른 변경이 먼저 저장되었습니다. 최신 내용을 불러온 뒤 다시 수정해 주세요.')
    before = dict(connection.execute('SELECT * FROM questions WHERE id=?', (problem_id,)).fetchone())
    changed = {}
    for field in CONTENT_FIELDS:
        if field in updates:
            value = updates[field]
            if field == 'question_text' and not value.strip():
                raise ValueError('문제 본문을 입력해 주세요.')
            if value != before[field]:
                changed[field] = value
    if 'difficulty' in updates and DIFFICULTIES[updates['difficulty']] != before['source_difficulty']:
        changed['source_difficulty'] = DIFFICULTIES[updates['difficulty']]
    if 'topic_code' in updates and updates['topic_code'] != before['source_topic_code']:
        topic = connection.execute('''SELECT source_topic_code,source_topic_name FROM questions
            WHERE grade=? AND semester=? AND unit_code=? AND source_topic_code=? LIMIT 1''',
            (before['grade'], before['semester'], before['unit_code'], updates['topic_code'])).fetchone()
        if topic is None:
            raise ValueError('같은 단원에 등록된 유형을 선택해 주세요.')
        changed.update(source_topic_code=topic[0], source_topic_name=topic[1])
    if not changed:
        return current
    if CONTENT_FIELDS.intersection(changed):
        changed['review_status'] = 'source_imported'
    after = {**before, **changed}
    # The import hash describes the 22 source fields, not administrative metadata.
    source = {key: value for key, value in after.items() if key not in {'source_member', 'content_sha256'}}
    for field in ('skill_tags', 'answer_box_texts'):
        if isinstance(source[field], str):
            source[field] = json.loads(source[field])
    changed['content_sha256'] = token(source)
    after.update(changed)
    prepare_changes(connection)
    connection.execute('UPDATE questions SET ' + ','.join(f'{field}=?' for field in changed) + ' WHERE id=?',
                       (*changed.values(), problem_id))
    connection.execute('''INSERT INTO admin_problem_changes
        (problem_id,version,before_json,after_json,changed_by,changed_at) VALUES (?,?,?,?,?,?)''',
        (problem_id, expected_version + 1, encode(before), encode(after), reviewer_id, datetime.now(UTC).isoformat()))
    return detail(connection, problem_id)

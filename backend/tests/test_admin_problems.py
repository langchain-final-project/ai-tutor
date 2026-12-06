"""Bank administration with real sessions and isolated bank/student databases."""

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from sqlalchemy.engine import make_url

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import update

from app.db.auth import users
from app.db.admin_problems import ProblemConflict, detail, edit_connection, list_problems, save_problem
from app.db.student_store import bank_connection, driver_dsn
from app.student_api import create_student_app
from test_student_api import database, no_pipeline, register_and_login


@pytest.fixture
def bank(tmp_path):
    path = tmp_path / 'bank.sqlite3'
    schema = Path(__file__).resolve().parents[1] / 'migrations/001_problem_bank.sqlite.sql'
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(schema.read_text(encoding='utf-8'))
        connection.execute("INSERT INTO units VALUES (1,1,'03','문자와 식')")
        connection.execute("INSERT INTO units VALUES (2,1,'04','연립방정식')")
        connection.executemany('INSERT INTO topics VALUES (?,?)', [('t1', '일차방정식'), ('t2', '괄호 풀기'), ('other', '연립방정식')])
        for index in range(1, 5):
            connection.execute('''INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                f'p{index}', 1, 1, '03', '문자와 식', f'source-{index}', None,
                't2' if index == 3 else 't1', '괄호 풀기' if index == 3 else '일차방정식',
                f'{index}번 문제 2x + 3 = 11' + (' 100%' if index == 2 else ''),
                '2x + 3 = 11', 'x = 4', 'linear_equation', '[]', '단답형', index if index <= 3 else 1,
                f'p{index}', 'answer.png', None, '양변에서 3을 빼요.', '[]', 'verified', 'source.json', 'a'*64))
        connection.execute("INSERT INTO dataset_sources VALUES ('test',?,1)", ('a'*64,))
        connection.execute("INSERT INTO benchmark_sets VALUES ('test',1,?,'test')", ('a'*64,))
        connection.execute("INSERT INTO benchmark_assets VALUES ('asset','asset.png','image/png',?,?)", ('a'*64, b'png'))
        connection.execute("INSERT INTO benchmark_items VALUES ('test',1,'p4','test','test','source','asset','asset','{}')")
        connection.commit()
    return path


@pytest.fixture
def clients(database, bank, monkeypatch):
    monkeypatch.setenv('ADMIN_PAGE_SIZE', '2')
    app = create_student_app(database, type_bank_database=bank, pipeline_factory=no_pipeline)
    with TestClient(app) as admin, TestClient(app) as student:
        admin_id = register_and_login(admin, 'bank-admin@example.com')
        register_and_login(student, 'bank-student@example.com')
        with app.state.auth_engine.begin() as connection:
            connection.execute(update(users).where(users.c.id == admin_id).values(role='admin'))
        yield admin, student


def dump(path):
    with closing(sqlite3.connect(path)) as connection:
        return list(connection.iterdump())


def test_read_only_views_filters_and_pagination(bank, clients):
    admin, _ = clients
    before = dump(bank)
    result = admin.get('/admin/problems')
    assert result.status_code == 200, result.text
    assert result.headers['cache-control'] == 'private, no-store'
    first = result.json()
    assert first['total'] == 4 and [p['problem_id'] for p in first['items']] == ['p1', 'p2']
    second = admin.get('/admin/problems', params={'cursor': first['next_cursor']}).json()
    assert [p['problem_id'] for p in second['items']] == ['p3', 'p4'] and second['next_cursor'] is None
    assert admin.get('/admin/problems', params={'q': '100%'}).json()['total'] == 1
    assert admin.get('/admin/problems', params={'q': '100_'}).json()['total'] == 0
    filtered = admin.get('/admin/problems?unit_id=1:1:03&topic_code=t2&difficulty=high').json()
    assert [p['problem_id'] for p in filtered['items']] == ['p3']
    options = admin.get('/admin/problems/options').json()
    assert [t['topic_code'] for t in options['units'][0]['topics']] == ['t1', 't2']
    assert admin.get('/admin/problems/p1').json()['version'] == 1
    assert admin.get('/admin/problems/p4').json()['editable'] is False
    assert admin.get('/admin/problems/absent').status_code == 404
    assert dump(bank) == before  # No migration or writes when viewing.


def test_auth_for_every_endpoint(clients):
    admin, student = clients
    for path in ('/admin/problems', '/admin/problems/options', '/admin/problems/p1'):
        assert student.get(path).status_code == 403
        with TestClient(admin.app) as anonymous:
            assert anonymous.get(path).status_code == 401
    assert student.patch('/admin/problems/p1', json={'version': 1, 'difficulty': 'high'}).status_code == 403
    with TestClient(admin.app) as anonymous:
        assert anonymous.patch('/admin/problems/p1', json={'version': 1, 'difficulty': 'high'}).status_code == 401


def test_updates_are_atomic_audited_and_leave_student_database_untouched(database, bank, clients):
    admin, _ = clients
    before_students = dump(database)
    original = admin.get('/admin/problems/p1').json()
    saved = admin.patch('/admin/problems/p1', json={
        'version': 1, 'content_token': original['content_token'], 'difficulty': 'high', 'topic_code': 't2',
        'question_text': '괄호를 풀어 계산하세요.', 'equation': '2(x+1)=10', 'answer': 'x=4', 'answer_text': '먼저 분배법칙을 사용해요.',
    })
    assert saved.status_code == 200, saved.text
    value = saved.json()
    assert value['version'] == 2 and value['difficulty'] == 'high' and value['topic_name'] == '괄호 풀기'
    assert value['equation'] == '2(x+1)=10' and value['review_status'] == 'source_imported'
    with closing(sqlite3.connect(bank)) as connection:
        row = connection.execute('SELECT before_json,after_json,changed_by FROM admin_problem_changes').fetchone()
        assert json.loads(row[0])['question_text'] == original['question_text']
        assert json.loads(row[1])['answer_text'] == value['answer_text'] and row[2]
        assert connection.execute('SELECT content_sha256 FROM questions WHERE id=?', ('p1',)).fetchone()[0] != 'a'*64
    assert dump(database) == before_students
    stale = admin.patch('/admin/problems/p1', json={'version': 1, 'difficulty': 'low'})
    assert stale.status_code == 409
    assert admin.get('/admin/problems/p1').json() == value
    # A no-op does not create a second audit version.
    assert admin.patch('/admin/problems/p1', json={'version': 2, 'difficulty': 'high'}).json()['version'] == 2


def test_classification_does_not_change_content_or_verification(bank, clients):
    admin, _ = clients
    before = admin.get('/admin/problems/p1').json()
    result = admin.patch('/admin/problems/p1', json={'version': 1, 'difficulty': 'medium', 'topic_code': 't2'})
    assert result.status_code == 200, result.text
    value = result.json()
    for field in ('question_text', 'equation', 'answer', 'answer_text', 'review_status'):
        assert value[field] == before[field]


@pytest.mark.parametrize('body', [
    {'version': 1}, {'version': True, 'difficulty': 'low'}, {'version': 1, 'difficulty': 'extreme'},
    {'version': 1, 'question_text': '   '}, {'version': 1, 'question_text': None},
    {'version': 1, 'difficulty': None}, {'version': 1, 'topic_code': 'other'},
    {'version': 1, 'unit_id': '2:1:04'}, {'version': 1, 'answer_text': 'x' * 24001},
])
def test_invalid_changes_never_mutate_bank(bank, clients, body):
    admin, _ = clients
    before = dump(bank)
    result = admin.patch('/admin/problems/p1', json=body)
    assert result.status_code == 422, result.text
    assert dump(bank) == before


def test_benchmark_protection_external_changes_and_nullable_fields(bank, clients):
    admin, _ = clients
    assert admin.patch('/admin/problems/p4', json={'version': 1, 'difficulty': 'high'}).status_code == 409
    original = admin.get('/admin/problems/p1').json()
    with closing(sqlite3.connect(bank)) as connection:
        connection.execute("UPDATE questions SET question_text='외부 수정' WHERE id='p1'")
        connection.commit()
    assert admin.patch('/admin/problems/p1', json={
        'version': 1, 'content_token': original['content_token'], 'difficulty': 'high',
    }).status_code == 409
    result = admin.patch('/admin/problems/p1', json={'version': 1, 'equation': None, 'answer': None, 'answer_text': ''})
    assert result.status_code == 200, result.text
    assert result.json()['equation'] is None and result.json()['answer'] is None


@pytest.mark.parametrize('query', ['cursor=invalid!', 'cursor=e30=', 'unit_id=bad', 'unit_id=1:1:missing', 'difficulty=4'])
def test_invalid_list_parameters(clients, query):
    admin, _ = clients
    assert admin.get('/admin/problems?' + query).status_code == 422


def test_cursor_is_bound_to_filters(clients):
    admin, _ = clients
    cursor = admin.get('/admin/problems').json()['next_cursor']
    assert admin.get('/admin/problems', params={'cursor': cursor, 'q': 'changed'}).status_code == 422


def test_postgres_jsonb_atomic_versions_and_concurrent_first_save(bank):
    """Optional integration test: requires a NEW, empty localhost test database."""
    url = os.getenv('DIDGO_TEST_POSTGRES_URL')
    if not url:
        pytest.skip('DIDGO_TEST_POSTGRES_URL is not configured')
    parsed = make_url(url)
    if parsed.host not in {'127.0.0.1', 'localhost'} or not (parsed.database or '').startswith('didgo_neon_test'):
        pytest.fail('Only an isolated localhost didgo_neon_test* database is allowed')
    with closing(sqlite3.connect(bank)) as source, psycopg.connect(driver_dsn(url)) as target:
        assert target.execute("SELECT to_regclass('public.questions')").fetchone()[0] is None, 'Use a fresh test database'
        for table in ('units', 'topics', 'questions'):
            columns = source.execute(f'PRAGMA table_info({table})').fetchall()
            fields = [sql.SQL('{} {}').format(sql.Identifier(row[1]), sql.SQL(
                'JSONB' if row[1] in {'skill_tags', 'answer_box_texts'} else 'BIGINT' if row[2] == 'INTEGER' else 'TEXT')) for row in columns]
            if table == 'questions':
                fields[0] += sql.SQL(' PRIMARY KEY')
            target.execute(sql.SQL('CREATE TABLE public.{} ({})').format(sql.Identifier(table), sql.SQL(',').join(fields)))
            insert = sql.SQL('INSERT INTO public.{} VALUES ({})').format(sql.Identifier(table), sql.SQL(',').join(sql.Placeholder() for _ in columns))
            for row in source.execute(f'SELECT * FROM {table}'):
                target.execute(insert, tuple(Jsonb(json.loads(value)) if column[1] in {'skill_tags', 'answer_box_texts'} else value for column, value in zip(columns, row)))
        target.execute('CREATE TABLE public.benchmark_items (question_id TEXT PRIMARY KEY)')
        target.execute("INSERT INTO public.benchmark_items VALUES ('p4')")
    with bank_connection(url) as connection:
        initial = detail(connection, 'p1')
        result = list_problems(connection, q='100%', unit_id=None, difficulty=None, topic_code=None, after=None, page_size=2)
        assert result['total'] == 1

    def save(_):
        try:
            with edit_connection(url) as connection:
                return save_problem(connection, 'p1', {'difficulty': 'high', 'question_text': '수정된 문제'},
                    expected_version=1, expected_token=initial['content_token'], reviewer_id='test-admin')['version']
        except ProblemConflict:
            return 'conflict'

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(map(str, pool.map(save, range(2)))) == ['2', 'conflict']
    with bank_connection(url) as connection:
        assert detail(connection, 'p1')['version'] == 2
        assert connection.execute('SELECT COUNT(*) FROM admin_problem_changes').fetchone()[0] == 1
        assert connection.execute("SELECT skill_tags FROM questions WHERE id='p1'").fetchone()[0] == []

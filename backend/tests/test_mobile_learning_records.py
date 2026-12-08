"""History pagination is read-only, complete, and restricted to the signed-in owner."""
import sqlite3
from app.db import mobile_learning_records as records


def test_pages_are_complete_owned_and_read_only(monkeypatch):
    connection = sqlite3.connect(':memory:')
    connection.executescript('''CREATE TABLE problem_submissions(id INTEGER,owner_id TEXT);
        CREATE TABLE tutor_sessions(id INTEGER,submission_id INTEGER);
        CREATE TABLE learning_paths(id INTEGER,source_session_id INTEGER);
        INSERT INTO problem_submissions VALUES(1,'one'),(2,'two');''')
    connection.executemany('INSERT INTO tutor_sessions VALUES (?,?)', [(id, 1 if id <= 130 else 2) for id in range(1, 151)])
    connection.executemany('INSERT INTO learning_paths VALUES (?,?)', [(id, id) for id in range(1, 151)])
    monkeypatch.setattr(records.tutor_sessions, 'snapshot', lambda c, *, session_id, owner_id: {'id': session_id, 'owner': owner_id})
    monkeypatch.setattr(records.learning_paths, 'snapshot', lambda c, *, path_id, owner_id, bank_database: {'id': path_id})
    changes = connection.total_changes
    collected, paths = [], []
    before_session, before_path = None, None
    while True:
        page = records.page(connection, owner_id='one', bank_database=None, limit=50, before_session_id=before_session, before_path_id=before_path)
        collected.extend(s['id'] for s in page['sessions'])
        paths.extend(p['id'] for p in page['paths'])
        before_session, before_path = page['next_session_id'] or 0, page['next_path_id'] or 0
        if not before_session and not before_path:
            break
    assert collected == list(range(130, 0, -1))
    assert paths == list(range(130, 0, -1))
    assert connection.total_changes == changes
    assert records.page(connection, owner_id='missing', bank_database=None)['sessions'] == []
    exhausted = records.page(connection, owner_id='one', bank_database=None, before_session_id=0)
    assert exhausted['sessions'] == []
    assert len(exhausted['paths']) == 50


def test_history_route_validates_limits_and_requires_login(tmp_path):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.mobile_learning_api import create_mobile_learning_router
    owner = {'value': None}
    def signed_in():
        if owner['value'] is None:
            raise HTTPException(401, 'Login required')
        return owner['value']
    database = tmp_path / 'history.sqlite3'
    with sqlite3.connect(database) as connection:
        connection.executescript('''CREATE TABLE problem_submissions(id INTEGER,owner_id TEXT);
            CREATE TABLE tutor_sessions(id INTEGER,submission_id INTEGER);
            CREATE TABLE learning_paths(id INTEGER,source_session_id INTEGER);''')
    app = FastAPI()
    app.include_router(create_mobile_learning_router(database, signed_in, bank_database=None))
    with TestClient(app) as client:
        assert client.get('/mobile/learning-records').status_code == 401
        owner['value'] = 'one'
        result = client.get('/mobile/learning-records')
        assert result.status_code == 200, result.text
        assert result.json() == {'sessions': [], 'paths': [], 'next_session_id': None, 'next_path_id': None}
        assert client.get('/mobile/learning-records?limit=0').status_code == 422
        assert client.get('/mobile/learning-records?before_session_id=-1').status_code == 422

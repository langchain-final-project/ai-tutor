"""History pagination is read-only, complete, and restricted to the signed-in owner."""
import sqlite3
import json
import pytest
from app.db import mobile_learning_records as records
from app.db import tutor_sessions
from app.db.solution_records import solution_connection
from test_tutor_api import problem, start, tutor, turn


@pytest.mark.parametrize('visual', [False, True])
@pytest.mark.parametrize('accepted', [False, True])
def test_rechecked_type_rebinds_detail_and_history_without_rewriting_saved_work(tutor, visual, accepted):
    from app.db.type_matches import save_type_match
    from app.tutor.visual_classification import POLICY, _reference
    database, _, client, _, owner = tutor
    session = start(client, problem(client))
    selected = {'source_topic_code': '7103048', 'source_topic_name': '괄호가 있는 일차방정식의 풀이'}
    with solution_connection(database, write=True) as connection:
        row = connection.execute('SELECT input_version_id,problem_json FROM tutor_sessions WHERE id=?', (session['id'],)).fetchone()
        value = json.loads(row[1])
        value['type_match'] = {'method': 'retrieval', 'status': 'candidates', 'selected_type': None}
        if visual:
            value['geometry_image'] = {'question_id': 'original-figure', 'sha256': 'a' * 64}
        # Model an older frozen session without disabling the immutability trigger.
        legacy = connection.execute('''INSERT INTO tutor_sessions
            (submission_id,input_version_id,subject,target_text,target_sha256,problem_json,state_json)
            SELECT submission_id,input_version_id,subject,target_text,?, ?,state_json
            FROM tutor_sessions WHERE id=?''', ('legacy-type-review', json.dumps(value), session['id'])).lastrowid
        session = {**session, 'id': legacy}
        reviewed = (_reference(value, 'agreed', selected=selected) if visual else {
            'method': 'confirmed_problem_rule', 'status': 'classified', 'selected_type': selected,
            'type_review_policy_version': POLICY if accepted else 'old-policy',
        })
        if visual and not accepted:
            reviewed['crosscheck']['policy_version'] = 'old-policy'
        save_type_match(connection, {'id': row[0], 'version_number': value['input_version_number'],
                                    'content_text': value['source_text']}, reviewed)
        before = connection.execute('SELECT problem_json,state_json,revision FROM tutor_sessions WHERE id=?', (session['id'],)).fetchone()
    detail = client.get(f"/tutor-sessions/{session['id']}").json()
    page = client.get('/mobile/learning-records?view=summary').json()
    summary = next(s for s in page['sessions'] if s['id'] == session['id'])
    assert detail['type_match'].get('selected_type') == (selected if accepted else None)
    assert summary['type_match'] == detail['type_match']
    with solution_connection(database) as connection:
        assert connection.execute('SELECT problem_json,state_json,revision FROM tutor_sessions WHERE id=?', (session['id'],)).fetchone() == before
        assert connection.execute('SELECT COUNT(*) FROM tutor_turns WHERE session_id=?', (session['id'],)).fetchone()[0] == 0


def test_pages_are_complete_owned_and_read_only(monkeypatch):
    connection = sqlite3.connect(':memory:')
    connection.executescript('''CREATE TABLE problem_submissions(id INTEGER,owner_id TEXT);
        CREATE TABLE tutor_sessions(id INTEGER,submission_id INTEGER);
        CREATE TABLE learning_paths(id INTEGER,source_session_id INTEGER);
        INSERT INTO problem_submissions VALUES(1,'one'),(2,'two');''')
    connection.executemany('INSERT INTO tutor_sessions VALUES (?,?)', [(id, 1 if id <= 130 else 2) for id in range(1, 151)])
    connection.executemany('INSERT INTO learning_paths VALUES (?,?)', [(id, id) for id in range(1, 151)])
    monkeypatch.setattr(records, '_snapshots', lambda c, owner, bank, sessions, paths, *, view: (
        [{'id': key, 'owner': owner} for key in sessions], [{'id': key} for key in paths]))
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


def test_fifty_sessions_match_individual_snapshots_without_per_row_sql(tutor):
    database, _, client, _, owner = tutor
    first = start(client, problem(client))
    endpoint = f"/tutor-sessions/{first['id']}/turns"
    assert client.post(endpoint, json=turn()).status_code == 200
    with solution_connection(database, write=True) as connection:
        # One source with many distinct session keys makes the query budget
        # independent of the amount of test setup and the number of devices.
        connection.executemany('''INSERT INTO tutor_sessions
            (submission_id,input_version_id,subject,target_text,target_sha256,problem_json,state_json)
            SELECT submission_id,input_version_id,subject,target_text,?,problem_json,state_json
            FROM tutor_sessions WHERE id=?''', [(f'key-{n}', first['id']) for n in range(49)])
        latest = connection.execute('SELECT MAX(id) FROM tutor_sessions').fetchone()[0]
        tutor_sessions.reserve(connection, owner_id=owner, session_id=latest, request=turn('awaiting-01'))
    with solution_connection(database) as connection:
        reads = []
        connection.set_trace_callback(reads.append)
        page = records.page(connection, owner_id=owner, bank_database=None)
        assert len(page['sessions']) == 50 and len(reads) == 4
        assert page['sessions'][0]['pending_request']['request_id'] == 'awaiting-01'
        assert len(page['sessions'][-1]['events']) == 1
        reads.clear()
        assert page['sessions'] == [tutor_sessions.snapshot(connection, owner_id=owner, session_id=s['id'])
                                     for s in page['sessions']]
        assert len(reads) == 150
        with pytest.raises(LookupError):
            records.TutorSessionPage(connection, 'other', [first['id']])


def test_photo_counts_include_whole_photo_and_only_matching_subquestion(tutor):
    database, _, client, _, owner = tutor
    first = start(client, problem(client))
    with solution_connection(database, write=True) as connection:
        value = tutor_sessions.saved_problem(connection, owner_id=owner, session_id=first['id'])
        value.update(input_kind='photo', target_choice_id='subquestion-1')
        photo = connection.execute('''INSERT INTO tutor_sessions
            (submission_id,input_version_id,subject,target_text,target_sha256,problem_json,state_json)
            SELECT submission_id,input_version_id,subject,target_text,'photo',?,state_json
            FROM tutor_sessions WHERE id=?''', (json.dumps(value), first['id'])).lastrowid
        connection.executemany('''INSERT INTO problem_photo_help
            (submission_id,revision_key,input_version_number,target_choice_id,mode,lease_token,lease_expires_at,message)
            VALUES (?,?,?,?,?,'held',0,'help')''', [
            (first['submission_id'], 'a', 0, '', 'hint')
        ] + [
            (first['submission_id'], 'b' * 64 + suffix, 1, choice, 'explain')
            for suffix, choice in [('one', 'subquestion-1'), ('two', 'subquestion-1'), ('three', 'subquestion-2')]
        ])
        expected = tutor_sessions.snapshot(connection, owner_id=owner, session_id=photo)
        actual = records.page(connection, owner_id=owner, bank_database=None, limit=1)['sessions']
        assert actual == [expected]
        assert expected['state']['photo_hint_count'] == expected['state']['photo_explanations_viewed'] == 1


def test_lightweight_views_preserve_public_status_and_skip_unused_turns(tutor):
    database, _, client, _, owner = tutor
    first = start(client, problem(client))
    assert client.post(f"/tutor-sessions/{first['id']}/turns", json=turn()).status_code == 200
    with solution_connection(database) as connection:
        def read(mode):
            return records.page(connection, owner_id=owner, bank_database=None, view=mode)['sessions'][0]
        full, summary = read('full'), read('summary')
        reads = []
        connection.set_trace_callback(reads.append)
        home = read('home')
        assert not any('FROM tutor_turns' in sql for sql in reads)
        assert home['events'] == []
        assert summary['tutoring_status'] == full['tutoring_status']
        assert summary['events'][0]['steps'] == full['events'][0]['steps']
        assert summary['events'][0]['response']['action'] == full['events'][0]['response']['action']
        for item in [home, summary]:
            assert 'pending_request' not in item and 'last_notebook' not in item['state']
            assert item['target_text'] == full['target_text']
            assert item['can_submit'] == full['can_submit']
            assert len(json.dumps(item)) < len(json.dumps(full))


def test_review_retains_calculation_roles_without_exposing_the_verifier_trace(tutor, monkeypatch):
    from app.tutor.session_service import run_turn
    _, _, client, runner, _ = tutor

    class NoModel:
        def generate(self, *args, **kwargs):
            pytest.fail('검증이 가능한 풀이에 모델 요청이 들어왔습니다.')

    def evaluate(_, problem, state, events, request):
        return run_turn(problem, state, events, request, model_client=NoModel())

    monkeypatch.setattr(type(runner), '__call__', evaluate)
    session = start(client, problem(client))
    url = f"/tutor-sessions/{session['id']}"
    lines = ['2x+4=3x-3', 'x=7', '4+3=7']
    submitted = {**turn(intent='submit'), 'student_text': '',
                 'steps': [{'id': f's{i}', 'text': text} for i, text in enumerate(lines, 1)]}
    assert client.post(url + '/turns', json=submitted).status_code == 200
    detail = client.get(url).json()
    verification = detail['events'][0]['response']['verification']
    assert verification['judgement'] == 'correct'
    assert verification['steps'][-1]['auxiliary'] is True
    home = client.get('/mobile/learning-records?view=home').json()['sessions'][0]
    assert home['state']['learning_status'] == 'solved_without_recorded_help'
    assert home['events'] == []
    summary = client.get('/mobile/learning-records?view=summary').json()['sessions'][0]
    assert summary['events'][0]['verified_complete'] is True
    rows = summary['events'][0]['response']['verification']['steps']
    assert len(rows) == 1 and rows[0]['step_id'] == 's3' and rows[0]['auxiliary'] is True
    assert 'reason_code' not in rows[0]
    assert client.get('/mobile/learning-records?view=other').status_code == 422

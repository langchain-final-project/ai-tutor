"""PostgreSQL persistence integration tests against an explicitly isolated DB.

Set DIDGO_TEST_POSTGRES_URL to a localhost database named didgo_neon_test*.
These tests never accept a Neon/production URL and never invoke an AI model.
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from io import BytesIO
import os
import runpy
import sqlite3

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
import pytest
from PIL import Image
from sqlalchemy import update
from sqlalchemy.engine import make_url

from app.db.auth import users
from app.db.neon_migration import migrate, TABLES
from app.db.student_store import record_connection, connect_postgres, translate_sql
from app.db.submissions import create_photo_submission, get_uploaded_photo
from app.student_api import create_student_app
from migrations.student_postgres import prepare


ROOT = Path(__file__).resolve().parents[2]
STUDENT = runpy.run_path(str(Path(__file__).with_name('test_student_api.py')))
TUTOR = runpy.run_path(str(Path(__file__).with_name('test_tutor_api.py')))
OCR = runpy.run_path(str(Path(__file__).with_name('test_ocr_job_api.py')))


def test_parameter_translation_preserves_literals_and_nullable_filters():
    translated = translate_sql("SELECT '?', ? WHERE (? IS NULL OR name=?) AND note LIKE '%x%'", parameters=True)
    assert translated == "SELECT '?', %s WHERE (CAST(%s AS TEXT) IS NULL OR name=%s) AND note LIKE '%%x%%'"
    assert '#>>' in translate_sql("SELECT json_extract(problem_json,'$.target.choice')")


@pytest.fixture
def postgres():
    url = os.getenv('DIDGO_TEST_POSTGRES_URL')
    if not url:
        pytest.skip('DIDGO_TEST_POSTGRES_URL is not configured')
    parsed = make_url(url)
    if parsed.host not in {'127.0.0.1', 'localhost'} or not parsed.database.startswith('didgo_neon_test'):
        pytest.fail('Only an isolated localhost didgo_neon_test* database is allowed')
    prepare(url)
    with connect_postgres(url) as connection:
        connection.execute(sql.SQL('TRUNCATE {} RESTART IDENTITY CASCADE').format(
            sql.SQL(',').join(map(sql.Identifier, TABLES))))
    return url


def client_app(database, runner=None):
    return create_student_app(database, pipeline_factory=STUDENT['no_pipeline'], tutor_runner=runner)


def test_migration_preserves_account_session_photo_work_and_inquiry(postgres, tmp_path):
    source = tmp_path / 'student.sqlite3'
    STUDENT['setup'].prepare(source, create_empty=True)
    with TestClient(client_app(source)) as original:
        owner = STUDENT['register_and_login'](original, 'migration@example.com')
        submission = STUDENT['create_problem'](original)
        result, viewed = STUDENT['verify_problem'](original, submission['id'])
        inquiry = original.post('/me/inquiries', json={'category': 'account', 'title': 'Question', 'body': 'Help'})
        assert inquiry.status_code == 201
        cookies = dict(original.cookies)
    picture = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(picture, format='PNG')
    with record_connection(source, write=True) as connection:
        photo = create_photo_submission(connection, owner_id=owner, original_filename='migration.png',
                                        mime_type='image/png', image_content=picture.getvalue())
    preview = migrate(source, postgres)
    assert preview['action'] == 'preview'
    imported = migrate(source, postgres, apply=True, bank_seed=ROOT / 'data/problem_bank/problem_bank.seed.sqlite3')
    assert imported['counts']['student_work_versions'] == 1
    assert migrate(source, postgres, apply=True)['action'] == 'already_imported'
    with record_connection(postgres) as connection:
        assert get_uploaded_photo(connection, submission_id=photo['submission_id'], owner_id=owner)['image_content'] == picture.getvalue()
    with TestClient(client_app(postgres)) as restored:
        restored.cookies.update(cookies)
        assert restored.get('/me').json()['user_id'] == owner
        assert restored.get(f"/submissions/{submission['id']}/verification").json() == result
        assert restored.get(f"/submissions/{submission['id']}/feedback/history").json() == [viewed]
        assert restored.get('/me/inquiries').json()['items'][0]['inquiry_id'] == inquiry.json()['inquiry_id']
        assert restored.post('/auth/logout').status_code == 204
        assert restored.post('/auth/login', json={'email': 'migration@example.com', 'password': STUDENT['PASSWORD']}).status_code == 200
        later = STUDENT['create_problem'](restored)
        assert later['id'] > submission['id']


def test_postgres_ownership_version_races_and_immutable_work(postgres):
    app = client_app(postgres)
    with TestClient(app) as first:
        STUDENT['register_and_login'](first, 'first@example.com')
        submission = STUDENT['create_problem'](first)
        body = {'expected_problem_version_number': 1, 'expected_work_version_number': 0,
                'steps': [{'id': 's1', 'text': 'x=6', 'state': 'active'}]}
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: first.put(f"/submissions/{submission['id']}/work", json=body).status_code, range(2)))
        assert sorted(responses) == [201, 409]
        with TestClient(app) as other:
            STUDENT['register_and_login'](other, 'other@example.com')
            assert other.get(f"/submissions/{submission['id']}").status_code == 404
            assert other.get('/submissions').json() == []
        with pytest.raises(sqlite3.IntegrityError):
            with record_connection(postgres, write=True) as connection:
                connection.execute("UPDATE student_work_versions SET steps_json='[]'")


def test_postgres_tutor_retry_restores_saved_response(postgres):
    runner = TUTOR['Runner']()
    with TestClient(client_app(postgres, runner)) as client:
        TUTOR['login'](client)
        submission_id = TUTOR['problem'](client)
        session = TUTOR['start'](client, submission_id)
        path = f"/tutor-sessions/{session['id']}/turns"
        response = client.post(path, json=TUTOR['turn']())
        assert response.status_code == 200, response.text
        repeated = client.post(path, json=TUTOR['turn']())
        assert repeated.status_code == 200, repeated.text
        assert response.json() == repeated.json()
        assert len(runner.calls) == 1
        cookies = dict(client.cookies)
    with TestClient(client_app(postgres, runner)) as restarted:
        restarted.cookies.update(cookies)
        saved = restarted.get(f"/tutor-sessions/{session['id']}")
        assert saved.status_code == 200, saved.text
        assert len(saved.json()['events']) == 1


def test_postgres_inquiry_reply_and_admin_role(postgres):
    app = client_app(postgres)
    with TestClient(app) as student:
        STUDENT['register_and_login'](student, 'student@example.com')
        inquiry = student.post('/me/inquiries', json={'category': 'account', 'title': 'Question', 'body': 'Help'}).json()
        assert student.get('/admin/session').status_code == 403
        with TestClient(app) as manager:
            administrator = STUDENT['register_and_login'](manager, 'manager@example.com')
            with app.state.auth_engine.begin() as connection:
                connection.execute(update(users).where(users.c.id == administrator).values(role='admin'))
            assert manager.get('/admin/session').status_code == 204
            path = f"/admin/inquiries/{inquiry['inquiry_id']}/replies"
            body = {'request_id': 'reply-once', 'body': 'Answer'}
            first = manager.post(path, json=body)
            assert first.status_code == 201, first.text
            assert manager.post(path, json=body).json() == first.json()
        detail = student.get(f"/me/inquiries/{inquiry['inquiry_id']}")
        assert detail.status_code == 200
        assert detail.json()['status'] == 'answered'


def test_postgres_photo_ocr_job_events_and_input_confirmation(postgres, monkeypatch):
    from app import submission_api
    monkeypatch.setattr(submission_api, 'check_photo_quality', lambda _image: {
        'policy_version': 'test', 'status': 'no_warning', 'retake_required': False, 'warnings': []})
    app = create_student_app(postgres, pipeline_factory=OCR['FixturePipeline'])
    with TestClient(app) as client:
        owner = STUDENT['register_and_login'](client, 'photo@example.com')
        response = client.post('/submissions/photo', files={'files': ('math.png', OCR['image_bytes'](), 'image/png')})
        assert response.status_code == 201, response.text
        submission_id = response.json()['id']
        response = client.post(f'/submissions/{submission_id}/ocr')
        assert response.status_code == 202, response.text
        job_id = response.json()['id']
        OCR['drain'](app)
        job = client.get(f'/ocr-jobs/{job_id}')
        assert job.status_code == 200, job.text
        assert job.json()['status'] == 'completed', job.text
        # Progress readers must not queue behind an unrelated student write.
        with ThreadPoolExecutor(max_workers=1) as executor:
            with record_connection(postgres, write=True):
                future = executor.submit(app.state.ocr_jobs.read_events, job_id, owner)
                saved, events = future.result(timeout=3)
        assert saved["status"] == events[-1]["event_type"] == "completed"
        record = client.get(f'/submissions/{submission_id}')
        assert record.json()['latest_input']['content_text'] == '3x = 9'
        result = client.post(f'/submissions/{submission_id}/confirm', json={
            'content_text': '3x = 9', 'expected_version_number': 1})
        assert result.status_code == 200, result.text
        assert 'storage_order' not in job.json()


def test_postgres_problem_bank_keeps_type_catalog_and_reviewed_practice(postgres):
    from app.tutor.learning_catalog import load_catalog, type_options
    seed = ROOT / 'data/problem_bank/problem_bank.seed.sqlite3'
    assert type_options(postgres) == type_options(seed)
    for grade in (1, 2, 3):
        for semester in (1, 2):
            filters = {'grade': grade, 'semester': semester}
            assert type_options(postgres, **filters) == type_options(seed, **filters)
    with connect_postgres(postgres) as connection:
        with sqlite3.connect(seed.as_uri() + '?mode=ro', uri=True) as source:
            ids = [r[0] for r in source.execute('SELECT question_id FROM benchmark_items')]
        for question_id in ids:
            connection.execute('INSERT INTO public.benchmark_exclusions(question_id) VALUES(%s) ON CONFLICT DO NOTHING', (question_id,))
    expected, expected_error = load_catalog(seed)
    actual, actual_error = load_catalog(postgres)
    assert actual_error == expected_error
    assert actual == expected


@pytest.mark.parametrize(('question', 'wrong', 'right'), (
    ('$x=-3$일 때, $2x+5$의 값을 구하여라.', ('2*3+5',), ('2*(-3)+5=-1',)),
    ('연립방정식 x+y=11; x-y=3을 가감법으로 풀어라.', ('2x=15',), ('2x=14', 'x=7', 'y=4')),
    ('두 점 (2,5), (5,-4)를 지나는 직선을 그래프로 하는 일차함수의 식을 구하여라.',
     ('m=3',), ('m=(-4-5)/(5-2)', '3x+y=11', 'y=-3x+11')),
))
def test_new_main_tutor_types_save_and_continue_learning_on_postgres(postgres, question, wrong, right):
    learning = runpy.run_path(str(Path(__file__).with_name('test_learning_paths.py')))
    app = create_student_app(postgres, pipeline_factory=learning['no_pipeline'], tutor_runner=learning['runner'])
    with TestClient(app) as client:
        learning['login'](client)
        source = learning['new_tutor'](client, question)
        mistaken, _ = learning['turn'](client, source['id'], lines=wrong)
        assert mistaken['events'][-1]['response']['verification']['judgement'] == 'incorrect'
        solved, _ = learning['turn'](client, source['id'], lines=right)
        assert solved['state']['solved']
        path = learning['next_activity'](client, learning['start'](client, source))
        assert path['phase'] == 'practice' and path['active_session_id'] is not None
        assert client.get(f"/learning-paths/{path['id']}").status_code == 200


def test_failed_import_rolls_back_records_and_trigger_changes(postgres, tmp_path):
    source = tmp_path / 'source.sqlite3'
    STUDENT['setup'].prepare(source, create_empty=True)
    with TestClient(client_app(source)) as client:
        STUDENT['register_and_login'](client, 'rollback@example.com')
        STUDENT['create_problem'](client)
    invalid_bank = tmp_path / 'invalid-bank.sqlite3'
    with sqlite3.connect(invalid_bank) as connection:
        connection.execute('CREATE TABLE benchmark_items(question_id TEXT)')
        connection.execute("INSERT INTO benchmark_items VALUES('missing-question-for-rollback-test')")
    with pytest.raises(psycopg.IntegrityError):
        migrate(source, postgres, apply=True, bank_seed=invalid_bank)
    with connect_postgres(postgres) as connection:
        assert connection.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0
        assert connection.execute('SELECT COUNT(*) FROM problem_submissions').fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='didgo_app' AND NOT t.tgisinternal AND t.tgenabled='D'").fetchone()[0] == 0
    assert migrate(source, postgres, apply=True)['action'] == 'imported_and_verified'


def test_r2_photo_upload_restart_access_control_ocr_and_failure(postgres, monkeypatch):
    from contextlib import contextmanager
    from app import submission_api
    from app.student_photo_r2 import R2PhotoStore

    store = R2PhotoStore('https://' + 'a' * 32 + '.r2.cloudflarestorage.com', 'test-photos', 'key', 'secret')
    objects, reads = {}, []
    offline = False

    class Client:
        def put_object(self, **kwargs):
            if offline:
                raise RuntimeError('storage offline')
            objects[kwargs['Key']] = kwargs['Body']

        def get_object(self, **kwargs):
            reads.append(kwargs['Key'])
            content = objects[kwargs['Key']]
            return {'Body': BytesIO(content), 'ContentLength': len(content)}

    @contextmanager
    def client(_self):
        yield Client()

    monkeypatch.setattr(R2PhotoStore, 'client', client)
    monkeypatch.setattr(R2PhotoStore, 'from_env', classmethod(lambda _cls: store))
    monkeypatch.setattr(submission_api, 'check_photo_quality', lambda _image: {
        'policy_version': 'test', 'status': 'no_warning', 'retake_required': False, 'warnings': []})
    app = create_student_app(postgres, pipeline_factory=OCR['FixturePipeline'])
    content = OCR['image_bytes']()
    with TestClient(app) as first:
        STUDENT['register_and_login'](first, 'r2@example.com')
        response = first.post('/submissions/photo', files={'files': ('math.png', content, 'image/png')})
        assert response.status_code == 201, response.text
        ident = response.json()['id']
        base = f'/submissions/{ident}'
        assert 'r2_key' not in response.text
        cookies = dict(first.cookies)
        with connect_postgres(postgres) as connection:
            row = connection.execute('SELECT image_content,r2_key,r2_byte_count FROM uploaded_problems').fetchone()
            assert row[0] is None and row[1] in objects and row[2] == len(content)
        assert first.get(base + '/photo').content == content
        assert first.get(base + '/photo?corrected=true').status_code == 200
        with TestClient(create_student_app(postgres, pipeline_factory=OCR['FixturePipeline'])) as second:
            STUDENT['register_and_login'](second, 'other-r2@example.com')
            count = len(reads)
            assert second.get(base + '/photo').status_code == 404
            assert len(reads) == count
        response = first.post(base + '/ocr', json={'region': {
            'coordinate_space': 'exif_transposed', 'image_size': [8, 8], 'bbox': [0, 0, 8, 8]}})
        assert response.status_code == 202, response.text
        job_id = response.json()['id']
        OCR['drain'](app)
        assert first.get(f'/ocr-jobs/{job_id}').json()['status'] == 'completed'
        offline = True
        response = first.post('/submissions/photo', files={'files': ('math.png', content, 'image/png')})
        assert response.status_code == 503
        with connect_postgres(postgres) as connection:
            assert connection.execute('SELECT COUNT(*) FROM problem_submissions').fetchone()[0] == 1
        offline = False
    with TestClient(create_student_app(postgres, pipeline_factory=OCR['FixturePipeline'])) as restarted:
        restarted.cookies.update(cookies)
        assert restarted.get(base + '/photo').content == content
        key = next(iter(objects))
        objects[key] = b'corrupted'
        assert restarted.get(base + '/photo').status_code == 503

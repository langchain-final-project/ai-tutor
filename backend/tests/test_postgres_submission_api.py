# 메모리 SQLite와 모의 S3·모델을 이용한 API 저장 연동 검증
# PostgreSQL 행 잠금·실제 Neon 및 R2 권한·GPU 성능은 검증 범위에서 제외

from contextlib import contextmanager
from io import BytesIO
import re
from types import SimpleNamespace
import time

from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from app.auth import SESSION_COOKIE, token_digest
from app.ocr_jobs import OCRJobManager
from app.postgres_ocr_jobs import PostgresOCRJobManager
from app.postgres_submission_api import create_postgres_submission_app
from app.tutor.unit_type_matcher import AUTOMATIC_POLICY_VERSION, VERSION


class MemoryConnection:
    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

    def __init__(self, connection):
        self.connection = connection

    def in_transaction(self):
        return self.connection.in_transaction()

    def execute(self, statement, parameters=None):
        if isinstance(statement, TextClause):
            # PostgreSQL과 다른 SQLite 문법만 변환
            sql = re.sub(r"\s+FOR UPDATE(?: OF j)?\s*$", "", str(statement))
            # SQLite 외래 키는 연결된 테이블이 속한 DB 안에서 참조
            sql = sql.replace('REFERENCES didgo_app.', 'REFERENCES ')
            statement = text(sql)
        return self.connection.execute(statement, parameters if parameters is not None else {})


class MemoryEngine:
    dialect = SimpleNamespace(name="postgresql")

    def __init__(self, engine):
        self.engine = engine

    @contextmanager
    def begin(self):
        with self.engine.begin() as connection:
            yield MemoryConnection(connection)

    @contextmanager
    def connect(self):
        with self.engine.connect() as connection:
            yield MemoryConnection(connection)


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.reads = 0

    def put_object(self, **request):
        self.objects[(request["Bucket"], request["Key"])] = request["Body"]
        return {"ETag": '"offline"'}

    def get_object(self, *, Bucket, Key):
        self.reads += 1
        content = self.objects[(Bucket, Key)]
        return {"Body": BytesIO(content), "ContentLength": len(content)}

    def close(self):
        pass


class FakePipeline:
    def stream(self, image):
        yield {"type": "stage", "stage": "reading"}
        yield {"type": "delta", "text": "Find x"}
        yield {"type": "result", "result": {
            "status": "needs_review", "text": "Find x if x + 2 = 5.",
        }}


class ImmediateExecutor:
    def submit(self, function, *args):
        function(*args)

    def shutdown(self, **_kwargs):
        pass


class ImmediateManager(PostgresOCRJobManager):
    def start(self):
        self.executor = ImmediateExecutor()


@pytest.fixture
def environment(monkeypatch):
    memory = create_engine(
        "sqlite://", poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    with memory.begin() as connection:
        statements = [
            "ATTACH DATABASE ':memory:' AS didgo_app",
            "CREATE TABLE users(id TEXT PRIMARY KEY, role TEXT)",
            "CREATE TABLE auth_sessions(token_hash TEXT PRIMARY KEY, user_id TEXT, expires_at INTEGER)",
            """CREATE TABLE didgo_app.uploaded_problems(
                id INTEGER PRIMARY KEY, original_filename TEXT, mime_type TEXT,
                image_sha256 TEXT, image_content BLOB, r2_bucket TEXT, r2_key TEXT,
                r2_byte_count INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(r2_bucket,r2_key))""",
            """CREATE TABLE didgo_app.problem_submissions(
                id INTEGER PRIMARY KEY, owner_id TEXT, input_kind TEXT,
                uploaded_problem_id INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE didgo_app.problem_ocr_results(
                id INTEGER PRIMARY KEY, uploaded_problem_id INTEGER,
                model_name TEXT, model_version TEXT, pipeline_version TEXT,
                status TEXT, ocr_text TEXT, raw_response_json TEXT,
                error_message TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE didgo_app.problem_input_versions(
                id INTEGER PRIMARY KEY, submission_id INTEGER, version_number INTEGER,
                source_ocr_result_id INTEGER, origin TEXT, content_text TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP, confirmed_at TEXT,
                UNIQUE(submission_id,version_number))""",
            """CREATE TABLE didgo_app.problem_ocr_jobs(
                storage_order INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE,
                submission_id INTEGER, status TEXT DEFAULT 'queued', ocr_result_id INTEGER,
                error_message TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                started_at TEXT, finished_at TEXT, selected_region_json TEXT)""",
            "CREATE UNIQUE INDEX didgo_app.active_job ON problem_ocr_jobs(submission_id) WHERE status IN ('queued','running')",
            """CREATE TABLE didgo_app.problem_ocr_job_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, event_type TEXT,
                payload_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE didgo_app.problem_input_type_matches(
                id INTEGER PRIMARY KEY, input_version_id INTEGER, scope_key TEXT,
                input_sha256 TEXT, result_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
            "INSERT INTO users VALUES('owner-a','student'),('admin-a','admin')",
        ]
        for statement in statements:
            connection.exec_driver_sql(statement)
        for user, token in (("owner-a", "student-session"), ("admin-a", "admin-session")):
            connection.execute(text("INSERT INTO auth_sessions VALUES(:hash,:user,:expires)"), {
                "hash": token_digest(token), "user": user, "expires": int(time.time()) + 3600,
            })

    s3 = FakeS3()
    monkeypatch.setattr("app.r2_storage.create_r2_client", lambda: (s3, "offline-bucket"))
    monkeypatch.setattr("app.cloud_photos.create_r2_client", lambda: (s3, "offline-bucket"))
    quality = {"policy_version": "offline", "status": "no_warning", "warnings": []}
    monkeypatch.setattr("app.postgres_submission_api.check_photo_quality", lambda _: dict(quality))
    monkeypatch.setattr("app.postgres_classification.get_unit_matcher", lambda _: SimpleNamespace(data_version="offline-bank"))
    predictions = []

    def classify(_matcher, content, **_kwargs):
        predictions.append(content)
        return {
            "classifier_version": VERSION, "data_version": "offline-bank",
            "selection_policy_version": AUTOMATIC_POLICY_VERSION,
            "purpose": "tutoring_reference", "status": "classified", "method": "retrieval",
            "scope": {"grade": 1, "semester": 1, "unit_code": "03", "unit_name": "test unit"},
            "bank_question_count": 1, "bank_type_count": 1,
            "selected_type": {"source_topic_code": "test", "source_topic_name": "test type"},
            "matched_question_id": None, "is_provisional": False, "candidates": [], "reasons": [],
        }

    monkeypatch.setattr("app.postgres_classification.classify_for_tutoring", classify)
    engine = MemoryEngine(memory)
    output = BytesIO()
    Image.new("RGB", (64, 48), "white").save(output, format="PNG")

    def make_app(owner="owner-a", *, cookie=False):
        return create_postgres_submission_app(
            engine, dev_token=None if cookie else "offline-token",
            owner_id=None if cookie else owner, pipeline_factory=FakePipeline,
            manager_factory=ImmediateManager,
        )

    with TestClient(make_app(), headers={"Authorization": "Bearer offline-token"}) as client:
        yield SimpleNamespace(
            client=client, engine=engine, raw_engine=memory, s3=s3,
            content=output.getvalue(), make_app=make_app, predictions=predictions,
        )
    memory.dispose()


def upload(environment):
    response = environment.client.post(
        "/submissions/photo", files={"files": ("test.png", environment.content, "image/png")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def recognize(environment, submission_id):
    response = environment.client.post(f"/submissions/{submission_id}/ocr", json={"region": {
        "coordinate_space": "exif_transposed", "image_size": [64, 48], "bbox": [8, 8, 48, 40],
    }})
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    job = environment.client.get(f"/ocr-jobs/{job_id}")
    assert job.json()["status"] == "completed", job.text
    return job_id


def test_upload_ocr_edit_confirm_and_classification(environment):
    e = environment
    sid = upload(e)
    current = e.client.get(f"/submissions/{sid}").json()
    assert current["review_status"] == "awaiting_input"
    assert current["training_collection_available"] is False
    assert e.client.get(f"/submissions/{sid}/package").status_code == 409
    assert e.client.get(f"/submissions/{sid}/photo").content == e.content
    with e.raw_engine.connect() as connection:
        row = connection.execute(text("SELECT * FROM didgo_app.uploaded_problems")).mappings().one()
        assert row["image_content"] is None and row["r2_bucket"] == "offline-bucket"
        candidate = connection.execute(text('SELECT submission_id, classification_status FROM didgo_app.problem_bank_candidates')).one()
        assert tuple(candidate) == (sid, 'unclassified')

    job_id = recognize(e, sid)
    original = e.client.get(f"/submissions/{sid}").json()
    assert original["latest_input"]["content_text"] == "Find x if x + 2 = 5."
    assert original["review_status"] == "needs_review"
    assert original["selected_region"]["bbox"] == [8, 8, 48, 40]
    selected = e.client.get(f"/submissions/{sid}/photo?selected=true&corrected=true")
    with Image.open(BytesIO(selected.content)) as image:
        assert image.size == (40, 32)
    archive = e.client.get(f"/submissions/{sid}/package")
    assert archive.status_code == 200 and archive.content.startswith(b"PK")
    assert archive.headers["cache-control"] == "no-store"
    stream = e.client.get(f"/ocr-jobs/{job_id}/events")
    assert stream.status_code == 200 and "event: completed" in stream.text

    body = {"content_text": "Find x if x + 2 = 6.", "expected_version_number": 1}
    edited = e.client.patch(f"/submissions/{sid}/input", json=body)
    assert edited.status_code == 200, edited.text
    assert edited.json()["latest_input"]["version_number"] == 2
    assert edited.json()["latest_input"]["confirmed_at"] is None
    assert e.client.patch(f"/submissions/{sid}/input", json=body).status_code == 409
    body["expected_version_number"] = 2
    confirmed = e.client.post(f"/submissions/{sid}/confirm", json=body)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["review_status"] == "confirmed"
    assert confirmed.json()["type_match"]["input_version_number"] == 2
    with e.raw_engine.connect() as connection:
        assert connection.scalar(text('SELECT classification_status FROM didgo_app.problem_bank_candidates')) == 'unclassified'
    assert e.client.post(f"/submissions/{sid}/confirm", json=body).status_code == 200
    assert e.predictions == [body["content_text"]]
    versions = e.client.get(f"/submissions/{sid}/input/history").json()
    assert [v["version_number"] for v in versions] == [1, 2]
    assert versions[0]["content_text"] == original["latest_input"]["content_text"]
    assert versions[0]["confirmed_at"] is None
    attempts = e.client.get(f"/submissions/{sid}/ocr/history").json()
    assert attempts[0]["ocr_text"] == original["latest_input"]["content_text"]
    assert "attempt_response" in attempts[0]["raw_response"]


def test_candidate_registration_failure_rolls_back_postgres_submission(environment):
    e = environment
    with e.raw_engine.begin() as connection:
        connection.exec_driver_sql('''CREATE TRIGGER didgo_app.reject_candidate
            BEFORE INSERT ON problem_bank_candidates
            BEGIN SELECT RAISE(ABORT, 'candidate unavailable'); END''')
    response = e.client.post('/submissions/photo', files={'files': ('new.png', e.content, 'image/png')})
    assert response.status_code == 503, response.text
    with e.raw_engine.connect() as connection:
        for table in ('problem_submissions', 'uploaded_problems', 'problem_bank_candidates'):
            assert connection.scalar(text(f'SELECT COUNT(*) FROM didgo_app.{table}')) == 0


def test_authentication_and_owner_guards(environment):
    e = environment
    sid = upload(e)
    reads = e.s3.reads
    assert e.client.get(f"/submissions/{sid}", headers={"Authorization": "Bearer wrong"}).status_code == 401
    with TestClient(e.make_app("other-owner"), headers={"Authorization": "Bearer offline-token"}) as other:
        for suffix in ("", "/photo", "/input/history", "/ocr/history"):
            assert other.get(f"/submissions/{sid}{suffix}").status_code == 404
        assert other.patch(f"/submissions/{sid}/input", json={
            "content_text": "intrusion", "expected_version_number": 1,
        }).status_code == 404
    assert e.s3.reads == reads
    with TestClient(e.make_app(cookie=True)) as real_session:
        assert real_session.get(f"/submissions/{sid}").status_code == 401
        real_session.cookies.set(SESSION_COOKIE, "admin-session")
        assert real_session.get(f"/submissions/{sid}").status_code == 403
        real_session.cookies.set(SESSION_COOKIE, "student-session")
        assert real_session.get(f"/submissions/{sid}", headers={"X-Didgo-Expected-User": "owner-b"}).status_code == 401
        assert real_session.get(f"/submissions/{sid}", headers={"X-Didgo-Expected-User": "owner-a"}).status_code == 200
        assert real_session.get(f"/submissions/{sid}").status_code == 200


def test_retake_and_invalid_images_do_not_upload(environment, monkeypatch):
    e = environment
    monkeypatch.setattr("app.postgres_submission_api.check_photo_quality", lambda _: {
        "policy_version": "offline", "status": "warning",
        "warnings": [{"code": "possibly_blurred", "message": "test"}],
    })
    response = e.client.post("/submissions/photo", files={"files": ("test.png", e.content, "image/png")})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "photo_retake_required"
    invalid = e.client.post("/submissions/photo", files={"files": ("invalid.png", b"not an image", "image/png")})
    assert invalid.status_code == 400
    assert not e.s3.objects


def test_storage_errors_are_redacted(environment, monkeypatch):
    def deny(**_request):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "hidden-private-detail"}}, "PutObject")

    monkeypatch.setattr(environment.s3, "put_object", deny)
    response = environment.client.post("/submissions/photo", files={"files": ("test.png", environment.content, "image/png")})
    assert response.status_code == 503
    assert "hidden-private-detail" not in response.text
    assert not environment.s3.objects


def test_stream_database_error_has_reconnect_event(environment, monkeypatch):
    sid = upload(environment)
    jid = recognize(environment, sid)

    def fail(*_args):
        raise SQLAlchemyError("hidden-database-detail")

    monkeypatch.setattr(environment.client.app.state.ocr_jobs, "read_events", fail)
    response = environment.client.get(f"/ocr-jobs/{jid}/events")
    assert response.status_code == 200 and "event: stream_error" in response.text
    assert "hidden-database-detail" not in response.text


def test_invalid_region_and_unknown_fields_are_rejected(environment):
    sid = upload(environment)
    invalid = environment.client.post(f"/submissions/{sid}/ocr", json={"region": {
        "coordinate_space": "exif_transposed", "image_size": [64, 48], "bbox": [0, 0, 65, 49],
    }})
    assert invalid.status_code == 422
    unknown = environment.client.patch(f"/submissions/{sid}/input", json={
        "content_text": "test", "expected_version_number": 1, "owner_id": "spoofed",
    })
    assert unknown.status_code == 422
    assert environment.client.post(f"/submissions/{sid}/type-match", json={"expected_version_number": 1}).status_code == 409


def test_manager_keeps_existing_retry_runner():
    assert PostgresOCRJobManager._run is OCRJobManager._run
    assert PostgresOCRJobManager._read_attempt is OCRJobManager._read_attempt

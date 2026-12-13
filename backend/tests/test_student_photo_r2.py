from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
from io import BytesIO
from threading import Barrier

import pytest

from app.student_photo_r2 import R2PhotoStore, PhotoStorageError, read_photo_bytes


@pytest.fixture
def storage(monkeypatch):
    store = R2PhotoStore('https://' + 'a' * 32 + '.r2.cloudflarestorage.com', 'test-photos', 'key', 'secret')
    objects = {}

    class Client:
        def put_object(self, **kwargs):
            assert kwargs['IfNoneMatch'] == '*'
            objects[kwargs['Key']] = kwargs['Body']

        def get_object(self, **kwargs):
            content = objects[kwargs['Key']]
            return {'Body': BytesIO(content), 'ContentLength': len(content)}

    @contextmanager
    def client(_self):
        yield Client()

    monkeypatch.setattr(R2PhotoStore, 'client', client)
    return store, objects


def test_upload_roundtrip_integrity_and_bucket_isolation(storage):
    store, objects = storage
    content = b'photo bytes'
    photo = {**store.put(content, 'image/png'), 'image_sha256': hashlib.sha256(content).hexdigest()}
    assert store.read(photo) == content
    assert store.put(content, 'image/png')['r2_key'] != photo['r2_key']
    with pytest.raises(PhotoStorageError):
        store.read({**photo, 'r2_bucket': 'another-bucket'})
    objects[photo['r2_key']] = b'wrong bytes'
    with pytest.raises(PhotoStorageError):
        store.read(photo)


def test_r2_http_pool_shared_across_requests_and_rotated_without_closing_inflight(monkeypatch):
    from app import student_photo_r2

    created = []

    class Client:
        closed = False

        def close(self):
            self.closed = True

    class Session:
        def client(self, service, **settings):
            assert service == "s3"
            created.append(Client())
            return created[-1]

    monkeypatch.setattr("boto3.session.Session", Session)
    student_photo_r2._shared_client.cache_clear()
    store = R2PhotoStore("https://r2.invalid", "photos", "access", "original")
    barrier = Barrier(4)

    def read(_):
        # A new store instance is created by read_photo_bytes() on every request.
        with replace(store).client() as client:
            barrier.wait(timeout=5)
            return client

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            clients = list(pool.map(read, range(4)))
        assert len(created) == 1 and all(client is created[0] for client in clients)
        with store.client() as first:
            with replace(store, secret_key="rotated").client() as second:
                assert first is not second
            assert not first.closed
        assert first.closed and not second.closed
    finally:
        student_photo_r2._shared_client.cache_clear()
    assert second.closed


def test_local_photos_are_read_without_cloud_credentials(monkeypatch):
    for suffix in ('ENDPOINT', 'BUCKET', 'ACCESS_KEY_ID', 'SECRET_ACCESS_KEY'):
        monkeypatch.delenv('DIDGO_STUDENT_R2_' + suffix, raising=False)
    assert R2PhotoStore.from_env() is None
    assert read_photo_bytes({'image_content': b'old photo'}) == b'old photo'
    monkeypatch.setenv('DIDGO_STUDENT_R2_BUCKET', 'test-photos')
    with pytest.raises(ValueError):
        R2PhotoStore.from_env()


def test_storage_failures_do_not_expose_secrets(storage, monkeypatch):
    store, _objects = storage
    def fail(_self):
        raise RuntimeError('secret-key-must-not-leak')
    monkeypatch.setattr(R2PhotoStore, 'client', fail)
    with pytest.raises(PhotoStorageError) as error:
        store.put(b'photo', 'image/png')
    assert 'secret-key-must-not-leak' not in str(error.value)


def test_student_entrypoint_import_selects_neon_with_r2_and_local_fallback(monkeypatch):
    import subprocess
    import sys
    import os

    monkeypatch.setenv('NEON_DATABASE_URL', 'postgresql://postgres:test@127.0.0.1:1/didgo_neon_test')
    monkeypatch.setenv('DIDGO_DATABASE', '/local/fallback.sqlite3')
    monkeypatch.setenv('DIDGO_STUDENT_R2_ENDPOINT', 'https://' + 'a' * 32 + '.r2.cloudflarestorage.com')
    monkeypatch.setenv('DIDGO_STUDENT_R2_BUCKET', 'test-photos')
    monkeypatch.setenv('DIDGO_STUDENT_R2_ACCESS_KEY_ID', 'test-key')
    monkeypatch.setenv('DIDGO_STUDENT_R2_SECRET_ACCESS_KEY', 'test-secret')
    result = subprocess.run([sys.executable, '-c',
        'from app.student_api import app; assert app.state.auth_engine.dialect.name == "postgresql"'],
        env=os.environ.copy(), capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr

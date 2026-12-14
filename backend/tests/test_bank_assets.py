"""Question-only ZIP layouts, optional startup checks and full read-only audit."""

from io import BytesIO
import sqlite3
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.tutor import bank_assets as assets
from scripts.check_bank_assets import audit
from test_student_api import database, make_app, register_and_login


def archive_path(root, grade, split, *, nested=False):
    folder = root / '3.개방데이터/1.데이터' / split / '01.원천데이터'
    if nested:
        folder /= f'중{grade}'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f'{split[0]}S_1.문제_중학교_{grade}학년.zip'


def write_archive(path, ident, payload):
    with ZipFile(path, 'w') as archive:
        archive.writestr('questions/' + ident, payload)


@pytest.fixture
def png():
    result = BytesIO()
    Image.new('RGB', (32, 24), 'white').save(result, 'PNG')
    return result.getvalue()


def test_relative_root_and_both_layouts_across_grades(tmp_path, monkeypatch, png):
    root = tmp_path / '문제 은행'
    monkeypatch.setattr(assets, 'ROOT', tmp_path)
    monkeypatch.setenv('DIDGO_DATASET_ROOT', root.name)
    bank = tmp_path / 'bank.sqlite3'
    with sqlite3.connect(bank) as db:
        db.execute('CREATE TABLE questions (grade INTEGER, id TEXT PRIMARY KEY)')
        for grade in (1, 2, 3):
            for n, split in enumerate(('Training', 'Validation')):
                ident = f'M{grade}_1_01_00001_{n:05}.png'
                db.execute('INSERT INTO questions VALUES (?,?)', (grade, ident))
                write_archive(archive_path(root, grade, split, nested=n == 1), ident, png)
                assert assets.question_image(ident) == png

    # The startup check must not decompress individual images.
    with monkeypatch.context() as check:
        check.setattr(ZipFile, 'read', lambda *_: pytest.fail('read PNG during preflight'))
        assert assets.archive_status()['status'] == 'ready'
    result = audit(bank)
    assert result['status'] == 'ok'
    assert [grade['linked'] for grade in result['grades'].values()] == [2, 2, 2]

    # Replacing an archive must invalidate its cached directory even without restart.
    write_archive(archive_path(root, 1, 'Training'), 'M1_1_01_00001_00000.png', b'broken PNG')
    write_archive(archive_path(root, 2, 'Training'), 'M2_1_01_00001_99999.png', png)
    result = audit(bank)
    assert result['status'] == 'incomplete'
    assert result['grades'][1]['invalid_images'] == 1
    assert result['grades'][2]['missing'] == 1
    assert result['grades'][3]['linked'] == 2


def test_bad_or_wrong_grade_archive_does_not_block_valid_fallback(tmp_path, monkeypatch, png):
    monkeypatch.setenv('DIDGO_DATASET_ROOT', str(tmp_path))
    ident = 'M3_1_01_00001_00001.png'
    archive_path(tmp_path, 3, 'Training').write_bytes(b'broken ZIP')
    write_archive(archive_path(tmp_path, 1, 'Training'), ident, png)
    write_archive(archive_path(tmp_path, 3, 'Validation'), ident, png)
    result = assets.archive_status()
    assert result['status'] == 'incomplete'
    assert result['issues']['TS_3'] == 'unreadable'
    assert result['issues']['TS_1'] == 'no_question_images'
    assert result['issues']['TS_2'] == 'missing'
    assert assets.question_image(ident) == png


def test_missing_archives_warn_without_blocking_student_login(database, tmp_path, monkeypatch, caplog):
    monkeypatch.setenv('DIDGO_DATASET_ROOT', str(tmp_path / 'missing-private-directory'))
    with TestClient(make_app(database)) as client:
        assert register_and_login(client, 'archive-test@example.com')
        assert client.get('/health').status_code == 200
    assert 'DIDGO_DATASET_ROOT' in caplog.text and 'TS_1' in caplog.text and 'VS_3' in caplog.text
    assert 'missing-private-directory' not in caplog.text

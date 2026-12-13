"""One resolved question bank for admin, OCR and students, without any network."""

from contextlib import contextmanager
from unittest.mock import Mock

import pytest

from app import student_api, submission_api
from app.db import admin_problems
from app.db.student_store import DEFAULT_BANK, configured_problem_bank
from app.tutor import bank_type_matcher, unit_type_matcher


PG_STUDENT = 'postgresql://offline.invalid/students'
PG_BANK = 'postgresql://offline.invalid/bank'


@pytest.mark.parametrize(('env', 'argument', 'expected'), [
    ('', None, PG_STUDENT),
    ('   ', None, PG_STUDENT),
    (PG_BANK, None, PG_BANK),
    (PG_STUDENT, PG_BANK, PG_BANK),
    ('local', None, 'local'),
    (PG_BANK, 'local', 'local'),
])
def test_postgres_app_binds_one_bank_for_all_services(tmp_path, monkeypatch, env, argument, expected):
    local = tmp_path / 'private-bank.sqlite3'
    monkeypatch.setenv('DIDGO_TYPE_BANK_DATABASE', str(local) if env == 'local' else env)
    monkeypatch.setattr(student_api, 'build_student_engine', Mock())
    captured = {}

    def observe(module, name):
        factory = getattr(module, name)

        def capture(*args, **kwargs):
            captured[name] = kwargs['bank_database']
            return factory(*args, **kwargs)
        monkeypatch.setattr(module, name, capture)

    observe(student_api, 'create_admin_problem_router')
    for name in ('create_tutor_router', 'create_learning_router', 'create_diagnostic_router',
                 'create_level_test_router', 'create_mobile_learning_router'):
        observe(submission_api, name)
    app = student_api.create_student_app(PG_STUDENT, type_bank_database=local if argument == 'local' else argument)
    monkeypatch.setenv('DIDGO_TYPE_BANK_DATABASE', 'new-setting-after-startup')
    captured['ocr'] = app.state.ocr_jobs.bank_database
    assert len(captured) == 7
    assert set(captured.values()) == {local if expected == 'local' else expected}
    assert not local.exists()


def test_local_seed_is_read_only_even_through_an_alias(tmp_path, monkeypatch):
    monkeypatch.delenv('DIDGO_TYPE_BANK_DATABASE', raising=False)
    assert configured_problem_bank(tmp_path / 'students.db') == DEFAULT_BANK
    seed = tmp_path / 'example.sqlite3'
    seed.write_bytes(b'original seed')
    alias = tmp_path / 'alias.sqlite3'
    alias.symlink_to(seed)
    monkeypatch.setattr(admin_problems, 'DEFAULT_BANK', seed)
    with pytest.raises(admin_problems.ProblemConflict, match='읽기 전용'):
        with admin_problems.edit_connection(alias):
            pytest.fail('seed cannot be edited')
    assert seed.read_bytes() == b'original seed'


def test_postgres_matcher_reloads_after_a_committed_admin_edit(monkeypatch):
    changes = []

    class Bank:
        def execute(self, statement):
            assert 'sqlite_master' not in statement
            if "to_regclass('public.units')" in statement:
                return Mock(fetchone=lambda: ('units',))
            if "to_regclass('public.admin_problem_changes')" in statement:
                return Mock(fetchone=lambda: ('admin_problem_changes' if changes else None,))
            if 'COUNT(*) FROM admin_problem_changes' in statement:
                return Mock(fetchone=lambda: (len(changes),))
            assert 'JOIN units' in statement
            return [{'grade': 1, 'semester': 1, 'unit_code': '03', 'unit_name': '문자와 식',
                     'source_topic_code': '7103047', 'source_topic_name': '일차방정식',
                     'id': 'first', 'question_text': changes[-1] if changes else '2x=14', 'figure_text': None}]

    @contextmanager
    def bank_connection(path):
        assert path == PG_BANK
        yield Bank()

    monkeypatch.setattr(unit_type_matcher, 'bank_connection', bank_connection)
    monkeypatch.setattr(bank_type_matcher, 'bank_connection', bank_connection)
    first = unit_type_matcher.get_unit_matcher(PG_BANK)
    assert unit_type_matcher.get_unit_matcher(PG_BANK) is first
    changes.append('2x=12')
    second = unit_type_matcher.get_unit_matcher(PG_BANK)
    assert second.data_version != first.data_version
    assert second.rows[0]['question_text'] == '2x=12'

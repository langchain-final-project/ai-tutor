# 메일 서버 접속 없이 임시 DB에서 계정 처리 검증
import hashlib
import time
from contextlib import ExitStack

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, update

from app import account_settings
from app.auth import create_auth_router
from app.db.account_settings import preferences, recovery
from app.db.auth import users
from app.db.connection import build_engine
from migrations.auth_initial import initialize_database

PASSWORD = 'isolated-test-password'


@pytest.fixture
def account(tmp_path, monkeypatch):
    monkeypatch.setenv('AUTH_LOGIN_ATTEMPT_LIMIT', '1000')
    monkeypatch.setenv('DIDGO_SMTP_HOST', 'mail.example.test')
    monkeypatch.setenv('DIDGO_SMTP_FROM', 'support@example.test')
    clock = [int(time.time())]
    monkeypatch.setattr(account_settings.time, 'time', lambda: clock[0])
    mail = []
    monkeypatch.setattr(account_settings, 'deliver_code', lambda email, code: mail.append((email, code)))
    engine = build_engine(f"sqlite:///{tmp_path / 'accounts.sqlite3'}")
    initialize_database(engine)
    app = FastAPI()
    app.include_router(create_auth_router(engine))
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app)) for _ in range(3)]
        client, other, anonymous = clients
        for person, name in [(client, 'learner'), (other, 'other')]:
            credentials = {'email': f'{name}@example.test', 'password': PASSWORD}
            assert person.post('/auth/signup', json={**credentials, 'name': name, 'password_confirmation': PASSWORD}).status_code == 201
            assert person.post('/auth/login', json=credentials).status_code == 200
        yield client, other, anonymous, engine, mail, clock
    engine.dispose()


def request_code(client, email='learner@example.test'):
    response = client.post('/auth/password-reset/request', json={'email': email})
    assert response.status_code == 202, response.text
    return response.json()['challenge_id']


def verify_code(client, challenge, code):
    return client.post('/auth/password-reset/verify', json={'challenge_id': challenge, 'code': code})


def confirm(client, token, password='replacement-password'):
    return client.post('/auth/password-reset/confirm', json={
        'reset_token': token, 'new_password': password, 'password_confirmation': password,
    })


def test_previous_tab_cannot_read_change_or_log_out_the_new_cookie_owner(account):
    student, other, anonymous, *_ = account
    expected = {'X-Didgo-Expected-User': student.get('/me').json()['user_id']}
    assert anonymous.get('/me', headers=expected).status_code == 401
    assert student.get('/me', headers=expected).status_code == 200
    assert student.get('/admin/session', headers=expected).status_code == 403
    assert student.patch('/me/preferences', headers=expected, json={'teacher_name': 'A'}).status_code == 200

    current = other.get('/me').json()
    for method, path, body in [
        ('GET', '/me', None),
        ('GET', '/admin/session', None),
        ('GET', '/me/preferences', None),
        ('PATCH', '/me/preferences', {'teacher_name': 'A'}),
        ('PATCH', '/me/password', {'current_password': PASSWORD, 'new_password': 'new-password',
                                   'password_confirmation': 'new-password'}),
        ('POST', '/me/withdrawal', {'password': PASSWORD}),
        ('POST', '/auth/logout', None),
    ]:
        response = other.request(method, path, headers=expected, json=body)
        assert response.status_code == 401, (path, response.text)
        assert 'set-cookie' not in response.headers
    assert other.get('/me').json() == current
    assert other.get('/me/preferences').json() == {'teacher_name': '딛고'}
    assert student.post('/auth/logout', headers=expected).status_code == 204


def test_preferences_are_persistent_private_and_validated(account):
    student, other, anonymous, engine, _, _ = account
    assert anonymous.get('/me/preferences').status_code == 401
    assert student.get('/me/preferences').json() == {'teacher_name': '딛고'}
    assert student.patch('/me/preferences', json={'teacher_name': ' 수학쌤 '}).json() == {'teacher_name': '수학쌤'}
    initialize_database(engine)
    assert student.get('/me/preferences').json() == {'teacher_name': '수학쌤'}
    assert other.get('/me/preferences').json() == {'teacher_name': '딛고'}
    for value in ['', ' ', 'x' * 21, 'bad\nname']:
        assert student.patch('/me/preferences', json={'teacher_name': value}).status_code == 422
    assert student.patch('/me/preferences', json={'teacher_name': 'Name', 'user_id': 'other'}).status_code == 422
    assert {'student_preferences', 'password_recovery_challenges'} <= set(inspect(engine).get_table_names())
    user = other.get('/me').json()['user_id']
    with engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == user).values(role='admin'))
    assert other.get('/me/preferences').status_code == 403


def test_find_id_uses_registered_login_email_and_no_other_profile_data(account):
    _, _, anonymous, _, _, _ = account
    found = anonymous.post('/auth/account-id', json={'email': ' LEARNER@EXAMPLE.TEST '})
    assert found.status_code == 200
    assert found.json() == {'email': 'learner@example.test'}
    assert found.headers['cache-control'] == 'no-store'
    assert anonymous.post('/auth/account-id', json={'email': 'missing@example.test'}).status_code == 404
    assert anonymous.post('/auth/account-id', json={'email': 'bad\nemail'}).status_code == 422


def test_reset_needs_email_proof_is_one_use_and_revokes_all_sessions(account):
    student, _, anonymous, engine, mail, _ = account
    assert anonymous.post('/auth/login', json={'email': 'learner@example.test', 'password': PASSWORD}).status_code == 200
    challenge = request_code(anonymous)
    assert len(mail) == 1
    code = mail[0][1]
    with engine.connect() as connection:
        row = connection.execute(select(recovery).where(recovery.c.id == challenge)).mappings().one()
        assert row['code_hash'] != code and row['code_hash'].startswith('scrypt$')
    wrong = verify_code(anonymous, challenge, '000000' if code != '000000' else '111111')
    assert wrong.status_code == 400
    token_response = verify_code(anonymous, challenge, code)
    assert token_response.status_code == 200
    token = token_response.json()['reset_token']
    with engine.connect() as connection:
        assert connection.scalar(select(recovery.c.grant_hash).where(recovery.c.id == challenge)) == hashlib.sha256(token.encode()).hexdigest()
    assert verify_code(anonymous, challenge, code).status_code == 400
    invalid = anonymous.post('/auth/password-reset/confirm', json={
        'reset_token': token, 'new_password': 'short', 'password_confirmation': 'short',
    })
    assert invalid.status_code == 422
    assert confirm(anonymous, token).status_code == 204
    assert student.get('/me').status_code == 401
    assert anonymous.get('/me').status_code == 401
    assert confirm(anonymous, token).status_code == 400
    assert anonymous.post('/auth/login', json={'email': 'learner@example.test', 'password': PASSWORD}).status_code == 401
    assert anonymous.post('/auth/login', json={'email': 'learner@example.test', 'password': 'replacement-password'}).status_code == 200


def test_unknown_address_has_generic_response_but_cannot_verify(account):
    _, _, anonymous, _, mail, _ = account
    result = anonymous.post('/auth/password-reset/request', json={'email': 'missing@example.test'})
    assert result.status_code == 202
    assert set(result.json()) == {'challenge_id', 'expires_in', 'resend_after', 'message'}
    assert mail == []
    assert verify_code(anonymous, result.json()['challenge_id'], '123456').status_code == 400


def test_failed_attempt_limit_cooldown_resend_and_expiry(account):
    _, _, anonymous, _, mail, clock = account
    challenge = request_code(anonymous)
    code = mail[-1][1]
    assert anonymous.post('/auth/password-reset/request', json={'email': 'learner@example.test'}).status_code == 429
    for _ in range(5):
        assert verify_code(anonymous, challenge, '000000' if code != '000000' else '111111').status_code == 400
    assert verify_code(anonymous, challenge, code).status_code == 400
    clock[0] += 61
    new = request_code(anonymous)
    assert verify_code(anonymous, challenge, code).status_code == 400
    clock[0] += 601
    assert verify_code(anonymous, new, mail[-1][1]).status_code == 400
    third = request_code(anonymous)
    token = verify_code(anonymous, third, mail[-1][1]).json()['reset_token']
    clock[0] += 601
    assert confirm(anonymous, token).status_code == 400


def test_normal_password_change_invalidates_outstanding_reset(account):
    student, _, anonymous, _, mail, _ = account
    challenge = request_code(anonymous)
    token = verify_code(anonymous, challenge, mail[-1][1]).json()['reset_token']
    assert student.patch('/me/password', json={
        'current_password': PASSWORD, 'new_password': 'changed-in-settings', 'password_confirmation': 'changed-in-settings',
    }).status_code == 204
    assert student.get('/me').status_code == 401
    assert confirm(anonymous, token).status_code == 400


def test_withdrawal_requires_password_and_cascades_only_own_records(account):
    student, other, _, engine, _, _ = account
    student.patch('/me/preferences', json={'teacher_name': 'Tutor'})
    other.patch('/me/preferences', json={'teacher_name': 'Other tutor'})
    inquiry = student.post('/me/inquiries', json={'category': 'account', 'title': 'Help', 'body': 'Question'})
    assert inquiry.status_code == 201
    assert student.post('/me/withdrawal', json={'password': 'incorrect'}).status_code == 403
    assert student.get('/me').status_code == 200
    assert student.post('/me/withdrawal', json={'password': PASSWORD}).status_code == 204
    assert student.get('/me').status_code == 401
    assert student.post('/auth/account-id', json={'email': 'learner@example.test'}).status_code == 404
    assert other.get('/me/preferences').json() == {'teacher_name': 'Other tutor'}
    with engine.connect() as connection:
        assert len(connection.execute(select(preferences)).all()) == 1


def test_unconfigured_or_failed_mail_reports_failure_without_echoing_code(account, monkeypatch):
    _, _, anonymous, engine, _, clock = account
    monkeypatch.delenv('DIDGO_SMTP_HOST')
    response = anonymous.post('/auth/password-reset/request', json={'email': 'learner@example.test'})
    assert response.status_code == 503 and 'not configured' in response.text
    monkeypatch.setenv('DIDGO_SMTP_HOST', 'mail.example.test')
    monkeypatch.setattr(account_settings, 'deliver_code', lambda *_: (_ for _ in ()).throw(RuntimeError('private smtp details')))
    response = anonymous.post('/auth/password-reset/request', json={'email': 'learner@example.test'})
    assert response.status_code == 503 and 'private smtp details' not in response.text
    with engine.connect() as connection:
        assert not connection.execute(select(recovery)).all()


def test_public_rate_limit_uses_bounded_hashed_keys(account):
    _, _, anonymous, engine, _, _ = account
    # 제한을 낮춘 라우터에서 저장 키의 PostgreSQL varchar(64) 적합성 확인
    from app.db.auth import login_attempts
    from dataclasses import replace
    from app.auth import AuthSettings, consume_login_attempt
    from fastapi import HTTPException
    settings = replace(AuthSettings.from_env(), login_attempt_limit=1)
    consume_login_attempt(engine, 'isolated-rate-key', int(time.time()), settings)
    with pytest.raises(HTTPException) as failure:
        consume_login_attempt(engine, 'isolated-rate-key', int(time.time()), settings)
    assert failure.value.status_code == 429
    anonymous.post('/auth/account-id', json={'email': 'learner@example.test'})
    with engine.connect() as connection:
        assert all(len(key) <= 64 for key in connection.scalars(select(login_attempts.c.client)))


def test_smtp_requires_tls_and_sends_code_only_to_requested_address(monkeypatch):
    events = []
    class Mail:
        def __init__(self, host, port, **options): events.append(('connect', host, port))
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def starttls(self, **_): events.append(('tls',))
        def login(self, username, password): events.append(('login', username))
        def send_message(self, message): events.append(('send', str(message['To']), message.get_content()))
    monkeypatch.setenv('DIDGO_SMTP_HOST', 'smtp.example.test')
    monkeypatch.setenv('DIDGO_SMTP_FROM', 'support@example.test')
    monkeypatch.setenv('DIDGO_SMTP_SECURITY', 'starttls')
    monkeypatch.setattr(account_settings.smtplib, 'SMTP', Mail)
    account_settings.deliver_code('learner@example.test', '123456')
    assert events[1] == ('tls',)
    assert events[-1][0:2] == ('send', 'learner@example.test') and '123456' in events[-1][2]
    monkeypatch.setenv('DIDGO_SMTP_SECURITY', 'plain')
    with pytest.raises(Exception):
        account_settings.deliver_code('learner@example.test', '123456')

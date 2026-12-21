# 학생 설정과 이메일 인증을 통한 계정 복구
import hashlib
import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.headerregistry import Address
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from app.db.auth import STUDENT_ROLE, auth_sessions, users
from app.db.account_settings import preferences, recovery


class EmailRequest(BaseModel):
    email: str

    @field_validator('email')
    @classmethod
    def clean_email(cls, value):
        from app.auth import Credentials
        return Credentials.normalize_email(value)


class TeacherRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    teacher_name: str = Field(min_length=1, max_length=20)

    @field_validator('teacher_name')
    @classmethod
    def clean(cls, value):
        value = value.strip()
        if not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('Teacher name is required')
        return value


class VerifyRequest(BaseModel):
    challenge_id: str = Field(min_length=32, max_length=64, pattern=r'^[a-f0-9]+$')
    code: str = Field(pattern=r'^\d{6}$', repr=False)


class ResetRequest(BaseModel):
    reset_token: str = Field(min_length=32, max_length=128, repr=False)
    new_password: str = Field(min_length=1, max_length=1024, repr=False)
    password_confirmation: str = Field(max_length=1024, repr=False)


def mail_configured():
    return bool(os.getenv('DIDGO_SMTP_HOST') and os.getenv('DIDGO_SMTP_FROM'))


def deliver_code(email, code):
    # 인증번호 노출 방지를 위해 개발용 응답과 비밀번호 로그, 원격 평문 전송 차단
    host, sender = os.getenv('DIDGO_SMTP_HOST'), os.getenv('DIDGO_SMTP_FROM')
    if not host or not sender:
        raise HTTPException(503, 'Password recovery email is not configured')
    security = os.getenv('DIDGO_SMTP_SECURITY', 'starttls')
    if security not in {'ssl', 'starttls', 'plain'} or security == 'plain' and host not in {'localhost', '127.0.0.1', '::1'}:
        raise HTTPException(503, 'Invalid recovery email configuration')
    message = EmailMessage()
    message['Subject'] = '딛고 비밀번호 재설정 인증번호'
    message['From'] = str(Address(addr_spec=sender))
    message['To'] = str(Address(addr_spec=email))
    message.set_content(f'딛고 인증번호는 {code}입니다. 10분 안에 앱에 입력해 주세요.\n요청하지 않았다면 이 메일을 무시해 주세요.')
    port = int(os.getenv('DIDGO_SMTP_PORT', '465' if security == 'ssl' else '587'))
    transport = smtplib.SMTP_SSL if security == 'ssl' else smtplib.SMTP
    options = {'context': ssl.create_default_context()} if security == 'ssl' else {}
    with transport(host, port, timeout=15, **options) as connection:
        if security == 'starttls':
            connection.starttls(context=ssl.create_default_context())
        username = os.getenv('DIDGO_SMTP_USERNAME')
        if username:
            connection.login(username, os.getenv('DIDGO_SMTP_PASSWORD', ''))
        connection.send_message(message)


def register_account_routes(router, engine, student_access, settings):
    from app.auth import consume_login_attempt, hash_password, password_matches, validate_new_password
    digest = lambda value: hashlib.sha256(value.encode()).hexdigest()

    def throttle(request, action, email=''):
        host = request.client.host if request.client else 'unknown'
        consume_login_attempt(engine, digest(f'account-public:{action}:{host}'), int(time.time()), settings)
        if email:
            consume_login_attempt(engine, digest(f'account-email:{action}:{email}'), int(time.time()), settings)

    @router.get('/me/preferences')
    def get_preferences(user_id: str = Depends(student_access)):
        with engine.connect() as connection:
            name = connection.scalar(select(preferences.c.teacher_name).where(preferences.c.user_id == user_id))
        return {'teacher_name': name or '딛고'}

    @router.patch('/me/preferences')
    def save_preferences(body: TeacherRequest, user_id: str = Depends(student_access)):
        constructor = sqlite_insert if engine.dialect.name == 'sqlite' else postgres_insert
        statement = constructor(preferences).values(user_id=user_id, teacher_name=body.teacher_name)
        with engine.begin() as connection:
            connection.execute(statement.on_conflict_do_update(index_elements=[preferences.c.user_id], set_={'teacher_name': body.teacher_name}))
        return {'teacher_name': body.teacher_name}

    @router.post('/auth/account-id')
    def account_id(body: EmailRequest, request: Request):
        throttle(request, 'lookup', body.email)
        with engine.connect() as connection:
            email = connection.scalar(select(users.c.email).where(users.c.email == body.email, users.c.role == STUDENT_ROLE))
        if email is None:
            raise HTTPException(404, 'Account email not found')
        return {'email': email}

    @router.post('/auth/password-reset/request', status_code=202)
    def request_reset(body: EmailRequest, request: Request):
        throttle(request, 'request', body.email)
        if not mail_configured():
            raise HTTPException(503, 'Password recovery email is not configured')
        now = int(time.time())
        challenge, code = secrets.token_hex(24), f'{secrets.randbelow(1000000):06d}'
        with engine.begin() as connection:
            recent = connection.scalar(select(recovery.c.created_at).where(recovery.c.email_digest == digest(body.email)).order_by(recovery.c.created_at.desc()).limit(1))
            if recent is not None and now - recent < 60:
                raise HTTPException(429, 'Wait before requesting another code', headers={'Retry-After': str(60 - (now - recent))})
            user = connection.execute(select(users.c.id, users.c.password_hash).where(users.c.email == body.email, users.c.role == STUDENT_ROLE)).one_or_none()
            connection.execute(delete(recovery).where((recovery.c.email_digest == digest(body.email)) | (recovery.c.expires_at < now - 3600)))
            connection.execute(insert(recovery).values(id=challenge, user_id=user.id if user else None,
                email_digest=digest(body.email), password_fingerprint=digest(user.password_hash) if user else None,
                code_hash=hash_password(code), created_at=now, expires_at=now + 600, attempts=0))
        if user:
            try:
                deliver_code(body.email, code)
            except Exception:
                with engine.begin() as connection:
                    connection.execute(delete(recovery).where(recovery.c.id == challenge))
                raise HTTPException(503, 'Unable to send recovery email') from None
        return {'challenge_id': challenge, 'expires_in': 600, 'resend_after': 60,
                'message': 'If the email is registered, a verification code has been sent.'}

    @router.post('/auth/password-reset/verify')
    def verify(body: VerifyRequest, request: Request):
        throttle(request, 'verify')
        now, token = int(time.time()), secrets.token_urlsafe(32)
        accepted = False
        with engine.begin() as connection:
            # 한 인증번호로 재설정 권한이 중복 발급되지 않도록 사용 여부와 횟수를 잠금 안에서 검사
            row = connection.execute(select(recovery).where(recovery.c.id == body.challenge_id).with_for_update()).mappings().one_or_none()
            if row and row['expires_at'] > now and row['attempts'] < 5 and row['grant_hash'] is None:
                correct = password_matches(body.code, row['code_hash']) and row['user_id'] is not None
                changed = connection.execute(update(recovery).where(recovery.c.id == body.challenge_id,
                    recovery.c.attempts < 5, recovery.c.grant_hash.is_(None)).values(
                    attempts=recovery.c.attempts + 1, **({'grant_hash': digest(token), 'grant_expires_at': now + 600} if correct else {})))
                accepted = correct and changed.rowcount == 1
        if not accepted:
            raise HTTPException(400, 'Invalid or expired verification code')
        return {'reset_token': token, 'expires_in': 600}

    @router.post('/auth/password-reset/confirm', status_code=204)
    def reset(body: ResetRequest, request: Request):
        throttle(request, 'reset')
        validate_new_password(body.new_password, body.password_confirmation, settings)
        now = int(time.time())
        with engine.begin() as connection:
            row = connection.execute(select(recovery).where(recovery.c.grant_hash == digest(body.reset_token)).with_for_update()).mappings().one_or_none()
            if not row or not row['user_id'] or (row['grant_expires_at'] or 0) <= now:
                raise HTTPException(400, 'Invalid or expired reset token')
            previous = connection.scalar(select(users.c.password_hash).where(users.c.id == row['user_id'], users.c.role == STUDENT_ROLE))
            # 발급 후 비밀번호가 바뀌면 이전 재설정 권한 무효화
            if not previous or digest(previous) != row['password_fingerprint']:
                raise HTTPException(400, 'Invalid or expired reset token')
            changed = connection.execute(update(users).where(users.c.id == row['user_id'], users.c.password_hash == previous).values(password_hash=hash_password(body.new_password)))
            if changed.rowcount != 1:
                raise HTTPException(400, 'Invalid or expired reset token')
            connection.execute(delete(auth_sessions).where(auth_sessions.c.user_id == row['user_id']))
            connection.execute(delete(recovery).where(recovery.c.user_id == row['user_id']))
        from fastapi import Response
        return Response(status_code=204)

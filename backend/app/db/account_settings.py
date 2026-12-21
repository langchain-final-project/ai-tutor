from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, Table, Text
from app.db.auth import metadata, users

preferences = Table('student_preferences', metadata,
    Column('user_id', ForeignKey(users.c.id, ondelete='CASCADE'), primary_key=True),
    Column('teacher_name', String(20), nullable=False, server_default='딛고'))

# 인증번호 검증과 비밀번호 재설정의 만료 시각을 따로 관리
recovery = Table('password_recovery_challenges', metadata,
    Column('id', String(64), primary_key=True),
    Column('user_id', ForeignKey(users.c.id, ondelete='CASCADE'), nullable=True, index=True),
    Column('email_digest', String(64), nullable=False, index=True),
    Column('password_fingerprint', String(64), nullable=True),
    Column('code_hash', Text, nullable=False),
    Column('created_at', BigInteger, nullable=False),
    Column('expires_at', BigInteger, nullable=False),
    Column('attempts', Integer, nullable=False, server_default='0'),
    Column('grant_hash', String(64), nullable=True, unique=True),
    Column('grant_expires_at', BigInteger, nullable=True))

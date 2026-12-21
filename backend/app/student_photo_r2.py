# 비공개 학생 사진 관리. 응답과 객체 이름에서 인증 정보 제외

from dataclasses import dataclass, field
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import os
import re
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4
from weakref import finalize


class PhotoStorageError(RuntimeError):
    # 인증 정보를 제외한 사용자용 저장 오류
    pass


class _ClientHandle:
    # 키 교체 중에도 진행 중인 요청이 끝날 때까지 HTTP 연결 풀 유지

    def __init__(self, client):
        self.client = client
        finalize(self, client.close)


_client_lock = Lock()


@lru_cache(maxsize=1)
def _shared_client(store, process_id):
    # 저장소 인증 정보와 프로세스 ID를 캐시 키에 포함하고 사진 원본은 캐시에서 제외
    import boto3
    from botocore.config import Config

    client = boto3.session.Session().client('s3', endpoint_url=store.endpoint, region_name='auto',
        aws_access_key_id=store.access_key, aws_secret_access_key=store.secret_key,
        config=Config(signature_version='s3v4', connect_timeout=5, read_timeout=30,
                      retries={'mode': 'standard', 'total_max_attempts': 2},
                      s3={'addressing_style': 'path'}))
    return _ClientHandle(client)


@dataclass(frozen=True)
class R2PhotoStore:
    endpoint: str
    bucket: str
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)

    @classmethod
    def from_env(cls):
        names = ('ENDPOINT', 'BUCKET', 'ACCESS_KEY_ID', 'SECRET_ACCESS_KEY')
        values = [os.getenv('DIDGO_STUDENT_R2_' + name, '').strip() for name in names]
        values[0] = values[0] or os.getenv('DIDGO_STUDENT_R2_ENDPOINT_URL', '').strip()
        if not any(values):
            return None
        if not all(values):
            raise ValueError('R2 사진 저장 설정 네 가지를 모두 입력해 주세요.')
        endpoint, bucket, access, secret = values
        parsed = urlsplit(endpoint)
        if (parsed.scheme != 'https' or parsed.username or parsed.password or parsed.port
                or parsed.query or parsed.fragment or parsed.path not in ('', '/')
                or not re.fullmatch(r'[a-f0-9]{32}\.r2\.cloudflarestorage\.com', parsed.hostname or '')):
            raise ValueError('R2 S3 API 주소를 확인해 주세요.')
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', bucket):
            raise ValueError('R2 버킷 이름을 확인해 주세요.')
        return cls(endpoint.rstrip('/'), bucket, access, secret)

    @contextmanager
    def client(self):
        # 동시 요청을 지원하는 boto3 클라이언트의 생성 단계만 순차 처리
        with _client_lock:
            handle = _shared_client(self, os.getpid())
        yield handle.client

    def put(self, content, mime_type):
        key = 'student-photos/' + str(uuid4())
        try:
            with self.client() as client:
                client.put_object(Bucket=self.bucket, Key=key, Body=content,
                                  ContentType=mime_type, IfNoneMatch='*')
        except Exception:
            # PUT 시간 초과 후에도 업로드가 완료됐을 수 있어 원격 객체의 임의 삭제 방지
            raise PhotoStorageError('사진 저장소에 업로드하지 못했습니다. 다시 시도해 주세요.') from None
        return {'r2_bucket': self.bucket, 'r2_key': key, 'r2_byte_count': len(content)}

    def read(self, photo):
        if photo['r2_bucket'] != self.bucket:
            raise PhotoStorageError('사진 저장소 설정이 기존 사진과 다릅니다.')
        try:
            with self.client() as client:
                response = client.get_object(Bucket=self.bucket, Key=photo['r2_key'])
                with response['Body'] as body:
                    expected = photo['r2_byte_count']
                    if response['ContentLength'] != expected:
                        raise ValueError('Photo size mismatch')
                    content = body.read(expected + 1)
            if len(content) != expected or hashlib.sha256(content).hexdigest() != photo['image_sha256']:
                raise ValueError('Photo hash mismatch')
            return content
        except Exception:
            raise PhotoStorageError('사진 저장소에서 원본을 읽지 못했습니다. 다시 시도해 주세요.') from None


def read_photo_bytes(photo):
    # DB에서 소유권을 확인하고 트랜잭션을 닫은 뒤 사진 조회
    if photo.get('r2_key'):
        store = R2PhotoStore.from_env()
        if store is None:
            raise PhotoStorageError('R2 사진 저장 설정이 필요합니다.')
        return store.read(photo)
    return bytes(photo['image_content'])

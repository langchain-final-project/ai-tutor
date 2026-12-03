"""검수 목록에 등록된 문제 그림을 원본 파일과 대조한다."""

from functools import lru_cache
import hashlib
from pathlib import Path
import re


GEOMETRY_ASSETS = Path(__file__).resolve().parents[3] / 'data/problem_bank/geometry_assets'
_QUESTION_ID = re.compile(r'M[123]_[12]_[0-9]{2}_[0-9]{5}_[0-9]{5}\.png')
_SHA256 = re.compile(r'[0-9a-f]{64}')
_PNG_HEADER = b'\x89PNG\r\n\x1a\n'


@lru_cache(maxsize=256)
def _checked_png(path, expected, version):
    content = path.read_bytes()
    if not content.startswith(_PNG_HEADER) or hashlib.sha256(content).hexdigest() != expected:
        raise ValueError('검수한 문제 그림과 저장된 파일이 일치하지 않습니다.')
    return content


def geometry_image(question_id: str, sha256: str) -> bytes:
    if not isinstance(question_id, str) or not _QUESTION_ID.fullmatch(question_id):
        raise ValueError('지원하지 않는 그림 파일 ID입니다.')
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
        raise ValueError('그림 검수 해시 형식이 올바르지 않습니다.')
    path = GEOMETRY_ASSETS / question_id
    info = path.stat()
    return _checked_png(path, sha256, (info.st_size, info.st_mtime_ns, info.st_ctime_ns))

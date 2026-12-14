"""Immutable notebook pages bound to an owned tutor turn, never external image URLs."""

import base64
from hashlib import sha256
from io import BytesIO
import json

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.db.student_store import query_one


class NotebookPage(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,60}$')
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    data_url: str = Field(max_length=1_400_000)
    has_diagram: bool = False

    @model_validator(mode='after')
    def valid_image(self):
        content = image_bytes(self.model_dump())
        try:
            with Image.open(BytesIO(content)) as image:
                if image.format != 'PNG' or min(image.size) < 10 or max(image.size) > 4096 or image.width * image.height > 8_000_000:
                    raise ValueError('필기 이미지의 크기나 형식을 확인해 주세요.')
                image.verify()
        except (OSError, Image.DecompressionBombError) as error:
            raise ValueError('필기 이미지를 읽을 수 없습니다.') from error
        return self


def image_bytes(page):
    prefix = 'data:image/png;base64,'
    if not page['data_url'].startswith(prefix):
        raise ValueError('필기는 PNG 이미지로 보내 주세요.')
    try:
        content = base64.b64decode(page['data_url'][len(prefix):], validate=True)
    except ValueError as error:
        raise ValueError('필기 이미지 형식이 올바르지 않습니다.') from error
    if len(content) > 1_048_576 or sha256(content).hexdigest() != page['sha256']:
        raise ValueError('필기 이미지와 저장 정보가 일치하지 않습니다.')
    return content


def resolve_notebook(connection, *, session_id, request, seen=()):
    """Caller has checked session ownership. References stay inside that session."""
    if request.get('notebook'):
        return request['notebook'], request['request_id']
    reference = request.get('notebook_ref')
    if not reference:
        return [], None
    if reference in seen or len(seen) >= 10:
        raise ValueError('필기 참조를 확인할 수 없습니다.')
    row = query_one(connection, """SELECT request_json FROM tutor_turns
        WHERE session_id=? AND request_id=? AND status='completed'""", (session_id, reference))
    if row is None:
        session = query_one(connection, 'SELECT state_json FROM tutor_sessions WHERE id=?', (session_id,))
        ending = (json.loads(session['state_json']).get('_session_end') or {}).get('request', {}) if session else {}
        if ending.get('request_id') == reference:
            return ending.get('notebook', []), reference
        raise ValueError('이 튜터에 저장된 필기를 찾을 수 없습니다.')
    return resolve_notebook(connection, session_id=session_id, request=json.loads(row['request_json']), seen=(*seen, reference))


def manifest(pages, request_id, session_id=None):
    return {'request_id': request_id, 'pages': [
        {'id': page['id'], 'sha256': page['sha256'], 'has_diagram': page['has_diagram'],
         **({'image_url': f'/api/tutor-sessions/{session_id}/notebook-images/{request_id}/{page["id"]}'} if session_id else {})}
        for page in pages
    ]}


def notebook_images(pages, steps=(), *, include_all=False):
    from .handwriting_math import fraction_page_ids
    fraction_pages = fraction_page_ids(pages, steps)
    return [{'id': 'student-' + page['id'], 'kind': 'student_work', 'source': 'student_handwriting',
             'sha256': page['sha256'], 'data': image_bytes(page)} for page in pages
            if include_all or page['has_diagram'] or page['id'] in fraction_pages]


def notebook_key(request):
    return [{key: page[key] for key in ('id', 'sha256', 'has_diagram')} for page in request.get('notebook', [])]

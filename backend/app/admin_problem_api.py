"""Administrator question-bank API, following team API sheet rows 41/43/44."""

import base64
import binascii
import json
import logging
import sqlite3
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.auth import positive_setting, require_admin, require_session_profile
from app.db.student_store import bank_connection
from app.db.admin_problems import ProblemConflict, detail, edit_connection, encode, list_problems, options, save_problem, token
from app.submission_api import InputBody


logger = logging.getLogger(__name__)
Difficulty = Literal['low', 'medium', 'high']
# Use the existing input text limit instead of creating another content policy.
Text = Annotated[str, *InputBody.model_fields['content_text'].metadata]


class ProblemPatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)
    content_token: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    question_text: Text | None = None
    equation: Text | None = None
    answer: Text | None = None
    answer_text: str | None = None
    difficulty: Difficulty | None = None
    topic_code: str | None = None

    @model_validator(mode='after')
    def check_changes(self):
        changed = self.model_fields_set - {'version', 'content_token'}
        if not changed:
            raise ValueError('수정할 내용을 선택해 주세요.')
        if any(getattr(self, key) is None for key in changed if key not in {'equation', 'answer'}):
            raise ValueError('빈 값을 사용할 수 없는 항목입니다.')
        # Answer explanations may legitimately be empty in the imported bank.
        maximum = next(v.max_length for v in InputBody.model_fields['content_text'].metadata if hasattr(v, 'max_length'))
        if self.answer_text is not None and len(self.answer_text) > maximum:
            raise ValueError('해설 길이를 확인해 주세요.')
        return self


class ProblemSummary(BaseModel):
    problem_id: str
    question_text: str
    equation: str | None
    answer: str | None
    unit_id: str
    grade: int
    semester: int
    unit_name: str
    topic_code: str
    topic_name: str
    difficulty: Difficulty
    question_type: str
    review_status: Literal['verified', 'source_imported']


class ProblemDetail(ProblemSummary):
    answer_text: str
    figure_text: str | None
    version: int
    content_token: str
    editable: bool


class ProblemPage(BaseModel):
    items: list[ProblemSummary]
    total: int
    next_cursor: str | None


def create_admin_problem_router(*, bank_database, auth_engine):
    page_size = positive_setting('ADMIN_PAGE_SIZE', 25)

    def admin_access(request: Request, response: Response):
        response.headers['Cache-Control'] = 'private, no-store'
        try:
            require_admin(auth_engine, request)
        except SQLAlchemyError as error:
            raise HTTPException(503, 'Database unavailable') from error

    router = APIRouter(prefix='/admin/problems', tags=['관리자 문제은행'], dependencies=[Depends(admin_access)])

    def execute(callback, *, write=False):
        try:
            with (edit_connection if write else bank_connection)(bank_database) as connection:
                return callback(connection)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except ProblemConflict as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except (sqlite3.Error, psycopg.Error, SQLAlchemyError, OSError) as error:
            # Do not log connection objects/URLs containing credentials.
            logger.warning('관리자 문제은행 처리 실패: %s', type(error).__name__)
            raise HTTPException(503, '문제은행에 연결하지 못했습니다. 연결과 쓰기 권한을 확인해 주세요.') from error

    @router.get('', response_model=ProblemPage)
    def read_problems(q: str = '', unit_id: str | None = None, difficulty: Difficulty | None = None,
                      topic_code: str | None = None, cursor: str | None = Query(default=None, max_length=4096)):
        filters = {'q': q.strip(), 'unit_id': unit_id, 'difficulty': difficulty, 'topic_code': topic_code}
        fingerprint = token(filters)
        after = None
        if cursor:
            try:
                payload = json.loads(base64.b64decode(cursor.encode('ascii'), altchars=b'-_', validate=True))
                if payload['filter'] != fingerprint or not isinstance(payload['after'], str):
                    raise ValueError('Invalid cursor')
                after = payload['after']
            except (ValueError, KeyError, TypeError, binascii.Error, UnicodeError) as error:
                raise HTTPException(422, '목록을 처음부터 다시 조회해 주세요.') from error
        result = execute(lambda connection: list_problems(connection, **filters, after=after, page_size=page_size))
        next_after = result.pop('after')
        result['next_cursor'] = base64.urlsafe_b64encode(encode({'after': next_after, 'filter': fingerprint}).encode()).decode() if next_after else None
        return result

    @router.get('/options')
    def read_options():
        return execute(options)

    @router.get('/{problem_id}', response_model=ProblemDetail)
    def read_problem(problem_id: str):
        return execute(lambda connection: detail(connection, problem_id))

    @router.patch('/{problem_id}', response_model=ProblemDetail)
    def edit_problem(problem_id: str, body: ProblemPatch, request: Request):
        try:
            reviewer_id = require_session_profile(auth_engine, request).user_id
        except SQLAlchemyError as error:
            raise HTTPException(503, 'Database unavailable') from error
        updates = body.model_dump(exclude_unset=True, exclude={'version', 'content_token'})
        if 'equation' in updates:
            updates['equation_latex'] = updates.pop('equation')
        return execute(lambda connection: save_problem(connection, problem_id, updates,
            expected_version=body.version, expected_token=body.content_token, reviewer_id=reviewer_id), write=True)

    return router

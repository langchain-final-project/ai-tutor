"""Authenticated answer-only diagnostics; isolated from existing tutor APIs."""
import sqlite3
from uuid import UUID
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from app.db import diagnostics as records
from app.db.solution_records import solution_connection, ConflictError
from app.tutor.unit_type_matcher import DEFAULT_BANK

class Next(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0, strict=True)

class PracticeNext(Next):
    type_code: str | None = Field(default=None, min_length=1, max_length=100)
    concept_id: str | None = Field(default=None, min_length=1, max_length=100)

class Answer(Next):
    request_id: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    item_id: str = Field(min_length=1, max_length=255)
    answer: str = Field(min_length=1, max_length=1000)


def create_diagnostic_router(database, current_owner, *, bank_database=DEFAULT_BANK):
    router = APIRouter(prefix='/diagnostics', tags=['진단평가 보충 학습'])
    def call(fn, owner, write=False, **values):
        try:
            with solution_connection(database, write=write) as connection:
                return fn(connection, owner_id=owner, bank_database=bank_database, **values)
        except ConflictError as error:
            raise HTTPException(409, str(error)) from None
        except LookupError:
            raise HTTPException(404, '진단 기록이 없거나 접근 권한이 없습니다.') from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except sqlite3.Error:
            raise HTTPException(503, '보충 학습에 잠시 연결할 수 없어요. 조금 뒤에 다시 시도해 주세요.') from None
    @router.get('')
    def listing(owner: Annotated[str, Depends(current_owner)]):
        return call(records.listing, owner)
    @router.get('/{assessment_id}')
    def read(assessment_id: UUID, owner: Annotated[str, Depends(current_owner)]):
        return call(records.snapshot, owner, assessment_id=str(assessment_id))
    @router.post('/{assessment_id}/answers')
    def answer(assessment_id: UUID, body: Answer, owner: Annotated[str, Depends(current_owner)]):
        return call(records.answer, owner, True, assessment_id=str(assessment_id), **body.model_dump())
    @router.post('/{assessment_id}/next')
    def next_item(assessment_id: UUID, body: PracticeNext, owner: Annotated[str, Depends(current_owner)]):
        return call(records.next_item, owner, True, assessment_id=str(assessment_id), **body.model_dump())
    @router.get('/{assessment_id}/image')
    def image(assessment_id: UUID, owner: Annotated[str, Depends(current_owner)]):
        try:
            content = call(records.current_image, owner, assessment_id=str(assessment_id))
            return Response(content, media_type='image/png', headers={'Cache-Control':'private, no-store'})
        except (OSError, ValueError, KeyError):
            raise HTTPException(404, '문제 그림을 읽을 수 없습니다.') from None
    return router

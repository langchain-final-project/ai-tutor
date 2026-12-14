"""앱의 기존 학습 경로와 학습 기록 조회를 로그인·DB에 연결한다."""
from typing import Annotated, Literal
import sqlite3
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from app.db import mobile_reviews, mobile_learning_records
from app.db.solution_records import ConflictError, solution_connection


class AdoptBody(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FinishBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0, strict=True)
    expected_session_id: int = Field(ge=1, strict=True)


def create_mobile_learning_router(database, current_owner, *, bank_database):
    router = APIRouter(tags=['앱 학습 경로'])

    def call(function, owner_id, path_id, **values):
        try:
            with solution_connection(database) as connection:
                return function(connection, path_id=path_id, owner_id=owner_id, bank_database=bank_database, **values)
        except LookupError:
            raise HTTPException(404, '학습 기록이 없거나 접근 권한이 없습니다.') from None
        except ConflictError as e:
            raise HTTPException(409, str(e)) from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        except sqlite3.Error:
            raise HTTPException(503, '학습 기록을 불러오지 못했어요. 다시 확인해 주세요.') from None

    @router.post('/mobile/learning-paths/{path_id}/adopt')
    def adopt(path_id: Annotated[int, Path(ge=1)], body: AdoptBody, owner_id: Annotated[str, Depends(current_owner)]):
        return call(mobile_reviews.adopt, owner_id, path_id)

    @router.post('/mobile/learning-paths/{path_id}/complete')
    def finish(path_id: Annotated[int, Path(ge=1)], body: FinishBody, owner_id: Annotated[str, Depends(current_owner)]):
        return call(mobile_reviews.finish, owner_id, path_id, **body.model_dump())

    @router.get('/mobile/learning-records')
    def records(owner_id: Annotated[str, Depends(current_owner)],
                view: Literal['full', 'home', 'summary'] = 'full',
                limit: Annotated[int, Query(ge=1, le=100)] = 50,
                before_session_id: Annotated[int | None, Query(ge=0)] = None,
                before_path_id: Annotated[int | None, Query(ge=0)] = None):
        try:
            with solution_connection(database) as connection:
                return mobile_learning_records.page(connection, owner_id=owner_id, bank_database=bank_database,
                    limit=limit, before_session_id=before_session_id, before_path_id=before_path_id, view=view)
        except LookupError:
            raise HTTPException(404, '학습 기록이 없거나 접근 권한이 없습니다.') from None
        except sqlite3.Error:
            raise HTTPException(503, '학습 기록을 불러오지 못했어요. 다시 확인해 주세요.') from None

    return router

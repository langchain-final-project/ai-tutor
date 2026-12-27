# 웹과 앱에서 같은 레벨테스트 회차를 관리하는 로그인 학생용 API

import sqlite3
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app.db import level_tests
from app.db.solution_records import ConflictError, solution_connection


RequestKey = Annotated[str, Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]
ItemKey = Annotated[str, Field(min_length=1, max_length=255)]


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: RequestKey


class StartBody(RequestBody):
    unit_id: str = Field(min_length=1, max_length=100)


class AnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: ItemKey
    answer: str = Field(max_length=1000)
    expected_version: int = Field(ge=0, strict=True)  # 학생이 마지막으로 확인한 문항 버전


class SubmitBody(RequestBody):
    answers: list[AnswerBody] = Field(default_factory=list, max_length=10)


def create_level_test_router(database, current_owner, *, bank_database):
    router = APIRouter(prefix="/level-tests", tags=["레벨테스트"])

    def call(function, owner_id, *, write=False, **values):
        try:
            with solution_connection(database, write=write) as connection:
                return function(connection, owner_id=owner_id, **values)
        except level_tests.SupplyUnavailable as error:
            raise HTTPException(503, str(error)) from None
        except ConflictError as error:  # 최신 답과 현재 입력을 비교할 수 있도록 충돌 상태 전달
            raise HTTPException(409, str(error)) from None
        except LookupError:
            raise HTTPException(404, "레벨테스트를 찾을 수 없어요.") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except sqlite3.Error:
            raise HTTPException(503, "레벨테스트를 저장하거나 불러오지 못했어요. 잠시 후 다시 시도해 주세요.") from None

    def private(response):
        response.headers["Cache-Control"] = "private, no-store"  # 공용 기기의 답안 캐시 방지

    @router.get("")
    def dashboard(response: Response, owner_id: Annotated[str, Depends(current_owner)]):
        private(response)
        return call(level_tests.dashboard, owner_id, bank_database=bank_database)

    @router.post("")
    def start(body: StartBody, response: Response, owner_id: Annotated[str, Depends(current_owner)]):
        private(response)
        return call(level_tests.start, owner_id, write=True, bank_database=bank_database, **body.model_dump())

    @router.get("/{round_id}")
    def snapshot(round_id: UUID, response: Response, owner_id: Annotated[str, Depends(current_owner)]):
        private(response)
        return call(level_tests.snapshot, owner_id, round_id=str(round_id))

    @router.patch("/{round_id}/answers")
    def save_answer(round_id: UUID, body: AnswerBody, response: Response, owner_id: Annotated[str, Depends(current_owner)]):
        private(response)
        return call(level_tests.save_answer, owner_id, write=True, round_id=str(round_id), **body.model_dump())

    @router.post("/{round_id}/submit")
    def submit(round_id: UUID, body: SubmitBody, response: Response, owner_id: Annotated[str, Depends(current_owner)]):
        private(response)
        return call(level_tests.submit, owner_id, write=True, round_id=str(round_id), **body.model_dump())

    @router.post("/{round_id}/next")
    def next_round(round_id: UUID, body: RequestBody, response: Response, owner_id: Annotated[str, Depends(current_owner)]):
        private(response)
        keys = {"round_id": str(round_id), "request_id": body.request_id}
        context = call(level_tests.next_context, owner_id, **keys)
        if context.get("known_request"):
            return context["existing"]
        if context.get("existing"):
            return call(level_tests.next_round, owner_id, write=True, chosen=(), **keys)
        # 문항 생성 시간 동안 다른 저장을 막지 않도록 쓰기 잠금 전에 생성
        try:
            chosen = level_tests.choose_next(context, bank_database)
        except level_tests.SupplyUnavailable as error:
            raise HTTPException(503, str(error)) from None
        return call(level_tests.next_round, owner_id, write=True, chosen=chosen, **keys)

    @router.get("/{round_id}/items/{item_id}/image")
    def image(round_id: UUID, item_id: ItemKey, owner_id: Annotated[str, Depends(current_owner)]):
        content = call(level_tests.image, owner_id, round_id=str(round_id), item_id=item_id)
        return Response(content, media_type="image/png", headers={"Cache-Control": "private, no-store"})

    return router

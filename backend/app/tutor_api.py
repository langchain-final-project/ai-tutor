"""사용자 확인·세션 버전·중복 요청을 지키며 실제 튜터 도움을 연결한다."""

from typing import Annotated, Literal
import logging
import sqlite3
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db import tutor_sessions as records
from app.db.solution_records import ConflictError, solution_connection
from app.tutor.geometry_assets import geometry_image
from app.tutor.learning_catalog import type_options
from app.tutor.unit_type_matcher import DEFAULT_BANK


logger = logging.getLogger(__name__)


class StartTutorBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_input_version_number: int = Field(ge=1, strict=True)
    target_text: str = Field(min_length=1, max_length=24000, strict=True)
    subject: str = Field(default='mathematics', min_length=1, max_length=80, strict=True)
    grade: int | None = Field(default=None, ge=1, le=3, strict=True)
    semester: int | None = Field(default=None, ge=1, le=2, strict=True)
    unit_code: str | None = Field(default=None, pattern=r'^[0-9]{2}$', strict=True)
    topic_code: str | None = Field(default=None, pattern=r'^[0-9]{7}$', strict=True)
    target_choice_id: str | None = Field(default=None, pattern=r'^subquestion-[1-9][0-9]?$', strict=True)

    @field_validator('target_text', 'subject')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('공백만 있는 값은 사용할 수 없습니다.')
        return value.strip()

    @model_validator(mode='after')
    def paired_type(self):
        if (self.unit_code is None) != (self.topic_code is None):
            raise ValueError('선택한 단원과 유형을 함께 보내 주세요.')
        if self.grade is not None or self.semester is not None:
            if self.grade is None or self.semester is None or self.topic_code is None:
                raise ValueError('학년과 학기를 선택한 단원·유형과 함께 보내 주세요.')
        if self.topic_code and self.subject != 'mathematics':
            raise ValueError('수학 문제에서 유형을 선택할 수 있어요.')
        return self


class TutorStepBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(min_length=1, max_length=100, strict=True)
    text: str = Field(max_length=10000, strict=True)
    state: Literal['active', 'deleted', 'uncertain'] = 'active'


class TutorTurnBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=8, max_length=100, pattern=r'^[A-Za-z0-9_-]+$', strict=True)
    expected_revision: int = Field(ge=0, strict=True)
    intent: Literal['hint', 'submit', 'more_help', 'answer']
    student_text: str = Field(default='', max_length=10000, strict=True)
    steps: list[TutorStepBody] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def valid_work(self):
        if len({step.id for step in self.steps}) != len(self.steps) or any(not step.id.strip() for step in self.steps):
            raise ValueError('풀이 줄에는 서로 다른 ID가 필요합니다.')
        if self.intent == 'submit' and not self.student_text.strip() and not self.steps:
            raise ValueError('풀이 또는 답변을 입력해 주세요.')
        if sum(len(step.text) for step in self.steps) + len(self.student_text) > 24000:
            raise ValueError('한 번의 풀이·답변은 24000자 이내로 입력해 주세요.')
        return self


def create_tutor_router(database, current_owner, *, runner=None, bank_database=DEFAULT_BANK):
    router = APIRouter(tags=['공통 튜터'])

    def call(function, owner_id, *, write=False, **values):
        try:
            with solution_connection(database, write=write) as connection:
                return function(connection, owner_id=owner_id, **values)
        except ConflictError as error:
            raise HTTPException(409, str(error)) from None
        except LookupError:
            raise HTTPException(404, '튜터 또는 문제가 없거나 접근 권한이 없습니다.') from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except sqlite3.Error:
            raise HTTPException(503, '튜터 저장 구조를 준비한 뒤 다시 시도해 주세요.') from None

    @router.get('/tutor-types')
    def types(_owner_id: Annotated[str, Depends(current_owner)]):
        try:
            return type_options(bank_database)
        except (sqlite3.Error, OSError) as error:
            logger.warning('튜터 유형 목록 조회 실패: %s', error)
            raise HTTPException(503, '유형 목록을 불러오지 못했어요. 선택 없이 시작할 수 있어요.') from None

    @router.get('/submissions/{submission_id}/tutor-targets')
    def targets(submission_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.target_options, owner_id, submission_id=submission_id)

    @router.post('/submissions/{submission_id}/tutor-sessions', status_code=201)
    def start(submission_id: Annotated[int, Path(ge=1)], body: StartTutorBody,
              owner_id: Annotated[str, Depends(current_owner)]):
        values = body.model_dump(exclude={'grade', 'semester', 'unit_code', 'topic_code'})
        if body.topic_code:
            try:
                # 이전 화면의 요청은 중1 1학기 단원에서 해석한다.
                matches = type_options(bank_database, grade=body.grade or 1, semester=body.semester or 1,
                                       unit_code=body.unit_code, topic_code=body.topic_code)
            except (sqlite3.Error, OSError) as error:
                logger.warning('튜터 선택 유형 확인 실패: %s', error)
                raise HTTPException(503, '선택한 유형을 확인할 수 없어요. 선택 없이 시작할 수 있어요.') from None
            if len(matches) != 1:
                raise HTTPException(422, '선택한 단원에서 유형을 찾을 수 없어요.')
            values['manual_type'] = matches[0]
        return call(records.create, owner_id, write=True, submission_id=submission_id, bank_database=bank_database, **values)

    @router.get('/tutor-sessions')
    def sessions(owner_id: Annotated[str, Depends(current_owner)],
                 limit: Annotated[int, Query(ge=1, le=100)] = 50):
        return call(records.list_sessions, owner_id, limit=limit)

    @router.get('/tutor-sessions/{session_id}')
    def read(session_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.snapshot, owner_id, session_id=session_id)

    @router.get('/tutor-sessions/{session_id}/geometry-image')
    def diagram(session_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        problem = call(records.saved_problem, owner_id, session_id=session_id)
        image = problem.get('geometry_image')
        if not image:
            raise HTTPException(404, '이 학습 문항에 등록된 그림이 없습니다.')
        try:
            content = geometry_image(image['question_id'], image['sha256'])
        except (OSError, KeyError, ValueError) as error:
            logger.warning('검수된 그림 조회 실패: session=%s, reason=%s', session_id, error)
            raise HTTPException(404, '검수한 문항 그림을 불러오지 못했어요.') from None
        return Response(content=content, media_type='image/png', headers={'Cache-Control': 'private, no-store'})

    @router.post('/tutor-sessions/{session_id}/turns')
    def turn(session_id: Annotated[int, Path(ge=1)], body: TutorTurnBody, response: Response,
             owner_id: Annotated[str, Depends(current_owner)]):
        payload = body.model_dump()
        reservation, cached = call(records.reserve, owner_id, write=True, session_id=session_id, request=payload)
        if cached is not None:
            if (cached.get('pending_request') or {}).get('status') == 'running':
                response.status_code = 202
            return cached
        from app.tutor.session_model import TutorModelError
        from app.tutor.session_service import run_turn

        def release_failed_turn():
            try:
                with solution_connection(database, write=True) as connection:
                    records.fail(connection, session_id=session_id, reservation=reservation)
            except Exception:
                logger.exception('튜터 요청 예약 해제 실패: session=%s', session_id)

        started = monotonic()
        try:
            # 외부 모델 응답을 기다리는 동안 DB 연결·쓰기 잠금을 보유하지 않는다.
            if reservation['problem'].get('visual_problem_package'):
                from app.tutor.visual_input import load_visual_images
                reservation['problem']['_visual_images'] = load_visual_images(
                    database, owner_id=owner_id, problem=reservation['problem'])
            result = (runner or run_turn)(reservation['problem'],
                                          reservation['state'], reservation['events'], payload)
            # 모델 요청 시간과 도구·정책을 포함한 전체 턴 시간을 덮어쓰지 않고 구분한다.
            result['response'].setdefault('usage', {})['turn_wall_seconds'] = round(monotonic() - started, 4)
        except Exception as error:
            release_failed_turn()
            if isinstance(error, (TutorModelError, TimeoutError)):
                logger.warning('튜터 모델 요청 실패: session=%s, reason=%s', session_id, error)
                raise HTTPException(503, '튜터 모델에 연결하지 못했어요. 저장한 입력으로 다시 시도해 주세요.') from None
            logger.exception('튜터 요청 처리 실패: session=%s', session_id)
            raise HTTPException(503, '도움 생성에 실패했어요. 입력을 보존했으니 다시 시도해 주세요.') from None
        try:
            saved = call(records.finish, owner_id, write=True, session_id=session_id,
                         reservation=reservation, result=result)
        except Exception as error:
            # 롤백으로 남은 예약만 해제한다. 이미 완료한 요청은 같은 번호로 다시 읽을 수 있다.
            release_failed_turn()
            if isinstance(error, HTTPException):
                raise
            logger.exception('튜터 응답 저장 실패: session=%s', session_id)
            raise HTTPException(503, '학습 기록의 저장 상태를 확인하지 못했어요. 입력을 보존했으니 같은 요청으로 다시 시도해 주세요.') from None
        if not saved:
            raise HTTPException(409, '문제나 요청 상태가 바뀌어 이전 응답을 공개하지 않았어요. 최신 기록을 확인해 주세요.')
        return call(records.snapshot, owner_id, session_id=session_id)

    @router.get('/tutor-sessions/{session_id}/visuals/{asset_id}')
    def problem_visual(session_id: Annotated[int, Path(ge=1)],
                       asset_id: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{1,80}$')],
                       owner_id: Annotated[str, Depends(current_owner)]):
        problem = call(records.saved_problem, owner_id, session_id=session_id)
        if not problem.get('visual_problem_package'):
            raise HTTPException(404, '문제에 연결된 원본 그림이 없습니다.')
        from app.tutor.visual_input import load_visual_images
        try:
            images = load_visual_images(database, owner_id=owner_id, problem=problem)
        except (OSError, ValueError, RuntimeError):
            raise HTTPException(503, '문제 그림을 불러오지 못했습니다.') from None
        image = next((item for item in images if item['id'] == asset_id), None)
        if image is None:
            raise HTTPException(404, '문제에 연결된 그림이 없습니다.')
        return Response(content=image['data'], media_type='image/png', headers={'Cache-Control': 'private, no-store'})

    return router

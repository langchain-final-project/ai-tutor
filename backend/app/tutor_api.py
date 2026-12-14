"""사용자 확인·세션 버전·중복 요청을 지키며 실제 튜터 도움을 연결한다."""

from typing import Annotated, Literal
import logging
import sqlite3
from time import monotonic

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db import tutor_sessions as records
from app.db.learning_evidence import completed_events
from app.db.solution_records import ConflictError, solution_connection
from app.tutor.telemetry import TurnTimer
from app.tutor.geometry_assets import geometry_image
from app.tutor.learning_catalog import type_options
from app.tutor.unit_type_matcher import DEFAULT_BANK, get_unit_matcher
from app.tutor.visual_classification import classification_context, needs_visual_classification
from app.tutor.notebook_input import NotebookPage, image_bytes, resolve_notebook
from app.tutor.step_source import StepSource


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
    source: StepSource | None = None


class TutorTurnBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=8, max_length=100, pattern=r'^[A-Za-z0-9_-]+$', strict=True)
    expected_revision: int = Field(ge=0, strict=True)
    intent: Literal['hint', 'submit', 'more_help', 'answer']
    student_text: str = Field(default='', max_length=10000, strict=True)
    steps: list[TutorStepBody] = Field(default_factory=list, max_length=100)
    notebook: list[NotebookPage] | None = Field(default=None, min_length=1, max_length=5)
    notebook_ref: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{8,100}$', strict=True)
    notebook_reset: bool = Field(default=False, strict=True)
    work_input_mode: Literal['handwriting', 'keyboard'] | None = None
    schedule_review: bool = Field(default=False, strict=True)

    def stored_payload(self, exclude):
        # Adding a null source changes the digest of interrupted v1.0.0 requests.
        payload = self.model_dump(exclude=exclude)
        for step in payload['steps']:
            if step['source'] is None:
                del step['source']
        return payload

    @model_validator(mode='after')
    def valid_work(self):
        if len({step.id for step in self.steps}) != len(self.steps) or any(not step.id.strip() for step in self.steps):
            raise ValueError('풀이 줄에는 서로 다른 ID가 필요합니다.')
        if sum((bool(self.notebook), bool(self.notebook_ref), self.notebook_reset)) > 1:
            raise ValueError('필기 이미지 또는 저장된 필기 참조 중 하나만 보내 주세요.')
        if self.notebook and (len({page.id for page in self.notebook}) != len(self.notebook)
                              or sum(len(page.data_url) for page in self.notebook) > 4_000_000):
            raise ValueError('필기 페이지 번호가 중복되었거나 이미지가 너무 큽니다.')
        if self.intent == 'submit' and not self.student_text.strip() and not self.steps and not self.notebook and not self.notebook_ref:
            raise ValueError('풀이 또는 답변을 입력해 주세요.')
        if sum(len(step.text) for step in self.steps) + len(self.student_text) > 24000:
            raise ValueError('한 번의 풀이·답변은 24000자 이내로 입력해 주세요.')
        return self


class PreviewTutorTargetBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    content_text: str = Field(min_length=1, max_length=24000, strict=True)
    expected_input_version_number: int = Field(ge=1, strict=True)


class EndTutorBody(TutorTurnBody):
    # Reuse image/size/ID validation while allowing an entirely empty draft.
    intent: Literal['end'] = 'end'


def create_tutor_router(database, current_owner, *, runner=None, bank_database=DEFAULT_BANK, preparation=None):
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
        except sqlite3.Error as error:
            cause = error
            while cause.__cause__ is not None:
                cause = cause.__cause__
            logger.error('튜터 저장 처리 실패: operation=%s, session=%s, error_type=%s, sqlstate=%s',
                         function.__name__, values.get('session_id'), type(cause).__name__,
                         getattr(cause, 'sqlstate', None))
            raise HTTPException(503, '튜터 저장 구조를 준비한 뒤 다시 시도해 주세요.') from None

    @router.post('/tutor-sessions/{session_id}/voice-question')
    def transcribe_question(response: Response, session_id: Annotated[int, Path(ge=1)], file: Annotated[UploadFile, File()],
                            owner_id: Annotated[str, Depends(current_owner)]):
        from app.tutor.speech_input import MAX_AUDIO_BYTES, SpeechInputError, SpeechTranscriber, validate_audio
        response.headers['Cache-Control'] = 'private, no-store'
        try:
            session = call(records.snapshot, owner_id, session_id=session_id)
            if not session['can_submit'] or (session.get('pending_request') or {}).get('status') == 'running':
                raise HTTPException(409, '현재 요청이 끝난 뒤 음성 질문을 해 주세요.')
            content = file.file.read(MAX_AUDIO_BYTES + 1)
            mime = validate_audio(content, file.content_type)
            # Read ownership/state before the remote request; hold no DB transaction during it.
            return SpeechTranscriber.from_env().transcribe(content, mime)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except SpeechInputError as error:
            raise HTTPException(503, str(error)) from None
        finally:
            file.file.close()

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

    @router.post('/submissions/{submission_id}/tutor-targets')
    def preview_targets(submission_id: Annotated[int, Path(ge=1)], body: PreviewTutorTargetBody,
                        owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.preview_target_options, owner_id, submission_id=submission_id,
                    content_text=body.content_text, expected_input_version_number=body.expected_input_version_number)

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
        session = call(records.create, owner_id, write=True, submission_id=submission_id, bank_database=bank_database, **values)
        if preparation is not None and session['can_submit']:
            preparation.schedule(session['id'], owner_id, session['revision'])
        return session

    @router.get('/tutor-sessions')
    def sessions(owner_id: Annotated[str, Depends(current_owner)],
                 limit: Annotated[int, Query(ge=1, le=100)] = 50):
        return call(records.list_sessions, owner_id, limit=limit, bank_database=bank_database)

    @router.get('/tutor-sessions/{session_id}')
    def read(session_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.snapshot, owner_id, session_id=session_id, bank_database=bank_database)

    @router.post('/tutor-sessions/{session_id}/end')
    def end_tutoring(session_id: Annotated[int, Path(ge=1)], body: EndTutorBody,
                     owner_id: Annotated[str, Depends(current_owner)]):
        payload = body.stored_payload(exclude={'schedule_review'})
        if body.schedule_review:
            payload['schedule_review'] = True
        return call(records.end_session, owner_id, write=True, session_id=session_id, request=payload)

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

    @router.get('/tutor-sessions/{session_id}/learning-evidence')
    def learning_evidence(session_id: Annotated[int, Path(ge=1)], response: Response,
                          owner_id: Annotated[str, Depends(current_owner)],
                          after_turn_id: Annotated[int, Query(ge=0)] = 0,
                          limit: Annotated[int, Query(ge=1, le=100)] = 100):
        page = call(completed_events, owner_id, session_id=session_id, after_turn_id=after_turn_id, limit=limit)
        response.headers['Cache-Control'] = 'private, no-store'
        return page

    @router.post('/tutor-sessions/{session_id}/turns')
    def turn(session_id: Annotated[int, Path(ge=1)], body: TutorTurnBody, response: Response,
             owner_id: Annotated[str, Depends(current_owner)]):
        timer = TurnTimer(body.intent)
        # Keep the digest of older text-only retries unchanged.
        payload = body.stored_payload(exclude={'notebook', 'notebook_ref', 'notebook_reset', 'work_input_mode', 'schedule_review'})
        if body.notebook is not None:
            payload['notebook'] = [page.model_dump() for page in body.notebook]
        if body.notebook_ref is not None:
            payload['notebook_ref'] = body.notebook_ref
        if body.notebook_reset:
            payload['notebook_reset'] = True
        if body.work_input_mode is not None:
            payload['work_input_mode'] = body.work_input_mode
        if body.schedule_review:
            payload['schedule_review'] = True
        try:
            reservation, cached = call(records.reserve, owner_id, write=True, session_id=session_id, request=payload)
        except HTTPException:
            timer.mark('reserve')
            timer.finish(response, status='reserve_failed')
            raise
        timer.mark('reserve')
        if cached is not None:
            if (cached.get('pending_request') or {}).get('status') == 'running':
                response.status_code = 202
            timer.finish(response, status='pending' if response.status_code == 202 else 'replay')
            return cached
        from app.tutor.inference import ModelBusy, TutorModelError
        from app.tutor.session_service import run_turn

        def load_problem_images(problem):
            from app.tutor.visual_input import load_visual_images
            return load_visual_images(database, owner_id=owner_id, problem=problem)

        def release_failed_turn():
            try:
                with solution_connection(database, write=True) as connection:
                    records.fail(connection, session_id=session_id, reservation=reservation)
            except Exception:
                logger.exception('튜터 요청 예약 해제 실패: session=%s', session_id)

        started = monotonic()
        try:
            if preparation is not None:
                prepared = preparation.for_turn(session_id, owner_id, reservation)
                if prepared is not None:
                    reservation['state']['visual_solution'] = prepared
            # 외부 모델 응답을 기다리는 동안 DB 연결·쓰기 잠금을 보유하지 않는다.
            reservation['problem']['session_id'] = session_id
            # Injected runners receive the original image list. The default tutor
            # fetches R2 bytes only after deciding that the image is necessary.
            if runner and reservation['problem'].get('visual_problem_package'):
                reservation['problem']['_visual_images'] = load_problem_images(reservation['problem'])
            working_payload = dict(reservation.get('request', payload))
            if reservation.get('notebook'):
                working_payload.update(notebook=reservation['notebook'], notebook_source_id=reservation['notebook_source_id'])
            if runner and reservation.get('notebook'):
                from app.tutor.notebook_input import notebook_images
                reservation['problem']['_visual_images'] = [*reservation['problem'].get('_visual_images', []),
                                                             *notebook_images(reservation['notebook'])]
            diagram = reservation['problem'].get('geometry_image')
            if (diagram and not reservation['problem'].get('visual_problem_package')
                    and (needs_visual_classification(reservation['problem'])
                         or any(page['has_diagram'] for page in working_payload.get('notebook', [])))):
                content = geometry_image(diagram['question_id'], diagram['sha256'])
                reservation['problem'].setdefault('_visual_images', []).insert(0, {
                    'id': 'geometry-source', 'kind': 'figure', 'source': 'curated_problem_image',
                    'sha256': diagram['sha256'], 'data': content})
            if needs_visual_classification(reservation['problem']):
                try:
                    type_matcher = get_unit_matcher(bank_database)
                except (OSError, ValueError, sqlite3.Error):
                    logger.warning('시각 유형 후보 목록 조회 실패: session=%s', session_id)
                    type_matcher = None
                reservation['problem']['_visual_type_context'] = classification_context(
                    reservation['problem'], type_matcher)
            args = reservation['problem'], reservation['state'], reservation['events'], working_payload
            result = runner(*args) if runner else run_turn(*args, load_problem_images=load_problem_images)
            timer.mark('turn')
            # 모델 요청 시간과 도구·정책을 포함한 전체 턴 시간을 덮어쓰지 않고 구분한다.
            result['response'].setdefault('usage', {})['turn_wall_seconds'] = round(monotonic() - started, 4)
        except Exception as error:
            timer.mark('turn')
            release_failed_turn()
            timer.finish(response, status='failed', usage=getattr(error, 'turn_usage', None))
            if isinstance(error, ModelBusy):
                logger.warning('튜터 모델 대기 한도 초과: session=%s, usage=%s',
                               session_id, getattr(error, 'turn_usage', None))
                raise HTTPException(503, str(error), headers={'Retry-After': '2'}) from None
            if isinstance(error, (TutorModelError, TimeoutError)):
                logger.warning('튜터 모델 요청 실패: session=%s, reason=%s', session_id, error)
                raise HTTPException(503, '튜터 모델에 연결하지 못했어요. 저장한 입력으로 다시 시도해 주세요.') from None
            logger.exception('튜터 요청 처리 실패: session=%s', session_id)
            raise HTTPException(503, '도움 생성에 실패했어요. 입력을 보존했으니 다시 시도해 주세요.') from None
        try:
            saved = call(records.finish, owner_id, write=True, session_id=session_id,
                         reservation=reservation, result=result)
        except Exception as error:
            timer.mark('finish')
            timer.finish(response, status='save_failed', usage=result['response'].get('usage'))
            # 롤백으로 남은 예약만 해제한다. 이미 완료한 요청은 같은 번호로 다시 읽을 수 있다.
            release_failed_turn()
            if isinstance(error, HTTPException):
                raise
            logger.exception('튜터 응답 저장 실패: session=%s', session_id)
            raise HTTPException(503, '학습 기록의 저장 상태를 확인하지 못했어요. 입력을 보존했으니 같은 요청으로 다시 시도해 주세요.') from None
        timer.mark('finish')
        if not saved:
            timer.finish(response, status='stale', usage=result['response'].get('usage'))
            raise HTTPException(409, '문제나 요청 상태가 바뀌어 이전 응답을 공개하지 않았어요. 최신 기록을 확인해 주세요.')
        try:
            snapshot = call(records.snapshot, owner_id, session_id=session_id, bank_database=bank_database)
        except HTTPException:
            timer.mark('snapshot')
            timer.finish(response, status='snapshot_failed', usage=result['response'].get('usage'))
            raise
        timer.mark('snapshot')
        timer.finish(response, result=result['response'])
        return snapshot

    @router.get('/tutor-sessions/{session_id}/notebook-images/{request_id}/{page_id}')
    def notebook_image(session_id: Annotated[int, Path(ge=1)],
                       request_id: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{8,100}$')],
                       page_id: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{1,60}$')],
                       owner_id: Annotated[str, Depends(current_owner)]):
        try:
            with solution_connection(database) as connection:
                records.saved_problem(connection, session_id=session_id, owner_id=owner_id)
                pages, _ = resolve_notebook(connection, session_id=session_id,
                                             request={'notebook_ref': request_id})
                page = next((page for page in pages if page['id'] == page_id), None)
                if page is None:
                    raise LookupError()
                content = image_bytes(page)
        except (LookupError, ValueError):
            raise HTTPException(404, '저장된 필기 이미지를 찾을 수 없어요.') from None
        return Response(content=content, media_type='image/png', headers={'Cache-Control': 'private, no-store'})

    @router.get('/tutor-sessions/{session_id}/visuals/{asset_id}')
    def problem_visual(session_id: Annotated[int, Path(ge=1)],
                       asset_id: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{1,80}$')],
                       owner_id: Annotated[str, Depends(current_owner)]):
        problem = call(records.saved_problem, owner_id, session_id=session_id)
        if not problem.get('visual_problem_package'):
            raise HTTPException(404, '문제에 연결된 원본 그림이 없습니다.')
        from app.tutor.visual_input import load_visual_images
        try:
            images = load_visual_images(database, owner_id=owner_id, problem=problem, asset_id=asset_id)
        except (OSError, ValueError, RuntimeError):
            raise HTTPException(503, '문제 그림을 불러오지 못했습니다.') from None
        image = next((item for item in images if item['id'] == asset_id), None)
        if image is None:
            raise HTTPException(404, '문제에 연결된 그림이 없습니다.')
        return Response(content=image['data'], media_type='image/png', headers={'Cache-Control': 'private, no-store'})

    return router

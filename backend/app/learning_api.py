"""로그인 사용자의 최소 학습 경로 생성·재개·다음 시도를 연결한다."""

from typing import Annotated
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from app.db import learning_paths as records
from app.db.solution_records import ConflictError, solution_connection
from app.tutor.learning_catalog import warm_recommendation_index
from app.tutor.unit_type_matcher import DEFAULT_BANK


class StartLearningBody(BaseModel):
    model_config = ConfigDict(extra='forbid')


class OpenBankPracticeBody(StartLearningBody):
    start_tutor: bool = Field(default=False, strict=True)


class NextLearningBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0, strict=True)


def create_learning_router(database, current_owner, *, bank_database=DEFAULT_BANK):
    router = APIRouter(tags=['학습 경로'])

    def call(function, owner_id, *, write=False, **values):
        try:
            if write:
                warm_recommendation_index(bank_database)
            with solution_connection(database, write=write) as connection:
                return function(connection, owner_id=owner_id, bank_database=bank_database, **values)
        except ConflictError as error:
            raise HTTPException(409, str(error)) from None
        except LookupError:
            raise HTTPException(404, '학습 경로 또는 문제가 없거나 접근 권한이 없습니다.') from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except sqlite3.Error:
            raise HTTPException(503, '학습 저장 구조를 준비한 뒤 다시 시도해 주세요.') from None

    @router.get('/tutor-sessions/{session_id}/learning-path')
    def for_session(session_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.get_for_session, owner_id, session_id=session_id)

    @router.post('/tutor-sessions/{session_id}/learning-path')
    def start(session_id: Annotated[int, Path(ge=1)], body: StartLearningBody,
              owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.create, owner_id, write=True, source_session_id=session_id)

    @router.get('/tutor-sessions/{session_id}/learning-availability')
    def availability(session_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.availability, owner_id, session_id=session_id)

    @router.get('/learning-paths')
    def listing(owner_id: Annotated[str, Depends(current_owner)], limit: Annotated[int, Query(ge=1, le=100)] = 50):
        return call(records.list_paths, owner_id, limit=limit)

    @router.post('/tutor-sessions/{session_id}/bank-recommendations/{question_id}/open')
    def open_bank_recommendation(session_id: Annotated[int, Path(ge=1)], question_id: str,
                                 body: OpenBankPracticeBody, owner_id: Annotated[str, Depends(current_owner)]):
        from app.db import tutor_sessions
        from app.db.submissions import (create_photo_submission, create_initial_input_version,
                                        record_ocr_attempt)
        from app.ocr.problem_package import build_problem_package
        from app.student_photo_r2 import R2PhotoStore, PhotoStorageError
        from app.tutor import bank_recommendations as bank
        from app.tutor.bank_assets import QUESTION_ID, question_image
        from zipfile import BadZipFile

        def context(connection):
            source = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=owner_id, include_diagnostics=True)
            problem = tutor_sessions.saved_problem(connection, session_id=session_id, owner_id=owner_id)
            if not bank.completed_source(source, problem):
                raise ConflictError('현재 문제의 튜터링을 마친 뒤 추천 문제를 열어 주세요.')
            return source, problem

        def opened_response(connection, opened):
            if not body.start_tutor:
                return opened
            return bank.start_opened_practice(connection, owner_id=owner_id, source_session_id=session_id,
                question_id=question_id, submission_id=opened['submission_id'], bank_database=bank_database)

        if not QUESTION_ID.fullmatch(question_id):
            raise HTTPException(422, '추천 문제 번호를 확인해 주세요.')
        try:
            with solution_connection(database, write=body.start_tutor) as connection:
                source, problem = context(connection)
                prior = bank.prior_opening(connection, owner_id, session_id, question_id)
                if prior:
                    return opened_response(connection, prior)
                recommended = bank.recommendations(connection, source, problem, owner_id, bank_database)
                item = next((item for item in (recommended or {}).get('items', []) if item['question_id'] == question_id), None)
                if item is None:
                    raise ValueError('현재 추천 목록에 없는 문제예요. 추천 목록을 다시 확인해 주세요.')
            # Archive and optional R2 I/O happen outside the student DB transaction.
            content = question_image(question_id)
            store = R2PhotoStore.from_env()
            r2_asset = store.put(content, 'image/png') if store else None
            result = {'status': 'needs_review', 'text': item['question_text'], 'rotation_ccw': 0, 'issues': [],
                      'bank_reference': {'source_session_id': session_id, 'question_id': question_id,
                                         'type_code': item['type_code'], 'type_name': item['type_name'],
                                         'source': 'problem_bank_label'}}
            package = build_problem_package(content, result, package_id=f'bank-{question_id}')
            package.update(origin='problem_bank', bank_reference=result['bank_reference'])
            result['problem_package'] = package
            with solution_connection(database, write=True) as connection:
                context(connection)  # Recheck source ownership and version after external I/O.
                prior = bank.prior_opening(connection, owner_id, session_id, question_id)
                if prior:
                    return opened_response(connection, prior)
                ids = create_photo_submission(connection, owner_id=owner_id,
                    original_filename=bank.filename(session_id, question_id), mime_type='image/png',
                    image_content=content, r2_asset=r2_asset)
                ocr_id = record_ocr_attempt(connection, submission_id=ids['submission_id'], owner_id=owner_id,
                    model_name='problem-bank-labels', pipeline_version='bank-recommendation-v1', result=result)
                create_initial_input_version(connection, submission_id=ids['submission_id'], owner_id=owner_id,
                                             ocr_result_id=ocr_id)
                return opened_response(connection, {'submission_id': ids['submission_id']})
        except ConflictError as error:
            raise HTTPException(409, str(error)) from None
        except LookupError:
            raise HTTPException(404, '문제 또는 튜터 기록에 접근할 수 없습니다.') from None
        except (ValueError, KeyError, FileNotFoundError) as error:
            raise HTTPException(422, '추천 문제의 원문·이미지를 확인하지 못했어요. 추천 목록을 다시 확인해 주세요.') from None
        except PhotoStorageError:
            raise HTTPException(503, '추천 문제 이미지를 저장하지 못했어요. 다시 시도해 주세요.') from None
        except (OSError, BadZipFile):
            raise HTTPException(503, '추천 문제의 원본 파일을 읽지 못했어요. 잠시 후 다시 시도해 주세요.') from None

    @router.get('/learning-paths/{path_id}')
    def read(path_id: Annotated[int, Path(ge=1)], owner_id: Annotated[str, Depends(current_owner)]):
        return call(records.snapshot, owner_id, path_id=path_id)

    @router.post('/learning-paths/{path_id}/next')
    def next_activity(path_id: Annotated[int, Path(ge=1)], body: NextLearningBody,
                      owner_id: Annotated[str, Depends(current_owner)]):
        from app.db import help_reviews
        with solution_connection(database) as connection:
            try:
                path = records._owned(connection, path_id, owner_id)
            except LookupError:
                raise HTTPException(404, '학습 경로에 접근할 수 없습니다.') from None
        if help_reviews.is_help_path(path):
            from app.tutor.help_review_open import open_review
            try:
                return open_review(database, path_id=path_id, owner_id=owner_id, bank_database=bank_database,
                                   expected_revision=body.expected_revision)
            except ConflictError as error:
                raise HTTPException(409, str(error)) from None
            except (ValueError, KeyError) as error:
                raise HTTPException(422, '같은 유형의 복습 문제를 확인하지 못했어요. 목록을 다시 확인해 주세요.') from None
            except (OSError, sqlite3.Error, RuntimeError):
                raise HTTPException(503, '복습 문제를 준비하지 못했어요. 예약은 유지했으니 다시 시도해 주세요.') from None
        return call(records.advance, owner_id, write=True, path_id=path_id, **body.model_dump())

    return router

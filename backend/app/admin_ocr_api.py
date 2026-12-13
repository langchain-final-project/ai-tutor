"""Administrator-only OCR comparison and corrections; preserves student records."""

import logging
import sqlite3
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.admin_ocr_document import OcrCorrectionDocument
from app.admin_ocr_sections import ReviewedSections
from app.auth import require_admin, positive_setting, require_session_profile
from app.db.admin_ocr_reviews import (
    list_ocr_reviews, get_ocr_review_detail, get_ocr_review_photo,
    save_ocr_correction, AdminCorrectionConflict,
)
from app.db.admin_ocr_training import add_training_sample, save_reviewed_sections, ReviewConflict, ReviewStorageUnavailable
from app.db.submissions import submission_connection
from app.student_photo_r2 import PhotoStorageError, read_photo_bytes
from app.submission_api import InputBody


logger = logging.getLogger(__name__)


class AdminOcrSections(BaseModel):
    body: str | None = None
    table: str | None = None
    visual: str | None = None
    unreadable: str | None = None


class ReviewedSample(BaseModel):
    sample_id: str
    status: Literal["draft", "queued", "trained", "withdrawn"]
    target_scope: Literal["qwen_body_equations_choices", "hybrid_full_transcription"]


class AdminOcrAttempt(BaseModel):
    ocr_result_id: int
    provider: str
    model: str
    status: Literal['completed', 'failed']
    finish_reasons: list[str]
    issues: list[str]
    text: str


class AdminOcrReviewSummary(BaseModel):
    review_id: str
    candidate_status: Literal['unclassified', 'classified'] | None = None
    type_match: dict | None = None
    created_at: str
    original_filename: str
    student_name: str | None
    recognized_equation: str | None
    confirmed_equation: str | None
    version_number: int | None
    confirmed_at: str | None
    is_modified: bool | None
    has_student_edit: bool
    status: Literal['pending', 'failed']
    failure_code: str | None
    admin_corrected_text: str | None
    admin_revision: int
    admin_corrected_at: str | None
    admin_corrected_by: str | None
    admin_correction_stale: bool


class AdminOcrReviewDetail(AdminOcrReviewSummary):
    recognized_sections: AdminOcrSections | None = None
    reviewed_sections: ReviewedSections | None = None
    reviewed_sample: ReviewedSample | None = None
    reviewed_body: str | None = None
    ocr_training_available: bool = False
    ocr_model_attempts: list[AdminOcrAttempt] = Field(default_factory=list)
    ocr_source: dict | None = None
    ocr_source_is_student_basis: bool = False
    ocr_attempts: list[dict] = Field(default_factory=list)
    ocr_document: dict | None = None
    admin_correction_document: dict | None = None
    admin_correction_history: list[dict] = Field(default_factory=list)
    admin_ocr_source_stale: bool = False


class AdminOcrCorrectionBody(InputBody):
    # Reuse the existing student input text constraints, including its length limit.
    expected_version_number: int | None = Field(ge=1, strict=True)
    expected_admin_revision: int = Field(ge=0, strict=True)
    correction_document: OcrCorrectionDocument | None = None
    expected_ocr_result_id: str | None = Field(default=None, strict=True, pattern=r'^[1-9][0-9]*$')

    @model_validator(mode='after')
    def coherent_document(self):
        if self.correction_document is not None:
            if 'expected_ocr_result_id' not in self.model_fields_set:
                raise ValueError('기준 OCR 결과 ID를 함께 보내 주세요.')
            if self.correction_document.body != self.content_text:
                raise ValueError('문서 본문과 저장 본문이 일치하지 않습니다.')
            # Reuse the existing text-field budget without imposing a new total
            # cap that would force administrators to drop whole OCR sections.
            maximum = next(meta.max_length for meta in InputBody.model_fields['content_text'].metadata if hasattr(meta, 'max_length'))
            def check_strings(value):
                if isinstance(value, str) and len(value) > maximum:
                    raise ValueError(f'각 편집 입력은 기존 입력 한도인 {maximum}자 이하여야 합니다.')
                if isinstance(value, dict):
                    for item in value.values():
                        check_strings(item)
                if isinstance(value, list):
                    for item in value:
                        check_strings(item)
            check_strings(self.correction_document.model_dump())
        return self


class AdminOcrReviewPage(BaseModel):
    items: list[AdminOcrReviewSummary]
    next_cursor: str | None


class AdminOcrTrainingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version_number: int = Field(ge=1, strict=True)
    final_text: str | None = Field(default=None, min_length=1, max_length=24000, strict=True)
    reviewed_sections: ReviewedSections | None = None
    expected_review_sample_id: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,18}$")

    @model_validator(mode="after")
    def one_payload(self):
        if (self.final_text is None) == (self.reviewed_sections is None):
            raise ValueError("본문 검수본 또는 전체 검수 항목 중 하나를 보내 주세요.")
        return self


class AdminOcrSectionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version_number: int = Field(ge=1, strict=True)
    reviewed_sections: ReviewedSections
    expected_review_sample_id: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,18}$")


class AdminOcrTrainingSaved(BaseModel):
    sample_id: str
    status: Literal["draft", "queued", "trained", "withdrawn"]
    created: bool
    target_scope: Literal["qwen_body_equations_choices", "hybrid_full_transcription"]
    training_started: Literal[False]


def create_admin_ocr_router(*, database, auth_engine):
    page_size = positive_setting('ADMIN_PAGE_SIZE', 25)

    def admin_access(request: Request, response: Response):
        response.headers['Cache-Control'] = 'private, no-store'
        try:
            require_admin(auth_engine, request)
        except SQLAlchemyError as error:
            raise HTTPException(503, 'Database unavailable') from error

    router = APIRouter(prefix='/admin/ocr-reviews', tags=['관리자 OCR 검토'], dependencies=[Depends(admin_access)])

    def store_review(body, request, response, review_id, *, queue):
        profile = require_session_profile(auth_engine, request)
        payload = ({"reviewed_sections": body.reviewed_sections.model_dump(),
                    "expected_review_sample_id": body.expected_review_sample_id}
                   if body.reviewed_sections is not None else {"final_text": body.final_text})
        try:
            operation = add_training_sample if queue else save_reviewed_sections
            result = operation(auth_engine, submission_id=review_id,
                expected_version_number=body.expected_version_number,
                reviewer_id=profile.user_id, **payload)
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from error
        except PermissionError as error:
            raise HTTPException(403, str(error)) from error
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except ReviewStorageUnavailable as error:
            raise HTTPException(503, str(error)) from error
        except SQLAlchemyError as error:
            logger.exception("관리자 OCR 검수본 저장 실패")
            raise HTTPException(503, "검수본을 저장하지 못했습니다. 저장 상태를 확인해 주세요.") from error
        if not result["created"]:
            response.status_code = 200
        return result

    def read_record(callback, *, write=False):
        try:
            with submission_connection(database, write=write) as connection:
                return callback(connection)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except AdminCorrectionConflict as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except (sqlite3.Error, psycopg.Error, SQLAlchemyError) as error:
            logger.exception('관리자 OCR 검토 처리 실패')
            raise HTTPException(503, 'Database unavailable') from error

    @router.get('', response_model=AdminOcrReviewPage)
    def read_reviews(
        modified: bool | None = None,
        candidate_status: Literal['unclassified', 'classified'] | None = None,
        cursor: int | None = Query(default=None, gt=0, le=9223372036854775807),
        status: Literal['pending', 'failed'] | None = None,
        q: str = '',
        date_from: date | None = None,
        date_to: date | None = None,
        sort: Literal['newest', 'oldest'] = 'newest',
    ):
        if date_from and date_to and date_from > date_to:
            raise HTTPException(422, '시작 날짜는 종료 날짜보다 늦을 수 없습니다.')
        def boundary(value, *, following=False):
            if value is None:
                return None
            try:
                # Dates selected by administrators are Korean calendar dates.
                local = datetime.combine(value, time.min, tzinfo=timezone(timedelta(hours=9)))
                local += timedelta(days=int(following))
                return local.astimezone(UTC).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
            except (ValueError, OverflowError) as error:
                raise HTTPException(422, '검색 가능한 날짜 범위를 확인해 주세요.') from error
        start, until = boundary(date_from), boundary(date_to, following=True)
        return read_record(lambda connection: list_ocr_reviews(
            connection, modified=modified, cursor=cursor, page_size=page_size,
            status=status,
            candidate_status=candidate_status,
            q=q, date_from=start, date_until=until, sort=sort,
        ))

    @router.get('/{review_id}', response_model=AdminOcrReviewDetail)
    def read_review(review_id: int = Path(gt=0, le=9223372036854775807)):
        return read_record(lambda connection: get_ocr_review_detail(connection, review_id))

    @router.patch('/{review_id}', response_model=AdminOcrReviewDetail)
    def edit_review(request: Request, body: AdminOcrCorrectionBody,
                    review_id: int = Path(gt=0, le=9223372036854775807)):
        try:
            reviewer_id = require_session_profile(auth_engine, request).user_id
        except SQLAlchemyError as error:
            raise HTTPException(503, 'Database unavailable') from error
        return read_record(lambda connection: save_ocr_correction(
            connection, review_id=review_id, content_text=body.content_text, reviewer_id=reviewer_id,
            expected_version_number=body.expected_version_number,
            expected_admin_revision=body.expected_admin_revision,
            correction_document=body.correction_document.model_dump(mode='json') if body.correction_document is not None else None,
            expected_ocr_result_id=body.expected_ocr_result_id,
        ), write=True)

    @router.get('/{review_id}/photo')
    def read_photo(review_id: int = Path(gt=0, le=9223372036854775807)):
        photo = read_record(lambda connection: get_ocr_review_photo(connection, review_id))
        try:
            content = read_photo_bytes(photo)
        except PhotoStorageError as error:
            raise HTTPException(503, str(error)) from error
        return Response(content=content, media_type=photo['mime_type'], headers={
            'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
        })

    @router.post(
        "/{review_id}/training-samples",
        response_model=AdminOcrTrainingSaved,
        status_code=201,
    )
    def approve_training_data(
        body: AdminOcrTrainingBody,
        request: Request,
        response: Response,
        review_id: int = Path(gt=0, le=9223372036854775807),
    ):
        return store_review(body, request, response, review_id, queue=True)

    @router.post("/{review_id}/reviewed-sections", response_model=AdminOcrTrainingSaved, status_code=201)
    def save_reviewed_data(body: AdminOcrSectionsBody, request: Request, response: Response,
                          review_id: int = Path(gt=0, le=9223372036854775807)):
        return store_review(body, request, response, review_id, queue=False)

    return router

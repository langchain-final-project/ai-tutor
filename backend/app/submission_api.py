# 텍스트·사진 질문 접수와 확인 API

from contextlib import asynccontextmanager
from io import BytesIO
from hashlib import sha256
import logging
import os
from pathlib import Path
import secrets
import sqlite3
from time import monotonic
from typing import Annotated, Callable, Literal
from urllib.parse import quote
import warnings

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.db.submissions import (
    create_equation_submission,
    create_photo_submission,
    create_text_submission,
    get_input_version_history,
    get_ocr_history,
    get_submission,
    get_uploaded_photo,
    save_and_confirm_input,
    save_student_input_version,
    submission_connection,
)
from app.db import tutor_sessions
from app.db.legacy_mobile_reviews import recover_verified_submissions
from app.db.student_store import PostgresStore, configured_problem_bank, configured_student_database, is_postgres, query_one
from app.student_photo_r2 import R2PhotoStore, PhotoStorageError, read_photo_bytes
from app.ocr_api import create_ocr_router
from app.ocr.problem_package import package_archive, package_source, png_bytes, two_file_package_archive
from app.db.problem_bank_candidates import ensure_candidate_schema
from app.ocr_jobs import OCRJobManager, build_qwen_backend, build_qwen_pipeline
from app.solution_api import create_solution_router
from app.tutor_api import create_tutor_router
from app.learning_api import create_learning_router
from app.diagnostic_api import create_diagnostic_router
from app.db import diagnostics, level_tests
from app.level_test_api import create_level_test_router
from app.mobile_learning_api import create_mobile_learning_router
from app.ocr.llama import OCRError
from app.ocr.quality import check_photo_quality, requires_photo_retake
from app.db.type_matches import ensure_type_match_schema, load_type_match, save_type_match
from app.db.visual_choices import ensure_schema as ensure_visual_choice_schema
from app.tutor.unit_type_matcher import (
    AUTOMATIC_POLICY_VERSION,
    SEARCH_SCOPE as SCOPE,
    VERSION as TYPE_MATCH_VERSION,
    classify_for_tutoring,
    get_unit_matcher,
)
from app.tutor.problem_target import analyze_target
from app.tutor.classification_input import classification_input, classification_input_metadata
from app.tutor.visual_context import VISUAL_CONDITIONS_HEADING
from app.tutor.work_photo import WorkPhotoReads, read_student_work

ROOT = Path(__file__).resolve().parents[2]
MAX_IMAGE_BYTES = 30 * 1024 * 1024
bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)


class VisualSources(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: Literal["qwen", "omniedu"] | None = None
    visual: Literal["qwen", "omniedu", "terra"] | None = None


class InputBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_text: str = Field(
        min_length=1, max_length=24000, strict=True
    )
    expected_version_number: int = Field(ge=1, strict=True)
    visual_sources: VisualSources | None = None


class TextSubmissionBody(BaseModel):
    """튜터 질문은 본문도 받으며 수학 자동 검증은 별도의 지원 범위를 따른다."""

    model_config = ConfigDict(extra="forbid")
    content_text: str = Field(min_length=1, max_length=10000, strict=True)


class EquationSubmissionBody(InputBody):
    """확인한 사진에서 학생이 직접 옮긴 평문 등식 한 개를 별도로 저장한다."""

    content_text: str = Field(min_length=1, max_length=512, strict=True)


class TypeMatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version_number: int = Field(ge=1, strict=True)


class VisualHelpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["hint", "explain"]
    expected_input_version_number: int | None = Field(default=None, ge=1, strict=True)
    target_choice_id: str | None = Field(default=None, pattern=r"^subquestion-[1-9][0-9]?$")


class VisualHelpResult(BaseModel):
    mode: Literal["hint", "explain"]
    message: str
    input_version_number: int | None
    target_choice_id: str | None
    source: Literal["visual_reference"] = "visual_reference"


def _visual_help_revision(submission):
    latest = submission["latest_input"] or {}
    return (
        latest.get("id"), latest.get("confirmed_at"), latest.get("source_ocr_result_id"),
        submission["selected_region"], submission["image_rotation_ccw"],
    )


def _require_practice_photo(connection, submission):
    # 초기 사진 접수 스키마에는 아직 학습 경로가 없을 수 있다.
    activities_table = isinstance(connection, PostgresStore) or query_one(
        connection, "SELECT 1 FROM sqlite_master WHERE type='table' AND name='learning_activities'",
    )
    if activities_table and query_one(connection, """
        SELECT 1 FROM learning_activities a
        JOIN tutor_sessions t ON t.id = a.session_id
        WHERE t.submission_id = ? AND a.mode IN ('independent', 'review')
        LIMIT 1
    """, (submission["id"],)):
        raise HTTPException(409, "독립 풀이와 복습 평가에서는 사진 도움을 사용할 수 없어요.")
    if submission["input_kind"] != "photo":
        raise HTTPException(422, "사진으로 접수한 문제에서 이 도움을 사용할 수 있어요.")


def validate_photo(content: bytes) -> str:
    # 실제 이미지 내용을 검사하고 MIME 형식을 반환
    if not content:
        raise HTTPException(400, "빈 사진 파일입니다.")

    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "사진은 30MB 이하여야 합니다.")

    formats = {
        "JPEG": "image/jpeg",
        "PNG": "image/png",
        "WEBP": "image/webp",
    }

    try:
        with warnings.catch_warnings():
            warnings.simplefilter(
                "error", Image.DecompressionBombWarning
            )

            with Image.open(BytesIO(content)) as image:
                mime_type = formats.get(image.format)

                if mime_type is None:
                    raise HTTPException(
                        415, "JPEG·PNG·WebP 사진을 사용해 주세요."
                    )

                if image.width * image.height > 20_000_000:
                    raise HTTPException(
                        413, "사진은 2천만 픽셀 이하여야 합니다."
                    )

                if getattr(image, "n_frames", 1) != 1:
                    raise HTTPException(
                        415, "움직이는 이미지 대신 사진을 사용해 주세요."
                    )

                image.verify()

            with Image.open(BytesIO(content)) as image:
                image.load()

    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(
            413, "이미지 크기가 너무 큽니다."
        ) from None

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
    ):
        raise HTTPException(
            400, "이미지를 정상적으로 읽을 수 없습니다."
        ) from None

    return mime_type


def create_submission_app(
    database: str | Path | None = None,
    *,
    dev_token: str | None = None,
    owner_id: str | None = None,
    owner_dependency: Callable[..., str] | None = None,
    pipeline_factory=build_qwen_pipeline,
    type_bank_database: str | Path | None = None,
    tutor_runner=None,
) -> FastAPI:
    database = database if database is not None else configured_student_database(
        str(ROOT / "data/problem_bank/didgo.sqlite3"))
    if not is_postgres(database):
        database = Path(database)

    photo_store = R2PhotoStore.from_env()
    if photo_store is not None and not is_postgres(database):
        raise ValueError("R2 사진 저장에는 Neon 학생 DB가 필요합니다.")

    token = (
        dev_token
        if dev_token is not None
        else os.getenv("DIDGO_API_TOKEN")
    )
    owner = (
        owner_id
        if owner_id is not None
        else os.getenv("DIDGO_DEV_USER_ID", "local-student")
    )

    type_bank = configured_problem_bank(database, type_bank_database)
    manager = OCRJobManager(database, pipeline_factory=pipeline_factory, bank_database=type_bank)
    from app.tutor.preparation import TutorPreparation
    preparation = TutorPreparation(database) if tutor_runner is None else None

    @asynccontextmanager
    async def lifespan(_app):
        from app.db.photo_help import ensure_schema as ensure_photo_help_schema

        with submission_connection(database, write=True) as connection:
            from app.db.learning_paths import review_policy_counts
            from app.tutor.learning_catalog import POLICY_VERSION
            counts = review_policy_counts(connection)
            pending = sum(n for policy, n in counts.items() if policy != POLICY_VERSION)
            if pending:
                logger.warning('복습 정책 전환 대기 %d건. 해당 경로만 읽기 전용입니다. REVIEW_POLICY.md를 확인하세요.', pending)
            ensure_candidate_schema(connection)
            ensure_type_match_schema(connection)
            ensure_visual_choice_schema(connection)
            ensure_photo_help_schema(connection)
            diagnostics.migrate(connection)
            level_tests.migrate(connection)
            level_tests.link_submitted_evidence(connection)
            recover_verified_submissions(connection)
        # DB 복구와 모델 작업의 종료 대기는 별도 스레드에서 처리한다.
        await run_in_threadpool(manager.start)
        try:
            yield
        finally:
            if preparation is not None:
                await run_in_threadpool(preparation.shutdown)
            await run_in_threadpool(manager.shutdown)

    app = FastAPI(title="딛고 질문·풀이 검증 API", lifespan=lifespan)
    app.state.ocr_jobs = manager
    app.state.tutor_preparation = preparation

    @app.exception_handler(PhotoStorageError)
    async def unavailable_photos(_request, error):
        return JSONResponse(status_code=503, content={"detail": str(error)})

    def current_owner(
        credentials: Annotated[
            HTTPAuthorizationCredentials | None,
            Depends(bearer),
        ],
    ) -> str:
        if not token or not owner.strip():
            raise HTTPException(
                503, "서버의 개발용 계정 설정이 필요합니다."
            )

        if credentials is None or not secrets.compare_digest(
            credentials.credentials.encode("utf-8"),
            token.encode("utf-8"),
        ):
            raise HTTPException(
                401,
                "인증이 필요합니다.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return owner

    if owner_dependency is not None:
        current_owner = owner_dependency

    @app.exception_handler(LookupError)
    async def missing_submission(_request, _error):
        return JSONResponse(
            status_code=404,
            content={
                "detail": "문제가 없거나 접근 권한이 없습니다."
            },
        )

    @app.exception_handler(ValueError)
    async def invalid_input(_request, error):
        return JSONResponse(
            status_code=422,
            content={"detail": str(error)},
        )

    @app.exception_handler(sqlite3.IntegrityError)
    async def conflicting_data(_request, _error):
        return JSONResponse(
            status_code=409,
            content={
                "detail": "저장 상태가 충돌했습니다. 다시 조회해 주세요."
            },
        )

    @app.exception_handler(sqlite3.OperationalError)
    async def unavailable_database(_request, _error):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "DB 연결·마이그레이션 또는 사용 상태를 확인해 주세요."
            },
        )

    def check_editable(
        connection, submission_id, student_id, expected
    ):
        current = get_submission(
            connection,
            submission_id=submission_id,
            owner_id=student_id,
        )
        latest = current["latest_input"]

        if latest is None:
            raise HTTPException(
                409, "OCR 처리가 완료된 뒤 내용을 수정해 주세요."
            )

        if latest["version_number"] != expected:
            raise HTTPException(
                409, "내용이 변경되었습니다. 다시 조회해 주세요."
            )

    @app.get("/health")
    def health():
        with submission_connection(database) as connection:
            connection.execute("SELECT 1")

        return {"status": "ok", "database": "postgresql" if is_postgres(database) else "sqlite"}

    @app.post("/submissions/text", status_code=201)
    def submit_text(
        body: TextSubmissionBody,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        """질문과 확인 대기 중인 첫 입력 버전을 함께 저장한다."""
        with submission_connection(database, write=is_postgres(database)) as connection:
            ids = create_text_submission(
                connection, owner_id=student_id, content_text=body.content_text,
            )
            return get_submission(
                connection, submission_id=ids["submission_id"], owner_id=student_id,
            )

    @app.post("/submissions/photo", status_code=201)
    def upload_photo(
        files: Annotated[
            list[UploadFile],
            File(min_length=1, max_length=1, json_schema_extra={"items": {
                "type":"string", "format":"binary",
            }}),
        ],
        student_id: Annotated[str, Depends(current_owner)],
    ):
        upload = files[0]

        try:
            content = upload.file.read(MAX_IMAGE_BYTES + 1)
            mime_type = validate_photo(content)

            filename = Path(
                (upload.filename or "photo").replace("\\", "/")
            ).name

            if not filename.strip() or len(filename) > 255:
                raise HTTPException(422, "파일명을 확인해 주세요.")

            photo_quality = check_photo_quality(content)
            photo_quality["retake_required"] = requires_photo_retake(photo_quality)

            # 재촬영 대상은 제출 ID를 발급하지 않아 OCR을 시작할 수 없다.
            if photo_quality["retake_required"]:
                raise HTTPException(422, detail={
                    "code": "photo_retake_required",
                    "message": "문제 전체가 선명하게 보이도록 사진을 다시 촬영해 주세요.",
                    "photo_quality": photo_quality,
                })

            # Remote I/O precedes the DB transaction; failed uploads create no submission.
            r2_asset = photo_store.put(content, mime_type) if photo_store else None
            with submission_connection(database, write=is_postgres(database)) as connection:
                ids = create_photo_submission(
                    connection,
                    owner_id=student_id,
                    original_filename=filename,
                    mime_type=mime_type,
                    image_content=content,
                    r2_asset=r2_asset,
                )

                submission = get_submission(
                    connection,
                    submission_id=ids["submission_id"],
                    owner_id=student_id,
                )

            submission["photo_quality"] = photo_quality
            return submission

        finally:
            upload.file.close()

    def work_photo_revision(session_id: int, student_id: str, expected_revision: int | None) -> int:
        try:
            with submission_connection(database) as connection:
                session = tutor_sessions.snapshot(connection, session_id=session_id, owner_id=student_id)
        except LookupError as error:
            raise HTTPException(404, "튜터 기록을 찾을 수 없어요.") from error
        if expected_revision is not None and session["revision"] != expected_revision:
            raise HTTPException(409, "풀이 상태가 바뀌었어요. 최신 상태에서 다시 읽어 주세요.")
        if not session["can_submit"] or (session["pending_request"] or {}).get("status") == "running":
            raise HTTPException(409, "현재 풀이를 확인한 뒤 사진을 올려 주세요.")
        return session["revision"]

    work_photo_reads = WorkPhotoReads()

    @app.post("/tutor-sessions/{session_id}/work-photo")
    def recognize_work_photo(
        session_id: int,
        file: Annotated[UploadFile, File()],
        student_id: Annotated[str, Depends(current_owner)],
        expected_revision: Annotated[int | None, Query(ge=0)] = None,
        visual_work: Annotated[bool, Form()] = False,
    ):
        try:
            revision = work_photo_revision(session_id, student_id, expected_revision)
            content = file.file.read(MAX_IMAGE_BYTES + 1)
        finally:
            file.file.close()
        validate_photo(content)
        started = monotonic()
        image_digest = sha256(content).hexdigest()
        transcription_status = 'ok'
        reused = False
        try:
            backend = build_qwen_backend()

            def recognize():
                return (read_student_work(backend, content, visual_work=True) if visual_work
                        else read_student_work(backend, content))

            if expected_revision is None:
                # Legacy uploads request a fresh read on each explicit attempt.
                lines = recognize()
            else:
                key = (student_id, session_id, revision, image_digest, visual_work,
                       getattr(backend, 'model_name', None), getattr(backend, 'url', None))
                lines, reused = work_photo_reads.read(key, recognize)
        except (OCRError, ValueError) as error:
            logger.warning("풀이 사진 인식 실패: session=%s, reason=%s", session_id, error)
            if not visual_work:
                raise HTTPException(503, "풀이 사진을 인식하지 못했어요. 다시 시도하거나 직접 입력해 주세요.") from error
            # Keep the legacy diagram path, but never mistake a failed read for
            # evidence that a page's previous transcription has been erased.
            transcription_status = 'failed'
            lines = []
        work_photo_revision(session_id, student_id, revision)
        if not lines and not visual_work:
            raise HTTPException(422, "읽을 풀이를 찾지 못했어요. 풀이가 잘 보이는 사진으로 다시 올려 주세요.")

        # Recognition alone saves no turn; notebook submissions retain the original separately.
        return {"lines": lines, "transcription_status": transcription_status, "transcription_reused": reused,
                "recognition_seconds": round(monotonic() - started, 3),
                "image_sha256": image_digest, "session_revision": revision}

    @app.post("/submissions/{submission_id}/equation", status_code=201)
    def submit_photo_equation(
        submission_id: int,
        body: EquationSubmissionBody,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        # 원문 확인·버전 검사와 파생 문제 생성을 같은 쓰기 잠금 안에서 처리한다.
        with submission_connection(database, write=True) as connection:
            source = get_submission(
                connection, submission_id=submission_id, owner_id=student_id,
            )
            latest = source["latest_input"]
            if source["input_kind"] != "photo" or latest is None or latest["confirmed_at"] is None:
                raise HTTPException(409, "사진의 인식 내용을 먼저 확인해 주세요.")
            if latest["version_number"] != body.expected_version_number:
                raise HTTPException(409, "사진의 인식 내용이 변경되었습니다. 다시 조회해 주세요.")
            ids = create_equation_submission(
                connection, source_submission_id=submission_id, owner_id=student_id,
                content_text=body.content_text, expected_version_number=body.expected_version_number,
            )
            return get_submission(
                connection, submission_id=ids["submission_id"], owner_id=student_id,
            )

    @app.get("/submissions/{submission_id}")
    def read_submission(
        submission_id: int,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        with submission_connection(database) as connection:
            return get_submission(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
            )

    @app.get("/submissions/{submission_id}/package")
    def download_problem_package(
        submission_id: int,
        student_id: Annotated[str, Depends(current_owner)],
        format: Literal["web", "handoff"] | None = None,
    ):
        with submission_connection(database) as connection:
            current = get_submission(connection, submission_id=submission_id, owner_id=student_id)
            package = current.get("problem_package")
            if package is None:
                raise HTTPException(409, "문제 자료가 준비되지 않았습니다. 사진 인식이 완료된 뒤 다시 시도해 주세요.")
            photo = get_uploaded_photo(connection, submission_id=submission_id, owner_id=student_id)
        try:
            archive = (two_file_package_archive if format == "handoff" or (
                format is None and package.get("ocr_pipeline") == "qwen-terra"
            ) else package_archive)
            content = archive(read_photo_bytes(photo), package)
        except ValueError as error:
            raise HTTPException(409, "문제 자료를 원본과 일치시킬 수 없습니다. 사진을 다시 인식해 주세요.") from error
        return Response(
            content=content, media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="problem-{submission_id}-v{package["input_version_number"]}.zip"',
                     "Cache-Control": "no-store"},
        )

    @app.post("/submissions/{submission_id}/visual-help")
    def visual_help(
        submission_id: int,
        body: VisualHelpBody,
        response: Response,
        student_id: Annotated[str, Depends(current_owner)],
    ) -> VisualHelpResult:
        from app.db import photo_help as history
        from app.tutor.session_model import TutorModelError
        from app.tutor.vision_model import generate_visual_help, visual_help_model_settings

        model_settings = visual_help_model_settings() if body.mode == "explain" else None
        with submission_connection(database, write=True) as connection:
            current = get_submission(connection, submission_id=submission_id, owner_id=student_id)
            _require_practice_photo(connection, current)
            revision = _visual_help_revision(current)
            latest = current["latest_input"] or {}
            version = latest.get("version_number")
            if ("expected_input_version_number" in body.model_fields_set
                    and body.expected_input_version_number != version):
                raise HTTPException(409, "문제가 바뀌었어요. 최신 사진과 소문항을 다시 확인해 주세요.")
            target = ""
            if body.target_choice_id is not None:
                if not latest.get("confirmed_at") or body.expected_input_version_number is None:
                    raise HTTPException(409, "최신 문제 내용을 확인한 뒤 소문항을 선택해 주세요.")
                stem = latest["content_text"].partition(VISUAL_CONDITIONS_HEADING)[0]
                target = next((item["target_text"] for item in analyze_target(stem)["choices"]
                               if item["id"] == body.target_choice_id), "")
                if not target:
                    raise HTTPException(422, "확인한 문제에서 소문항을 다시 선택해 주세요.")
            elif latest.get("confirmed_at"):
                target = latest["content_text"]
            reservation, message = history.reserve(
                connection, submission_id=submission_id, revision=revision, version=version,
                choice=body.target_choice_id, mode=body.mode,
                cache_variant=model_settings.explanation_cache_variant() if model_settings else None,
            )
            if reservation is None and message is None:
                raise HTTPException(409, "같은 사진의 도움을 준비하고 있어요. 잠시 뒤 다시 확인해 주세요.")
            photo = (get_uploaded_photo(connection, submission_id=submission_id, owner_id=student_id)
                     if reservation is not None and body.mode == "explain" else None)

        if reservation is not None:
            saved = False
            try:
                if body.mode == "hint":
                    # 사진 답을 검산하지 않은 상태에서는 생성 문장으로 답을 유출하지 않는다.
                    message = "문제에서 구하라는 것과 그림에 적힌 조건을 하나씩 찾아볼까요?"
                else:
                    content = read_photo_bytes(photo)
                    with package_source(content, current["selected_region"], current["image_rotation_ccw"]) as image:
                        message = generate_visual_help(png_bytes(image), target, mode=body.mode, settings=model_settings)
                with submission_connection(database, write=True) as connection:
                    updated = get_submission(connection, submission_id=submission_id, owner_id=student_id)
                    _require_practice_photo(connection, updated)
                    if _visual_help_revision(updated) != revision or not history.finish(connection, reservation, message):
                        raise HTTPException(409, "도움을 기다리는 동안 문제가 바뀌었어요. 최신 문제로 다시 요청해 주세요.")
                saved = True
            except TutorModelError as error:
                logger.warning("사진 도움 생성 실패: submission=%s", submission_id)
                raise HTTPException(503, "사진 도움을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.") from error
            finally:
                if not saved:
                    try:
                        with submission_connection(database, write=True) as connection:
                            history.release(connection, reservation)
                    except sqlite3.Error:
                        logger.exception("사진 도움 예약 해제 실패: submission=%s", submission_id)

        response.headers["Cache-Control"] = "no-store"
        return VisualHelpResult(mode=body.mode, message=message, input_version_number=version,
                                target_choice_id=body.target_choice_id)

    @app.get("/submissions/{submission_id}/photo")
    def read_photo(
        submission_id: int,
        student_id: Annotated[str, Depends(current_owner)],
        corrected: bool = False,
        selected: bool = False,
    ):
        with submission_connection(database) as connection:
            photo = get_uploaded_photo(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
            )

            rotation = 0
            region = None
            if corrected or selected:
                current = get_submission(
                    connection, submission_id=submission_id, owner_id=student_id,
                )
                if corrected:
                    rotation = current["image_rotation_ccw"]
                if selected:
                    region = current["selected_region"]

        photo["image_content"] = read_photo_bytes(photo)
        if corrected or selected:
            with package_source(photo["image_content"], region, rotation) as image:
                content = png_bytes(image)
            suffix = "-selected" if region else ""
            filename = Path(photo["original_filename"]).stem + suffix + "-upright.png"
            return Response(
                content=content,
                media_type="image/png",
                headers={"Content-Disposition": "inline; filename*=UTF-8''" + quote(filename)},
            )

        return Response(
            content=photo["image_content"],
            media_type=photo["mime_type"],
            headers={
                "Content-Disposition":
                    "inline; filename*=UTF-8''"
                    + quote(photo["original_filename"])
            },
        )

    @app.get("/submissions/{submission_id}/input/history")
    def read_input_history(
        submission_id: int,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        with submission_connection(database) as connection:
            return get_input_version_history(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
            )

    @app.get("/submissions/{submission_id}/ocr/history")
    def read_ocr_history(
        submission_id: int,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        with submission_connection(database) as connection:
            return get_ocr_history(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
            )

    @app.patch("/submissions/{submission_id}/input")
    def edit_input(
        submission_id: int,
        body: InputBody,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        with submission_connection(database, write=is_postgres(database)) as connection:
            check_editable(
                connection,
                submission_id,
                student_id,
                body.expected_version_number,
            )

            save_student_input_version(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
                content_text=body.content_text,
                expected_version_number=body.expected_version_number,
                visual_sources=body.visual_sources.model_dump(exclude_none=True) if body.visual_sources is not None else None,
            )

            return get_submission(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
            )

    @app.post("/submissions/{submission_id}/confirm")
    def confirm_input(
        submission_id: int,
        body: InputBody,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        with submission_connection(database, write=is_postgres(database)) as connection:
            check_editable(
                connection,
                submission_id,
                student_id,
                body.expected_version_number,
            )
            save_and_confirm_input(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
                content_text=body.content_text,
                expected_version_number=body.expected_version_number,
                visual_sources=body.visual_sources.model_dump(exclude_none=True) if body.visual_sources is not None else None,
            )
            saved = get_submission(
                connection,
                submission_id=submission_id,
                owner_id=student_id,
            )

        version = saved["latest_input"]["version_number"]
        classify_confirmed_input(submission_id, student_id, version)

        with submission_connection(database) as connection:
            current, _ = confirmed_type_input(
                connection, submission_id, student_id, version,
            )
            return current

    def confirmed_type_input(connection, submission_id, student_id, expected):
        current = get_submission(
            connection, submission_id=submission_id, owner_id=student_id,
        )
        latest = current["latest_input"]
        if not latest or latest["version_number"] != expected:
            raise HTTPException(409, "문제 내용이 변경되었습니다. 최신 내용을 불러와 주세요.")
        if not latest["confirmed_at"]:
            raise HTTPException(409, "문제 내용 확인 완료가 필요합니다.")
        return current, latest

    def classify_confirmed_input(submission_id, student_id, expected, *, force=False):
        with submission_connection(database) as connection:
            current, latest = confirmed_type_input(
                connection, submission_id, student_id, expected,
            )
            cached = load_type_match(connection, latest["id"])

        scope = dict(SCOPE)
        try:
            text, has_visuals = classification_input(current)
            matcher = get_unit_matcher(type_bank)

            def reusable(value):
                return (
                    value
                    and value.get("data_version") == matcher.data_version
                    and value.get("classifier_version") == TYPE_MATCH_VERSION
                    and value.get("selection_policy_version") == AUTOMATIC_POLICY_VERSION
                    and value.get("method") != "manual"
                )

            from app.tutor.type_fallback import (agreed_text_type, needs_type_fallback,
                                                 review_input_type, verified_text_type)
            from app.tutor.visual_classification import POLICY as TYPE_REVIEW_POLICY
            cached_review = bool(cached and cached.get('type_review_policy_version') == TYPE_REVIEW_POLICY)
            if not force and reusable(cached) and (cached_review or not needs_type_fallback(cached, has_visuals)):
                result = cached
            else:
                result = classify_for_tutoring(
                    matcher, text, has_visuals=has_visuals,
                )
                result["input_context"] = classification_input_metadata(current)
                agreed = None if force or has_visuals else agreed_text_type(current, result, matcher)
                if agreed:
                    result = agreed
                elif needs_type_fallback(result, has_visuals):
                    original = result
                    try:
                        result = review_input_type(current, result, matcher, database, student_id)
                        # A fully parsed text equation can have a known bank type
                        # even when the model cannot choose a catalog code.
                        if not has_visuals and (result.get('crosscheck') or {}).get('status') == 'unmapped':
                            result = verified_text_type(current, original, matcher) or result
                    except (RuntimeError, ValueError, OSError, KeyError):
                        logger.warning('유형 보완 응답을 받지 못함: submission_id=%s', submission_id)
                        result = {**original, 'method':'terra_visual_crosscheck', 'status':'needs_review',
                            'selected_type':None, 'scope':None, 'candidates':[], 'classifier_reference':original,
                            'type_review_policy_version':TYPE_REVIEW_POLICY,
                            'crosscheck':{'policy_version':TYPE_REVIEW_POLICY,'status':'pending','verified':False},
                            'reasons':['유형 보완을 완료하지 못했어요. 유형 다시 확인으로 재시도할 수 있어요.']}
                        result = verified_text_type(current, original, matcher) or result
        except Exception:
            logger.exception("내부 유형 분류 실패: submission_id=%s", submission_id)
            result = {
                "classifier_version": TYPE_MATCH_VERSION,
                "data_version": None,
                "selection_policy_version": AUTOMATIC_POLICY_VERSION,
                "purpose": "tutoring_reference",
                "status": "needs_review",
                "method": "retrieval",
                "scope": scope,
                "bank_question_count": 0,
                "bank_type_count": 0,
                "selected_type": None,
                "matched_question_id": None,
                "is_provisional": False,
                "candidates": [],
                "reasons": ["내부 유형 분류를 완료하지 못했습니다."],
                "error_code": "internal_type_classification_failed",
            }

        with submission_connection(database, immediate=True) as connection:
            _, latest = confirmed_type_input(
                connection, submission_id, student_id, expected,
            )
            existing = load_type_match(connection, latest["id"])
            # Explicit refresh runs the reviewer again. Only changed results
            # should add history for this confirmed input version.
            if existing == {**result, "input_version_number": latest["version_number"]}:
                return existing
            if (
                not force and existing
                and existing.get("selection_policy_version") == AUTOMATIC_POLICY_VERSION
                and existing.get("classifier_version") == TYPE_MATCH_VERSION
                and existing.get("data_version") is not None
                and existing.get("method") != "manual"
                and existing.get("scope") == result.get("scope")
                and (
                    result["data_version"] is None
                    or existing["data_version"] == result["data_version"]
                )
                and existing.get('type_review_policy_version') == result.get('type_review_policy_version')
            ):
                return existing
            return save_type_match(connection, latest, result)

    @app.post("/submissions/{submission_id}/type-match")
    def match_type(
        submission_id: int,
        body: TypeMatchBody,
        student_id: Annotated[str, Depends(current_owner)],
    ):
        return classify_confirmed_input(
            submission_id, student_id, body.expected_version_number, force=True,
        )

    app.include_router(create_ocr_router(manager, current_owner))
    app.include_router(create_solution_router(database, current_owner))
    app.include_router(create_tutor_router(database, current_owner, runner=tutor_runner, bank_database=type_bank,
                                         preparation=preparation))
    app.include_router(create_learning_router(database, current_owner, bank_database=type_bank))
    app.include_router(create_diagnostic_router(database, current_owner, bank_database=type_bank))
    app.include_router(create_level_test_router(database, current_owner, bank_database=type_bank))
    app.include_router(create_mobile_learning_router(database, current_owner, bank_database=type_bank))

    return app


app = create_submission_app()

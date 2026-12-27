# 기존 웹 OCR 요청을 R2 및 PostgreSQL 저장소에 연결

from contextlib import asynccontextmanager
from io import BytesIO
import json
import logging
from pathlib import Path
import secrets
from typing import Annotated, Literal
from urllib.parse import quote

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.auth import SESSION_COOKIE, active_session, check_expected_user, token_digest
from app.cloud_photos import get_cloud_photo
from app.cloud_submissions import create_cloud_photo_submission
from app.db.auth import STUDENT_ROLE, users
from app.db.postgres_inputs import save_student_input
from app.db.postgres_queries import get_postgres_submission
from app.db.problem_bank_candidates import prepare_engine_candidates
from app.ocr.images import open_image
from app.ocr.problem_package import package_archive, two_file_package_archive
from app.ocr.quality import check_photo_quality, requires_photo_retake
from app.ocr.selection import crop_photo_region
from app.ocr_api import create_ocr_router
from app.ocr_jobs import build_qwen_pipeline
from app.postgres_classification import (
    InputVersionConflict, classify_postgres_submission,
)
from app.postgres_ocr_jobs import PostgresOCRJobManager
from app.submission_api import (
    InputBody, MAX_IMAGE_BYTES, TypeMatchBody, validate_photo,
)
from app.tutor.unit_type_matcher import DEFAULT_BANK

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


def create_postgres_submission_app(
    engine,
    *,
    dev_token=None,
    owner_id=None,
    pipeline_factory=build_qwen_pipeline,
    type_bank_database=DEFAULT_BANK,
    manager_factory=PostgresOCRJobManager,
) -> FastAPI:
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")
    if dev_token is not None and (
        not isinstance(dev_token, str) or not dev_token.strip()
        or not isinstance(owner_id, str) or not owner_id.strip()
    ):
        raise ValueError("로컬 테스트 토큰과 학생 ID를 확인해 주세요.")

    manager = manager_factory(engine, pipeline_factory=pipeline_factory)
    type_bank = Path(type_bank_database)

    @asynccontextmanager
    async def lifespan(_app):
        # 기존 저장 구조 확인 후 업로드 후보 저장소만 추가
        with engine.connect() as connection:
            for statement in (
                "SELECT id, r2_bucket, r2_key FROM didgo_app.uploaded_problems LIMIT 0",
                "SELECT id, owner_id FROM didgo_app.problem_submissions LIMIT 0",
                "SELECT id, raw_response_json FROM didgo_app.problem_ocr_results LIMIT 0",
                "SELECT id, confirmed_at FROM didgo_app.problem_input_versions LIMIT 0",
                "SELECT id, storage_order, selected_region_json FROM didgo_app.problem_ocr_jobs LIMIT 0",
                "SELECT id, payload_json FROM didgo_app.problem_ocr_job_events LIMIT 0",
                "SELECT input_version_id, result_json FROM didgo_app.problem_input_type_matches LIMIT 0",
            ):
                connection.execute(text(statement))
        await run_in_threadpool(prepare_engine_candidates, engine)
        await run_in_threadpool(manager.start)
        try:
            yield
        finally:
            await run_in_threadpool(manager.shutdown)

    app = FastAPI(title="딛고 사진 제출 API — PostgreSQL", lifespan=lifespan)
    app.state.ocr_jobs = manager
    app.state.database_backend = "postgresql"

    @app.middleware("http")
    async def private_response(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    def current_owner(
        request: Request,
        credentials: Annotated[
            HTTPAuthorizationCredentials | None, Depends(bearer)
        ],
    ) -> str:
        # 실행 스크립트에서 명시한 경우에만 개발용 고정 계정 허용
        if dev_token is not None:
            if credentials is None or not secrets.compare_digest(
                credentials.credentials.encode("utf-8"), dev_token.encode("utf-8")
            ):
                raise HTTPException(401, "인증이 필요합니다.")
            return owner_id

        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            raise HTTPException(401, "인증이 필요합니다.")
        with engine.connect() as connection:
            user = connection.execute(
                select(users.c.id, users.c.role).where(
                    users.c.id == active_session(token_digest(token)).scalar_subquery()
                )
            ).one_or_none()
        if user is None:
            raise HTTPException(401, "인증이 필요합니다.")
        # 다른 탭에서 계정을 바꾼 뒤 이전 화면이 새 계정으로 자료를 요청하는 상황 차단
        check_expected_user(request, user.id)
        if user.role != STUDENT_ROLE:
            raise HTTPException(403, "학생 계정이 필요합니다.")
        return user.id

    @app.exception_handler(LookupError)
    async def missing_record(_request, _error):
        return JSONResponse(status_code=404, content={"detail": "문제가 없거나 접근 권한이 없습니다."})

    @app.exception_handler(InputVersionConflict)
    async def version_conflict(_request, error):
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(ValueError)
    async def invalid_value(_request, error):
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(IntegrityError)
    async def conflicting_record(_request, _error):
        return JSONResponse(status_code=409, content={"detail": "저장 상태가 변경됐습니다. 다시 불러와 주세요."})

    @app.exception_handler(SQLAlchemyError)
    async def database_unavailable(_request, _error):
        return JSONResponse(status_code=503, content={"detail": "DB 연결 또는 저장 상태를 확인해 주세요."})

    @app.exception_handler(BotoCoreError)
    @app.exception_handler(ClientError)
    @app.exception_handler(RuntimeError)
    async def storage_unavailable(_request, error):
        logger.warning("사진 저장·조회 실패: %s", type(error).__name__)
        return JSONResponse(status_code=503, content={"detail": "사진 저장·조회를 완료하지 못했습니다. 저장 상태를 확인해 주세요."})

    def read(submission_id, student_id):
        current = get_postgres_submission(
            engine, submission_id=submission_id, owner_id=student_id
        )
        # 관리자 승인 기반 학습 자료 수집은 별도 연결
        return {**current, "training_collection_available": False}

    def classify(submission_id, student_id, version):
        return classify_postgres_submission(
            engine,
            submission_id=submission_id,
            owner_id=student_id,
            expected_version_number=version,
            type_bank_database=type_bank,
        )

    @app.get("/health")
    def health():
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "postgresql", "photo_storage": "r2"}

    @app.post("/submissions/photo", status_code=201)
    def upload_photo(
        files: Annotated[list[UploadFile], File(min_length=1, max_length=1)],
        student_id: Annotated[str, Depends(current_owner)],
    ):
        upload = files[0]
        try:
            content = upload.file.read(MAX_IMAGE_BYTES + 1)
            mime_type = validate_photo(content)
            filename = Path((upload.filename or "photo").replace("\\", "/")).name
            if not filename.strip() or len(filename) > 255:
                raise HTTPException(422, "파일명을 확인해 주세요.")
            quality = check_photo_quality(content)
            quality["retake_required"] = requires_photo_retake(quality)
            if quality["retake_required"]:
                raise HTTPException(422, detail={
                    "code": "photo_retake_required",
                    "message": "문제 전체가 선명하게 보이도록 다시 촬영해 주세요.",
                    "photo_quality": quality,
                })
            ids = create_cloud_photo_submission(
                engine, owner_id=student_id, original_filename=filename,
                mime_type=mime_type, image_content=content,
            )
            return {**read(ids["submission_id"], student_id), "photo_quality": quality}
        finally:
            upload.file.close()

    @app.get("/submissions/{submission_id}")
    def read_submission(submission_id: int, student_id: Annotated[str, Depends(current_owner)]):
        return read(submission_id, student_id)

    @app.get("/submissions/{submission_id}/photo")
    def read_photo(
        submission_id: int,
        student_id: Annotated[str, Depends(current_owner)],
        corrected: bool = False,
        selected: bool = False,
    ):
        photo = get_cloud_photo(engine, submission_id=submission_id, owner_id=student_id)
        content, filename, mime_type = photo["image_content"], photo["original_filename"], photo["mime_type"]
        if corrected or selected:
            current = read(submission_id, student_id)
            region = current["selected_region"] if selected else None
            rotation = current["image_rotation_ccw"] if corrected else 0
            if region:
                content = crop_photo_region(content, region)
            with open_image(content) as image, image.rotate(rotation, expand=True) as upright:
                output = BytesIO()
                upright.save(output, format="PNG")
                content = output.getvalue()
            filename, mime_type = Path(filename).stem + "-upright.png", "image/png"
        return Response(content=content, media_type=mime_type, headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(filename),
        })

    @app.get("/submissions/{submission_id}/package")
    def download_package(submission_id: int, student_id: Annotated[str, Depends(current_owner)],
                         format: Literal["web", "handoff"] | None = None):
        current = read(submission_id, student_id)
        package = current.get("problem_package")
        if package is None:
            raise HTTPException(409, "문제 자료가 준비되지 않았습니다. 사진 인식 후 다시 시도해 주세요.")
        photo = get_cloud_photo(engine, submission_id=submission_id, owner_id=student_id)
        try:
            archive = (two_file_package_archive if format == "handoff" or (
                format is None and package.get("ocr_pipeline") == "qwen-terra"
            ) else package_archive)
            content = archive(photo["image_content"], package)
        except ValueError:
            raise HTTPException(409, "문제 자료와 원본 사진을 대조하지 못했습니다.") from None
        return Response(content=content, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="problem-{submission_id}-v{package["input_version_number"]}.zip"',
        })

    @app.get("/submissions/{submission_id}/input/history")
    def read_input_history(submission_id: int, student_id: Annotated[str, Depends(current_owner)]):
        read(submission_id, student_id)
        with engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT v.* FROM didgo_app.problem_input_versions v
                JOIN didgo_app.problem_submissions s ON s.id = v.submission_id
                WHERE s.id = :id AND s.owner_id = :owner
                ORDER BY v.version_number
            """), {"id": submission_id, "owner": student_id}).mappings().all()
        return [dict(row) for row in rows]

    @app.get("/submissions/{submission_id}/ocr/history")
    def read_ocr_history(submission_id: int, student_id: Annotated[str, Depends(current_owner)]):
        read(submission_id, student_id)
        with engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT o.* FROM didgo_app.problem_ocr_results o
                JOIN didgo_app.problem_submissions s ON s.uploaded_problem_id = o.uploaded_problem_id
                WHERE s.id = :id AND s.owner_id = :owner
                ORDER BY o.id
            """), {"id": submission_id, "owner": student_id}).mappings().all()
        history = []
        for row in rows:
            item = dict(row)
            raw = item.pop("raw_response_json")
            item["raw_response"] = json.loads(raw) if isinstance(raw, str) else raw
            history.append(item)
        return history

    def save(submission_id, student_id, body, *, confirm):
        try:
            return save_student_input(
                engine, submission_id=submission_id, owner_id=student_id,
                content_text=body.content_text,
                expected_version_number=body.expected_version_number,
                confirm=confirm,
            )
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.patch("/submissions/{submission_id}/input")
    def edit_input(submission_id: int, body: InputBody, student_id: Annotated[str, Depends(current_owner)]):
        save(submission_id, student_id, body, confirm=False)
        return read(submission_id, student_id)

    @app.post("/submissions/{submission_id}/confirm")
    def confirm_input(submission_id: int, body: InputBody, student_id: Annotated[str, Depends(current_owner)]):
        saved = save(submission_id, student_id, body, confirm=True)
        classify(submission_id, student_id, saved["version_number"])
        return read(submission_id, student_id)

    @app.post("/submissions/{submission_id}/type-match")
    def match_type(submission_id: int, body: TypeMatchBody, student_id: Annotated[str, Depends(current_owner)]):
        return classify(submission_id, student_id, body.expected_version_number)

    app.include_router(create_ocr_router(manager, current_owner))
    return app

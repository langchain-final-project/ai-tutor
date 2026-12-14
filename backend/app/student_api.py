# 회원 세션과 질문·풀이·OCR API를 같은 SQLite DB에 연결

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from sqlalchemy.engine import URL
from starlette.concurrency import run_in_threadpool

from app.auth import create_auth_router, require_session_profile
from app.admin_ocr_api import create_admin_ocr_router
from app.admin_problem_api import create_admin_problem_router
from app.db.connection import build_engine
from app.db.student_store import is_postgres, build_student_engine, configured_student_database, configured_problem_bank
from app.ocr_jobs import build_qwen_pipeline
from app.submission_api import create_submission_app
from app.tutor.bank_assets import archive_status
from migrations.auth_initial import initialize_database


ROOT = Path(__file__).resolve().parents[2]


def create_student_app(
    database: str | Path | None = None,
    *,
    pipeline_factory=build_qwen_pipeline,
    tutor_runner=None,
    type_bank_database: str | Path | None = None,
) -> FastAPI:
    """학생 API는 세션 쿠키만 사용하며 개발용 Bearer 토큰으로 우회하지 않는다."""
    configured_neon = os.getenv("NEON_DATABASE_URL")
    if database is None and configured_neon and not is_postgres(configured_neon):
        raise ValueError("NEON_DATABASE_URL must be a PostgreSQL connection URL")
    database = database if database is not None else configured_student_database(
        str(ROOT / "data/local/solution-flow.sqlite3"))
    if is_postgres(database):
        engine = build_student_engine(database)
    else:
        database = Path(database).resolve()
        engine = build_engine(URL.create("sqlite", database=str(database)))

    def current_owner(request: Request) -> str:
        return require_session_profile(engine, request).user_id

    bank_database = configured_problem_bank(database, type_bank_database)
    try:
        app = create_submission_app(
            database, owner_dependency=current_owner, pipeline_factory=pipeline_factory,
            tutor_runner=tutor_runner,
            type_bank_database=bank_database,
        )
        app.include_router(create_auth_router(engine))
        app.include_router(create_admin_ocr_router(database=database, auth_engine=engine))
        app.include_router(create_admin_problem_router(bank_database=bank_database, auth_engine=engine))
    except BaseException:
        engine.dispose()
        raise

    submission_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(current_app):
        try:
            # Recommendations are optional. Missing ZIPs must not block tutoring or login.
            assets = await run_in_threadpool(archive_status)
            log = logging.getLogger('uvicorn')
            if assets['issues']:
                log.warning('문제은행 원본 일부를 사용할 수 없습니다. DIDGO_DATASET_ROOT 확인 필요 %s', assets['issues'])
            else:
                log.info('문제은행 원본 ZIP %d개 확인, 이미지 %d개 색인 완료',
                         len(assets['indexed']), sum(assets['indexed'].values()))
            if is_postgres(database):
                from migrations.student_postgres import prepare
                prepare(database)
            initialize_database(engine)
            async with submission_lifespan(current_app):
                from migrations.admin_ocr_corrections import prepare as prepare_admin_ocr
                prepare_admin_ocr(database)
                yield
        finally:
            engine.dispose()

    app.router.lifespan_context = lifespan
    app.title = "딛고 학생 API"
    app.state.auth_engine = engine
    return app


app = create_student_app()

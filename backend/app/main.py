# 딛고 FastAPI 진입점과 데이터베이스 상태 확인 API

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.auth import create_auth_router
from app.db.connection import build_engine
from migrations.auth_initial import initialize_database


def create_app(database_url: str | None = None) -> FastAPI:
    # 별도 DB 설정이 없으면 현재 작업 폴더의 SQLite 파일 사용
    engine = build_engine(database_url or os.getenv("DATABASE_URL", "sqlite:///./didgo.sqlite3"))

    # 시작 시 DB 초기화 및 종료 시 연결 풀 정리
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            initialize_database(engine)
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="딛고 API", lifespan=lifespan)
    app.include_router(create_auth_router(engine))

    @app.get("/health")
    def health() -> dict[str, str]:
        # 실제 쿼리로 현재 DB 연결 상태 확인
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            raise HTTPException(status_code=503, detail="Database unavailable") from error

        return {"status": "ok", "database": engine.dialect.name}

    return app


app = create_app()

"""R2 사진과 PostgreSQL 저장소를 사용하는 OCR 작업 관리자."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from threading import RLock

from sqlalchemy import text

from app.cloud_photos import get_cloud_photo
from app.db.postgres_inputs import (
    _lock_submission,
    _latest_input,
    save_ocr_and_initial_input,
    create_initial_input_from_ocr,
)
from app.db.postgres_jobs import (
    _get_job,
    _append_event,
    enqueue_postgres_job,
    get_postgres_job,
    read_postgres_events,
)
from app.ocr.problem_package import build_problem_package
from app.ocr.selection import validate_photo_region
from app.ocr_jobs import (
    OCRJobManager,
    build_qwen_pipeline,
    configured_qwen_model,
)


def _now():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


class PostgresOCRJobManager(OCRJobManager):
    """기존 재시도·결과 선택 로직을 재사용하고 저장소를 교체한다."""

    def __init__(
        self,
        engine,
        *,
        pipeline_factory=build_qwen_pipeline,
        model_name=None,
        model_version=None,
        pipeline_version="qwen-api-v12-postgresql",
    ):
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL 연결이 필요합니다.")

        self.engine = engine
        self.pipeline_factory = pipeline_factory
        self.model_name = (
            model_name if model_name is not None
            else configured_qwen_model() or "Qwen3-VL-4B-Instruct"
        )

        if model_name is None and os.getenv("DIDGO_QWEN_OCR_MODE") == "hybrid":
            self.model_name += "+" + os.getenv(
                "DIDGO_OMNIEDU_MODEL", "omniedu-4b-ocr-lora"
            )

        self.model_version = model_version
        self.pipeline_version = pipeline_version
        self.executor = None
        self._lifecycle_lock = RLock()

    @contextmanager
    def connection(self):
        with self.engine.begin() as connection:
            yield connection

    def _job(self, connection, job_id, owner_id=None):
        return _get_job(connection, job_id, owner_id)

    def _event(self, connection, job_id, event_type, payload):
        _append_event(connection, job_id, event_type, payload)

    def get_job(self, job_id, owner_id):
        return get_postgres_job(
            self.engine,
            job_id=job_id,
            owner_id=owner_id,
        )

    def read_events(self, job_id, owner_id, after_id=0):
        return read_postgres_events(
            self.engine,
            job_id=job_id,
            owner_id=owner_id,
            after_id=after_id,
        )

    def start(self):
        with self._lifecycle_lock:
            if self.executor is not None:
                return

            with self.engine.connect() as connection:
                queued = connection.execute(
                    text("""
                        SELECT id
                        FROM didgo_app.problem_ocr_jobs
                        WHERE status = 'queued'
                        ORDER BY created_at, storage_order
                    """)
                ).scalars().all()

            self.executor = ThreadPoolExecutor(
                max_workers=1,
                thread_name_prefix="didgo-postgres-ocr",
            )

            for job_id in queued:
                self.executor.submit(self._run, job_id)

    def shutdown(self):
        with self._lifecycle_lock:
            executor = self.executor
            self.executor = None

        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)

    def submit(self, *, submission_id, owner_id, selected_region=None):
        with self._lifecycle_lock:
            if self.executor is None:
                raise RuntimeError("OCR 작업 관리자가 시작되지 않았습니다.")

        if selected_region is not None:
            photo = get_cloud_photo(
                self.engine,
                submission_id=submission_id,
                owner_id=owner_id,
            )
            selected_region = validate_photo_region(
                photo["image_content"],
                selected_region,
            )

        with self._lifecycle_lock:
            if self.executor is None:
                raise RuntimeError("OCR 작업 관리자가 종료 중입니다.")

            job, created = enqueue_postgres_job(
                self.engine,
                submission_id=submission_id,
                owner_id=owner_id,
                selected_region=selected_region,
            )

            if created:
                try:
                    self.executor.submit(self._run, job["id"])
                except RuntimeError:
                    self._mark_failed(
                        job["id"],
                        "OCR 작업을 시작하지 못했습니다.",
                    )
                    raise

        return job

    def _begin(self, job_id):
        with self.engine.connect() as connection:
            initial = _get_job(connection, job_id)

        with self.connection() as connection:
            _lock_submission(
                connection,
                initial["submission_id"],
                initial["owner_id"],
            )
            job = _get_job(connection, job_id, lock=True)

            if job["status"] != "queued":
                return None

            if _latest_input(connection, job["submission_id"]) is not None:
                raise ValueError("이미 학생 수정 단계로 넘어간 문제입니다.")

            connection.execute(
                text("""
                    UPDATE didgo_app.problem_ocr_jobs
                    SET status = 'running',
                        started_at = :started_at
                    WHERE id = :job_id
                """),
                {
                    "job_id": job_id,
                    "started_at": _now(),
                },
            )

            _append_event(
                connection,
                job_id,
                "running",
                {
                    "job_id": job_id,
                    "status": "running",
                },
            )

        # R2 통신 중에는 DB 연결이나 행 잠금을 유지하지 않는다.
        photo = get_cloud_photo(
            self.engine,
            submission_id=job["submission_id"],
            owner_id=job["owner_id"],
        )

        return photo["image_content"], job["selected_region"]

    def _publish(self, job_id, events):
        if not events:
            return

        parameters = []

        for event in events:
            event_type = event["type"]

            if (
                not isinstance(event_type, str)
                or not event_type.strip()
                or "\r" in event_type
                or "\n" in event_type
            ):
                raise ValueError("진행 이벤트 이름을 확인해 주세요.")

            parameters.append({
                "job_id": job_id,
                "event_type": event_type,
                "payload_json": json.dumps(
                    event,
                    ensure_ascii=False,
                    allow_nan=False,
                ),
            })

        with self.connection() as connection:
            job = _get_job(connection, job_id, lock=True)

            if job["status"] != "running":
                raise ValueError("실행 중인 OCR 작업이 아닙니다.")

            # 진행 이벤트를 묶어서 저장해 DB 왕복 통신을 줄인다.
            connection.execute(
                text("""
                    INSERT INTO didgo_app.problem_ocr_job_events (
                        job_id, event_type, payload_json
                    )
                    VALUES (
                        :job_id, :event_type, :payload_json
                    )
                """),
                parameters,
            )

    def _record_attempt(self, job_id, result):
        with self.engine.connect() as connection:
            job = _get_job(connection, job_id)

        if job["status"] not in ("queued", "running"):
            raise ValueError("이미 종료된 OCR 작업입니다.")

        saved = save_ocr_and_initial_input(
            self.engine,
            submission_id=job["submission_id"],
            owner_id=job["owner_id"],
            model_name=self.model_name,
            model_version=self.model_version,
            pipeline_version=self.pipeline_version,
            result={
                **result,
                "selected_region": job["selected_region"],
            },
            create_initial=False,
        )

        return saved["ocr_result_id"]

    def _finish(self, job_id, result, ocr_id=None):
        with self.engine.connect() as connection:
            initial = _get_job(connection, job_id)

        if initial["status"] not in ("queued", "running"):
            return

        result = {
            **result,
            "selected_region": initial["selected_region"],
        }
        succeeded = result["status"] == "needs_review"

        if succeeded:
            photo = get_cloud_photo(
                self.engine,
                submission_id=initial["submission_id"],
                owner_id=initial["owner_id"],
            )
            result["problem_package"] = build_problem_package(
                photo["image_content"],
                result,
                package_id=job_id,
            )

        if ocr_id is None:
            ocr_id = self._record_attempt(job_id, result)

        with self.connection() as connection:
            submission = _lock_submission(
                connection,
                initial["submission_id"],
                initial["owner_id"],
            )
            job = _get_job(connection, job_id, lock=True)

            if job["status"] not in ("queued", "running"):
                return

            if succeeded and job["status"] != "running":
                raise ValueError("실행 중인 작업만 완료할 수 있습니다.")

            selected = connection.execute(
                text("""
                    SELECT ocr_text, status, raw_response_json
                    FROM didgo_app.problem_ocr_results
                    WHERE id = :ocr_id
                      AND uploaded_problem_id = :photo_id
                    FOR UPDATE
                """),
                {
                    "ocr_id": ocr_id,
                    "photo_id": submission["uploaded_problem_id"],
                },
            ).mappings().one()

            expected_status = "completed" if succeeded else "failed"

            if (
                selected["status"] != expected_status
                or selected["ocr_text"] != result.get("text", "")
            ):
                raise ValueError("선택한 OCR 결과와 최종 결과가 다릅니다.")

            # 최초 시도의 실행 정보를 관리자 비교용으로 보존한다.
            raw = selected["raw_response_json"]
            result["attempt_response"] = (
                json.loads(raw) if isinstance(raw, str) else raw
            )

            connection.execute(
                text("""
                    UPDATE didgo_app.problem_ocr_results
                    SET raw_response_json = :raw
                    WHERE id = :ocr_id
                """),
                {
                    "ocr_id": ocr_id,
                    "raw": json.dumps(
                        result,
                        ensure_ascii=False,
                        allow_nan=False,
                    ),
                },
            )

            version_id = None

            if succeeded:
                version_id = create_initial_input_from_ocr(
                    connection,
                    submission_id=job["submission_id"],
                    owner_id=job["owner_id"],
                    ocr_result_id=ocr_id,
                )

            status = "completed" if succeeded else "failed"
            error_message = None if succeeded else (
                "인식 서버의 연결·설정을 확인해 주세요."
                if result.get("retryable_error") is False
                else "문제를 끝까지 읽지 못했어요. 사진을 확인해 주세요."
            )

            connection.execute(
                text("""
                    UPDATE didgo_app.problem_ocr_jobs
                    SET status = :status,
                        ocr_result_id = :ocr_id,
                        error_message = :error_message,
                        finished_at = :finished_at
                    WHERE id = :job_id
                """),
                {
                    "job_id": job_id,
                    "status": status,
                    "ocr_id": ocr_id,
                    "error_message": error_message,
                    "finished_at": _now(),
                },
            )

            _append_event(
                connection,
                job_id,
                status,
                {
                    "job_id": job_id,
                    "submission_id": job["submission_id"],
                    "status": status,
                    "ocr_result_id": ocr_id,
                    "input_version_id": version_id,
                    "error_message": error_message,
                },
            )

    def _mark_failed(self, job_id, message):
        with self.connection() as connection:
            job = _get_job(connection, job_id, lock=True)

            if job["status"] not in ("queued", "running"):
                return

            connection.execute(
                text("""
                    UPDATE didgo_app.problem_ocr_jobs
                    SET status = 'failed',
                        error_message = :message,
                        finished_at = :finished_at
                    WHERE id = :job_id
                """),
                {
                    "job_id": job_id,
                    "message": message,
                    "finished_at": _now(),
                },
            )

            _append_event(
                connection,
                job_id,
                "failed",
                {
                    "job_id": job_id,
                    "status": "failed",
                    "error_message": message,
                },
            )
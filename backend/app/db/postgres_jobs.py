"""PostgreSQL에 OCR 작업과 진행 이벤트를 저장하고 조회한다."""

import json
from uuid import uuid4

from sqlalchemy import text

from app.db.postgres_inputs import _lock_submission, _latest_input


def _check_access_arguments(engine, owner_id):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("학생 ID가 필요합니다.")


def _get_job(connection, job_id, owner_id=None, *, lock=False):
    """내부 조회 함수. 웹 요청에서는 반드시 owner_id를 전달한다."""
    sql = """
        SELECT j.*, s.owner_id
        FROM didgo_app.problem_ocr_jobs j
        JOIN didgo_app.problem_submissions s
            ON s.id = j.submission_id
        WHERE j.id = :job_id
    """
    parameters = {"job_id": job_id}

    if owner_id is not None:
        sql += " AND s.owner_id = :owner_id"
        parameters["owner_id"] = owner_id

    if lock:
        sql += " FOR UPDATE OF j"

    row = connection.execute(
        text(sql), parameters
    ).mappings().first()

    if row is None:
        raise LookupError("OCR 작업이 없거나 접근 권한이 없습니다.")

    job = dict(row)
    raw_region = job.pop("selected_region_json", None)
    job["selected_region"] = (
        json.loads(raw_region) if isinstance(raw_region, str)
        else raw_region
    )
    return job


def _append_event(connection, job_id, event_type, payload):
    """같은 작업의 이벤트가 저장 순서대로 확정되도록 잠근다."""
    if (
        not isinstance(event_type, str)
        or not event_type.strip()
        or "\r" in event_type
        or "\n" in event_type
    ):
        raise ValueError("진행 이벤트 이름을 확인해 주세요.")

    if not isinstance(payload, dict):
        raise ValueError("진행 이벤트 내용은 객체여야 합니다.")

    _get_job(connection, job_id, lock=True)

    connection.execute(
        text("""
            INSERT INTO didgo_app.problem_ocr_job_events (
                job_id, event_type, payload_json
            )
            VALUES (:job_id, :event_type, :payload_json)
        """),
        {
            "job_id": job_id,
            "event_type": event_type,
            "payload_json": json.dumps(
                payload, ensure_ascii=False, allow_nan=False
            ),
        },
    )


def get_postgres_job(engine, *, job_id, owner_id):
    """소유자의 OCR 작업 상태를 조회한다."""
    _check_access_arguments(engine, owner_id)

    with engine.connect() as connection:
        return _get_job(connection, job_id, owner_id)


def read_postgres_events(
    engine, *, job_id, owner_id, after_id=0
):
    """마지막으로 받은 이벤트 이후의 기록을 최대 200개 조회한다."""
    _check_access_arguments(engine, owner_id)

    if type(after_id) is not int or not 0 <= after_id <= 2**63 - 1:
        raise ValueError("이벤트 번호를 확인해 주세요.")

    with engine.connect() as connection:
        job = _get_job(connection, job_id, owner_id)

        rows = connection.execute(
            text("""
                SELECT *
                FROM didgo_app.problem_ocr_job_events
                WHERE job_id = :job_id AND id > :after_id
                ORDER BY id
                LIMIT 200
            """),
            {"job_id": job_id, "after_id": after_id},
        ).mappings().all()

    events = []

    for row in rows:
        event = dict(row)
        raw = event.pop("payload_json")
        payload = json.loads(raw) if isinstance(raw, str) else raw

        if not isinstance(payload, dict):
            raise ValueError("저장된 진행 이벤트 형식을 확인해 주세요.")

        event["payload"] = payload
        events.append(event)

    return job, events


def enqueue_postgres_job(
    engine, *, submission_id, owner_id, selected_region=None
):
    """대기 작업을 등록하고 (작업 정보, 새로 등록했는지)를 반환한다."""
    _check_access_arguments(engine, owner_id)

    # 실제 이미지와 범위가 맞는지 검사는 작업 관리자가 먼저 수행한다.
    if selected_region is not None and not isinstance(selected_region, dict):
        raise ValueError("선택 범위는 객체여야 합니다.")

    region_json = (
        json.dumps(selected_region, ensure_ascii=False, allow_nan=False)
        if selected_region is not None
        else None
    )
    normalized_region = (
        json.loads(region_json) if region_json is not None else None
    )

    with engine.begin() as connection:
        _lock_submission(connection, submission_id, owner_id)

        if _latest_input(connection, submission_id) is not None:
            raise ValueError(
                "학생 수정 단계가 시작된 문제에는 OCR을 실행할 수 없습니다."
            )

        active_id = connection.execute(
            text("""
                SELECT id
                FROM didgo_app.problem_ocr_jobs
                WHERE submission_id = :submission_id
                  AND status IN ('queued', 'running')
            """),
            {"submission_id": submission_id},
        ).scalar_one_or_none()

        if active_id is not None:
            job = _get_job(connection, active_id, owner_id)

            if job["selected_region"] != normalized_region:
                raise ValueError("이미 다른 범위의 OCR이 진행 중입니다.")

            return job, False

        job_id = str(uuid4())

        connection.execute(
            text("""
                INSERT INTO didgo_app.problem_ocr_jobs (
                    id, submission_id, selected_region_json
                )
                VALUES (
                    :job_id, :submission_id, :region_json
                )
            """),
            {
                "job_id": job_id,
                "submission_id": submission_id,
                "region_json": region_json,
            },
        )

        _append_event(
            connection,
            job_id,
            "queued",
            {
                "job_id": job_id,
                "status": "queued",
                "selected_region": normalized_region,
            },
        )

        job = _get_job(connection, job_id, owner_id)

    return job, True

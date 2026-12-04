"""OCR 원문과 사용자 수정본을 PostgreSQL에 버전별로 저장한다."""

from datetime import datetime, timezone
import json

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine


def _lock_submission(connection, submission_id, owner_id):
    """문제 소유자를 확인하고 동시에 수정되지 않도록 잠근다."""
    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("학생 ID가 필요합니다.")

    submission = connection.execute(
        text("""
            SELECT id, uploaded_problem_id, input_kind
            FROM didgo_app.problem_submissions
            WHERE id = :submission_id AND owner_id = :owner_id
            FOR UPDATE
        """),
        {
            "submission_id": submission_id,
            "owner_id": owner_id,
        },
    ).mappings().first()

    if submission is None:
        raise LookupError("문제가 없거나 접근 권한이 없습니다.")

    if submission["input_kind"] != "photo":
        raise ValueError("사진 문제에 사용하는 저장 함수입니다.")

    return submission


def _latest_input(connection, submission_id):
    return connection.execute(
        text("""
            SELECT *
            FROM didgo_app.problem_input_versions
            WHERE submission_id = :submission_id
            ORDER BY version_number DESC
            LIMIT 1
        """),
        {"submission_id": submission_id},
    ).mappings().first()


def save_ocr_and_initial_input(
    engine: Engine,
    *,
    submission_id: int,
    owner_id: str,
    model_name: str,
    pipeline_version: str,
    result: dict,
    model_version: str | None = None,
    create_initial: bool = True,
) -> dict:
    """OCR 결과를 저장하고, 요청한 경우 성공 결과의 첫 입력 버전도 만든다."""
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not model_name.strip() or not pipeline_version.strip():
        raise ValueError("모델 이름과 파이프라인 버전이 필요합니다.")

    if type(create_initial) is not bool:
        raise ValueError("첫 입력 생성 여부는 True 또는 False여야 합니다.")

    pipeline_status = result.get("status")
    if pipeline_status not in ("needs_review", "incomplete", "failed"):
        raise ValueError("지원하지 않는 OCR 결과 상태입니다.")

    content = result.get("text", "")
    if not isinstance(content, str):
        raise ValueError("OCR 본문은 문자열이어야 합니다.")

    completed = pipeline_status == "needs_review"
    if completed and not content.strip():
        raise ValueError("인식 성공 결과에는 본문이 필요합니다.")

    error_message = None
    if not completed:
        error_message = (
            "일부 영역의 OCR 처리가 완료되지 않았습니다."
            if pipeline_status == "incomplete"
            else "OCR 인식에 실패했습니다."
        )

    # 방향·선택 영역 등 원래 실행 정보도 함께 보존한다.
    raw_response = json.dumps(
        result,
        ensure_ascii=False,
        allow_nan=False,
    )

    with engine.begin() as connection:
        submission = _lock_submission(
            connection, submission_id, owner_id
        )

        if _latest_input(connection, submission_id) is not None:
            raise ValueError(
                "이미 입력 버전이 있어 OCR 원문을 다시 설정할 수 없습니다."
            )

        ocr_result_id = connection.execute(
            text("""
                INSERT INTO didgo_app.problem_ocr_results (
                    uploaded_problem_id,
                    model_name, model_version, pipeline_version,
                    status, ocr_text, raw_response_json, error_message
                )
                VALUES (
                    :photo_id,
                    :model_name, :model_version, :pipeline_version,
                    :status, :content, :raw_response, :error_message
                )
                RETURNING id
            """),
            {
                "photo_id": submission["uploaded_problem_id"],
                "model_name": model_name,
                "model_version": model_version,
                "pipeline_version": pipeline_version,
                "status": "completed" if completed else "failed",
                "content": content,
                "raw_response": raw_response,
                "error_message": error_message,
            },
        ).scalar_one()

        input_version_id = None

        if completed and create_initial:
            input_version_id = connection.execute(
                text("""
                    INSERT INTO didgo_app.problem_input_versions (
                        submission_id, version_number,
                        source_ocr_result_id, origin, content_text
                    )
                    VALUES (
                        :submission_id, 1,
                        :ocr_result_id, 'ocr', :content
                    )
                    RETURNING id
                """),
                {
                    "submission_id": submission_id,
                    "ocr_result_id": ocr_result_id,
                    "content": content,
                },
            ).scalar_one()

    return {
        "ocr_result_id": ocr_result_id,
        "input_version_id": input_version_id,
    }


def save_student_input(
    engine: Engine,
    *,
    submission_id: int,
    owner_id: str,
    content_text: str,
    expected_version_number: int,
    confirm: bool = False,
) -> dict:
    """수정 내용을 새 버전으로 저장하고, 요청한 경우 확인 완료한다."""
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if (
        not isinstance(content_text, str)
        or not content_text.strip()
        or len(content_text) > 24000
    ):
        raise ValueError("문제 내용은 1~24000자의 문자열이어야 합니다.")

    if (
        type(expected_version_number) is not int
        or expected_version_number < 1
    ):
        raise ValueError("기준 버전은 1 이상의 정수여야 합니다.")

    if type(confirm) is not bool:
        raise ValueError("확인 완료 여부는 True 또는 False여야 합니다.")

    with engine.begin() as connection:
        _lock_submission(connection, submission_id, owner_id)
        latest = _latest_input(connection, submission_id)

        if latest is None:
            raise ValueError("아직 OCR 입력 버전이 없습니다.")

        if latest["version_number"] != expected_version_number:
            raise ValueError(
                "내용이 변경되었습니다. 최신 내용을 다시 조회해 주세요."
            )

        # 내용이 달라졌을 때만 새 버전을 추가한다.
        if content_text != latest["content_text"]:
            latest = connection.execute(
                text("""
                    INSERT INTO didgo_app.problem_input_versions (
                        submission_id, version_number,
                        source_ocr_result_id, origin, content_text
                    )
                    VALUES (
                        :submission_id, :version_number,
                        :ocr_result_id, 'student', :content
                    )
                    RETURNING *
                """),
                {
                    "submission_id": submission_id,
                    "version_number": latest["version_number"] + 1,
                    "ocr_result_id": latest["source_ocr_result_id"],
                    "content": content_text,
                },
            ).mappings().one()

        if confirm and latest["confirmed_at"] is None:
            confirmed_at = (
                datetime.now(timezone.utc)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z")
            )

            latest = connection.execute(
                text("""
                    UPDATE didgo_app.problem_input_versions
                    SET confirmed_at = :confirmed_at
                    WHERE id = :version_id
                    RETURNING *
                """),
                {
                    "confirmed_at": confirmed_at,
                    "version_id": latest["id"],
                },
            ).mappings().one()

        return dict(latest)


def create_initial_input_from_ocr(
    connection: Connection,
    *,
    submission_id: int,
    owner_id: str,
    ocr_result_id: int,
) -> int:
    """최종 선택한 OCR 결과를 첫 입력 버전으로 연결한다."""
    if connection.engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL 연결이 필요합니다.")

    if not connection.in_transaction():
        raise ValueError("engine.begin() 범위 안에서 호출해야 합니다.")

    submission = _lock_submission(
        connection, submission_id, owner_id
    )

    if _latest_input(connection, submission_id) is not None:
        raise ValueError("이미 입력 버전이 만들어진 문제입니다.")

    version_id = connection.execute(
        text("""
            INSERT INTO didgo_app.problem_input_versions (
                submission_id,
                version_number,
                source_ocr_result_id,
                origin,
                content_text
            )
            SELECT
                :submission_id,
                1,
                o.id,
                'ocr',
                o.ocr_text
            FROM didgo_app.problem_ocr_results o
            WHERE o.id = :ocr_result_id
              AND o.uploaded_problem_id = :photo_id
              AND o.status = 'completed'
            RETURNING id
        """),
        {
            "submission_id": submission_id,
            "ocr_result_id": ocr_result_id,
            "photo_id": submission["uploaded_problem_id"],
        },
    ).scalar_one_or_none()

    if version_id is None:
        raise ValueError(
            "같은 사진에서 나온 인식 성공 결과인지 확인해 주세요."
        )

    return version_id

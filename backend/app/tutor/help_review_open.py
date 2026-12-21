# 모든 활동에서 공통 학습 과정을 사용하는 기존 호출부 호환 진입점
from app.db.solution_records import solution_connection
from app.db import learning_paths


def open_review(database, *, path_id, owner_id, expected_revision, bank_database):
    with solution_connection(database, write=True) as connection:
        return learning_paths.advance(connection, path_id=path_id, owner_id=owner_id,
            expected_revision=expected_revision, bank_database=bank_database)

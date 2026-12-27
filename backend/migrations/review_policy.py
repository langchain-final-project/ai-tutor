# 복습 정책 전환은 명시적으로 요청한 경우에만 단일 트랜잭션으로 처리

import argparse
import json
import os
from pathlib import Path

from app.db.learning_paths import review_policy_counts, unify_review_policy
from app.db.student_store import is_postgres, record_connection
from app.tutor.learning_catalog import POLICY_VERSION


def migrate(database, *, apply=False):
    with record_connection(database, write=apply) as connection:
        if not apply:
            connection.execute('SET TRANSACTION READ ONLY' if is_postgres(database) else 'PRAGMA query_only=ON')
        if not connection.execute('PRAGMA table_info(learning_paths)').fetchone():
            raise RuntimeError('학습 경로 테이블이 없습니다. 학생 DB 설정을 확인하세요.')
        counts = review_policy_counts(connection)
        pending = sum(count for policy, count in counts.items() if policy != POLICY_VERSION)
        changed = 0
        if apply:
            changed = unify_review_policy(connection)
            after = review_policy_counts(connection)
            # 대상 건수와 실제 변경 건수가 다르면 전체 정책 이전을 롤백
            if changed != pending or after.get(POLICY_VERSION, 0) != sum(counts.values()) or set(after) - {POLICY_VERSION}:
                raise RuntimeError('복습 정책 전환 건수 불일치로 전체 작업을 취소합니다.')
    return {'target': POLICY_VERSION, 'before': counts, 'pending_before': pending, 'changed': changed}


def main():
    parser = argparse.ArgumentParser(description="학습 경로의 복습 정책 점검 또는 --apply로 지정한 버전으로 전환")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--sqlite', type=Path, help='Existing local student database')
    target.add_argument('--neon', action='store_true', help='Use NEON_DATABASE_URL from the process environment')
    parser.add_argument('--apply', choices=[POLICY_VERSION], help='Apply the named target policy. Default is read-only.')
    args = parser.parse_args()
    database = os.getenv('NEON_DATABASE_URL') if args.neon else args.sqlite
    if args.neon and not is_postgres(database):
        parser.error('NEON_DATABASE_URL 환경 변수에 PostgreSQL 주소를 설정하세요.')
    if args.sqlite and not database.is_file():
        parser.error('기존 학생 SQLite DB 파일을 지정하세요.')
    print(json.dumps(migrate(database, apply=bool(args.apply)), ensure_ascii=False))


if __name__ == '__main__':
    main()

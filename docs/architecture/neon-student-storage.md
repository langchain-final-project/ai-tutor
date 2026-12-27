# Neon 학생 저장소와 데이터 이전

[학생 API 실행](../setup/README.md) · [문제은행 선택](DATABASE.md) · [사진 저장소 설정](student-photo-r2.md)

## 저장 위치와 연결 순서

[학생 API](../../backend/app/student_api.py)는 앱 생성 시 지정한 `database`를 우선합니다. 인자를 생략하면 [연결 설정](../../backend/app/db/student_store.py)에서 `NEON_DATABASE_URL`, `DIDGO_DATABASE`, PostgreSQL 형식의 `DATABASE_URL` 순서로 확인합니다. 설정이 없으면 `data/local/solution-flow.sqlite3`를 사용합니다.

| 저장 위치 | 용도 |
| --- | --- |
| PostgreSQL `didgo_app` | 계정·세션·문의, 사진 메타데이터, 제출·풀이·판정, OCR 기록, 튜터 대화, 학습 경로와 마이그레이션 이력 |
| PostgreSQL `public` | 같은 DB에 문제은행을 둘 때 `questions`, `units`, `topics` 및 조회용 뷰 |
| 메모리의 SQLite FTS | 선택한 문제은행에서 만드는 유형 검색 인덱스 |

연결 풀에서 다른 요청의 스키마 설정이 남지 않도록 트랜잭션마다 `SET LOCAL search_path`를 적용합니다. 계정용 SQLAlchemy 연결에도 같은 규칙을 적용합니다. 관리자 API를 거치지 않고 문제은행을 직접 교체했다면 API를 재시작합니다. [복습 정책 변경과 복원](../setup/REVIEW_POLICY.md)은 별도로 진행합니다.

## SQLite에서 이전하기

1. 학생 기록을 쓰는 API를 멈추고 SQLite 백업 API로 일관된 스냅샷을 만듭니다. 원본 볼륨과 백업을 모두 보존합니다. 비밀번호 해시, 세션과 사진이 들어 있는 백업은 Git에 올리지 않습니다.
2. 대상 DB의 `public`에 원본과 맞는 문제은행을 준비합니다. 학생 테이블은 비어 있어야 합니다.
3. [백엔드 환경](../../backend/README.md)에서 `NEON_DATABASE_URL`을 프로세스 환경 변수로 설정합니다. [이전 스크립트](../../backend/scripts/migrate_student_to_neon.py)는 `.env`를 직접 읽지 않습니다. 접속 주소를 명령줄 인자로 전달하지 않습니다.
4. 저장소 루트에서 아래 예시의 `백업.sqlite3`을 실제 스냅샷 경로로 바꿔 실행합니다.

```bash
# 원본 무결성, 외래 키, 제출 소유자와 테이블별 건수 확인
python -B backend/scripts/migrate_student_to_neon.py --source "백업.sqlite3"
```

**미리보기의 `counts`를 확인한 뒤 이전 범위를 결정합니다.** 미리보기는 원본만 검사합니다. [이전 대상 목록](../../backend/app/db/neon_migration.py)의 `AUTH_TABLES`와 `RECORD_TABLES`에 없는 레벨테스트 회차, 진단 결과, 관리자 OCR 교정 이력 등은 이 명령으로 옮겨지지 않습니다. 필요한 기록이 있으면 전환 전에 별도 이전·대조 계획을 세웁니다.

```bash
# 대상 DB에 학생 기록 입력 및 공통 평가 문항 제외 목록 반영
python -B backend/scripts/migrate_student_to_neon.py --source "백업.sqlite3" --bank-seed data/problem_bank/problem_bank.seed.sqlite3 --apply
```

`--bank-seed`에는 이전에 사용한 문제은행 원본을 지정합니다. 이 옵션은 `benchmark_items`의 문항 ID를 `public.benchmark_exclusions`에 등록하며 문제은행 전체를 복사하지 않습니다.

대상 테이블에 기록이 있으면 덮어쓰기나 계정 병합을 거부합니다. 기존 ID와 사진 바이트를 포함한 대상 열의 값·건수, 외래 키를 대조한 후 확정합니다. 실패하면 데이터 입력을 되돌립니다. 이미 가져온 스냅샷은 SHA-256으로 식별하여 `already_imported`를 반환합니다.

## 서비스 전환과 복구

저장소 루트 `.env`에 `NEON_DATABASE_URL`을 설정합니다. 팀 릴리스는 [모델과 실행 조건](../setup/OCR_TEAM_SETUP.md)을 먼저 확인하고 아래 구성을 사용합니다.

```bash
docker compose -f compose.yaml -f compose.release.yaml up --build -d --wait api
```

`/health`의 `database`가 `postgresql`인지 확인하고 기존 계정으로 사진·풀이·문의 기록을 대조합니다. 이 확인만으로 R2 사진이나 OCR 모델 연결까지 검증되지는 않습니다.

이전 SQLite는 복구용으로 보존합니다. Neon에 새 기록이 생긴 뒤 SQLite로 되돌리려면 먼저 추가된 기록을 역방향으로 이전하고 대조합니다.

## 업로드 문항과 문제은행 후보

학생 API는 [후보 테이블](../../backend/migrations/013_problem_bank_candidates.sql)을 준비하고 기존 사진 제출 중 연결이 빠진 건을 등록합니다. SQLite와 PostgreSQL 모두 사진 정보, 제출과 후보 연결을 같은 DB 트랜잭션에 저장합니다. 사진과 검수본은 제출 ID로 연결합니다.

[관리자 OCR 검토](../features/admin-ocr-review.md)에서 미분류 후보를 열면 사진·OCR 원문·학생 입력을 비교할 수 있습니다. 최신 입력을 학생이 확인한 경우에만 그 버전의 유형 분류 결과를 함께 표시합니다. 학생이 입력을 다시 수정하면 이전 유형을 새 버전에 붙이지 않습니다.

교정하거나 학습 대기에 등록해도 후보 상태는 `unclassified`로 유지됩니다. 후보 등록 단계에서는 유형·난이도·정답·해설이나 기존 문항과의 중복 여부를 확정하지 않으며 공용 `questions`에 자동 추가하지 않습니다.

## 격리된 PostgreSQL 검증

[저장소 통합 테스트](../../backend/tests/test_neon_storage.py)는 `DIDGO_TEST_POSTGRES_URL`에 `localhost` 또는 `127.0.0.1`의 `didgo_neon_test`로 시작하는 전용 DB를 지정합니다. **테스트가 학생 기록을 초기화하므로 운영 Neon과 사용 중인 개발 DB를 지정하지 않습니다.**

학생 스키마가 문제은행에 외래 키를 연결하므로 테스트 DB의 `public`에 배포 원본과 같은 `units`, `topics`, `questions` 사본을 먼저 준비합니다. [관리자 동시 수정 검사](../../backend/tests/test_admin_problems.py)는 자체 문제은행을 만들기 때문에 별도의 빈 DB를 사용합니다.

```bash
# 회원·사진·풀이 이전, 소유권, 동시 저장, 재시작과 학습 기록 확인
python -m pytest -q backend/tests/test_neon_storage.py
```

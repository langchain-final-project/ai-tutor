# 문제은행 구성과 로컬 실행

[데이터 관계도](README.md) · [학생 API 실행](../setup/README.md) · [관리자 문제 관리](../features/admin-problem-management.md)

[배포용 SQLite 원본](../../data/problem_bank/problem_bank.seed.sqlite3)은 약 45.8 MB입니다. 저장소를 받으면 ZIP을 풀거나 데이터를 다시 적재하지 않고 바로 조회할 수 있습니다. **관리자가 문항을 편집할 때는 별도 사본을 사용합니다.**

| 데이터 | 배포 원본의 구성 |
| --- | --- |
| 문항과 분류 | 30,339문항, 24개 단원, 수학 유형 1,165개 |
| OCR 공통 평가 | 50문항, 문제·답안 이미지 100개, 선정 순서와 해시 |
| 업로드 및 분석 이력 | 사진·OCR 결과·유형 분류·후보 유형 테이블은 비어 있음 |

## 학생 API의 문제은행 선택

[학생 API](../../backend/app/student_api.py)는 시작할 때 [저장소 선택 규칙](../../backend/app/db/student_store.py)에 따라 한 곳을 정합니다. 사진 판독 결과 대조, 유형 분류, 튜터, 다음 학습, 진단, 레벨테스트와 관리자 화면이 같은 문제은행을 사용합니다.

| 순서 | 조건 | 선택하는 문제은행 |
| --- | --- | --- |
| 1 | 앱 생성 시 `type_bank_database` 지정 | 지정한 PostgreSQL 연결 주소 또는 SQLite 파일 |
| 2 | 앱 인자를 생략하고 `DIDGO_TYPE_BANK_DATABASE` 설정 | 환경 변수에 지정한 주소 또는 파일 |
| 3 | 별도 설정 없이 PostgreSQL 학생 DB 사용 | 같은 DB의 `public` 스키마 |
| 4 | 별도 설정 없이 SQLite 학생 DB 사용 | 읽기 전용 `data/problem_bank/problem_bank.seed.sqlite3` |

선택한 문제은행에 연결하지 못하면 다른 DB로 자동 전환하지 않습니다. 설정을 바꿔도 문항이나 교정 이력은 이동하지 않으므로 전환 전에 두 DB의 문항 수와 수정 이력을 비교합니다.

Neon에서는 학생 기록을 `didgo_app`에 저장합니다. 같은 DB의 문제은행을 쓰려면 `DIDGO_TYPE_BANK_DATABASE`를 비우고 `public`에 필수 테이블과 조회용 뷰를 준비합니다. [Neon 연결](neon-student-storage.md)과 [복습 정책 전환](../setup/REVIEW_POLICY.md)은 각각 별도로 확인합니다.

## 로컬 편집용 SQLite 사본

저장소 루트에서 Python 3.12로 실행합니다. 아래 검증·복사 스크립트는 표준 라이브러리만 사용합니다.

```bash
# 원본의 크기, SHA-256, 무결성, 외래 키, 테이블별 건수와 스키마 확인
python -B backend/scripts/prepare_problem_bank.py --verify-seed

# 기본 위치에 작업용 사본 준비
python -B backend/scripts/prepare_problem_bank.py
```

기본 경로는 `data/problem_bank/didgo.sqlite3`입니다. 다른 위치가 필요하면 두 번째 명령에 `--database data/problem_bank/my-work.sqlite3`를 추가합니다. 새 파일이나 테이블이 없는 빈 DB만 초기화합니다. 기존 DB는 호환성을 확인하고 데이터를 보존하며, 호환되지 않으면 덮어쓰지 않고 중단합니다.

학생 API를 직접 실행한다면 같은 셸에서 사본의 절대 경로를 지정하고 API를 다시 시작합니다.

```bash
# macOS와 Linux
export DIDGO_TYPE_BANK_DATABASE="$PWD/data/problem_bank/didgo.sqlite3"
```

```powershell
# Windows PowerShell
$env:DIDGO_TYPE_BANK_DATABASE = (Resolve-Path data/problem_bank/didgo.sqlite3).Path
```

Docker에서는 컨테이너가 실제로 읽을 수 있는 경로를 사용합니다. `compose.solution-flow.yaml`은 문제은행 원본을 읽기 전용으로 마운트합니다. 위 호스트 경로를 지정하는 것만으로 이 구성이 바뀌지는 않습니다.

## 기본 API로 DB 연결 확인

[기본 API](../../backend/app/main.py)는 인증 경로와 DB 연결을 검사하는 `/health`를 제공합니다. 학생 제출, OCR, 유형 분류 및 관리자 기능을 확인하려면 [학생 API 실행 절차](../setup/README.md)를 따릅니다.

[백엔드 의존성](../../backend/README.md)을 설치한 뒤 기본 API에 연결할 사본을 `DATABASE_URL`로 지정합니다. 복사 스크립트가 출력하는 `database_url`도 사용할 수 있습니다.

```powershell
$env:DATABASE_URL = 'sqlite:///data/problem_bank/didgo.sqlite3'
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Docker로 기본 API를 실행할 때는 [문제은행 초기화 구성](../../compose.problem-bank.yaml)을 함께 사용합니다. 초기화 서비스가 원본을 읽기 전용으로 열고 `sqlite_data` 볼륨의 `/var/lib/didgo/dev.db`를 준비합니다. 호환성 검사가 실패하면 API가 시작되지 않습니다.

```powershell
docker compose -f compose.yaml -f compose.problem-bank.yaml up --build --wait
curl.exe --fail http://127.0.0.1:8000/health
docker compose -f compose.yaml -f compose.problem-bank.yaml down
```

기본 포트는 8000입니다. `API_PORT`를 설정했다면 조회 주소도 맞춥니다. SQLite 초기화 구성과 `compose.postgres.yaml`은 함께 사용하지 않습니다. 데이터를 유지하려면 종료할 때 `--volumes` 옵션을 사용하지 않습니다.

## 문항과 평가 자료 조회

`topics`는 유형을 한 번씩 세고 `problem_topic_catalog`는 단원별로 집계합니다. 배포 원본에서 ‘곱셈 공식을 이용한 분모의 유리화’(`9102016`)는 중3 1학기 두 단원에 각각 16문항, 14문항이 있습니다. 따라서 고유 유형은 1,165개이고 단원별 집계 결과는 1,166행입니다.

```sql
SELECT COUNT(*) FROM questions;
SELECT COUNT(*) FROM topics;

SELECT grade, semester, unit_name, source_topic_code, source_topic_name, question_count
FROM problem_topic_catalog
ORDER BY grade, semester, unit_code, source_topic_code;

SELECT position, id, question_text, source_topic_code, source_topic_name
FROM ocr50_questions
ORDER BY position;
```

SQLite에 쓰는 서비스는 연결마다 `PRAGMA foreign_keys = ON`을 적용합니다. [스키마와 마이그레이션](../../backend/migrations/README.md), [제출과 OCR 입력](../../backend/app/db/submissions.py), [유형 분류 결과](../../backend/app/db/type_matches.py)에서 저장 구조를 확인할 수 있습니다.

## 배포 검증과 공유 범위

원본의 크기, 해시, 기대 건수는 [검증 메타데이터](../../data/problem_bank/problem_bank.seed.json)에 기록합니다. [Git 제외 규칙](../../data/problem_bank/.gitignore)과 [바이너리 설정](../../data/problem_bank/.gitattributes)을 유지하고, 개인 작업 DB와 저널 파일은 공유하지 않습니다.

```bash
# 사본 생성, 재실행 시 데이터 보존, 손상된 원본 거부 검사
python -B -m unittest discover -s backend/tests -p test_problem_distribution_db.py -v

# 원천 ZIP과 배포 DB의 문항 및 분류 스키마 대조
python -B backend/scripts/setup_problem_classification.py --database data/problem_bank/problem_bank.seed.sqlite3 --verify
```

두 번째 검사는 [원천 ZIP](../../data/problem_bank/sources/)이 필요합니다. 일반 조회와 사본 생성에는 배포 원본과 메타데이터만 필요합니다.

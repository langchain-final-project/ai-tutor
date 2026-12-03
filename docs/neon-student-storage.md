# Neon 학생 저장소 전환

`NEON_DATABASE_URL`이 있으면 `app.student_api`는 회원·세션·문의와 학생 제출,
사진, 풀이 버전·판정, OCR 이벤트, 튜터 턴, 학습 경로를 PostgreSQL에 저장한다.
없으면 기존 `DIDGO_DATABASE` SQLite 경로를 유지한다. 프론트와 API 경로·본문은 유지한다.

- `public`: 공유 문제은행 `questions`, `units`, `topics`와 조회용 뷰.
- `didgo_app`: 회원·학생 기록과 마이그레이션 이력. 기존 SQLite ID를 보존한다.
- 문제 유형 검색용 SQLite FTS는 읽어 온 문제은행으로 만드는 메모리 인덱스다.
  학생 기록이나 문제은행 원본의 저장 위치는 아니다.
- R2 연결은 별도 작업이다. 이번 전환은 기존 사진 바이트도 그대로 보존한다.
- Neon 연결 풀에서도 동작하도록 스키마 선택은 접속 시작 옵션이 아닌 각 거래의
  `SET LOCAL search_path`로 적용한다. 회원용 SQLAlchemy 연결도 같은 규칙을 사용한다.
- 문제 유형 검색 인덱스는 서버 메모리에 캐시한다. 문제은행 데이터를 갱신한 뒤에는
  API를 재시작하여 검색 인덱스도 다시 읽는다.

## 기존 학생 데이터 이전

실행 중인 SQLite에 새 기록이 추가되지 않도록 API를 멈춘 뒤 SQLite backup API로
일관된 스냅샷을 만든다. 원본 볼륨과 백업을 보관한다. 암호 해시·세션도 들어 있으므로
백업은 Git에 올리지 않는다. 접속 문자열은 터미널 인수가 아닌 환경 변수로 전달한다.

아래 명령은 backend 폴더와 기존 Python 의존성 설치 환경을 기준으로 한다.

```powershell
python scripts/migrate_student_to_neon.py --source "백업.sqlite3"
```

기본 동작은 읽기 전용 미리보기다. 실제 입력은 `--apply`를 명시한다.
`--bank-seed`에는 기존 읽기 전용 문제은행을 지정하여 공통 평가 문항 제외 목록도 보존한다.

```powershell
python scripts/migrate_student_to_neon.py --source "백업.sqlite3" --bank-seed "문제은행.seed.sqlite3" --apply
```

목적지 학생 테이블에 데이터가 있으면 덮어쓰거나 계정을 자동 병합하지 않는다.
원본의 회원 ID, 데이터 전체와 사진 바이트를 대조하고 외래키를 검사한 뒤 한 번에 확정한다.
실패하면 해당 데이터 입력을 롤백한다. 이미 같은 스냅샷을 가져왔으면 다시 입력하지 않는다.

## 실행과 확인

프로젝트 루트 `.env`에 `NEON_DATABASE_URL`을 설정한 뒤 기존 명령을 사용한다.

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml up --build -d --wait
```

`/health`의 `database`는 실제 연결 종류인 `postgresql`을 반환한다.
기존 회원으로 로그인하여 본인의 사진·풀이·문의 기록을 확인한다.
변경 전 SQLite는 롤백용으로 보관한다. Neon에서 새 데이터가 생성된 후 단순히
SQLite로 복귀하면 그 새 기록이 SQLite에 없으므로 역방향 이전 없이 전환하지 않는다.

## 검증

기존 SQLite 테스트에 더해 `tests/test_neon_storage.py`는 격리된 localhost PostgreSQL
DB(`didgo_neon_test*`)에서만 실행된다. `DIDGO_TEST_POSTGRES_URL`로 지정한다.
Neon/운영 URL은 테스트 대상에서 거부한다. 회원·쿠키·문의·사진·풀이 이전,
소유권·동시 저장·불변 기록, 튜터 중복 방지·재시작, OCR 및 학습 문항 일치를 검사한다.

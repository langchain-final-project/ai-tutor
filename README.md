# ai-tutor : didgo

딛고는 단계별 질문과 힌트를 주는 AI 튜터

## 로컬 개발 환경

팀 내부 실험 및 검증 진행할 때 공통된 환경에서 진행하기 위해 Docker Compose 로 진행 
저장소 루트에서 다음 명령을 실행하면 API와 SQLite를 사용 가능 (로컬 개발 환경에서 검증 후 PostgreSQL로 전환 가능 compose.postgres.yaml)

```bash
docker compose up --build --wait
curl --fail http://localhost:8000/health
docker compose run --rm --no-deps api pytest -q
docker compose down
```

`/health` 응답은 API와 실제 DB 연결을 확인하며, API 문서는 `http://localhost:8000/docs`
기본 포트가 사용 중이면 `.env.example`을 `.env`로 복사하고 `API_PORT`를 변경
Docker가 빌드 경로에 대해 `fs.read` 권한 오류를 표시하면 이미지를 직접 빌드한 뒤 Compose로 실행

```bash
docker build -f backend/Dockerfile -t ai-tutor-api .
docker compose -p ai-tutor up --no-build --wait
```

같은 이미지를 PostgreSQL 검증에 쓸 때도 아래 시작 명령의 `--build`를 `--no-build`로 바꾸면 됩니다.

## PostgreSQL 통합 환경

기본 환경을 종료한 다음, 같은 API를 PostgreSQL로 실행

```bash
docker compose -f compose.yaml -f compose.postgres.yaml up --build --wait
curl --fail http://localhost:8000/health
docker compose -f compose.yaml -f compose.postgres.yaml down
```

두 환경은 DB 연결 설정만 다르게 사용합니다. PostgreSQL은 Compose 내부에서 접속하며 로컬 검증용 계정을 사용합니다. 현재 단계의 검증 대상은 API 기동과 DB 연결입니다. 문항·세션 테이블과 마이그레이션은 첫 저장 기능과 함께 추가합니다.

## 폴더 역할

| 위치 | 역할 |
| --- | --- |
| `backend/app/tutor/` | 일차방정식 파서, 중간식 판정, 검산, 힌트 로직 |
| `backend/app/db/`, `backend/migrations/` | DB 연결, 테이블 정의, 스키마 변경 이력 |
| `backend/tests/` | API 및 알고리즘 테스트와 재현용 입력 |
| `backend/experiments/` | 모델 비교 스크립트와 실행 방법 |
| `frontend/` | React/Vite 화면 |
| `data/examples/`, `docs/` | 공개 문항 예제와 팀 개발 문서 |


## 웹·앱 UI 및 연결 기능 인계 (feat/web-mobile-ui)

이 브랜치에는 웹(`frontend/`), Expo 앱(`mobile/`), 그리고 두 프론트가 사용하는
계정 설정·계정 찾기·학습 기록·복습 완료 백엔드가 함께 포함되어 있습니다.
프론트 폴더만 복사하면 새 API가 빠질 수 있으므로 브랜치 전체를 가져오세요.

### 처음 받아 실행하기 (PowerShell)

```powershell
git clone --branch feat/web-mobile-ui --single-branch https://github.com/langchain-final-project/ai-tutor.git didgo-ui
cd didgo-ui
Copy-Item .env.example .env
npm.cmd --prefix frontend ci
npm.cmd --prefix mobile ci
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
npm.cmd --prefix frontend run dev
```

기존 저장소가 있다면 로컬 변경을 먼저 보존한 뒤 `git fetch origin`으로 브랜치를 가져옵니다.
이미 `.env`가 있으면 예제 파일로 덮어쓰지 말고 새 항목만 비교해서 추가하세요.
사진 인식·AI 힌트를 사용할 때는 `.env.example`의 모델 설정에 맞는 서버도 필요합니다.
위 Docker 명령은 새 체크아웃용이며, 기존 계정/기록을 사용할 때는 기존 Docker 프로젝트와
DB 볼륨 또는 공유 서버 설정을 유지해야 합니다. `down -v`로 DB 볼륨을 삭제하지 마세요.

앱은 Android Studio에서 만든 에뮬레이터를 켠 뒤 별도 PowerShell에서 실행합니다.

```powershell
cd mobile
$env:EXPO_PUBLIC_API_URL = 'http://127.0.0.1:8000'
npm.cmd run android
```

가상 기기 이름이 기본값 `Pixel_8_2`와 다르면 다음처럼 지정합니다.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/android.ps1 -AvdName '내_가상기기_이름'
```

스크립트가 로컬 Android 에뮬레이터용 포트 연결을 설정합니다. 실물 기기나 공유 API를
사용하면 `EXPO_PUBLIC_API_URL`을 해당 기기에서 접속 가능한 주소로 설정하세요.
앱 실행 상세 내용은 [mobile/README.md](mobile/README.md)를 참고하세요.

### 함께 인계되는 기능과 설정

- 웹·앱 로그인/홈, 질문하기(사진·수식·풀이·힌트·정답), 오늘 할 학습, 이어서 풀기.
- 개념·예제와 12개 시험/300문제, 채점, 실제 학습 기록과 복습 노트.
- 선생님 이름·비밀번호 변경, 문의, 탈퇴 및 계정 찾기 화면과 연결 API.
- 질문 → 유사 문제 → 독립 풀이 완료 후 다음날 1차 복습,
  1차 완료일 +3일에 2차, 2차 완료일 +7일에 3차 복습. 각 복습 완료 버튼으로 확정.
- 계정 설정 테이블은 기존 초기화 절차에 등록되어 있습니다. 새 백엔드로 재빌드해야
  라우터와 초기화 변경도 반영됩니다. 최신 소스를 받아도 옛 컨테이너만 시작하면 API가 바뀌지 않습니다.
- 이메일 인증/비밀번호 재설정 메일을 실제 발송하려면 `.env.example`의 `DIDGO_SMTP_*`를
  서버의 비공개 환경 설정에 채워야 합니다. SMTP 비밀번호와 실제 `.env`는 커밋하지 않습니다.
- 개인 PC의 회원 계정·풀이 기록, Docker 볼륨, 모델 파일은 Git에 포함되지 않습니다.
  같은 기록을 보려면 같은 API/DB를 사용해야 하며, 별도 로컬 DB라면 새로 가입합니다.

### 변경 후 검증

```powershell
npm.cmd --prefix frontend run build
npm.cmd --prefix mobile run typecheck
npm.cmd --prefix mobile run lint
npm.cmd --prefix mobile test
docker compose -f compose.yaml -f compose.solution-flow.yaml run --rm --no-deps api python -m pytest -q tests/test_account_settings.py tests/test_mobile_learning_records.py tests/test_mobile_reviews.py
```

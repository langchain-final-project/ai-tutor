# ai-tutor : didgo

딛고는 단계별 질문과 힌트를 주는 AI 튜터

## Python 패키지 설치

설치 목록은 `backend/requirements-api.txt`와 `backend/requirements-finetune.txt` 두 개로 관리합니다.
`api312`는 API·사진 방향/영역 검출·PDF 준비·기존 유형분류 도구용,
`finetune`은 Qwen·OmniEdu 추론과 QLoRA 학습용입니다. 두 목록은 각각의 가상환경에 설치합니다.

새 환경을 준비할 때 프로젝트 루트의 PowerShell에서 실행합니다. 이미 정상 실행 중인 환경을 다시 설치할 필요는 없습니다.

```powershell
.\.venv\api312\Scripts\python.exe -X utf8 -m pip install -e "./backend[test]" -r backend/requirements-api.txt
.\.venv\finetune\Scripts\python.exe -X utf8 -m pip install -r backend/requirements-finetune.txt
```

위 명령은 패키지만 설치하며 모델 다운로드·OCR·학습은 시작하지 않습니다.
학습용 목록은 현재 Python 3.12/NVIDIA 환경의 CUDA 12.8용 PyTorch·torchvision을 고정합니다.
두 환경의 NumPy·Pydantic 버전이 다르므로 하나의 환경에 두 목록을 합쳐 설치하지 않습니다.
직접 의존성을 고정한 목록이며 전체 하위 의존성의 잠금 파일은 아닙니다.
`pyproject.toml`은 패키지 정의와 공통 API·테스트 의존성으로 유지하고, Docker는 API용 목록을 사용합니다.

## 로컬 개발 환경

Apple Silicon Mac에서 베이스 모델과 로컬 SQLite로 검증하려면 [Mac 하이브리드 OCR 실행 안내](backend/LOCAL_MAC_HYBRID.md)를 사용합니다.

### 웹 OCR — Neon과 R2

`backend/scripts/run_student_api.py`가 로그인·OCR·풀이·튜터를 같은 학생 API에 연결합니다.
원본 사진은 R2, 사진 경로·OCR 실행 이력·수정 버전·유형분류·풀이·학습 기록은 Neon의 `didgo_app` 스키마에 저장합니다.
유형 검색에는 기존 로컬 문제은행 `data/problem_bank/problem_bank.seed.sqlite3`를 사용합니다.
기존 SQLite 자료를 자동으로 이전하거나 삭제하지 않습니다.

기존 `.env`를 유지하면서 `.env.example`의 `DATABASE_URL` 및 네 개의 R2 설정을 채웁니다.
연결 주소와 키는 프런트엔드에 전달하지 않습니다. 다음 검사는 외부 요청이나 OCR을 실행하지 않습니다.

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/run_student_api.py --check-only
```

이 브랜치의 웹·CLI OCR은 Qwen·OmniEdu 하이브리드 하나로 고정합니다.
두 모델이 같은 전체 문제 사진을 읽고, 본문·선택지·본문 수식은 Qwen,
표·도형·수직선·그래프 설명은 OmniEdu의 판독을 우선 사용합니다.
모델 간 차이와 판독 불가는 원문·출처와 함께 보존합니다. 설명을 검증된 수학 조건으로 자동 확정하지 않습니다.
`DIDGO_QWEN_OCR_MODE` 선택은 제거했으며 예전 터미널에 해당 변수가 남아 있어도 OCR 방식은 바뀌지 않습니다.

첫 번째 터미널에서 모델 서버를 실행합니다. Qwen과 OmniEdu의 공통 학습 체크포인트를 함께 확인하고,
요청에 따라 GPU 모델을 하나씩 순서대로 로딩합니다. `--check-only`를 추가하면 모델을 로딩하지 않고 체크포인트만 확인합니다.

```powershell
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py
```

체크포인트는 OCR 서버를 실행하는 PC에만 필요합니다. 팀원과 공유하는 방법과 LAN 바인딩·인증 설정은
[하이브리드 OCR 실행 안내](backend/experiments/qwen_beta/HYBRID_OCR.txt)를 참고하세요.

두 번째 터미널에서 기존 8000번 로그인 API와 8001번 OCR API를 종료한 뒤 통합 학생 API를 실행합니다.

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 -u backend/scripts/run_student_api.py
```

학생 API는 `127.0.0.1:8000`에서 로그인 세션 쿠키를 사용하며, 웹의 모든 요청은 Vite `/api` 프록시를 통합니다.
기존 `.env`의 `DATABASE_URL`과 `DIDGO_STUDENT_R2_ENDPOINT_URL`을 그대로 지원합니다.
별도로 지정한 `NEON_DATABASE_URL` 또는 `DIDGO_DATABASE`가 있으면 해당 학생 DB를 우선합니다.
튜터 기본 연결은 같은 로컬 모델 서버의 `qwen3vl-4b-base-tutor`이며 OCR LoRA는 튜터에 적용하지 않습니다.

세 번째 터미널에서 프론트엔드를 실행하고 `http://localhost:5173/home`에 접속합니다.

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

로그인 후 홈에서 사진 문제를 등록하면 인식·확인·유형분류·풀이·튜터로 이어집니다.
사진 인식 화면의 직접 주소는 `/review`이며 `/review-preview`도 로그인 후 같은 화면으로 연결됩니다.
`/health`의 `database`가 `postgresql`인지 확인한 뒤 새 사진으로 테스트합니다.
`run_review_api.py`는 독립 OCR API를 점검하기 위한 예전 8001번 진입점으로만 유지합니다.

현재 클라우드 경로는 학습 승인·자동 학습을 실행하지 않으며, 해당 수집 패널도 표시하지 않습니다.
관리자 검토 대기·승인은 별도 연결 대상입니다. 독립 OCR API의 SQLite 점검은 `run_review_api.py --sqlite`로 실행합니다.

원본 사진·잘라낸 그림 이미지·수정한 본문을 담은 문제 패키지 다운로드도 유지합니다.
한 장을 CLI로 읽을 때도 `backend/scripts/recognize_problem.py 사진경로 --stream`으로 같은 하이브리드를 사용합니다.
Qwen 단독, 영역별 FormulaNet 조합, 그림 이미지만 보존하는 OCR, TikZ 도형 재생성 실험은
로컬 보존 브랜치 `backup/didgo-ocr-all-methods-20261204`에 저장했습니다.
공통 Qwen·OmniEdu 학습/서빙 코드와 검수 정답은 유지합니다. `.venv`의 모델·학습 결과는 Git 밖에서 그대로 보관합니다.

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
| `backend/experiments/` | 하이브리드 모델 서빙·공통 학습·유형분류 검증 |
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

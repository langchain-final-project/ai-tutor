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

웹·앱·CLI의 기본 문제 OCR은 `DIDGO_OCR_PIPELINE=qwen-omniedu`입니다.
두 모델이 같은 전체 문제 사진을 읽습니다. 본문·선택지·본문 수식은 Qwen,
표·도형·수직선·그래프 설명은 OmniEdu의 판독을 우선 사용합니다.
모델 간 차이와 판독 불가는 원문·출처와 함께 보존합니다. 설명을 검증된 수학 조건으로 자동 확정하지 않습니다.
기본 학생 API Compose 구성은 `qwen-omniedu`를 사용합니다. 로컬 Python으로 직접 실행하는 경우에는 `.env`의 OCR 설정이 적용됩니다.
Terra로 도형과 그래프를 따로 읽는 실험은 [Terra 설정](backend/WEB_PROBLEM_PACKAGE.md#모델-설정)에 따라 명시적으로 실행합니다.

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

관리자 화면에서 OCR 원문과 학생이 확인한 내용을 비교하고 별도의 관리자 수정본을 저장할 수 있습니다.
Neon에 OCR 학습 자료용 마이그레이션을 적용한 환경에서는 검수본도 저장할 수 있습니다.
검수본 저장으로 모델 학습이 시작되지는 않습니다. 독립 OCR API의 SQLite 점검은 `run_review_api.py --sqlite`로 실행합니다.

원본 사진·잘라낸 그림 이미지·수정한 본문을 담은 문제 패키지도 다운로드할 수 있습니다.
한 장을 CLI로 읽을 때도 `backend/scripts/recognize_problem.py 사진경로 --stream`으로 설정한 OCR을 사용합니다.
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

### 사진 참고 풀이와 웹 필기판

사진 검토 화면의 **사진으로 첫 힌트**와 **사진 참고 풀이 보기**는 OCR과 별도로 저장된
문제 사진을 읽습니다. 웹 필기판과 앱 풀이 사진의 줄 전사에는 Qwen 설정을 사용합니다.
확인한 줄을 튜터에 제출하면 검산과 학습 기록 저장이 이루어집니다.

로컬 멀티모달 서버를 사용하려면 백엔드의 환경에 아래 값을 설정합니다.
모델과 포트는 현재 실행 중인 이미지 지원 서버의 값으로 바꿉니다.

```ini
DIDGO_VISION_PROVIDER=openai-compatible
DIDGO_VISION_URL=http://127.0.0.1:18191/v1
DIDGO_VISION_MODEL=qwen3vl-4b-ocr-lora
```

OpenAI Responses는 `DIDGO_VISION_PROVIDER=openai`와 `OPENAI_API_KEY`로,
Anthropic Messages는 `DIDGO_VISION_PROVIDER=anthropic`과 `ANTHROPIC_API_KEY`로 설정합니다.
서버에 키를 설정하고 백엔드를 다시 시작합니다. 초기 비교에는 합성·비식별 사진을 사용합니다.

웹 튜터의 필기판에서 **풀이 읽기**를 누르고, 인식한 줄을 확인한 후 **풀이 확인**을 누르세요.
그래프·표·작도는 문제에서 지원하는 기존 답안 도구로 함께 제출할 수 있습니다.
모델을 비교할 때는 [사진·손글씨 비교 실행기](backend/experiments/compare_math_models.md)를 사용합니다.

## 폴더 역할

| 위치 | 역할 |
| --- | --- |
| `backend/app/tutor/` | 일차방정식 파서, 중간식 판정, 검산, 힌트 로직 |
| `backend/app/db/`, `backend/migrations/` | DB 연결, 테이블 정의, 스키마 변경 이력 |
| `backend/tests/` | API 및 알고리즘 테스트와 재현용 입력 |
| `backend/experiments/` | 하이브리드 모델 서빙·공통 학습·유형분류 검증 |
| `frontend/` | React/Vite 화면 |
| `mobile/` | Expo 앱 |
| `data/examples/`, `docs/` | 공개 문항 예제와 팀 개발 문서 |

## 웹과 모바일 앱 실행

웹(`frontend/`)과 Expo 앱(`mobile/`)은 학생 API의 계정 설정·계정 찾기·학습 기록·복습 기능을 함께 사용합니다.
저장소 전체를 가져오고 백엔드도 같은 소스로 빌드하세요.

### 처음 받아 실행하기 (PowerShell)

```powershell
git clone https://github.com/langchain-final-project/ai-tutor.git didgo-ui
cd didgo-ui
Copy-Item .env.example .env
npm.cmd --prefix frontend ci
npm.cmd --prefix mobile ci
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
npm.cmd --prefix frontend run dev
```

기존 저장소가 있다면 로컬 변경을 먼저 보존한 뒤 `git fetch origin`으로 변경을 가져옵니다.
이미 `.env`가 있으면 새 항목만 비교해서 추가하세요.
위 Compose 구성은 기본으로 로컬 SQLite를 사용합니다. 기존 계정과 학습 기록을 사용하려면
같은 Docker 프로젝트의 DB 볼륨이나 공유 API·DB 설정을 유지하세요.

사진 인식과 AI 힌트는 모델 서버가 필요합니다. 모델을 호스트에서 실행하면 Docker 컨테이너가
접속할 수 있게 모델 URL의 호스트를 `host.docker.internal`로 설정하고 서버 바인딩을 확인하세요.
Compose에서 Neon·R2를 사용하려면 `NEON_DATABASE_URL`과 네 개의 R2 설정을 지정하세요.
새 Neon DB에서 학생 API를 시작하기 전에 공유 문제은행 테이블 `public.units`,
`public.topics`, `public.questions`를 준비하세요. 자세한 설정은
[Neon 학생 저장소 안내](docs/neon-student-storage.md)를 참고하세요.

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

### 연결되는 기능과 설정

- 웹·앱 로그인/홈, 질문하기(사진·수식·풀이·힌트·정답), 오늘 할 학습, 이어서 풀기.
- 개념·예제와 12개 시험/300문제, 채점, 실제 학습 기록과 복습 노트.
- 선생님 이름·비밀번호 변경, 문의, 탈퇴 및 계정 찾기 화면과 연결 API.
- 유사 문제에 이어 무힌트 독립 풀이에 성공하면 다음 날 1차 복습이 자동으로 예약됩니다.
  무힌트 풀이가 검증되면 1차 성공 3일 뒤에 2차, 2차 성공 7일 뒤에 3차 복습을 예약합니다.
  3차 성공으로 복습 일정을 마칩니다. 풀이에 도움을 받은 경우에는 보충 학습으로 이어집니다.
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

### 발표 전 리허설

1. 발표 빌드의 커밋을 기록하고 웹과 Android에서 같은 테스트 학생 API를 지정합니다. 실행 중인 컨테이너에서 `docker compose -f compose.yaml -f compose.solution-flow.yaml exec api python -B scripts/run_student_api.py --check-only`로 OCR 프로필과 모델명, DB와 사진 저장소 설정을 확인합니다. 이 출력은 설정 확인입니다. 실기기 로그인과 실제 사진 업로드로 모델 호출, Neon 기록 저장, R2 원본 조회까지 확인합니다.
2. 합성 또는 비식별 사진을 올리고 조건을 확정합니다. 학생의 `GET /submissions/{id}/ocr/history`에 `model_name`이 `verified-problem-bank`로 표시되면 저장된 검수본으로 처리된 경우입니다. 모델을 시연할 때는 실제 인식 경로를 타는 사진을 하나 더 확인합니다.
3. 예제 `2x+6=12`에서 `2x=6`, `x=5`를 필기나 풀이 사진으로 넣습니다. 원래 작성한 줄이 그대로 전사되고 마지막 줄이 첫 오류로 표시되는지 봅니다. 자동으로 제공된 첫 힌트 뒤에 추가 도움을 요청하고 `x=3`으로 고칩니다. 실제 배정된 유사 문제를 푼 다음, 다른 원문에서 중간식과 최종 답을 도움 없이 제출합니다. 같은 요청을 재전송해도 첫 복습이 성공 후 24시간 뒤에 한 번만 예약되고 완료 회차가 0인지 확인합니다. 재로그인 후 웹·앱에서 같은 문제 버전, 학습 경로, 복습 시간을 대조합니다.
4. 두 테스트 계정에 박물관 입장료 문제를 줍니다. 공통 단가는 어른 1,000원, 어린이 500원입니다. A는 인원 합계를 잘못 세우고, B는 식 두 개를 바르게 세운 뒤 `x=0`을 적습니다. `15명·8,500원` 문항을 다시 제출해도 다른 원문에서 반복한 오류로 누적되지 않아야 합니다. `17명·9,500원` 문항에서 각각 같은 오류를 확인하면 A는 식 세우기, B는 가감법 보충으로 이어져야 합니다.
5. 테스트 환경에서 모델 응답을 지연시키거나 흐린 풀이 사진을 올립니다. 학생이 확인한 입력을 보존한 채 인식 취소·재시도·직접 입력으로 이어지는지, 받지 못한 힌트나 판독 보류가 오답·도움 기록에 들어가지 않는지 확인합니다. 관리자 교정 뒤에도 학생이 실제 제출에 사용한 문제 버전과 풀이가 유지되는지 대조합니다. 정상·실패 경로의 화면과 로그는 테스트 데이터만 사용해 기록합니다.

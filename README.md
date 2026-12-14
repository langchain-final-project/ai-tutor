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

팀의 Windows·CUDA 실행과 최종 OCR 설정은 [팀 실행 안내](backend/OCR_TEAM_SETUP.md)를 따릅니다. Mac 전용 로컬 OCR 검사는 같은 문서의 부록에서만 다룹니다.

### 웹 OCR — Neon과 R2

`backend/scripts/run_student_api.py`가 로그인·OCR·풀이·튜터를 같은 학생 API에 연결합니다.
원본 사진은 R2, 사진 경로·OCR 실행 이력·수정 버전·유형분류·풀이·학습 기록은 Neon의 `didgo_app` 스키마에 저장합니다.
학생·관리자·OCR은 같은 문제은행을 사용합니다. 명시적 인자와 `DIDGO_TYPE_BANK_DATABASE`를 순서대로 우선하며, 지정하지 않으면 학생 PostgreSQL DB를 사용합니다. 로컬 SQLite 환경에서는 `data/problem_bank/problem_bank.seed.sqlite3`를 기본으로 사용합니다.
서버를 시작해도 복습 정책은 자동 전환되지 않습니다. 이전 정책이 있다면 [복습 전환 및 복구 절차](backend/REVIEW_POLICY.md)를 먼저 확인하세요.
기존 SQLite 자료를 자동으로 이전하거나 삭제하지 않습니다.

기존 `.env`를 유지하면서 `.env.example`의 `NEON_DATABASE_URL` 및 네 개의 R2 설정을 채웁니다.
연결 주소와 키는 프런트엔드에 전달하지 않습니다. 다음 검사는 외부 요청이나 OCR을 실행하지 않습니다.

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/run_student_api.py --release --check-only
```

팀 최종 OCR은 **`qwen-20261213-review12-v1`**의 `checkpoint-000060`이다. [배포 설정](backend/ocr_release.json)에 원본 모델과 추가 학습 파일의 해시를 기록했다.
`qwen-visual`에서 방향과 문서 레이아웃을 확인하고 Qwen이 본문·수식·선택지·표를 읽는다.
도형·그래프는 필요에 따라 Terra가 전체 문제와 세부 이미지를 함께 확인한다. 호출 횟수는 그림 수와 다를 수 있다.
Terra 조건은 검증 전 후보로 저장하며 원본 이미지를 대체하지 않는다. 실패·판독 불가·본문 충돌은 검토 상태로 남긴다.

결과는 **`problem.json` + `figure-1.png`, `figure-2.png`, …** ZIP이다.
JSON에는 본문·표, 기준 이미지 크기, 크롭 좌표·크기, 후보 조건과 조건 근거 좌표가 들어간다.
원본 크롭과 텍스트 수정·확인은 유지하며, 크롭 갤러리·다운로드 버튼·수동 조건 입력·수집 현황은 OCR 화면에서 숨긴다.
인증된 `GET /submissions/{id}/package` API와 CLI의 `--package-output`으로 패키지를 받을 수 있다.

**팀원 실행 순서·기존 모델/R2 체크포인트 경로·환경변수·오프라인 검사·실행 명령은
[OCR 팀 실행 안내](backend/OCR_TEAM_SETUP.md)를 따른다.**
실제 API 키, R2 서명 URL, 모델 가중치, 사진 결과물은 Git에 포함하지 않는다.
각 PC에서 기존 `.env`에 `OPENAI_API_KEY`와 모델 경로를 설정해야 한다.

#### 풀이 검토와 힌트

중1~중3 전 대단원 자동 평가, 보류 사유와 모델 사용량 집계, 웹·앱 화면 표시 시간 및 로컬 동시 요청 측정은 [튜터 성능 점검](backend/TUTOR_PERFORMANCE.md)에 정리했습니다.
팀 배포 설정으로 실행한 [19개 대단원 SOL 평가와 통합 검사 기록](backend/RELEASE_VALIDATION_2026-12-14.md)에서 자동 점수, 응답 검토 결과와 남은 출시 조건을 확인할 수 있습니다.

- 학생이 확인한 문제와 풀이를 수학 검증기로 먼저 대조합니다. 직접 입력과 필기 전사에 같은 검증 규칙을 적용합니다. 괄호와 사칙연산이 섞인 수식은 분수로 정확하게 계산하고, 모호한 분수와 생략된 연산은 추측하지 않습니다.
- 풀이 확인 시 처음 틀린 줄과 확인이 필요한 줄을 구분합니다. 마지막 답이 맞아도 중간에 해결되지 않은 오류가 있으면 완료로 처리하지 않습니다. 연습에서 필수 풀이 과정이 빠지면 필요한 근거를 안내하며 독립·복습 평가에서는 자동 힌트를 주지 않습니다.
- 릴리스의 일반 튜터는 SOL입니다. 별도 로컬 실험에서만 `DIDGO_TUTOR_PROVIDER=openai-compatible`과 `DIDGO_TUTOR_MODEL=qwen3vl-4b-base-tutor`를 함께 설정하면 수학 대화에 짧은 전용 프롬프트를 사용합니다. 정답 요청에서만 검증한 해와 계산 근거를 전달합니다.
- Terra는 시각 정보 판독과 유형 검토를 담당합니다. SOL은 검증기가 처리할 수 없는 텍스트 풀이와 시각 자료가 필요한 풀이를 검토합니다. 이 선택은 사진을 처음 읽는 OCR 설정과 별개입니다.
- 웹과 모바일의 일반 연습에서 초록은 검증한 줄, 빨강은 처음 확인된 오류, 노랑은 입력이나 조건을 다시 확인해야 하는 줄입니다. 앞줄에 오류가 있으면 그 줄에 의존하는 뒷줄도 노랑으로 표시합니다. 질문과 수정 전 기록은 회색입니다. 풀이를 고치면 다시 제출할 때까지 이전 색을 숨깁니다.
- 사진에서 확인한 단일 수식이 서버에 저장한 식과 같고 추가 시각 조건이 필요 없으면 풀이 제출 시 검증기를 먼저 사용합니다. 그림 검토가 필요해도 직접 확인한 텍스트의 수식은 줄별로 검증할 수 있습니다. 미확정 필기 전사나 모델 의견만으로 정오를 확정하지 않습니다. 도수는 학생이 제출한 풀이에서 가져오지 않습니다.
- 일반 연습의 제출 응답에 포함하는 `step_feedback`은 각 줄의 `step_id`, `status`, `label`을 담습니다. 웹과 앱은 이 값을 표시하고, 전체 정답과 학습 성취는 기존 `verification`과 세션 상태로 확인합니다. 일부 식의 검증, 튜터링 종료, 힌트 사용을 각각 구분합니다. 독립·복습 평가에는 이 줄별 표시를 제공하지 않습니다.

검증 가능한 단일 일차방정식은 처음 정답을 열 때부터 현재 식으로 해와 계산 과정, 양변의 대입값을 구합니다. AI의 연습 풀이 검토는 문제 버전, 풀이, 페이지·이미지, 검토 조건과 정책이 일치할 때 재사용합니다. 미확정 검토, 확인 질문이 남은 제출, 평가 제출은 재사용하지 않습니다.

튜터를 확장할 때는 `backend/app/tutor/` 안에서 변경할 책임을 먼저 구분합니다.

| 변경할 동작 | 담당 코드 |
| --- | --- |
| 수식 표기, 문제 해석, 새 유형의 검증 | `problem_target.py`, `step_verifier.py`와 각 유형의 `check_step` |
| 풀이 원문과 줄 ID 보존, 검증기 연결, 오류 근거 구성 | `session_evidence.py` |
| 일반 연습의 줄별 표시, 확인할 줄과 후속 줄 구분 | `step_feedback.py` |
| 제출 판정과 보완 요청, 세션 상태·도움 이력 | `submission_policy.py`, `session_service.py`, `learning_state.py` |
| 검증기와 AI의 역할 구분, 이전 검토 재사용 | `text_fallback.py`, `visual_service.py` |
| 공통 교육 지시와 생성 수식 검산 | `teaching_policy.py`, `response_math.py` |
| 모델별 메시지 변환과 호출 | `qwen_tutor_prompt.py`, `solver_text.py`, `terra_tutor_prompt.py`, `visual_solver.py` |

새 유형을 추가하면 수치나 문자를 바꾼 정답, 중간 오답, 미확인 입력, 독립 평가에서 답만 적은 경우를 함께 검사합니다. 모델과 외부 저장소 없이 공통 동작을 확인하려면 프로젝트 루트에서 다음 명령을 실행합니다.

```bash
python -m pytest -q backend/tests/test_shared_math_notation.py backend/tests/test_shared_tutor_policy.py backend/tests/test_selective_tutor.py backend/tests/test_selective_tutor_api.py backend/tests/test_visual_turn_reuse.py backend/tests/test_qwen_tutor_prompt.py backend/tests/test_step_feedback.py backend/tests/test_verified_photo_route.py
```

#### Windows에서 웹 실행

```powershell
# 설정 검사: 네트워크·모델 로딩·추가학습·유료 호출 없음
.\.venv\api312\Scripts\python.exe backend/scripts/check_ocr_setup.py --local-qwen

# 터미널 1: 기존 Qwen + R2 추가학습 체크포인트
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py --release --host 127.0.0.1 --port 8091 --checkpoint ".venv/ocr-deploy/qwen-20261213-review12-v1/qwen/checkpoint-000060"

# 터미널 2: 기존 Neon/R2 설정으로 학생 API 실행
.\.venv\api312\Scripts\python.exe -B -X utf8 -u backend/scripts/run_student_api.py --release

# 터미널 3: 프론트엔드
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

[학생 웹](http://127.0.0.1:5173/home)에서 로그인하고 새 사진으로 확인한다.
SOL과 Terra는 프로젝트의 예산 장부를 공유하며 유료 호출이 발생한다.
CUDA 서버의 `/health`에서 `adapter_sha256`을 확인한다. Mac에서는 모델 서버 시작 전에 GGUF 프리셋을 검사한다.
`--release`는 기존 OmniEdu 실험 및 자동 학습과 분리되어 있다.

## PostgreSQL 통합 환경

기본 환경을 종료한 다음, 같은 API를 PostgreSQL로 실행

```bash
docker compose -f compose.yaml -f compose.postgres.yaml up --build --wait
curl --fail http://localhost:8000/health
docker compose -f compose.yaml -f compose.postgres.yaml down
```

두 환경은 DB 연결 설정만 다르게 사용합니다. PostgreSQL은 Compose 내부에서 접속하며 로컬 검증용 계정을 사용합니다. 현재 단계의 검증 대상은 API 기동과 DB 연결입니다. 문항·세션 테이블과 마이그레이션은 첫 저장 기능과 함께 추가합니다.

### Terra 유형 분류와 SOL 문제 풀이

학생 API의 기본 생성 튜터는 `DIDGO_TUTOR_PROVIDER=openai`,
`DIDGO_SOLVER_MODEL=gpt-6.2-sol`을 사용합니다. `--release` 기동 시 이 조합을 고정합니다. 일반 실행에서 기존 `.env`가
`DIDGO_TUTOR_PROVIDER=openai-compatible`을 지정하면 로컬 텍스트 튜터 설정이 우선하므로,
일반 텍스트 힌트도 SOL로 사용하려면 해당 값을 `openai`로 설정합니다.
도형·텍스트 AI 보완 풀이의 모델은 별도의 `DIDGO_SOLVER_MODEL`로 선택합니다.

OCR 파이프라인과 유형 분류 보완의 Terra 모델은 변경하지 않습니다.
SOL에는 확인된 본문·도형 PNG·좌표·OCR 조건 후보와 학생의 현재 풀이를 전달합니다.
Terra가 보완한 유형은 참고 정보로만 전달하고 SOL의 응답에서는 유형을 다시 분류하지 않습니다.
유형 보완 결과가 없을 때만 Terra 분류기를 따로 호출하며, SOL이 반환한 유형으로 덮어쓰지 않습니다.
풀이·해설·힌트와 학생 풀이의 AI 검토는 기존 구조화 JSON 및 근거 검증을 통과해야 합니다.
계산 검증기의 판정·독립 수행 기록은 모델 의견과 계속 구분합니다.

풀이 캐시는 제공자·모델·프롬프트·응답 스키마·입력 모드를 함께 확인합니다.
Terra로 만든 예전 풀이 캐시는 SOL에 재사용하지 않지만, 같은 문제의 Terra 유형 보완은 유지합니다.
기존 `.env`와 키를 Git에 넣지 않고 `OPENAI_API_KEY` 또는 별도 `DIDGO_SOLVER_API_KEY`를 사용합니다.
`DIDGO_SOLVER_ENABLED`와 `DIDGO_SOLVER_TIMEOUT`은 풀이 전용이며,
`DIDGO_TERRA_ENABLED`와 `DIDGO_TERRA_TIMEOUT`은 OCR·유형 보완의 기존 설정입니다.
두 모델은 기존 예산 장부를 공유하고 SOL 예약액·토큰 비용은 Terra의 2배 단가로 계산합니다.
공유 누적 한도는 기본 4달러이며 서버의 `.env`에서 `DIDGO_TERRA_BUDGET_LIMIT_USD`로 0~8달러 범위에서 지정합니다.
같은 장부를 사용하는 서버에 동일한 한도를 적용하세요. 기존 사용액과 미정산 예약액은 한도를 바꿔도 유지됩니다.
모델별 단가는 [Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra)와
[SOL](https://developers.openai.com/api/docs/models/gpt-6.2-sol)의 Standard 단가 기준입니다.

풀이만 되돌려 비교하려면 `DIDGO_SOLVER_MODEL=gpt-6.1-terra`를 적용하고 API를 재시작합니다.
`DIDGO_TUTOR_MODEL`은 기존 로컬 튜터 설정으로 남아 있으며 `openai` 제공자는
`DIDGO_SOLVER_MODEL`을 실제 모델 선택에 사용합니다.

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

저장소를 받은 뒤 [OCR 팀 실행 안내](backend/OCR_TEAM_SETUP.md)에 따라 모델 서버, 방향·레이아웃 파일, SOL·Terra 키를 준비하고 Compose를 시작합니다. `--release` 모드에서는 필수 설정이 빠지면 API가 시작되지 않습니다.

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

1. 발표 빌드의 커밋을 기록하고 웹과 Android에서 같은 테스트 학생 API를 지정합니다. 실행 중인 컨테이너에서 `docker compose -f compose.yaml -f compose.solution-flow.yaml exec api python -B scripts/run_student_api.py --release --check-only`로 OCR 프로필과 모델명, DB와 사진 저장소 설정을 확인합니다. 이 출력은 설정 확인입니다. 실기기 로그인과 실제 사진 업로드로 모델 호출, Neon 기록 저장, R2 원본 조회까지 확인합니다.
2. 합성 또는 비식별 사진을 올리고 조건을 확정합니다. 학생의 `GET /submissions/{id}/ocr/history`에 `model_name`이 `verified-problem-bank`로 표시되면 저장된 검수본으로 처리된 경우입니다. 모델을 시연할 때는 실제 인식 경로를 타는 사진을 하나 더 확인합니다.
3. 예제 `2x+6=12`에서 `2x=6`, `x=5`를 필기나 풀이 사진으로 넣습니다. 원래 작성한 줄이 그대로 전사되고 마지막 줄이 첫 오류로 표시되는지 봅니다. 자동으로 제공된 첫 힌트 뒤에 추가 도움을 요청하고 `x=3`으로 고칩니다. 실제 배정된 유사 문제를 푼 다음, 다른 원문에서 중간식과 최종 답을 도움 없이 제출합니다. 같은 요청을 재전송해도 첫 복습이 성공 후 24시간 뒤에 한 번만 예약되고 완료 회차가 0인지 확인합니다. 재로그인 후 웹·앱에서 같은 문제 버전, 학습 경로, 복습 시간을 대조합니다.
4. 두 테스트 계정에 박물관 입장료 문제를 줍니다. 공통 단가는 어른 1,000원, 어린이 500원입니다. A는 인원 합계를 잘못 세우고, B는 식 두 개를 바르게 세운 뒤 `x=0`을 적습니다. `15명·8,500원` 문항을 다시 제출해도 다른 원문에서 반복한 오류로 누적되지 않아야 합니다. `17명·9,500원` 문항에서 각각 같은 오류를 확인하면 A는 식 세우기, B는 가감법 보충으로 이어져야 합니다.
5. 테스트 환경에서 모델 응답을 지연시키거나 흐린 풀이 사진을 올립니다. 학생이 확인한 입력을 보존한 채 인식 취소·재시도·직접 입력으로 이어지는지, 받지 못한 힌트나 판독 보류가 오답·도움 기록에 들어가지 않는지 확인합니다. 관리자 교정 뒤에도 학생이 실제 제출에 사용한 문제 버전과 풀이가 유지되는지 대조합니다. 정상·실패 경로의 화면과 로그는 테스트 데이터만 사용해 기록합니다.

### 일차방정식 적응형 생성

- `data/adaptive_learning/linear_graph.json`은 기존 개념 ID와 유형 연결표를 참조하는 소규모 개념 관계 그래프입니다.
  로딩할 때 실제 개념 파일·연결표와 일치하는지 검사합니다. 원본 개념과 연결표는 변경하지 않습니다.
- `backend/app/tutor/adaptive_linear.py`는 7103042, 7103047~7103051의 기본 일차방정식 6개 유형에
  7가지 생성 틀을 적용합니다. 정수·괄호·소수·분수·혼합 계수를 지원하되 현재 생성하는 해는 정수입니다.
  지원하지 않는 유형이나 분수 해 등은 기존 문제은행 선택을 사용합니다. LLM·추가 패키지·새 DB 마이그레이션은 필요하지 않습니다.
- 맞는 중간 풀이를 제출하면 계산 방향을 알려주지 않는 확인만 표시하고 힌트로 집계하지 않습니다.
  오답도 틀린 줄만 표시하고 자동 힌트를 생성하거나 집계하지 않습니다. 힌트·추가 힌트 요청과 정답 열람만 도움으로 처리합니다.
- 검증된 독립 성공에는 상수항 정리 → 양변 문자항 → 음수 계수 중 한 요소만 확장합니다.
  도움을 받거나 스스로 수정한 경우, 반복 오류·정답 열람은 난이도를 유지합니다. 이후 새 문제를 오류 없이 혼자 해결하면 한 요소를 높입니다.
  계수의 표현 종류와 원래 개념 범위는 유지합니다. 이는 초기 규칙 기반 정책이며 통계적으로 보정된 난이도 점수는 아닙니다.
- 1차 복습은 질문한 원래 문제의 조건 수준으로 돌아갑니다. 2차는 직전 수행에 따라 한 요소를 조절하고,
  3차는 직전 독립 성공 시 같은 개념에서 양변의 제시 순서도 바꿉니다. 각 회차의 실제 완료일을 기준으로 1일 → 3일 → 7일 일정을 유지합니다.
  복습은 도움을 받아도 검증된 정답 제출이면 회차를 완료하며 3차에서 종료합니다. 독립 성취 여부는 별도로 유지합니다. 초기 독립 풀이의 보충 학습 정책은 유지합니다.
- 유일한 해, 정확한 유리수 계산, 기존 풀이 검증기 통과, 동일·동치 문제 중복을 확인합니다.
  최대 40회 안에 조건을 만족하는 새 문제가 없거나 그래프를 읽지 못하면 기존 검수된 같은 유형 DB 선택으로 돌아갑니다.
  기존의 명시적인 선수 개념 보충 추천이 있으면 그 DB 추천을 우선합니다.
- 생성된 문제·정답·예시 풀이와 선택 근거는 내부 학습 세션에 저장합니다. 재진입할 때 문제를 다시 뽑지 않고,
  내부 생성 메타데이터는 학생용 세션 응답에서 제외합니다. 기존 정답 보기 동작은 유지합니다.
- 웹·앱은 기존 공통 학습 API로 연결됩니다. 적용하려면 사용하는 Compose 프로젝트에서 API를 재빌드하세요.
  그래프와 개념 데이터는 기존 Dockerfile의 `COPY data`에 포함됩니다.

검증:

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml run --rm --no-deps api python -m pytest -q tests/test_adaptive_linear.py tests/test_mobile_reviews.py tests/test_mobile_learning_records.py
```

`test_learning_paths.py`의 기존 고정 정답·문제은행 소진 검사는 생성 실패를 모의하여 DB 대체 경로를 검사합니다.
`test_adaptive_linear.py`는 생성을 활성화한 실제 세션 API로 독립 풀이와 1~3차 복습을 검사합니다.


### 중1-1 소인수분해 단원 적응형 생성 — 현재 적용 범위

- `data/adaptive_learning/number_theory_graph.json`은 실제 u01의 개념 21개와 연결표 유형 34개를 대조합니다.
  선수 개념 관계와 생성 틀의 필요 개념을 검사하며 원본 개념·연결표를 수정하지 않습니다.
- 현재 생성 지원은 `7101004` 소인수분해하기, `7101009` 약수 나열, `7101010` 약수의 개수,
  `7101015` 최대공약수, `7101016` 공약수 나열·개수, `7101020` 최소공배수입니다.
  나머지 유형은 기존 처리를 유지합니다. 약수 개수가 주어진 역문제·공배수 조건 문제·문장제 활용 생성까지 구현된 것은 아닙니다.
- 소인수의 총 반복 횟수, 서로 다른 소인수 수, 소수 범위, 주어진 수의 개수,
  최대공약수의 소인수 개수를 조건으로 사용합니다. 오류 후 직접 수정·도움 사용은 조건을 유지하고,
  깨끗한 독립 성공은 반복 횟수 또는 소인수 종류 한 요소만 늘립니다. 공인 난이도 등급을 뜻하지는 않습니다.
- 1차 복습은 원래 조건으로, 2차는 직전 수행에 맞게, 3차는 직전 독립 성공 시 제시 표현을 바꿉니다.
  도움을 받아도 검증된 복습은 3차에서 종료하며 독립 성취 기록과는 구분합니다.
- 생성 결과는 소인수분해·최대공약수 검증기와 기존 구조화 수학 검증기로 과정과 답을 검사합니다.
  약수 나열은 누락·중복·약수가 아닌 수를 거부하고, 최소공배수는 단순 공배수와 최소값을 구분합니다.
  정수로 주어진 수와 소인수분해된 형태로 주어진 수를 구분하며 3차 복습의 독립 성공 후에는 제시 표현을 바꿉니다.
  약수 나열 DB 대체용 검수 목록에는 실제 원문·정답 해시로 대조한 5개 원본의 약수 소문항을 등록했습니다.
  같은 수의 순서만 바꾼 중복은 제외합니다. 최대 80번 안에 검증된 새 문항을 못 만들거나 지원 범위 밖이면 같은 유형 DB 문항을 사용합니다.
- 웹·앱은 기존 공통 API로 사용합니다. 프론트 변경이나 별도 마이그레이션 없이 API 재빌드가 필요합니다.

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml run --rm --no-deps api python -m pytest -q tests/test_adaptive_number_theory.py tests/test_adaptive_linear.py
```


### 중1-1 대단원 2까지: 정수·유리수와 문자·식 생성 확장

`adaptive_m1_foundations.py`는 기존 검증기 기반 49개 유형과 대단원 2 확장 52개 유형을 연결합니다.
전용 소인수분해 생성 6개와 일차방정식 생성 6개를 합하면 현재 생성 지원은 113개 유형입니다.
범위는 `m1_s1_u01`~`u03`이며 좌표·그래프 대단원은 포함하지 않습니다.

| 범위 | 실제 개념 | 전체 연결 유형 | 생성 지원 | 기존 DB만 지원 | 검증기 확장 필요 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 소인수분해 | 21 | 34 | 13 | 0 | 21 |
| 정수와 유리수 | 24 | 42 | 19 | 1 | 22 |
| 문자와 식·일차방정식 | 28 | 81 | 81 | 0 | 0 |

- `m1_s1_foundations_graph.json`은 개념 73개·유형 157개를 실제 개념 파일·연결표와 대조합니다.
  선수 관계는 순환을 허용하지 않습니다. 템플릿마다 필요 개념과 검수한 출발 문항을 기록합니다.
- 추가 범위는 소수·거듭제곱·소인수·완전제곱·서로소·공배수·약수배수 관계,
  부호·분류·대소 관계·정수 개수·정수/유리수 사칙 계산, 문자식·대입·다항식·동류항·일차식 계산,
  빈칸/바른 계산·이항·비례식·매개변수·해 확인·어떤 수/연속수·왕복 거리의 지원 가능한 형태입니다.
- 매개변수 틀은 엄격한 기존 파서와 명시적 풀이 어댑터를 통과한 문항에서만 만듭니다.
  수치만 무작정 교체해 제공하지 않습니다. 새 조건을 다시 파싱하고 목표·질문 방식·구조 상수를 확인한 뒤,
  독립 풀이 검증기로 모든 풀이 줄과 최종 답을 재검사합니다. 생성 중 모델을 호출하지 않습니다.
- 0/1 같은 구조 상수와 지수는 유지합니다. 정답만 본 경우나 오류 뒤 직접 수정은 수치 조건을 유지하고,
  깨끗한 독립 성공에는 한 번만 등장하는 매개변수 한 가지의 자릿수 범위만 한 단계 늘립니다.
  결과의 정수/분수 여부와 부호도 유지하며, 한 조건만 늘릴 수 없으면 현재 범위를 유지합니다.
  차수·동류항·문자식 세우기처럼 숫자만 커져도 개념 난이도가 높아지지 않는 유형은 자동 상승시키지 않습니다.
  이는 조건 조절 규칙이며 보정된 난이도 점수나 전체 수학 능력 판정이 아닙니다.
- 1차 복습은 원래 조건으로 돌아갑니다. 3차에서 직전 독립 성공이 확인되면 같은 목표의 다른 검증된 틀을
  사용합니다. 맞는 전이 틀이 없으면 DB 대체를 사용하며, 단순 서식 변경을 전이 성공으로 표시하지 않습니다.
- 새 문제가 48회 안에 검증되지 않거나 같은 문제가 이미 있으면 기존 검수 DB 선택기로 돌아갑니다.
  생성 메타데이터는 내부 저장하고 학생 응답에는 노출하지 않습니다. 웹·앱 공통 API와 3차 종료 정책을 사용합니다.
  기존 DB 정책의 관련 역산 유형 전이와 후보 소진 후 지연 복습 재사용도 유지합니다. 재사용은 새 문항 생성으로 표시하지 않습니다.
- 대단원 2는 연결표의 81개 유형·28개 개념에 모두 출제 경로가 있습니다.
  새 52개 유형은 `m1_unit2.py`의 엄격한 문장/표 문법과 정확한 수·식 검증을 사용합니다.
  각 유형에 별도 작성하고 검증한 예비 문항 6개(총 312개)를 추가했으며, DB 원본 문항으로 위장하지 않습니다.
  생성 실패 시 기존 선택기가 검수 DB와 별도 작성 예비 문항에서 선택합니다.
  **이는 81개 유형의 지원 문법·출제 경로 완성입니다. 임의의 모든 사진·문장·도형을 이해한다는 뜻은 아닙니다.**
  모르는 문법이나 빠진 그림 조건은 추정하지 않습니다. 수치 증가가 불가능한 자리 숫자·시계 유형은 유지합니다.
- 대단원 1은 추가 확장하지 않았습니다. 소인수분해·정수와 유리수의 미등록 43개 유형과
  기존 DB만 사용하는 수직선 그림 유형 1개는 이전 상태로 남습니다.
  원본 개념·연결표·문제은행 DB는 수정하지 않습니다.
- 범위별 연결과 수동 확인 방법: [대단원 2 구현 범위](data/adaptive_learning/m1_unit2_implementation.md).

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml run --rm --no-deps api python -m pytest -q tests/test_adaptive_m1_unit2.py tests/test_adaptive_m1_foundations.py tests/test_adaptive_number_theory.py tests/test_adaptive_linear.py
```


### 중1-1 좌표평면과 그래프: 별도 생성 모듈

`adaptive_coordinates.py`는 `m1_s1_u04` 중 좌표평면과 그래프 소단원만 담당합니다.
실제 연결표의 7104001~7104012 유형 12개와 c001~c005 개념을 확인하며,
정비례·반비례는 포함하지 않습니다. c004(그래프 정의)·c005(그래프 해석)는 현재 연결표에
독립 유형이 없으므로 기초 설명 개념으로 구분합니다. 원본 개념·연결표를 임의로 바꾸지 않습니다.

- 수직선 눈금, 순서쌍, 좌표 읽기, 축 위의 점, 점 찍기, 좌표 활용, 사분면·부호, 대칭을 지원합니다.
- 점 찍기는 기존 웹·앱의 좌표평면 입력 계약을 사용하며 실제 점 표시를 검증합니다.
- 오류는 줄 표시만 하고 자동 힌트를 만들지 않습니다. 도움 사용·3차 복습 종료는 기존 공통 정책을 따릅니다.
- 독립 성공 시 가능한 수치 조건 한 가지에만 분수를 도입합니다. 칸 수는 정수, 눈금 간격은 양수로 유지합니다.
  기존 분수의 분모와 축 위의 0은 유지합니다. 사분면·순서쌍·축 구분은 큰 수로 바꿨다는 이유로 난도를 높이지 않습니다.
- 1차 복습은 원래 조건, 3차는 가능한 유형에서 조건표로 제시 형식을 바꿉니다.
  단순한 문장 변경을 전이로 기록하지 않습니다. 적절한 다른 틀이 없으면 기존 선택기로 넘어갑니다.
- 별도 작성·검증한 예비 문항 70개를 등록했습니다. 부호 조합 4개인 유형은 억지로 복제하지 않습니다.
  기존 DB와 수학적으로 같은 문항은 카탈로그에서 중복 제거하며, 후보 소진 후 지연 복습 재사용은 새 문제로 표시하지 않습니다.
- 지원 문법으로 확인되지 않는 임의 사진·자유 서술·불명확한 눈금은 추정하지 않습니다.

구현 범위와 수동 확인은 [좌표 출제 설명](data/adaptive_learning/coordinates_implementation.md)을 참고하세요.

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml run --rm --no-deps api python -m pytest -q tests/test_adaptive_coordinates.py tests/test_graph_drawing.py
```


### 중1-1 정비례·반비례: 문제 생성 틀

`adaptive_proportions.py`는 같은 u04 파일의 c006~c013을 사용하는 실제 연결 유형 20개를 담당합니다.
선행 좌표·그래프 개념 5개도 선수 관계로 참조하며, 개념 원본·연결표·문제은행 DB는 변경하지 않습니다.

- 관계식·값의 변화·비례상수·그래프 위의 점·교점·넓이·실생활 활용을 명시된 문장과 조건표로 출제합니다.
- 정비례 직선과 반비례 곡선은 기존 그림 입력을 이용합니다. 반비례는 양쪽 가지, x=0 제외, 분리 연결을 검사합니다.
- 계수 0, 반비례의 x=0, 비례상수가 정해지지 않는 점, 물리적으로 불가능한 길이·넓이는 생성하지 않습니다.
- 교점 틀은 유리수 좌표가 정확히 계산되는 경우 또는 두 그래프가 만나지 않는 경우를 다룹니다.
  지원하지 않는 형태를 추정해서 답하지 않습니다. 생성 실패·중복은 기존 검수 문항 선택기로 넘깁니다.
- 별도 작성·검증한 예비 문항 120개를 추가했습니다. 원본 DB 문제인 것처럼 표시하지 않으며 기존 문항과 중복을 제거합니다.
- 오류 뒤 직접 수정은 조건 유지, 이후 깨끗한 독립 성공에는 가능한 수치 조건 한 가지에만 분수를 적용합니다.
  단순히 큰 수를 사용하는 부호·사분면 질문은 난도 상승으로 기록하지 않습니다.
  조건 유지 시에는 정답의 정수/분수 여부·부호와 그래프 모델 점의 분모도 유지합니다.
- 1차 복습은 원래 조건, 가능한 3차 독립 성공 전이는 조건표로 제시합니다. 도움을 받아도 3차에서 복습을 종료합니다.
  자동 힌트를 만들지 않고 명시적 도움 사용만 기존 공통 정책에 따라 기록합니다.

[정비례·반비례 구현 범위와 테스트](data/adaptive_learning/proportions_implementation.md)

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml run --rm --no-deps api python -m pytest -q tests/test_adaptive_proportions.py tests/test_proportion_context.py tests/test_curve_drawing.py tests/test_proportion_type_focus.py
```

### 중2-1 일차부등식 생성 틀

실제 40개 유형·12개 개념을 기반으로 검증된 문제 생성과 수행별 조절, 3회 복습을 연결했습니다. 중1-2는 기존 검수 DB 선택을 유지합니다. 범위와 제한은 [구현 문서](data/adaptive_learning/inequalities_implementation.md)를 확인하세요.

### 중2-1 연립일차방정식 생성 틀

실제 49개 유형·20개 개념에 기반한 생성 틀과 수행별 수치 범위 조절, 3회 복습을 연결했습니다. 검증 실패 시 기존 동일 유형 DB 선택을 유지합니다. [구현 범위와 검증 방식](data/adaptive_learning/systems_implementation.md)을 확인하세요.

### 중2-1 일차함수 생성 틀

실제 80개 유형·14개 개념에 대표 생성 틀과 수행별 수치 범위 조절, 3회 복습을 연결했습니다. 직선 그리기는 공통 그래프 입력을 사용하고 검증 실패 시 동일 유형 DB 선택을 유지합니다. [지원 범위와 검증 방식](data/adaptive_learning/functions_implementation.md)을 확인하세요.

### 공통 학습 근거 learning_evidence.v1

기존 세션·완료 제출·도움 기록을 읽는 서버 내부 표준 형식입니다. 지식그래프의 생성 선택과 모든 adaptive 수행 분류가 같은 근거를 사용하며 DB 스키마와 공개 API는 유지합니다. [필드와 서버 사용법](data/adaptive_learning/learning_evidence_implementation.md)을 확인하세요.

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

현재 기본 OCR은 **Qwen 본문·수식·선택지·표 + DocLayout 크롭 + Terra 도형·그래프 판독**이다.
기존 Qwen 설치와 R2의 추가학습 체크포인트를 재사용한다. Qwen 재설치·새 학습은 필요하지 않다.
도형·그래프는 Qwen 입력에서 가리고 표는 보존한다. 선택된 Qwen 결과에 대해 Terra를 그림당 한 번 호출한다.
Terra 조건은 검증 전 후보로 저장하며 원본 이미지를 대체하지 않는다. 실패·판독 불가·본문 충돌은 검토 상태로 남긴다.

결과는 **`problem.json` + `figure-1.png`, `figure-2.png`, …** ZIP이다.
JSON에는 본문·표, 기준 이미지 크기, 크롭 좌표·크기, 후보 조건과 조건 근거 좌표가 들어간다.
원본 크롭과 텍스트 수정·확인은 유지하며, 크롭 갤러리·다운로드 버튼·수동 조건 입력·수집 현황은 OCR 화면에서 숨긴다.
인증된 `GET /submissions/{id}/package` API와 CLI의 `--package-output`으로 패키지를 받을 수 있다.

**팀원 실행 순서·기존 모델/R2 체크포인트 경로·환경변수·오프라인 검사·실행 명령은
[OCR 팀 실행 안내](backend/OCR_TEAM_SETUP.md)를 따른다.**
실제 API 키, R2 서명 URL, 모델 가중치, 사진 결과물은 Git에 포함하지 않는다.
각 PC에서 기존 `.env`에 `OPENAI_API_KEY`와 모델 경로를 설정해야 한다.

```powershell
# 설정 검사: 네트워크·모델 로딩·추가학습·유료 호출 없음
.\.venv\api312\Scripts\python.exe backend/scripts/check_ocr_setup.py --local-qwen

# 터미널 1: 기존 Qwen + R2 추가학습 체크포인트
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py

# 터미널 2: 기존 Neon/R2 설정으로 학생 API 실행
.\.venv\api312\Scripts\python.exe -B -X utf8 -u backend/scripts/run_student_api.py

# 터미널 3: 프론트엔드
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

`http://127.0.0.1:5173/home`에서 로그인하고 새 사진으로 확인한다.
실제 그림 판독에는 Terra 비용이 발생하며 프로젝트의 누적 $4 예산 장부를 적용한다.
모델이 같은 이름이어도 실제 추가학습 파일은 `--check-only`와 `/health`의 `adapter_sha256`으로 확인한다.
이번 커밋은 OCR 실행·JSON+PNG 계약·OCR 화면을 대상으로 하며 기존 튜터·분류·학습 기능은 유지한다.
예전 OmniEdu 실험 코드와 체크포인트 배포 도구는 보존하고, 명시적 `--enable-omniedu` 실행에서만 사용한다.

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

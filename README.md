# ai-tutor : didgo

딛고는 단계별 질문과 힌트를 주는 AI 튜터

## Python 패키지 설치

설치 목록은 `backend/requirements-api.txt`와 `backend/requirements-finetune.txt` 두 개로 관리합니다.
`api312`는 API·Paddle·FormulaNet·PDF 준비·기존 유형분류 도구용,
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

`diddo-ocr`의 본문·수식 + 원본 그림 이미지 실험은
[TEXT_IMAGE_OCR.txt](backend/experiments/TEXT_IMAGE_OCR.txt)에 실행 순서가 있습니다.
현재 beta 웹과 분리된 명령이며, 문제 패키지·유형 후보·이미지 입력 JSON을 저장합니다.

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
docker build -t ai-tutor-api ./backend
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
| `data/examples/` | 공개 문항 예제 |

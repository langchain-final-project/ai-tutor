# 팀 OCR·튜터 릴리스 실행

[로컬 실행](README.md) · [서버 개발 환경](local-development.md) · [Mac 전용 설정](LOCAL_MAC_HYBRID.md)

저장소 루트에서 **모델 서버 → 학생 API → 웹·앱** 순서로 실행합니다. 사용할 모델 조합은 [릴리스 설정](../../backend/ocr_release.json)에 고정돼 있습니다. 같은 이름으로 이전 학습본을 실행할 수 있으므로 모델 이름과 파일 해시를 함께 대조합니다.

| 항목 | 고정값 |
| --- | --- |
| 릴리스 | `qwen-20261213-review12-v1` |
| 원본 모델 | `Qwen/Qwen3-VL-4B-Instruct` |
| 원본 리비전 | `ebb281ec70b05090aa6165b016eac8ec08e71b17` |
| OCR 추가 학습본 | `checkpoint-000060` |
| 어댑터 SHA-256 | `0aadb46f6fe91585ff0ce94c34bb8ddef5a57462d59c1729a4c1c11aa163c0d2` |

## 모델별 역할

- **Qwen** · `qwen-visual` 파이프라인에서 방향과 레이아웃을 확인한 뒤 `qwen3vl-4b-ocr-lora`가 본문·수식·선택지·표를 전사합니다.
- **Terra** · `gpt-6.1-terra`가 모호한 그림 영역을 분리하고 전체 문제와 세부 이미지를 함께 검토합니다. 문제 유형도 교차 검토합니다. 호출 횟수는 그림 수와 다를 수 있으며 판독 후보는 학생이 확인한 조건과 구분합니다.
- **SOL** · `DIDGO_TUTOR_PROVIDER=openai`와 `DIDGO_SOLVER_MODEL=gpt-6.2-sol`을 사용합니다. 공통 규칙으로 처리하지 못한 힌트와 대화, AI 풀이·검토, 사진 참고 해설을 담당합니다. 수학 검산과 독립 성공 판정은 공통 정책을 따릅니다. 로컬 `qwen3vl-4b-base-tutor`는 비교용입니다.

## 공통 준비

1. [환경 설정 예시](../../.env.example)를 참고해 서버의 비공개 `.env`를 준비합니다. 가중치는 팀 배포본에서 별도로 받습니다. 키, 서명된 다운로드 주소, 체크포인트, GGUF와 사진 결과물은 Git과 공유 로그에서 제외합니다.
2. API를 직접 실행하면 [Python 환경](local-development.md#python-개발-환경)을 준비합니다. Docker에서는 이미지가 패키지를 설치합니다.
3. 모델 서버 주소는 직접 실행 시 `DIDGO_QWEN_URL`에 지정합니다. 기본값은 `http://127.0.0.1:8091/v1`입니다. 인증이 필요한 서버에는 `DIDGO_MODEL_SERVER_API_KEY`를 사용합니다. Terra·SOL 키와 구별합니다.
4. 학생 API에서 아래 두 모델 폴더를 준비합니다. 각각 `inference.json`, `inference.yml`, `inference.pdiparams`가 필요합니다. `python backend/scripts/setup_orientation_model.py`는 지정한 리비전의 방향 모델을 기본 경로에 내려받고 검증합니다.
5. Terra·SOL은 `OPENAI_API_KEY` 또는 각각 `DIDGO_TERRA_API_KEY`, `DIDGO_SOLVER_API_KEY`를 사용합니다. 실제 호출 시 비용이 발생합니다.
6. [학생 DB와 사진 저장소](local-development.md#db와-파일-저장)는 검증용 환경을 사용합니다. SQLite에서는 예시의 PostgreSQL 주소도 비웁니다. 서버 기동 과정에서 테이블 준비 등 DB 쓰기가 발생할 수 있습니다. 기존 복습 정책은 [별도 전환](REVIEW_POLICY.md)이 필요합니다.

| 환경 변수 | 저장소 루트 기준 기본 경로 |
| --- | --- |
| `DIDGO_LAYOUT_MODEL_DIR` | `.venv/layout-model-cache/official_models/PP-DocLayout_plus-L` |
| `DIDGO_ORIENTATION_MODEL_DIR` | `.venv/ocr-models/PP-LCNet_x1_0_doc_ori` |

### 모델 호출 예산

[프로젝트 예산 코드](../../backend/app/ocr/terra_budget.py)는 Terra와 SOL의 누적 한도를 기본 4달러로 계산합니다. SOL의 예약액과 비용 추정에는 Terra의 2배 계수를 적용합니다. 이 값은 프로젝트 내부 기준이며 서비스 계정 전체의 결제 한도를 제한하지 않습니다.

직접 실행 시 장부는 기본적으로 `.venv/terra-vision-budget.sqlite3`에 저장됩니다. `DIDGO_TERRA_BUDGET_LIMIT_USD`를 0~8 사이로 지정할 수 있습니다. 같은 장부를 쓰는 서버에는 같은 한도를 적용합니다. 한도를 바꿔도 사용액과 미정산 예약액은 유지됩니다. 릴리스 Compose의 장부는 별도 `solution_data` 볼륨에 있습니다.

## 모델 서버 선택

이미 검증된 원격 서버가 있다면 해당 PC에서 해시와 실행 정보를 확인한 뒤 [모델 서버 확인](#모델-서버-확인)으로 이동합니다. 로컬에서는 아래 CUDA 실행, NVIDIA Docker, [Mac 릴리스 모델 서버](LOCAL_MAC_HYBRID.md#릴리스-모델-서버) 중 하나를 선택합니다.

### Windows와 CUDA

`DIDGO_QWEN_MODEL_DIR`에 원본 모델 폴더를 지정합니다. `.cache/huggingface/download/config.json.metadata`와 토크나이저·프로세서 파일도 함께 보존합니다. 어댑터의 기본 위치는 다음과 같습니다.

```text
.venv/ocr-deploy/qwen-20261213-review12-v1/qwen/
  run_config.json
  checkpoint-000060/
    adapter_model.safetensors
    adapter_config.json
    checkpoint_info.json
    ...
```

[학습용 가상환경](local-development.md#python-개발-환경)을 활성화한 뒤 각 명령이 성공할 때만 다음 단계로 이동합니다. 팀의 `qwen-team-share.zip`을 풀어 사용한 경우에도 실제 체크포인트 폴더를 확인합니다.

```powershell
$checkpoint = ".venv/ocr-deploy/qwen-20261213-review12-v1/qwen/checkpoint-000060"
python -B backend/scripts/check_release.py --checkpoint $checkpoint
python -B -X utf8 backend/experiments/serve_qwen_beta.py --release --check-only --checkpoint $checkpoint
python -B -X utf8 -u backend/experiments/serve_qwen_beta.py --release --checkpoint $checkpoint --host 127.0.0.1 --port 8091
```

`check_release.py`는 어댑터, 토크나이저, 프로세서와 실행 설정의 해시를 확인해 `"verified": "adapter"`를 출력합니다. 이 검사는 `.env`를 읽지 않습니다. `serve_qwen_beta.py --release --check-only`는 원본 모델 가중치·설정과 학습 기록까지 대조합니다. 모델 서버는 `--checkpoint`, `DIDGO_QWEN_CHECKPOINT`, 릴리스 기본 경로 순으로 체크포인트를 선택합니다.

API와 CUDA 서버를 같은 PC에서 실행한다면 API 가상환경에서 `python backend/scripts/check_ocr_setup.py --local-qwen`으로 파일 위치를 먼저 확인할 수 있습니다. 이 점검은 `DIDGO_QWEN_CHECKPOINT`를 직접 읽으므로 해당 경로도 설정합니다. 모델을 불러오거나 외부 요청을 보내지 않습니다.

### NVIDIA Docker

CUDA와 BF16을 지원하는 GPU, Docker GPU 런타임, 위의 원본 모델과 어댑터를 준비합니다. [모델 서버 구성](../../compose.models.release.yaml)은 `DIDGO_QWEN_MODEL_DIR`과 릴리스 폴더의 상위 경로 `DIDGO_OCR_DEPLOY_DIR`을 읽기 전용으로 연결합니다. 후자의 기본값은 `./.venv/ocr-deploy`입니다. 컨테이너는 이미지의 릴리스 설정에서 체크포인트를 선택합니다.

`DIDGO_MODEL_SERVER_API_KEY`를 설정한 뒤 순서대로 실행합니다. 기본 공개 주소는 `127.0.0.1:8091`입니다. `DIDGO_DOCKER_MODEL_PORT`를 바꾸면 호스트를 거쳐 연결하는 학생 API의 모델 주소도 맞춥니다.

```bash
docker compose -f compose.models.release.yaml config --quiet
docker compose -f compose.models.release.yaml build ocr-models
docker compose -f compose.models.release.yaml run --rm --no-deps ocr-models --check-only
docker compose -f compose.models.release.yaml up -d ocr-models
```

### 모델 서버 확인

- `GET /v1/models`에서 OCR과 비교용 튜터의 이름을 대조합니다. 인증을 설정한 서버에는 Bearer 키를 보냅니다.
- CUDA 서버의 `GET /health`에서 `ocr_release`, `base_revision`, `adapter_sha256`, `tutor_uses_ocr_adapter=false`를 확인합니다. Mac에서는 기동 직전의 GGUF 해시 검사와 사용한 프리셋을 확인합니다.
- 파일 해시와 모델 목록 검사는 실제 사진 추론까지 수행하지 않습니다. 아래 학생 API를 연결한 뒤 새 사진으로 확인합니다.

## 학생 API 선택

`--release`는 모델 조합과 릴리스 ID를 고정합니다. 서버 주소, 인증 정보, 시간 제한과 파일 경로는 실행 환경에서 지정합니다. 직접 실행과 Docker 중 하나를 선택합니다.

### Python으로 직접 실행

새 터미널에서 API 가상환경을 활성화합니다. 첫 명령의 [사전 검사 결과](#사전-검사-결과)를 확인한 뒤 서버를 시작합니다.

```bash
python -B backend/scripts/run_student_api.py --release --check-only
python -B backend/scripts/run_student_api.py --release --port 8000
```

### Docker로 실행

[릴리스 구성](../../compose.release.yaml)은 OCR 서버 주소로 `DIDGO_DOCKER_MODEL_URL`을 사용합니다. 기본값은 `http://host.docker.internal:8091/v1`입니다. 모델이 호스트에서 실행 중이면 컨테이너에서 해당 주소에 접속할 수 있는지 확인합니다.

모델과 API를 같은 Docker 프로젝트에서 실행할 때는 모델 서버를 먼저 기동하고 `DIDGO_DOCKER_MODEL_URL=http://ocr-models:8091/v1`을 지정합니다. 아래 각 명령의 `-f compose.release.yaml` 뒤에 `-f compose.models.release.yaml`을 추가합니다. `up --wait api`만으로 모델 서버가 시작되지는 않습니다.

```bash
docker compose -f compose.yaml -f compose.release.yaml config --quiet
docker compose -f compose.yaml -f compose.release.yaml build api
docker compose -f compose.yaml -f compose.release.yaml run --rm --no-deps api python -B scripts/run_student_api.py --release --check-only
docker compose -f compose.yaml -f compose.release.yaml up -d --wait api
```

개발용 `compose.solution-flow.yaml`, `compose.models.yaml`, `compose.local-mac.yaml`, `compose.ocr-terra.yaml`을 릴리스 명령에 추가하지 않습니다. 전체 Compose 설정 출력에는 키가 포함될 수 있으므로 `config --quiet`로 검사합니다.

### 사전 검사 결과

[학생 API의 사전 검사](../../backend/scripts/run_student_api.py)는 모델 서버·DB·R2에 접속하거나 추론을 시작하지 않습니다. `configuration_incomplete`가 나오면 `configuration_errors`의 항목을 확인합니다.

| 출력 | 확인할 값 |
| --- | --- |
| `status`, `ocr_release` | `configuration_ok`와 위 릴리스 ID |
| `ocr_pipeline_version` | `qwen-full-problem-terra-overview-v4:qwen-20261213-review12-v1` |
| `ocr_checks` | 방향·레이아웃 모델 파일, API 패키지, 키와 Qwen 주소. 릴리스에서 로컬 11434·18092 포트는 사용 불가 |
| `tutor_model`, `solver_model`, `type_review_model` | SOL, SOL, Terra의 모델 이름 |
| `type_review_configured`, `solver_configured` | 두 값 모두 `true`. `terra: null`은 이전 파이프라인 전용 항목 |
| `external_requests`, `ocr_started`, `model_identity_verified` | 사전 검사에서는 모두 `false` |

## 실제 연결과 종료

[화면 연결](README.md#화면-연결) 절차로 웹을 열고 테스트 계정에서 새 본문 문제와 시각 문제를 각각 등록합니다. 기존 결과를 열면 OCR이 다시 실행되지 않습니다. 원본과 전사를 비교한 뒤 유형 확인, 힌트, 후속 대화, 풀이 검토, 새로고침 후 기록을 확인합니다. 이 과정에서 외부 요금과 검증용 DB·스토리지 쓰기가 발생할 수 있습니다.

학생 기록 없이 [문제 패키지](../features/WEB_PROBLEM_PACKAGE.md)를 확인하려면 API와 같은 Python 환경과 모델 경로에서 아래 명령을 사용합니다. 도형 판독 시 Terra 비용이 발생할 수 있습니다. 기존 ZIP을 덮어쓰지 않으므로 실행할 때마다 새 파일명을 지정합니다.

```bash
python -B backend/scripts/recognize_problem.py --release backend/tests/fixtures/geometry_photos/triangle-angles.jpg --package-output outputs/triangle-release.zip
```

`orientation`, `layout_detection`, `issues`, `problem_package.visual_conditions`를 확인합니다. 판독한 그림 조건은 학생이 확인해야 하는 후보입니다.

직접 실행한 서버는 해당 터미널에서 Ctrl+C로 종료합니다. Docker는 시작할 때 사용한 Compose 파일 조합으로 `down`을 실행합니다. 예를 들어 학생 API만 릴리스 Compose로 실행했다면 `docker compose -f compose.yaml -f compose.release.yaml down`을 사용합니다. 모델 서버도 별도로 실행했다면 점검을 마친 뒤 종료합니다. DB와 예산 장부를 보존하려면 볼륨 삭제 옵션을 붙이지 않습니다.

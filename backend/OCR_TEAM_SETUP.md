# 팀 공통 OCR·튜터 실행 안내

프로젝트 루트에서 실행한다. 2026년 12월 13일 기준 실행 조합은 [ocr_release.json](ocr_release.json)에 고정했다. 같은 모델 이름으로 이전 어댑터도 구동할 수 있으므로 **모델 이름과 파일 해시를 함께 확인한다**.

| 항목 | 고정값 |
| --- | --- |
| 릴리스 | `qwen-20261213-review12-v1` |
| 원본 모델 | `Qwen/Qwen3-VL-4B-Instruct` |
| 원본 리비전 | `ebb281ec70b05090aa6165b016eac8ec08e71b17` |
| OCR 추가 학습본 | `checkpoint-000060` |
| 어댑터 SHA-256 | `0aadb46f6fe91585ff0ce94c34bb8ddef5a57462d59c1729a4c1c11aa163c0d2` |

## 모델별 역할

- `qwen-visual`에서 방향과 레이아웃을 확인하고 `qwen3vl-4b-ocr-lora`가 본문·수식·선택지·표를 전사한다.
- `gpt-6.1-terra`는 그림 구분이 모호할 때 영역을 분리하고, 판독이 필요하면 전체 문제와 세부 이미지를 함께 본다. 문제 유형 교차 검토에도 쓰인다. 그림 개수와 호출 횟수는 일치하지 않는다. 판독 후보는 학생이 확인한 조건과 구분한다.
- 팀 기본값은 `DIDGO_TUTOR_PROVIDER=openai`와 `DIDGO_SOLVER_MODEL=gpt-6.2-sol`이다. 공통 검증·정책으로 처리되지 않는 일반 힌트와 대화도 SOL을 쓴다. `qwen3vl-4b-base-tutor`는 별도 비교 실험에서만 선택한다.
- 별도 AI 풀이와 시각 풀이 검토에는 `gpt-6.2-sol`을 사용한다. 사진 참고 해설 API도 릴리스 모드에서 같은 SOL 설정·동시 요청 제한·비용 장부를 사용한다. 수학 검증과 독립 성공 판정은 공통 정책이 담당한다.

## 1. 공통 준비

1. Git에는 가중치가 없다. 승인된 팀 배포본에서 사용하는 플랫폼에 맞는 파일을 받는다. `.env`, 키, 서명된 다운로드 주소, 체크포인트, GGUF는 커밋하거나 실행 기록에 붙여 넣지 않는다.
2. API용 Python 3.12 환경에서 아래 의존성을 준비한다. Docker로 API를 실행할 때는 이미지에서 설치한다. 모델 서버는 **Mac GGUF, CUDA 원본, CUDA Docker 중 한 가지만** 선택한다. 이미 다른 PC에서 검증한 서버를 쓰면 그 PC에서 파일 해시와 실행 정보를 확인한다.

```sh
python -X utf8 -m pip install -e "./backend[test]" -r backend/requirements-api.txt
```

3. 기존 비공개 `.env`와 팀 서버 주소를 유지한다. 로컬 기본값은 `DIDGO_QWEN_URL=http://127.0.0.1:8091/v1`이다. 다른 PC의 인증된 Qwen 서버를 쓰면 팀에서 받은 URL과 `DIDGO_MODEL_SERVER_API_KEY`를 사용하고 2절의 서버 실행은 생략한다. SOL과 Terra에는 Qwen 인증 키를 사용하지 않는다.
4. API PC의 `DIDGO_LAYOUT_MODEL_DIR`에 `PP-DocLayout_plus-L`, `DIDGO_ORIENTATION_MODEL_DIR`에 `PP-LCNet_x1_0_doc_ori` 폴더를 지정한다. 각 폴더에는 `inference.json`, `inference.yml`, `inference.pdiparams`가 필요하다. 방향 모델이 없으면 `python backend/scripts/setup_orientation_model.py`로 지정 리비전을 내려받아 검증한다.
5. Terra와 SOL은 `OPENAI_API_KEY` 또는 모델별 `DIDGO_TERRA_API_KEY`, `DIDGO_SOLVER_API_KEY`를 쓴다. 유료 요청은 기본적으로 `.venv/terra-vision-budget.sqlite3`의 4달러 예산을 공유한다. 이 장부는 계정 전체의 결제 한도를 제한하지 않는다.
6. Neon과 R2를 시험할 때는 격리된 검증용 `NEON_DATABASE_URL`과 `DIDGO_STUDENT_R2_`로 시작하는 네 항목을 설정한다. 로컬 SQLite 검증 시에는 기존 PostgreSQL용 `DATABASE_URL`도 비운다. **학생 API·관리자·OCR이 문제은행을 선택하는 우선순위는 명시적 인자 → `DIDGO_TYPE_BANK_DATABASE` → 학생 PostgreSQL DB → 로컬 seed**다. Neon에서 기본 문제은행을 사용하려면 별도 문제은행 설정을 비운다.
7. 학생 API가 시작될 때 기존 복습 정책을 자동 전환하지 않는다. 기존 데이터 전환은 [복습 정책](REVIEW_POLICY.md)을 확인하고 백업·복구 검증 후 별도로 진행한다. API 기동 자체는 테이블 준비 등 DB 쓰기를 수반할 수 있다.

## 2. 팀 Windows·CUDA 서버 실행

팀의 `qwen-team-share.zip`으로 설치한 최종 OCR 서버는 기존 명령을 유지한다. 학생 API와 웹은 기존 포트 8000, 5173을 사용한다.

```powershell
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py --host 127.0.0.1 --port 8091 --checkpoint ".venv/ocr-deploy/qwen-20261213-review12-v1/qwen/checkpoint-000060"
```

아래는 릴리스 해시까지 검사할 때 선택하는 절차다. 두 서버를 동시에 실행하지 않는다. API와 분리한 Python 3.12 환경에 `backend/requirements-finetune.txt` 의존성을 설치한다. `DIDGO_QWEN_MODEL_DIR`은 위 원본 모델의 로컬 폴더로 지정한다. 배포 폴더는 토크나이저와 프로세서 파일까지 그대로 보존한다.

```text
.venv/ocr-deploy/qwen-20261213-review12-v1/qwen/
  run_config.json
  checkpoint-000060/
    adapter_model.safetensors
    adapter_config.json
    checkpoint_info.json
    ...
```

```powershell
python -B backend/scripts/check_release.py
python -B -X utf8 backend/experiments/serve_qwen_beta.py --release --check-only --checkpoint ".venv/ocr-deploy/qwen-20261213-review12-v1/qwen/checkpoint-000060"
python -B -X utf8 -u backend/experiments/serve_qwen_beta.py --release --checkpoint ".venv/ocr-deploy/qwen-20261213-review12-v1/qwen/checkpoint-000060"
```

각 검사가 성공해야 다음 명령을 실행한다. 첫 명령은 기본 위치의 어댑터, 토크나이저, 프로세서와 실행 설정 파일을 대조하고 `"verified": "adapter"`를 출력한다. 두 번째 명령은 원본 모델 가중치와 설정 파일의 SHA-256 및 학습 기록까지 확인한다. 다른 위치라면 **세 명령 모두** `--checkpoint "실제_체크포인트_폴더"`를 붙인다. 첫 명령은 `.env`를 읽지 않고, 모델 서버는 `--checkpoint`, `DIDGO_QWEN_CHECKPOINT`, 릴리스 기본 경로 순으로 찾는다. 이전 환경변수도 점검한다.

## 2.1 선택 사항 — NVIDIA Docker로 모델 서버 실행

CUDA·BF16 지원 NVIDIA GPU와 Docker GPU 런타임, 2절의 파일을 준비한다. `DIDGO_QWEN_MODEL_DIR`은 원본 모델 폴더다. 학습 기록과 대조할 `.cache/huggingface/download/config.json.metadata`를 포함해 복사한다. `DIDGO_OCR_DEPLOY_DIR`은 릴리스 폴더를 담은 상위 경로이며 기본값은 `./.venv/ocr-deploy`다. 두 폴더는 읽기 전용으로 연결한다. 컨테이너는 이미지에 포함한 `ocr_release.json`에서 릴리스와 체크포인트를 선택하며 호스트의 옛 `DIDGO_QWEN_CHECKPOINT`를 상속하지 않는다.

모델 서버용 `DIDGO_MODEL_SERVER_API_KEY`가 필요하다. 기본 공개 주소는 `127.0.0.1:8091`이다. 호스트 포트를 `DIDGO_DOCKER_MODEL_PORT`로 바꾸면 두 API 주소도 맞춘다.

```sh
docker compose -f compose.models.release.yaml config --quiet
docker compose -f compose.models.release.yaml build ocr-models
docker compose -f compose.models.release.yaml run --rm --no-deps ocr-models --check-only
docker compose -f compose.models.release.yaml up -d ocr-models
```

앞 명령이 성공할 때만 다음 명령을 실행한다. API를 기동하기 전에 모델 서버의 인증된 `GET /health`와 `GET /v1/models`를 4절에 따라 확인한다. 학생 API의 상태 검사만 통과해도 모델 서버가 꺼져 있을 수 있다. 이미지의 진입점이 항상 `--release`를 전달하므로 검사와 기동에서 동일하게 원본·어댑터 해시와 학습 기록을 확인한다. 이 검사는 GPU에서 실제 추론을 수행하지 않는다.

## 3. 학생 API 실행

팀의 일반 실행은 기존 `backend/scripts/run_student_api.py`와 `.env`를 그대로 사용한다. `--check-only` 출력에서 튜터와 풀이가 모두 `gpt-6.2-sol`인지 확인한다. 아래는 릴리스 설정으로 검사하고 기동하는 선택 절차다. 새 터미널에서 기존 API와 중복되지 않게 실행한다.

```sh
python -B backend/scripts/run_student_api.py --release --check-only
python -B backend/scripts/run_student_api.py --release --port 8000
```

릴리스 전용 Docker로 실행할 경우 `compose.yaml`과 `compose.release.yaml`을 함께 지정한다. `DIDGO_LAYOUT_MODEL_DIR`과 `DIDGO_ORIENTATION_MODEL_DIR`은 호스트의 실제 모델 디렉터리여야 한다. 호스트에서 기존에 지정한 `127.0.0.1`이나 Ollama 주소를 피하기 위해 Compose는 OCR에 `DIDGO_DOCKER_MODEL_URL`을 사용한다. 기본값은 `http://host.docker.internal:8091/v1`이다. 두 컨테이너를 같은 Docker 프로젝트에서 운영할 때는 `DIDGO_DOCKER_MODEL_URL=http://ocr-models:8091/v1`로 지정한다. 같은 프로젝트 이름으로 2.1절의 `ocr-models`를 먼저 기동하고 확인한 뒤 아래 명령마다 `-f compose.models.release.yaml`을 추가한다. `up --wait api`는 모델 서버를 시작하지 않는다. Terra와 SOL은 `solution_data` 볼륨의 예산 장부를 공유한다. 호스트에서 직접 실행한 장부는 별개다.

```sh
docker compose -f compose.yaml -f compose.release.yaml config --quiet
docker compose -f compose.yaml -f compose.release.yaml build api
docker compose -f compose.yaml -f compose.release.yaml run --rm --no-deps api python -B scripts/run_student_api.py --release --check-only
docker compose -f compose.yaml -f compose.release.yaml up -d --build --wait api
```

기존 개발용 `compose.solution-flow.yaml`, `compose.models.yaml`, `compose.local-mac.yaml`, `compose.ocr-terra.yaml`은 이전 조합을 유지한다. 위 릴리스 전용 명령에는 섞지 않는다. 전체 `docker compose config` 출력은 키를 포함할 수 있어 공유하지 않는다.

## 4. 웹 실행 및 실제 연결 확인

**API의 `--release`는 실행 설정을 고정한다.** `ocr_release.json`의 `runtime`과 릴리스 ID가 우선하며 URL, 인증 정보, 타임아웃과 모델 경로는 실행 환경에 남는다. 구형 로컬 Ollama·OmniEdu 포트 `11434`, `18092`가 남아 있거나 URL이 잘못된 경우 `ocr_checks`의 `qwen_url_configured`를 확인하고 실제 팀 모델 서버 주소로 바꾼다. `--release`를 생략하면 기존 설정과 기본값에 따라 다른 모델로 동작할 수 있다.

**학생 API의 `--check-only`는 실행 중인 모델 서버에 접속하지 않는다.** `configuration_ok`와 `ocr_release`는 가중치, 로딩, 실제 추론, Neon·R2 접속, API 권한을 보증하지 않는다. `qwen-visual`에서 `terra: null`은 구형 `qwen-terra` 전용 항목이 비어 있다는 뜻이다. `ocr_checks`에서 방향 모델·레이아웃 파일을, `type_review_configured`와 `solver_configured`에서 유형 검토·풀이의 활성화와 키 유무를 확인한다. `external_requests: false`와 `ocr_started: false`도 이 검사에만 해당한다.

- 설정 출력에서 `ocr_pipeline_version`이 `qwen-full-problem-terra-overview-v4:qwen-20261213-review12-v1`인지 확인하고 튜터·풀이·유형 검토 모델을 위의 ‘모델별 역할’과 대조한다.
- 모델 서버의 `GET /v1/models`에서 OCR과 튜터 두 이름을 확인한다. CUDA 서버는 인증된 `GET /health`에서 `base_revision`, `adapter_sha256`, `tutor_uses_ocr_adapter=false`를 대조한다. 모델 서버를 `--release`로 기동했을 때만 `ocr_release`도 확인한다. Mac은 기동 직전의 해시 검사와 실제로 사용한 프리셋을 함께 확인한다. 모델 목록만으로 로컬 파일이나 원격 서버의 가중치를 식별할 수 없다.
- 새 터미널에서 아래 명령으로 웹을 연다.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

`http://127.0.0.1:5173/home`에서 테스트 계정으로 새 본문 문제와 시각 문제를 각각 등록한다. 기존 결과를 다시 열면 OCR이 재실행되지 않는다. 원본과 전사를 비교하고, 유형 확인 후 힌트·후속 대화·풀이 검토·새로고침 후 저장 결과를 확인한다. 이 과정에서 외부 모델 요금과 검증용 DB·스토리지 쓰기가 발생할 수 있다. 실제 호출 여부는 서버의 모델별 실행 기록으로 확인한다.


학생 기록 없이 시각 처리를 확인하려면 API와 같은 Python 및 모델 경로 환경에서 다음 명령을 실행한다. 새 ZIP을 저장하며 도형 판독 시 Terra 비용이 발생할 수 있다.

```sh
python -B backend/scripts/recognize_problem.py --release backend/tests/fixtures/geometry_photos/triangle-angles.jpg --package-output outputs/triangle-release.zip
```

`orientation`, `layout_detection`, `issues`, `problem_package.visual_conditions`를 확인한다. 도형의 조건은 학생 확인이 필요한 후보이며 패키지 생성 성공만으로 정확도를 보증하지 않는다.

## 부록. Mac 전용 로컬 OCR 검사

배포용 OCR GGUF는 위 리비전의 **원본 Hugging Face 모델에 추가 학습 어댑터를 병합한 뒤** GGUF로 변환하고 Q8_0으로 양자화했다. 이미 양자화한 모델에 어댑터를 다시 적용하지 않는다. 프리셋의 기본 Qwen 튜터는 비교용이다. 릴리스 학생 API는 일반 대화에 SOL을 호출한다. 릴리스에서 지원하는 조합은 `mac_q8_sha256`, `mac_mmproj_sha256`, `mac_tutor_sha256` 세 값과 각각 일치하는 파일로 한정한다.

새 OCR 파일을 직접 만들려면 위 2절의 어댑터 폴더를 준비한다. 변환에 사용한 별도 Mac Python 환경은 torch 2.11.0, transformers 5.24.0, peft 0.22.0, safetensors 0.8.0, numpy 2.5.5 및 llama.cpp 변환 의존성을 포함한다. `--base`에는 원본 모델 경로, `--converter`에는 팀에서 사용한 llama.cpp 변환 파일 경로를 지정한다.

```sh
python -B backend/scripts/export_mac_ocr.py --base /path/to/Qwen3-VL-4B-Instruct --converter /path/to/llama.cpp/convert_hf_to_gguf.py
```

기존 출력이 있으면 그 파일의 해시를 검사하고 종료한다. 새로 만들 때는 원본과 체크포인트, 변환 스크립트 해시를 대조한다. 임시 폴더에서 병합과 양자화를 수행하고 고정된 SHA-256과 일치한 파일만 설치한다. 다른 llama.cpp 버전, 연산 환경, 모델 파일로 결과가 달라지면 배포 설정의 해시를 임의로 바꾸지 말고 팀에서 검증한 파일로 확인한다. 이 명령은 OCR 파일만 만들며 기본 튜터와 시각 프로젝터는 별도로 준비한다.

`.venv/team-local-8091/models.ini`와 `run.sh`는 각 PC의 로컬 파일이다. 새 환경에서는 `llama-server`와 세 파일을 준비하고 아래 형식으로 `models.ini`를 만든다. 경로는 프로젝트 루트 기준으로 실제 파일 위치에 맞춘다.

```ini
version = 1

[*]
ctx-size = 8192
parallel = 1
jinja = true

[qwen3vl-4b-ocr-lora]
model = .venv/ocr-deploy/qwen-20261213-review12-v1/model-q8.gguf
mmproj = .venv/team-local-8091/mmproj-f16.gguf

[qwen3vl-4b-base-tutor]
model = .venv/team-local-8091/qwen3vl-4b-base-tutor-q8.gguf
```

다음 명령은 프로젝트 루트에서 같은 프리셋으로 검증과 기동을 수행한다. 검사만 필요하면 맨 뒤에 `--check-only`를 붙인다. 셸 환경변수 `DIDGO_MAC_PRESET`으로 프리셋 경로를, `DIDGO_MAC_PYTHON`으로 Python 3.12 경로를 지정할 수 있다. 기본값은 위 프리셋과 `python3`이다. 이 스크립트는 `.env`를 읽지 않는다.

```sh
bash backend/scripts/run_mac_models.sh
```

`"verified": "mac_gguf"`가 나오면 GGUF 세 파일의 해시가 일치한 것이다. `adapter_sha256`은 릴리스에 등록된 출처 정보다. 다른 모델, 별칭, 추가 LoRA를 프리셋에 섞지 않는다. 개인 PC의 `.venv/team-local-8091/run.sh`는 Git에 없는 로컬 파일이므로 배포 절차에서 사용하지 않는다.

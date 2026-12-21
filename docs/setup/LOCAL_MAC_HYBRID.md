# Mac에서 OCR 실행하기

Apple Silicon Mac에서 저장소 루트를 기준으로 실행합니다. 릴리스와 이전 실험은 모델 파일, 포트, 학생 API 구성이 다릅니다.

| 목적 | 모델 서버 | 학생 API |
| --- | --- | --- |
| 릴리스 확인 | 병합된 Qwen GGUF · 8091 | [릴리스 API](OCR_TEAM_SETUP.md#학생-api-선택) · 8000 |
| 이전 하이브리드 실험 재현 | Ollama · 11434, OmniEdu · 18092 | 전용 SQLite 컨테이너 · 18000 |

## 릴리스 모델 서버

[팀 릴리스](OCR_TEAM_SETUP.md#공통-준비)에 맞는 `llama-server`, OCR GGUF, 시각 프로젝터와 비교용 튜터 GGUF를 준비합니다. 모델은 Git에 포함되지 않습니다. 아래 예시를 `.venv/team-local-8091/models.ini`에 저장하고 파일 경로를 실제 위치에 맞춥니다.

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

[실행 스크립트](../../backend/scripts/run_mac_models.sh)는 `.env`를 읽지 않습니다. 다른 위치의 프리셋이나 Python 3.12를 사용하면 셸에 `DIDGO_MAC_PRESET`과 `DIDGO_MAC_PYTHON`을 지정합니다. 기본값은 위 프리셋과 `python3`입니다.

```bash
# GGUF 세 파일과 모델 별칭 확인
bash backend/scripts/run_mac_models.sh --check-only

# 같은 프리셋을 다시 검사한 뒤 127.0.0.1:8091에서 기동
bash backend/scripts/run_mac_models.sh
```

`"verified": "mac_gguf"`가 나오면 [릴리스 설정](../../backend/ocr_release.json)의 `mac_q8_sha256`, `mac_mmproj_sha256`, `mac_tutor_sha256`과 세 파일의 해시가 일치합니다. `adapter_sha256`은 병합에 사용한 어댑터의 출처 정보입니다. 프리셋에 다른 모델, 별칭 또는 LoRA를 추가하지 않습니다.

[모델 서버 확인](OCR_TEAM_SETUP.md#모델-서버-확인)부터 이어서 학생 API와 웹을 연결합니다. 릴리스의 일반 대화에는 SOL을 사용합니다. 확인을 마치면 서버를 실행한 터미널에서 Ctrl+C를 누릅니다.

### OCR GGUF 재생성

이미 검증한 파일이 있다면 이 과정은 생략합니다. 재생성할 때는 [원본 Qwen과 체크포인트](OCR_TEAM_SETUP.md#windows와-cuda), 팀에서 사용한 llama.cpp 변환 스크립트가 필요합니다. 변환에 사용한 별도 Mac 환경에는 torch 2.11.0, transformers 5.24.0, peft 0.22.0, safetensors 0.8.0, numpy 2.5.5와 llama.cpp 변환 의존성이 들어 있습니다.

```bash
python -B backend/scripts/export_mac_ocr.py --base /path/to/Qwen3-VL-4B-Instruct --converter /path/to/llama.cpp/convert_hf_to_gguf.py
```

[변환 스크립트](../../backend/scripts/export_mac_ocr.py)는 기존 출력이 있으면 해시를 확인하고 종료합니다. 새로 만들 때는 원본, 체크포인트, 변환 스크립트의 해시를 대조한 뒤 임시 폴더에서 어댑터를 원본에 병합하고 Q8_0으로 양자화합니다. 이미 양자화한 파일에 어댑터를 다시 적용하지 않습니다.

정해진 해시와 일치한 OCR 파일만 설치합니다. 결과가 다르면 릴리스 설정의 해시를 바꾸지 말고 변환 환경과 원본 파일을 확인합니다. 시각 프로젝터와 튜터 파일은 별도로 준비합니다.

## 기존 하이브리드 실험

Docker Desktop과 Ollama를 켜고 `ollama list`에서 `qwen3-vl:4b-instruct-q4_K_M`을 확인합니다. 아래 OmniEdu 파일도 별도로 준비합니다. [Mac 전용 구성](../../compose.local-mac.yaml)은 Paddle 런타임을 생략하므로 정방향 사진을 사용합니다.

첫 번째 터미널에서 OmniEdu를 시작합니다.

```bash
llama-server -m .venv/mac-team-ocr/models/omni/Omni-Edu-4B.Q4_K_M.gguf \
  --mmproj .venv/mac-team-ocr/models/omni/Omni-Edu-4B.mmproj-bf16.gguf \
  --alias didgo-omniedu --host 127.0.0.1 --port 18092 -c 8192 --jinja
```

두 번째 터미널에서 [전용 스크립트](../../backend/scripts/local_mac_hybrid.sh)로 API를 시작합니다. 첫 실행과 백엔드 변경 후에는 `build`가 필요합니다. 이 명령은 한글 경로의 두 가지 유니코드 표기에 대해 Buildx 읽기 권한을 설정합니다.

```bash
bash backend/scripts/local_mac_hybrid.sh build
bash backend/scripts/local_mac_hybrid.sh up
```

[웹 의존성](README.md#처음-실행할-때)을 준비한 뒤 세 번째 터미널에서 실행합니다. 별도로 지정한 `DIDGO_API_ORIGIN`이 있다면 로컬 API 주소와 일치하는지 확인합니다.

```bash
API_PORT=18000 npm --prefix frontend run dev -- --host 127.0.0.1 --port 15173 --strictPort
```

[로컬 화면](http://127.0.0.1:15173/home)에서 테스트 계정으로 사진 문제를 등록합니다. OmniEdu의 본문이 비어 있어도 형식이 올바른 표·그림은 후보로 남습니다. 학생이 확인한 조건으로 풀이를 검토합니다.

```bash
# 컨테이너, 모델 두 개, 학생 API와 Vite 프록시 상태 확인
bash backend/scripts/local_mac_hybrid.sh status
bash backend/scripts/local_mac_hybrid.sh logs

# 점검 후 전용 컨테이너 종료와 SQLite 볼륨 보존
bash backend/scripts/local_mac_hybrid.sh down
```

컨테이너는 `host.docker.internal`을 통해 두 모델에 연결합니다. API와 프록시의 `/health` 응답에서 DB가 모두 `sqlite`인지 확인합니다. 웹과 OmniEdu는 각 터미널에서 별도로 종료합니다.

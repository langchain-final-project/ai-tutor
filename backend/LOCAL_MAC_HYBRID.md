# Mac의 딛고 하이브리드 OCR 실행 안내

Apple Silicon Mac에서 Ollama의 Qwen과 llama.cpp의 OmniEdu 베이스 모델을 실행합니다.
Docker Compose의 학생 API는 두 모델에 연결하고, 학생 데이터는 로컬 SQLite 볼륨에 저장합니다.
이 구성에서는 정방향 사진으로 검증합니다. 사진 방향 자동 보정에는 별도의 모델이 필요합니다.

## 시작

Docker Desktop과 Ollama를 켜고 저장소 루트에서 `ollama list`로
`qwen3-vl:4b-instruct-q4_K_M` 모델을 확인합니다. OmniEdu는 기존 모델 파일로 실행합니다.

```bash
llama-server -m .venv/mac-team-ocr/models/omni/Omni-Edu-4B.Q4_K_M.gguf \
  --mmproj .venv/mac-team-ocr/models/omni/Omni-Edu-4B.mmproj-bf16.gguf \
  --alias didgo-omniedu --host 127.0.0.1 --port 18092 -c 8192 --jinja
```

다른 터미널에서 학생 API를 시작합니다. 첫 실행이나 백엔드 코드를 수정했을 때 이미지를 빌드합니다.
빌드 명령은 한글 경로를 포함해 Buildx에 현재 저장소를 읽을 수 있도록 지정합니다.

```bash
bash backend/scripts/local_mac_hybrid.sh build
bash backend/scripts/local_mac_hybrid.sh up
```

프런트엔드 의존성을 설치한 상태에서 새 터미널을 열고 실행합니다.

```bash
API_PORT=18000 npm --prefix frontend run dev -- --host 127.0.0.1 --port 15173 --strictPort
```

[딛고 로컬 화면](http://127.0.0.1:15173/home)에서 가입한 뒤 사진 문제를 올립니다.
API 컨테이너는 `host.docker.internal`을 통해 Qwen `11434`와 OmniEdu `18092`에 연결합니다.

## 상태 확인과 재실행

```bash
bash backend/scripts/local_mac_hybrid.sh status
bash backend/scripts/local_mac_hybrid.sh logs
```

`status`는 학생 API 컨테이너, 두 OCR 모델, API와 Vite 프록시의 `/health`를 확인합니다.
두 상태 확인 응답의 DB는 `sqlite`입니다.
`down`으로 Compose를 내린 뒤 `up`으로 다시 시작하면 같은 SQLite 볼륨을 사용합니다.
모델 서버나 Vite를 종료했다면 위 실행 명령으로 다시 시작합니다.

표·그림은 원본 확인용 후보로 표시됩니다. OmniEdu의 본문이 비어도 올바른 응답 형식의
표·그림은 후보로 남고, 학생이 확인한 조건으로 튜터 풀이를 판정합니다.

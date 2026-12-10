# didgo-ocr 팀 실행 안내

기존 Qwen 설치와 R2에서 받은 추가학습 체크포인트를 그대로 사용한다. 새 학습이나 Qwen 재설치는 필요하지 않다.

## 처리 방식

1. 방향·레이아웃을 확인한다.
2. Qwen은 본문·수식·선택지·표를 읽는다. 도형·그래프 영역은 가리고 표 영역은 보존한다.
3. Terra `gpt-6.1-terra`는 원본에서 크롭한 도형·그래프만 읽는다. 표에는 호출하지 않는다.
4. 본문과 판독 후보를 검사해 문제별 JSON과 크롭 PNG를 저장한다.
5. 불확실한 조건·판독 불가·본문 충돌은 검토 상태로 남긴다. 자동 검사 통과는 정확성 인증이 아니다.

Qwen 재시도가 끝난 뒤 선택된 결과에 대해 Terra를 그림당 한 번만 호출한다. 실패해도 본문과 원본 이미지를 보존한다.
한 문제당 최대 8개 도형·그래프를 처리하며 초과 항목은 검토 대상으로 남긴다.
OmniEdu 전환·대체 인식·그림 재생성은 기본 OCR 경로에서 실행하지 않는다. 기존 튜터 기능은 이번 OCR 변경 범위 밖이다.

## 1. 코드 받기와 기존 환경 사용

```powershell
git switch didgo-ocr
git pull --ff-only origin didgo-ocr
```

프로젝트 루트에서 실행한다. 기존 `api312`, `finetune` 환경을 사용한다.
API 의존성이 부족한 환경에서만 아래 명령으로 맞춘다. Qwen 모델을 다시 받는 명령이 아니다.

```powershell
.\.venv\api312\Scripts\python.exe -X utf8 -m pip install -e "./backend[test]" -r backend/requirements-api.txt
```

모델 서버는 프로젝트 `.env`를 읽기 위해 `python-dotenv`를 사용한다. 기존 finetune 환경에 없을 때만 설치한다.

```powershell
.\.venv\finetune\Scripts\python.exe -m pip install python-dotenv==1.2.4
```

## 2. 기존 모델·R2 체크포인트 경로 설정

기존 `.env`를 유지하고 `.env.example`의 OCR 항목만 추가한다. 실제 키·DB 연결 문자열은 Git에 넣지 않는다.

```dotenv
DIDGO_QWEN_URL=http://127.0.0.1:8091/v1
DIDGO_QWEN_MODEL=qwen3vl-4b-ocr-lora
DIDGO_QWEN_MODEL_DIR=C:/models/Qwen3-VL-4B-Instruct
DIDGO_QWEN_CHECKPOINT=C:/models/qwen-run/checkpoint-000144
DIDGO_LAYOUT_MODEL_DIR=C:/models/PP-DocLayout_plus-L
DIDGO_ORIENTATION_MODEL_DIR=C:/models/PP-LCNet_x1_0_doc_ori
OPENAI_API_KEY=발급받은_API_키
DIDGO_TERRA_ENABLED=1
DIDGO_TERRA_TIMEOUT=120
```

예시 경로는 자기 PC의 기존 경로로 바꾼다. 이미 기본 `.venv` 경로를 사용한다면 해당 경로 설정을 생략해도 된다.
체크포인트는 R2 배포 설치 때의 폴더 구조와 상위 `run_config.json`을 유지한다.
기존 팀 배포 `hybrid-20261204-v1`의 Qwen 어댑터 SHA-256은 다음과 같으며, 현재 운영 모델과 동일함을 확인했다.

```text
000897ab0eced55eb550941d028ddb547d4eed36d5017dde895eef9a4364bcc5
```

R2 다운로드 티켓·서명 URL·모델 가중치는 기존 팀 배포 경로로 공유하며 저장소에 포함하지 않는다.
`--checkpoint`를 직접 지정하면 `.env`보다 우선한다. 모델 서버의 `--check-only` 출력에서 어댑터 해시를 확인할 수 있다.

다른 PC의 기존 Qwen 서버를 쓰는 경우 `DIDGO_QWEN_URL`과 `DIDGO_MODEL_SERVER_API_KEY`를 해당 서버에 맞춘다.
Qwen 서버를 재설치하거나 이 PC에서 실행할 필요는 없다. LAN 공유는 기존 인증·네트워크 설정을 유지한다.

### 레이아웃·방향 모델

API PC에는 `PP-DocLayout_plus-L`과 `PP-LCNet_x1_0_doc_ori`의 `inference.json`, `inference.yml`, `inference.pdiparams`가 필요하다.
기존 모델 폴더 경로를 위 환경변수로 지정하면 재사용한다.
레이아웃 파일이 없다면 기존 준비 도구를 한 번 실행한다. 아래 명령은 유료 LLM을 호출하지 않는다.

```powershell
.\.venv\api312\Scripts\python.exe backend/scripts/setup_orientation_model.py
.\.venv\api312\Scripts\python.exe backend/scripts/inspect_problem_layout.py "확인할_문제.jpg"
```

두 번째 명령은 공식 레이아웃 모델을 `.venv/layout-model-cache`에 준비하고 검출 결과를 저장한다.
다운로드한 기본 경로를 쓸 때는 다른 폴더를 가리키는 `DIDGO_LAYOUT_MODEL_DIR` 설정을 남겨두지 않는다.

## 3. 먼저 설정 확인

```powershell
.\.venv\api312\Scripts\python.exe backend/scripts/check_ocr_setup.py --local-qwen
.\.venv\finetune\Scripts\python.exe -B -X utf8 backend/experiments/serve_qwen_beta.py --check-only
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/run_student_api.py --check-only
```

이 검사는 모델 추론·추가학습·유료 API 호출을 하지 않는다. 다른 PC의 Qwen을 사용하면 첫 명령의 `--local-qwen`은 생략한다.
모델 서버 실행 후 `GET http://127.0.0.1:8091/health`에서 실제 로딩된 체크포인트와 `adapter_sha256`을 확인한다.
설정 검사만으로 실제 API 권한이나 사진 판독 정확성이 검증되는 것은 아니다.

## 4. 웹 실행: PowerShell 터미널 3개

각 터미널에서 프로젝트 루트로 이동한다. 이미 정상 실행 중인 서버는 중복 실행하지 않는다.

```powershell
# 터미널 1: 기존 Qwen + R2 체크포인트
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py
```

```powershell
# 터미널 2: 기존 Neon/R2 설정을 쓰는 학생 API
.\.venv\api312\Scripts\python.exe -B -X utf8 -u backend/scripts/run_student_api.py
```

```powershell
# 터미널 3: 프론트엔드
npm --prefix frontend ci
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

`http://127.0.0.1:5173/home`에서 로그인 후 **새 사진 문제**를 등록한다. 기존 결과를 조회한다고 OCR을 다시 실행하지 않는다.
원본 사진·인식 본문·수정·저장·확인 기능을 유지하고, 크롭 갤러리·패키지 다운로드 버튼·조건 직접 추가·수집 현황은 OCR 화면에서 숨겼다.
패키지는 기존 인증된 `GET /submissions/{id}/package` API로 받을 수 있다.

## 5. CLI에서 패키지 확인

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/recognize_problem.py "문제.jpg" --package-output "outputs/problem.zip"
```

새 파일에만 저장하며 기존 ZIP을 덮어쓰지 않는다. 이 명령은 실제 Qwen OCR과, 도형·그래프가 있으면 유료 Terra 판독을 실행한다.

```text
problem.zip
  problem.json
  figure-1.png
  figure-2.png
```

JSON에는 다음을 포함한다.

- `problem_text`: Qwen 본문·수식·선택지·표 전사
- `source_image`: 선택·회전 보정이 끝난 기준 이미지의 크기·해시·좌표 체계
- `visuals`: 크롭 PNG 이름·해시·`bbox_px`·`size_px`·기준 이미지 ID
- `visual_conditions`: Terra 후보 조건과 연결 이미지 ID, 대상·값·단위·근거
- `evidence_region`: 내보낸 크롭 기준 0~1 좌표와 `bbox_px`. 위치를 못 읽으면 `null`, 위치 상태는 `needs_review`
- `visual_condition_extraction`: 실행·검토 상태와 충돌/누락 경고. `content_accuracy_verified=false`

크롭 좌표는 좌상단 원점의 `[left, top, right, bottom]` 픽셀 좌표이며 오른쪽·아래 경계는 제외한다.
Terra가 반환한 조건 근거 좌표는 모델의 판독 후보이고, 프로그램이 기록한 실제 크롭 좌표와 구분한다.
본문 수정 후에는 저장된 응답으로 로컬 검사를 다시 하며 다운로드·조회 자체로 Terra를 재호출하지 않는다.
크롭 검출 실패 시 기존 전체 문제 이미지를 대체 PNG로 보존하며 성공으로 표시하지 않는다.

## 비용과 검사

프로젝트의 Terra 호출은 `.venv/terra-vision-budget.sqlite3`의 누적 $4 예산을 적용한다.
요청 전 $0.15를 예약하고 실패·사용량 미확정 시 예약을 유지한다. 입력 토큰 사전 확인·출력 상한·캐시 사용량 정산을 적용한다.
여러 서버에서 한 예산을 공유해야 하면 `DIDGO_TERRA_BUDGET_PATH`를 같은 장부로 지정한다. 계정 전체 결제 한도는 아니다.
`DIDGO_TERRA_ENABLED=0`이면 Terra를 호출하지 않고 본문·이미지를 보존하며 그림 검토 필요 상태로 남긴다.

```powershell
$env:DIDGO_TERRA_ENABLED="0"
.\.venv\api312\Scripts\python.exe -m pytest -c backend/pyproject.toml backend/tests/test_package_coordinates.py backend/tests/test_qwen_table_routing.py backend/tests/test_terra_visual_pipeline.py backend/tests/test_web_problem_package.py
```

테스트는 합성 이미지·가짜 응답으로 검증하며 실제 모델을 호출하지 않는다. 실제 웹 인식 전에 해당 터미널의 `DIDGO_TERRA_ENABLED`를 다시 `1`로 설정한다.

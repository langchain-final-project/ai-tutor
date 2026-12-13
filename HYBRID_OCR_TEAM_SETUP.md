# 팀원 PC에서 LoRA 하이브리드 OCR 실행하기

작성일: 2026-12-06 · 다음 테스트 예정일: 2026-12-07

## 1. 무엇을 실행하나요?

팀원 노트북의 GPU에서 **우리가 학습한 LoRA 체크포인트를 적용한 Qwen·OmniEdu**를 실행합니다. 다시 학습하지 않습니다.

- Qwen: 본문·선택지·본문 수식 인식
- OmniEdu: 표·도형·수직선·그래프 정보 판독
- 두 모델은 같은 전체 문제 사진을 읽습니다. 결과의 차이와 미확정 정보는 유지합니다.
- GPU에는 모델 하나씩 올리고 요청에 따라 교체하므로 전환 시간이 발생합니다.

배포 브랜치: `didgo-ocr-hybrid`

배포 스크립트 커밋: `a3e88a55`

배포 버전: `hybrid-20261204-v1`

| 구성 | 받는 곳 | 크기 |
|---|---|---|
| 기본 모델 두 개 | Hugging Face에서 고정 버전 다운로드 | 합계 약 17GB |
| LoRA 체크포인트·실행 설정 | 비공개 R2의 `adapters.zip` | 압축 후 약 19.46MB |
| 실행 코드 | GitHub 브랜치 | Git으로 받음 |

기본 모델과 체크포인트는 최초 준비 후 검증해서 재사용합니다. 팀원이 기본 모델을 직접 전달받거나 재학습할 필요는 없습니다.

### 고정 모델 버전

| 모델 | Hugging Face revision | 적용할 체크포인트 |
|---|---|---|
| `Qwen/Qwen3-VL-4B-Instruct` | `ebb281ec70b05090aa6165b016eac8ec08e71b17` | `checkpoint-000144` |
| `lhpku20010120/Omni-Edu-4B` | `bf842b196ea0f91fe98b5464878b78e0c690fdea` | `checkpoint-000144` |

ZIP SHA-256:

```text
9622ad675bbfa1f81d30eff5f985872c02eaee1aabbda85e6317d1af147a6f98
```

### 현재 확인한 범위

- 기존 개발 PC에서 R2 배포 파일과 로컬 파일의 검증값 일치를 확인했습니다.
- 배포용 경로의 체크포인트로 모델 서버가 시작됐습니다.
- 기존 개발 PC의 웹에서 문제 OCR이 정상 동작했습니다.
- **신규 팀원 노트북에서의 전체 설치·웹 실행은 아직 확인하지 않았습니다.** GPU와 드라이버, 설치 결과에 따라 추가 확인이 필요합니다.
- 이번에 올린 배포 커밋에는 준비 스크립트 3개가 들어 있습니다. 개발 PC에 남아 있는 미커밋 관리자·유형분류·표 표시 수정 전체를 배포한 것은 아닙니다.
- 이 안내는 **Windows PowerShell에서 Python으로 직접 실행하는 방식**입니다. GPU 모델 서버까지 포함하는 Docker Compose는 아직 준비하지 않았습니다.

## 2. 먼저 준비할 것

팀원 PC 기준입니다. 이미 실행에 성공한 기존 개발 PC에서 환경을 다시 만들 필요는 없습니다.

- Windows 및 Git
- Python 3.12 (`py -3.12 --version`으로 확인)
- Node.js와 npm: 프로젝트 Vite의 조건을 충족하는 버전. Node.js 22.12 이상을 기준으로 준비합니다.
- NVIDIA GPU와 동작하는 드라이버
- 현재 코드의 `torch.cuda.is_available()` 및 `torch.cuda.is_bf16_supported()` 검사 통과
- 기본 모델 약 17GB 외에 Python 환경·설치 캐시·프론트 의존성을 저장할 디스크 여유
- GitHub·Hugging Face·R2 다운로드가 가능한 인터넷 연결

GPU 이름과 메모리는 다음 명령으로 확인할 수 있습니다.

```powershell
nvidia-smi --query-gpu=name,memory.total --format=csv
```

VRAM만으로 실행 가능 여부를 보장하지 않습니다. 이미지 해상도와 출력 길이에 따라서도 사용량이 달라집니다.

## 3. 배포 담당자: 당일 다운로드 파일 새로 생성

**이 단계는 기존 개발 PC의 배포 담당자만 실행합니다.**

프로젝트 루트에서 실행하세요.

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/create_hybrid_download_link.py
```

출력된 `team-download-날짜.json`을 팀원에게 비공개로 전달합니다.

- 링크는 생성 후 **24시간** 동안 유효합니다. 내일 테스트 직전에 새로 생성하는 편이 좋습니다.
- JSON에는 임시 다운로드 권한이 들어 있습니다. Git에 올리거나 공개 채팅에 붙이지 않습니다.
- 팀원에게 R2 Access Key·Secret Key나 기존 개발 PC의 `.env` 전체를 전달할 필요는 없습니다.
- 준비가 끝난 PC는 파일이 정상인 한 링크가 만료된 뒤에도 같은 JSON과 로컬 파일로 실행할 수 있습니다. JSON 자체는 보관해야 합니다.

## 4. 팀원: 새 폴더에 코드 받기

기존 작업 폴더를 덮어쓰지 않도록 별도 테스트 폴더를 사용합니다. 아래 폴더가 이미 있다면 다른 새 폴더 이름을 정하세요.

```powershell
git clone --branch didgo-ocr-hybrid --single-branch https://github.com/langchain-final-project/ai-tutor.git ai-tutor-hybrid-test
cd ai-tutor-hybrid-test
```

이후 명령은 모두 `ai-tutor-hybrid-test` 프로젝트 루트에서 실행합니다.

이미 이 테스트 브랜치로 받은 별도 폴더를 업데이트하는 경우에는 로컬 변경을 먼저 확인하세요.

```powershell
git status --short
git pull --ff-only origin didgo-ocr-hybrid
```

충돌하거나 업데이트가 거부되면 강제 초기화하지 말고 상태를 확인합니다.

## 5. 팀원: 모델 실행 환경 설치

최초 한 번 실행합니다. **아래 명령은 설치이며 학습이 아닙니다.**

```powershell
py -3.12 -m venv .venv\finetune
.\.venv\finetune\Scripts\python.exe -m pip install --upgrade pip
.\.venv\finetune\Scripts\python.exe -m pip install -r backend/requirements-finetune.txt
.\.venv\finetune\Scripts\python.exe -m pip check
```

GPU 지원을 확인합니다.

```powershell
.\.venv\finetune\Scripts\python.exe -c "import torch; print('PyTorch:', torch.__version__); print('CUDA:', torch.cuda.is_available()); print('BF16:', torch.cuda.is_bf16_supported()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else '없음')"
```

현재 코드는 `CUDA: True`, `BF16: True`가 필요합니다. False이거나 설치 오류가 있으면 여기서 멈추고 출력 결과를 확인하세요.

## 6. 팀원: 체크포인트 준비와 OCR 서버 실행

전달받은 JSON 파일을 프로젝트 안에 다음 이름으로 저장합니다.

```text
ai-tutor-hybrid-test/.venv/team-download.json
```

첫 번째 터미널에서 실행합니다.

```powershell
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/scripts/prepare_hybrid_ocr.py ".venv/team-download.json" --serve
```

진행 순서:

1. 체크포인트 ZIP 다운로드
2. ZIP과 내부 파일의 SHA-256 검증
3. 기본 모델이 없으면 고정된 Hugging Face revision 다운로드
4. 학습 당시의 기본 모델 정보·체크포인트 정보 검사
5. GPU에 Qwen을 로딩하고 하이브리드 OCR 서버 시작

기존에 일치하는 기본 모델이 있으면 재사용합니다. 다른 버전의 기본 모델 폴더는 자동 덮어쓰지 않습니다.

마지막 출력에서 확인할 항목:

```text
status: ready
ocr_model: qwen3vl-4b-ocr-lora
omniedu.model: omniedu-4b-ocr-lora
url: http://127.0.0.1:8091/v1
```

`active_model: qwen`은 정상입니다. OmniEdu 요청이 오면 모델을 교체합니다. `ready`는 서버 시작을 확인한 것이며, OmniEdu의 실제 판독까지 성공했는지는 사진 테스트로 확인합니다.

**이 터미널은 계속 켜둡니다.**

다운로드·파일 검사까지만 하고 GPU 모델 서버는 시작하지 않으려면 `--serve`를 빼고 실행하세요.

## 7. 팀원: 웹 테스트용 백엔드 환경 설치

여기부터는 웹에서도 OCR을 시험하려는 경우에 진행합니다. 두 번째 터미널을 열고 프로젝트 루트로 이동합니다.

```powershell
cd C:\본인작업경로\ai-tutor-hybrid-test
```

위 경로는 실제로 받은 폴더 경로로 바꿉니다. 최초 한 번 설치합니다.

```powershell
py -3.12 -m venv .venv\api312
.\.venv\api312\Scripts\python.exe -m pip install --upgrade pip
.\.venv\api312\Scripts\python.exe -m pip install -e "./backend" -r backend/requirements-api.txt
.\.venv\api312\Scripts\python.exe -m pip check
```

GPU 모델 환경인 `finetune`과 API 환경인 `api312`는 분리해서 사용합니다.

### 로컬 테스트용 .env 만들기

새 테스트 폴더의 루트에 `.env`를 만들고 아래 내용을 넣습니다. 기존 개발 PC의 비밀 설정을 복사하지 않습니다.

이 구성은 사진·OCR 이력을 **팀원 PC의 SQLite DB**에 저장합니다. 체크포인트 다운로드만 비공개 R2 링크를 사용합니다.

```ini
API_PORT=8000
DATABASE_URL=sqlite:///./data/local/solution-flow.sqlite3
DIDGO_DATABASE=./data/local/solution-flow.sqlite3
NEON_DATABASE_URL=

DIDGO_STUDENT_R2_ENDPOINT=
DIDGO_STUDENT_R2_ENDPOINT_URL=
DIDGO_STUDENT_R2_BUCKET=
DIDGO_STUDENT_R2_ACCESS_KEY_ID=
DIDGO_STUDENT_R2_SECRET_ACCESS_KEY=

DIDGO_QWEN_URL=http://127.0.0.1:8091/v1
DIDGO_QWEN_MODEL=qwen3vl-4b-ocr-lora
DIDGO_OMNIEDU_URL=http://127.0.0.1:8091/v1
DIDGO_OMNIEDU_MODEL=omniedu-4b-ocr-lora
DIDGO_MODEL_SERVER_API_KEY=
DIDGO_OCR_TIMEOUT=300
DIDGO_OMNIEDU_TIMEOUT=180

DIDGO_TUTOR_PROVIDER=openai-compatible
DIDGO_TUTOR_URL=http://127.0.0.1:8091/v1
DIDGO_TUTOR_MODEL=qwen3vl-4b-base-tutor
DIDGO_TUTOR_TIMEOUT=90
```

### 로컬 DB 초기화

새 테스트 폴더에서 최초 한 번 실행합니다.

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/setup_solution_flow.py --database data/local/solution-flow.sqlite3 --create-empty --with-auth
```

기존 DB를 삭제하거나 다른 컴퓨터의 SQLite 파일로 덮어쓰지 않습니다. 유형 검색용 문제은행은 저장소에 있는 `data/problem_bank/problem_bank.seed.sqlite3`를 사용합니다.

### 백엔드·API 시작

**백엔드와 API는 같은 서버입니다.** 두 번째 터미널에서 실행합니다.

먼저 설정을 점검합니다. `database`가 `sqlite`, `photo_storage`가 `database`인지 확인하세요. 다르게 나오면 기존 환경변수가 남아 있는지 확인한 뒤 진행합니다.

```powershell
.\.venv\api312\Scripts\python.exe -B -X utf8 backend/scripts/run_student_api.py --check-only
```

설정이 맞으면 서버를 시작합니다.

```powershell
$env:DIDGO_QWEN_URL = "http://127.0.0.1:8091/v1"
$env:DIDGO_OMNIEDU_URL = "http://127.0.0.1:8091/v1"

.\.venv\api312\Scripts\python.exe -B -X utf8 -u backend/scripts/run_student_api.py
```

`Application startup complete`를 확인하고 이 터미널도 켜둡니다.

## 8. 팀원: 프론트 실행

세 번째 터미널을 열고 같은 프로젝트 루트로 이동합니다. 최초 한 번 설치합니다.

```powershell
npm --prefix frontend ci
```

실행합니다.

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

브라우저에서 접속합니다.

```text
http://localhost:5173/home
```

새 로컬 DB이므로 필요한 경우 테스트 계정을 회원가입한 뒤 로그인합니다.

켜둘 터미널은 총 세 개입니다.

| 터미널 | 역할 | 포트 |
|---|---|---|
| 1 | Qwen·OmniEdu 모델 서버 | 8091 |
| 2 | 백엔드·API | 8000 |
| 3 | 프론트 | 5173 |

## 9. 테스트할 순서

1. 먼저 글자·수식 위주의 문제 한 장을 업로드합니다.
2. 본문과 선택지가 출력되는지 확인합니다.
3. 다음으로 표 또는 도형·그래프가 포함된 문제를 업로드합니다.
4. OmniEdu 판독 결과가 사용됐는지, 실패해서 Qwen 대체 결과가 표시된 것은 아닌지 확인합니다.
5. 원본 사진과 본문·수식·숫자·부호·표·그림 정보를 비교합니다.
6. 사용자 수정·확인 완료와 유형 후보 표시를 확인합니다.

문제가 읽혔다고 내용까지 정확한 것은 아닙니다. 빠진 조건이나 근거 없는 추가 정보도 함께 기록합니다. 풀이·힌트의 정확성은 OCR 성공과 별도로 확인해야 합니다.

## 10. 자주 만난 오류

### 인식 서버 연결·설정 오류

이 실행 방식에서는 모델 서버와 백엔드가 **같은 PC**에서 동작합니다. 다음 두 주소는 `127.0.0.1`이어야 합니다.

```ini
DIDGO_QWEN_URL=http://127.0.0.1:8091/v1
DIDGO_OMNIEDU_URL=http://127.0.0.1:8091/v1
```

`ipconfig`의 다른 IP나 VMware 주소로 바꾸지 않습니다. 현재 모델 서버는 기본적으로 `127.0.0.1`에만 바인딩됩니다. 추후 Docker API 또는 다른 PC에서 접근하는 구성은 별도로 맞춰야 합니다.

`.env`를 고쳐도 실행 중인 백엔드의 설정은 바뀌지 않습니다. 백엔드 터미널만 `Ctrl+C`로 종료하고 7절의 두 환경변수 설정과 실행 명령을 다시 사용합니다. 터미널 환경변수는 `.env`보다 우선할 수 있습니다.

### 다운로드 링크 만료 / HTTP 403

배포 담당자가 3절의 명령을 다시 실행해서 새 JSON을 전달합니다. 팀원은 `.venv/team-download.json`을 새 파일로 교체하고 6절의 명령을 다시 실행합니다.

파일 준비가 이미 완료되어 정상 재사용되는 PC에는 링크 만료만으로 재다운로드가 필요하지 않습니다.

### CUDA 또는 BF16이 False

현재 모델 실행 설정을 그대로 사용할 수 없는 상태입니다. GPU·드라이버·설치된 PyTorch 출력을 확인합니다. CPU 환경이나 GPU 메모리 부족을 이 배포 스크립트가 자동 해결하지는 않습니다.

### GPU 메모리 부족

다른 GPU 프로그램이나 중복 OCR 서버가 떠 있는지 먼저 확인합니다. 모델 두 개를 별도 서버로 동시에 올리지 않습니다. 계속 부족하면 이미지 해상도와 실행 설정을 검토해야 하며, 기본 모델 파일을 임의로 교체하지 않습니다.

### 기존 모델 또는 파일 검증 실패

기본 모델 버전·체크포인트·코드의 조합이 맞는지 확인합니다. 검증을 건너뛰거나 기존 학습 결과 폴더 전체를 삭제하지 않습니다. 실패 메시지를 공유하고 확인합니다.

### 포트 사용 중

8091은 모델 서버, 8000은 API, 5173은 프론트입니다. 본인이 켜둔 이전 테스트 서버가 있는지 확인하고 해당 터미널에서만 `Ctrl+C`로 종료합니다.

### Neon의 invalid channel_binding 오류

이 문서의 기본 테스트 구성은 SQLite이므로 Neon 연결이 필요하지 않습니다. 실제로 Neon을 쓰도록 별도 설정한 경우에는 URL 끝이 `channel_binding=require`여야 하며, 뒤에 불필요한 역슬래시가 붙지 않았는지 확인합니다.

## 11. 테스트가 끝난 뒤

- 세 서버는 각 터미널에서 `Ctrl+C`로 종료합니다.
- 다음 실행에는 가상환경 설치와 프론트 설치를 반복하지 않습니다.
- 기본 모델과 체크포인트 파일이 정상이라면 다운로드도 반복하지 않습니다.
- 다음 실행은 6절의 모델 서버, 7절의 백엔드 시작, 8절의 프론트 실행 명령을 사용합니다.
- `.env`, 다운로드 JSON, 모델 파일, 체크포인트 ZIP, 로컬 DB는 Git에 올리지 않습니다.

팀원 확인 결과를 공유할 때는 GPU 이름·VRAM, CUDA/BF16 확인 결과, `ready` 출력, 오류 메시지, OCR 비교 결과를 전달합니다. 비밀키·다운로드 링크·DB 비밀번호는 제외합니다.

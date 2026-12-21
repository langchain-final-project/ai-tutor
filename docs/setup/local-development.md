# 서버 개발과 모델 비교

[로컬 실행](README.md) · [팀 OCR 릴리스](OCR_TEAM_SETUP.md) · [Mac 모델 서버](LOCAL_MAC_HYBRID.md)

이 문서는 API를 직접 실행하거나 튜터의 검증 규칙과 모델 설정을 변경할 때 사용합니다. 명령은 저장소 루트에서 실행합니다.

## Python 개발 환경

Python 3.12 가상환경을 역할별로 분리합니다. 아래는 Windows PowerShell에서 새 환경을 만드는 예입니다. 이미 설치한 환경이 있다면 해당 인터프리터를 사용합니다.

```powershell
# 학생 API, 사진 방향·영역 검출, PDF 처리, 문제 유형 분류
py -3.12 -m venv .venv/api312
.\.venv\api312\Scripts\python.exe -X utf8 -m pip install -e "./backend[test]" -r backend/requirements-api.txt

# NVIDIA GPU에서 Qwen·OmniEdu 추론 또는 QLoRA 학습 시에만 설치
py -3.12 -m venv .venv/finetune
.\.venv\finetune\Scripts\python.exe -X utf8 -m pip install -r backend/requirements-finetune.txt
```

[API 환경](../../backend/requirements-api.txt)과 [학습 환경](../../backend/requirements-finetune.txt)은 NumPy와 Pydantic 버전이 다릅니다. 학습 목록은 CUDA 12.8용 PyTorch와 torchvision을 지정합니다. 두 목록은 직접 의존성만 고정하며 설치만으로 모델을 내려받거나 학습을 시작하지 않습니다. 이후 `python` 명령은 사용할 가상환경을 활성화한 상태에서 실행합니다.

## DB와 파일 저장

| 용도 | 준비와 확인 |
| --- | --- |
| 로컬 학생 기록 | [SQLite 학생 API](README.md#로컬-학생-api)에서 계정과 학습 기록 확인 |
| 공유 학생 기록 | [Neon 준비](../architecture/neon-student-storage.md) 후 `NEON_DATABASE_URL` 지정. 새 DB에는 문제은행의 `public.units`, `public.topics`, `public.questions` 준비 |
| 원본 사진 | PostgreSQL 학생 DB에서 [R2 설정](../architecture/student-photo-r2.md) 사용. 네 가지 `DIDGO_STUDENT_R2_*` 값은 서버에만 보관 |
| 이메일 인증과 비밀번호 재설정 | [환경 예시](../../.env.example)의 `DIDGO_SMTP_*`를 비공개 서버 설정에 입력 |

[학생 DB 선택 코드](../../backend/app/db/student_store.py)는 `NEON_DATABASE_URL`, `DIDGO_DATABASE`, PostgreSQL 형식의 `DATABASE_URL`, 기본 SQLite 경로 순으로 확인합니다. 문제은행은 명시적 인자 → `DIDGO_TYPE_BANK_DATABASE` → 학생 PostgreSQL DB → 로컬 seed 순으로 선택합니다. 로컬 학생용 Compose는 seed 경로를 명시합니다. 공유 DB의 문제은행을 읽으려면 [릴리스 설정](OCR_TEAM_SETUP.md)에서 별도 문제은행 경로를 비웁니다.

서버를 시작해도 기존 SQLite 자료가 공유 DB로 옮겨지지는 않습니다. 이전 정책의 학생 기록은 [복습 정책 전환 절차](REVIEW_POLICY.md)를 확인합니다.

### 로컬 PostgreSQL 연결 점검

기존 API를 종료한 뒤 [기본 API](../../backend/app/main.py)와 Compose 내부 PostgreSQL의 연결을 확인합니다. 이 명령은 학생용 OCR·튜터 서버를 시작하지 않습니다.

```bash
docker compose -f compose.yaml -f compose.postgres.yaml up -d --build --wait
curl --fail http://127.0.0.1:8000/health
docker compose -f compose.yaml -f compose.postgres.yaml down
```

## 풀이 검토와 학습 기록

학생이 확인한 문제와 풀이를 수학 검증기로 먼저 대조합니다. 직접 입력과 확인된 필기 전사에 같은 규칙을 적용합니다. 모호한 분수, 누락된 연산, 확인되지 않은 그림 조건은 학생에게 다시 묻습니다. 예를 들어 도수분포표의 도수는 학생 풀이에서 추정하지 않습니다.

일반 연습의 `step_feedback`은 각 줄의 `step_id`, `status`, `label`을 반환합니다. 초록은 검증한 줄, 빨강은 첫 오류, 노랑은 입력이나 조건을 확인할 줄을 표시합니다. 오류에 의존하는 뒷줄도 노랑으로 남기고, 질문과 수정 전 기록은 회색으로 표시합니다. 풀이를 고치면 재제출 전까지 이전 색을 숨깁니다.

마지막 답이 맞아도 중간 오류가 남으면 완료로 처리하지 않습니다. 전체 판정은 `verification`과 세션 상태로 확인합니다. 독립·복습 평가에서는 연습용 줄별 표시와 자동 힌트를 제공하지 않습니다. **학생이 도움을 받아도 풀이 검증을 완료하면 다음 복습 일정이 진행됩니다.** 독립 성공과 완료의 차이는 [복습 정책](REVIEW_POLICY.md#도움과-완료는-별도-기록)에 정리했습니다.

검증 가능한 단일 일차방정식은 처음 정답을 열 때 해와 계산 과정, 양변의 대입값을 구합니다. AI의 연습 풀이 검토는 문제 버전, 풀이, 페이지·이미지, 검토 조건과 정책이 같을 때만 재사용합니다. 확인 질문이 남은 제출, 미확정 검토, 평가 제출은 제외합니다.

### 변경할 코드 찾기

[튜터 모듈](../../backend/app/tutor/)에서 변경할 동작에 따라 다음 파일을 확인합니다.

| 동작 | 담당 코드 |
| --- | --- |
| 수식 표기, 문제 해석, 새 유형 검증 | `problem_target.py`, `step_verifier.py`, 유형별 `check_step` |
| 풀이 원문과 줄 ID 보존, 오류 근거 | `session_evidence.py`, `step_feedback.py` |
| 제출 판정, 세션 상태, 도움 이력 | `submission_policy.py`, `session_service.py`, `learning_state.py` |
| AI 검토와 이전 결과 재사용 | `text_fallback.py`, `visual_service.py` |
| 공통 교육 지시와 생성 수식 검산 | `teaching_policy.py`, `response_math.py` |
| 모델별 메시지 변환과 호출 | `qwen_tutor_prompt.py`, `solver_text.py`, `terra_tutor_prompt.py`, `visual_solver.py` |

## 모델 비교 설정

[릴리스 실행](OCR_TEAM_SETUP.md)에서는 모델 조합이 고정됩니다. 아래 비교 설정은 `--release` 없이 학생 API를 실행할 때 사용합니다. 모델이나 키를 바꾼 뒤에는 API를 다시 시작합니다.

- **텍스트 튜터** · `DIDGO_TUTOR_PROVIDER=openai`는 `DIDGO_SOLVER_MODEL`을 사용합니다. 로컬 Qwen을 비교하려면 `DIDGO_TUTOR_PROVIDER=openai-compatible`, `DIDGO_TUTOR_MODEL=qwen3vl-4b-base-tutor`와 해당 `DIDGO_TUTOR_URL`을 설정합니다.
- **유형 검토와 풀이** · Terra가 유형을 검토하고 SOL이 확인된 본문, 도형, OCR 후보, 제출 풀이를 참고합니다. SOL의 답변으로 유형을 덮어쓰지 않습니다. 풀이만 Terra로 비교하려면 `DIDGO_SOLVER_MODEL=gpt-6.1-terra`를 지정합니다. 풀이 캐시는 제공자, 모델, 프롬프트, 응답 스키마, 입력 모드를 구분합니다.
- **모델별 제어** · 풀이에는 `DIDGO_SOLVER_ENABLED`와 `DIDGO_SOLVER_TIMEOUT`, OCR·유형 보완에는 `DIDGO_TERRA_ENABLED`와 `DIDGO_TERRA_TIMEOUT`을 사용합니다. 비용과 키는 [릴리스 준비](OCR_TEAM_SETUP.md#공통-준비)에서 확인합니다.

### 사진 참고 풀이와 필기판

**사진으로 첫 힌트**와 **사진 참고 풀이 보기**는 저장된 문제 사진을 읽습니다. 웹 필기판과 앱 풀이 사진의 줄 전사에는 Qwen 설정을 사용합니다. 웹에서 **풀이 읽기**로 전사된 줄을 확인하고 **풀이 확인**을 누르면 검산과 학습 기록 저장이 진행됩니다.

아래 예시의 포트와 모델명은 실행 중인 이미지 지원 서버에 맞춥니다.

```ini
DIDGO_VISION_PROVIDER=openai-compatible
DIDGO_VISION_URL=http://127.0.0.1:18191/v1
DIDGO_VISION_MODEL=qwen3vl-4b-ocr-lora
```

OpenAI Responses는 `DIDGO_VISION_PROVIDER=openai`와 `OPENAI_API_KEY`, Anthropic Messages는 `DIDGO_VISION_PROVIDER=anthropic`과 `ANTHROPIC_API_KEY`로 설정합니다. [사진·손글씨 비교 실행기](../../backend/experiments/compare_math_models.md)에는 합성·비식별 사진을 사용합니다.

## 변경 후 검증

새 유형을 추가할 때는 숫자와 문자를 바꾼 정답, 중간 오답, 미확인 입력, 독립 평가에서 답만 적은 경우를 함께 확인합니다. API 가상환경에서 아래 명령으로 공통 동작과 계정·학습 기록을 점검합니다.

```bash
python -m pytest -q backend/tests/test_shared_math_notation.py backend/tests/test_shared_tutor_policy.py backend/tests/test_selective_tutor.py backend/tests/test_selective_tutor_api.py backend/tests/test_visual_turn_reuse.py backend/tests/test_qwen_tutor_prompt.py backend/tests/test_step_feedback.py backend/tests/test_verified_photo_route.py
python -m pytest -q backend/tests/test_account_settings.py backend/tests/test_mobile_learning_records.py backend/tests/test_mobile_reviews.py
```

[웹 빌드](../../frontend/README.md) · [Android 번들과 검사](../../mobile/README.md) · [응답 시간 측정](../evaluation/TUTOR_PERFORMANCE.md) · [웹·앱 통합 검증](../evaluation/README.md#웹과-앱의-통합-검증)

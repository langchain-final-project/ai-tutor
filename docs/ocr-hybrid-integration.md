# 하이브리드 OCR 선별 연결

## 기준과 범위

- 원본: `origin/didgo-ocr-hybrid`, `f53febb34b8d6bb8cd8d7c8207214034c97954b5`.
- 현재 `Gil`에서 OCR 관련 변경만 반영했다. 브랜치 전환·전체 병합·커밋·Push는 하지 않았다.
- 기존 관리자 문제 관리, Neon/R2 연결, 도형 미리보기의 미커밋 변경은 유지한다.
- 자동 학습·학습 데이터 수집, 별도 PostgreSQL 라우터, 문제 패키지 다운로드는 가져오지 않았다.

## OCR 동작

학생이 선택한 문제 사진 전체를 Qwen과 OmniEdu가 같은 네 항목 프롬프트로 읽는다.
Qwen은 본문·선택지·본문 수식을 담당하고, OmniEdu는 표·그림·그래프 설명의 우선 후보다.
OmniEdu가 실패하거나 시각 정보를 누락하면 Qwen 후보를 미확정 상태로 보존한다.
두 모델의 불일치를 자동 정답으로 합치지 않고 출처·원문·경고를 유지한다.

기본 웹 OCR 팩토리는 `HybridOCRPipeline` 하나다. 기존 `DIDGO_QWEN_OCR_MODE`는 무시한다.
FormulaNet·PP-DocLayout은 이 기본 OCR 경로에서 호출하지 않는다. 방향 검출은 기존 PP-LCNet 연결을 유지한다.
기존 단일 모델/영역 인식 모듈은 다른 기능과 기존 테스트를 위해 보존했으며 기본 팩토리에서 선택하지 않는다.

DB 스키마와 공개 API 응답 형식은 바꾸지 않았다. 두 모델의 전체 전사·출처는 기존 `problem_ocr_results.raw_response_json`의 `hybrid_transcription`에 저장한다.
화면에는 기존 `condition_extraction`과 `ocr_review.review_warnings`로 후보·불일치를 표시한다.
OCR 기록의 모델 이름과 파이프라인 버전은 하이브리드로 식별한다.
튜터 모델 설정과 수학 검증기는 이번에 변경하지 않았다. 시각 설명은 기하 관계가 검증됐다는 뜻이 아니다.

## 실행 전 필요한 것

모델 가중치·학습 체크포인트·Python 가상환경은 Git Pull로 내려오지 않는다.
조사 시 이 작업 폴더에는 `.venv/finetune-runs`가 없었으며 8081·8091의 모델 서버도 응답하지 않았다.
팀원의 완료된 Qwen·OmniEdu 체크포인트, 각 학습 실행의 `run_config.json` 등 원본 실행 구조와 동일한 공통 데이터 해시가 필요하다.
팀에서 배포한 체크포인트가 있다면 이번 연결을 위해 새로 학습할 필요는 없다.
기존 `AI-models/Qwen3-VL-4B` GGUF 파일만으로 학습된 두 모델 서버를 대신할 수는 없다.

두 모델 서버가 이미 다른 컴퓨터에 실행 중이라면 주소·모델명을 환경 변수로 설정할 수도 있다.
실제 서비스 연결 전 `/v1/models`에 설정한 두 모델명이 있는지 확인한다.

## 모델 서버

기존 단일 Qwen 서버 파일은 보존하고 원본 브랜치 서버를 새 `qwen_beta/hybrid_server.py`로 가져왔다.
팀의 모델 실행 환경과 체크포인트가 준비된 경우 프로젝트 루트 PowerShell에서 실행한다.

```powershell
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_hybrid_ocr.py --check-only
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_hybrid_ocr.py
```

다른 위치의 체크포인트는 `--checkpoint`와 `--omniedu-checkpoint`로 지정한다.
기본 모델 이름은 `qwen3vl-4b-ocr-lora`, `omniedu-4b-ocr-lora`이며 기본 모델 서버 포트는 8091이다.
원본 브랜치처럼 한 GPU에서 Qwen과 OmniEdu를 번갈아 올리므로 모델 전환 시간이 추가된다.

## API와 화면

기존 Docker 실행 구성을 유지한다. 모델 서버가 Windows 호스트에 있고 API가 컨테이너 안에 있으면 `host.docker.internal`을 사용한다.
기본 Compose 설정에 두 모델 주소·이름·시간 제한을 추가했다. 기존 `.env`의 DB·R2 비밀 설정은 수정하지 않았다.
기존 `.env`에 오래된 `DIDGO_QWEN_URL`/`DIDGO_QWEN_MODEL`이 설정되어 있으면 새 모델 서버 값으로 맞춰야 한다.

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
```

Docker 밖에서 Python API/CLI를 실행한다면 `DIDGO_QWEN_URL`과 `DIDGO_OMNIEDU_URL`의 호스트를 `127.0.0.1`로 지정한다.
모델 URL 기본값과 모델명 기본값은 원본 브랜치를 따른다. `DIDGO_OCR_TIMEOUT`, `DIDGO_OMNIEDU_TIMEOUT`으로 요청 제한을 조절한다.
`frontend/src/utils/ocrProgress.ts`에 OmniEdu 판독 진행 문구를 추가했다.
기존 API가 `layout_detection` 미사용 상태를 반환하므로 사진 확인 화면의 검출 영역은 표시되지 않는다.
이전 JSXGraph 미리보기는 보존했다. 자연어 도형 설명을 모두 좌표·수학 제약으로 바꾸는 기능은 별개다.

단일 이미지의 하이브리드 CLI:

```powershell
python backend/scripts/recognize_hybrid_problem.py "사진.png" --stream
```

이전 `recognize_problem.py`는 과거 독립 실험용으로 보존했다. 새 웹 OCR 점검에는 위 명령을 사용한다.

## 검증 범위

원본 브랜치의 하이브리드 역할 분담·누락·실패·회전·출처 보존 테스트를 가져왔다.
API 저장 테스트는 현재 공개 응답을 변경하지 않고 기존 raw OCR 기록에 두 모델 결과가 남는지 검사하도록 맞췄다.
단일 모델을 기대하던 팩토리/모델 기록 관련 회귀 테스트를 하이브리드 기준으로 수정했다.
모델 서버의 교대 로딩 테스트는 실제 GPU 없이 이전 모델 해제·재사용·로딩 실패를 확인한다.
실제 모델 가중치가 없어 이번 작업에서 실제 사진 인식 정확도·속도·GPU 메모리 사용량은 검증할 수 없다.

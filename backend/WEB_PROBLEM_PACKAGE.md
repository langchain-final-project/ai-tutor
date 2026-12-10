# 웹 사진 OCR과 문제 자료 패키지

## 모델 설정

`DIDGO_OCR_PIPELINE=qwen-terra`는 Qwen‑VL에서 발문·선택지·수식·표를 읽고, PP‑DocLayout_plus‑L이 검출한 도형·그래프 영역만 Terra에 보낸다. 수식이나 표와 중복된 영역을 제외한 뒤, 최종 본문 판독에 채택된 이미지의 영역을 잘라 보낸다. 레이아웃 검출이나 Terra가 실패하면 Qwen 본문을 유지하고 해당 조건을 확인 대상으로 표시한다.

- Qwen 서버는 `DIDGO_QWEN_URL`, 모델은 `DIDGO_QWEN_MODEL`에서 설정한다.
- DocLayout의 모델 폴더는 `DIDGO_LAYOUT_MODEL_DIR`로 지정한다. 폴더에는 `inference.json`, `inference.yml`, `inference.pdiparams`가 있어야 한다. Python 환경에는 Paddle과 PaddleOCR이 필요하다.
- Terra 기본 모델은 `gpt-6.1-terra`다. `DIDGO_TERRA_MODEL`과 `DIDGO_TERRA_TIMEOUT`으로 조정하고, 키는 `DIDGO_TERRA_API_KEY` 또는 `OPENAI_API_KEY`로 전달한다.
- `qwen-omniedu`는 기존 설정 및 저장 결과와 호환된다. `DIDGO_VISION_*`는 사진 참고 해설에만 적용한다.

`python backend/scripts/run_student_api.py --check-only`는 파이프라인 이름, DocLayout 파일·런타임 설치 여부, Terra 키 존재 여부를 외부 호출 없이 출력한다.

## 문제 패키지

인증된 `GET /submissions/{id}/package`는 Qwen‑Terra 결과에서 두 파일을 반환한다.

- `source.png`는 방향을 보정한 문제 범위의 PNG다.
- `problem.json`은 `didgo-ocr-package-v1` 형식으로 문제 ID, 입력 버전, 본문, 시각 영역의 좌표와 판독 후보, 원본 해시를 담는다. `bbox_px`는 `source.png`의 [왼쪽, 위, 오른쪽, 아래] 픽셀이며 오른쪽·아래 경계는 포함하지 않는다. 반환된 `recognition.crop_sha256`이 있으면 같은 방식으로 저장한 PNG 크롭을 대조할 수 있다.

웹 검수용 기존 패키지는 `?format=web`으로 받을 수 있다. 기존 OmniEdu 결과는 기본으로 웹 패키지를 반환한다. 패키지를 다시 다운로드할 때 모델을 호출하지 않는다. Terra가 읽었다고 표시한 내용은 후보로 보존하고, 학생이 선택하거나 직접 확인한 조건으로 유형 후보와 튜터 입력을 갱신한다.

## 학습 근거 전달

인증된 `GET /tutor-sessions/{id}/learning-evidence`는 현재 문제 버전의 완료된 튜터 이벤트를 `learning_evidence.v1`로 반환한다. `after_turn_id`와 응답의 `next_after_turn_id`를 사용해 다음 페이지를 요청한다. 그래프에서 `event_id`로 중복을 제거하며 검산 지원 여부, 첫 오류, 힌트 요청과 실제 표시 횟수, 도움 여부를 사용한다. 판정 보류는 개념 오답으로 집계하지 않는다. 사진 힌트와 해설 기록은 같은 문제 버전 및 소문항의 후속 학습 이력과 연결된다.

오프라인 검증은 `python -m pytest backend/tests/test_terra_crop_ocr.py backend/tests/test_web_problem_package.py backend/tests/test_visual_help_api.py`로 실행한다.

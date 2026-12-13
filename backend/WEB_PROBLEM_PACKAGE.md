# 웹 사진 OCR과 문제 자료 패키지

## 모델 설정

기본 문제 OCR은 `DIDGO_OCR_PIPELINE=qwen-omniedu`입니다. 웹 필기판과 웹·앱에서 첨부한 풀이 사진은 학생 API에서 Qwen으로 줄 단위로 전사합니다. `DIDGO_VISION_*`는 사진 참고 설명에 적용합니다.

`DIDGO_OCR_PIPELINE=qwen-terra`는 Qwen‑VL에서 발문·선택지·수식·표를 읽고, PP‑DocLayout_plus‑L이 검출한 도형·그래프 영역만 Terra에 보낸다. 수식이나 표와 중복된 영역을 제외한 뒤, 최종 본문 판독에 채택된 이미지의 영역을 잘라 보낸다. 레이아웃 검출이나 Terra가 실패하면 Qwen 본문을 유지하고 해당 조건을 확인 대상으로 표시한다.

- Qwen 서버는 `DIDGO_QWEN_URL`, 모델은 `DIDGO_QWEN_MODEL`에서 설정한다.
- DocLayout의 모델 폴더는 `DIDGO_LAYOUT_MODEL_DIR`로 지정한다. 폴더에는 `inference.json`, `inference.yml`, `inference.pdiparams`가 있어야 한다. Python 환경에는 Paddle과 PaddleOCR이 필요하다.
- Terra 기본 모델은 `gpt-6.1-terra`다. `DIDGO_TERRA_MODEL`과 `DIDGO_TERRA_TIMEOUT`으로 조정하고, 키는 `DIDGO_TERRA_API_KEY` 또는 `OPENAI_API_KEY`로 전달한다.

로컬 Python으로 실행할 때 `.env`에서 `DIDGO_OCR_PIPELINE=qwen-terra`를 선택합니다. Compose는 호스트의 `DIDGO_LAYOUT_MODEL_DIR`를 채우고 Paddle 런타임이 포함된 학생 API에 읽기 전용으로 연결합니다.

```bash
docker compose -f compose.yaml -f compose.solution-flow.yaml -f compose.ocr-terra.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.solution-flow.yaml -f compose.ocr-terra.yaml exec api python -B scripts/run_student_api.py --check-only
```

`python backend/scripts/run_student_api.py --check-only`는 파이프라인 이름·버전과 모델 이름을 출력합니다. Terra 모드에서 DocLayout 파일, Paddle·PaddleOCR 모듈, 키 중 하나라도 누락되면 `configuration_incomplete`와 종료 코드 `1`을 반환합니다. 출력에는 키와 주소가 빠지며, 실제 모델·DB·사진 저장소 연결과 도형 판독은 테스트 계정의 사진 업로드로 확인합니다.

## 문제 패키지

인증된 `GET /submissions/{id}/package`는 Qwen‑Terra 결과에서 두 파일을 반환한다.

- `source.png`는 방향을 보정한 문제 범위의 PNG다.
- `problem.json`은 `didgo-ocr-package-v1` 형식으로 문제 ID, 입력 버전, 본문, 시각 영역의 좌표와 판독 후보, 원본 해시를 담는다. `bbox_px`는 `source.png`의 [왼쪽, 위, 오른쪽, 아래] 픽셀이며 오른쪽·아래 경계는 포함하지 않는다. 반환된 `recognition.crop_sha256`이 있으면 같은 방식으로 저장한 PNG 크롭을 대조할 수 있다.

웹 검수용 기존 패키지는 `?format=web`으로 받을 수 있다. 기존 OmniEdu 결과는 기본으로 웹 패키지를 반환한다. 패키지를 다시 다운로드할 때 모델을 호출하지 않는다. Terra가 읽었다고 표시한 내용은 후보로 보존하고, 학생이 선택하거나 직접 확인한 조건으로 유형 후보와 튜터 입력을 갱신한다.

## 학습 근거 전달

인증된 `GET /tutor-sessions/{id}/learning-evidence`는 현재 문제 버전의 완료된 튜터 이벤트를 `learning_evidence.v1`로 반환한다. `after_turn_id`와 응답의 `next_after_turn_id`를 사용해 다음 페이지를 요청한다. 그래프에서 `event_id`로 중복을 제거하며 검산 지원 여부, 첫 오류, 힌트 요청과 서버 응답 횟수, 도움 여부를 사용한다. 판정 보류는 개념 오답으로 집계하지 않는다. 사진 힌트와 해설 기록은 같은 문제 버전 및 소문항의 후속 학습 이력과 연결된다.

지식그래프 서비스는 서버 내부의 `app.db.learning_evidence.completed_graph_events`에서 `learning_evidence.v2`를 읽습니다. 사용자용 v1 API는 그대로 사용합니다.

- v2의 `student_id`는 가명 ID입니다. `problem.id`는 학생 제출 ID이고, `problem.bank_question_id`와 `problem.subquestion_id`가 문제은행 문항과 소문항을 나타냅니다.
- 추천과 v2는 확인한 문제를 같은 유형 해석기로 읽습니다. `mapping.source`로 확인된 문제, 배정된 검수 문항, 참고 유형, 사용자가 선택한 연습 유형을 구분합니다. 연습 유형 선택은 확인된 개념으로 집계하지 않습니다.
- `verification`은 해당 제출의 판정입니다. `attempt_history`의 오류 횟수와 도움 횟수는 이 턴까지의 누적 값입니다. `event_id`로 재전송을 구분하고, 같은 세션과 문제 버전의 누적 값을 합산하지 않습니다. 풀이를 수정하지 않은 재제출은 새 요청 ID로 들어와도 오류 횟수를 늘리지 않습니다. 다음 문제를 고를 때는 확인 가능한 제출을 기준으로 삼습니다.
- `provenance`는 정책·검산기 버전, 응답 출처, 판정 입력의 지문을 담습니다. 모델의 참고 설명과 서버가 확인한 판정을 구분하고, 문제 버전과 함께 결정 근거를 추적할 수 있습니다.
- `self_corrected`는 확인된 오류 뒤에 정답까지 검산을 마쳤고 서버에 도움 기록이 없다는 뜻입니다. 독립 풀이 단계 여부는 `activity.mode`, 공식 독립 통과는 `attempt_history.independent_verified`로 확인합니다. 오류 코드와 개념의 대응을 확인하기 전에는 `error_attribution_status`가 `unknown`입니다.
- 서버 힌트 응답과 학생 화면에 표시된 횟수를 구분합니다. 사진 참고 해설은 도움 이력에 포함되고, 다음 튜터 턴의 스냅샷에 반영됩니다. 화면 표시와 실제 풀이 시간 계측 전에는 `hint_display_count`와 `active_solve_seconds`가 `null`입니다.
- `help.help_requested`에는 풀이와 함께 직접 쓴 도움 요청도 포함합니다. 질문을 입력한 뒤 안내를 받지 못했다면 요청만 기록합니다. 독립 성공에는 독립 풀이 또는 복습 단계에서 도움 없이 검산을 마친 제출만 반영합니다.
- 문제은행에서 배정할 때 원문 난이도를 세션에 저장합니다. `mapping.difficulty_basis`가 `bank_source_level`이면 `mapping.difficulty`는 원문에 붙은 1~3단계입니다. 생성 조건만 확인한 문항은 `adaptive_profile`로 기록하고 숫자는 비워 둡니다. 진단 보충 문제는 `assessment.difficulty`에서 요청 단계와 실제 출제 단계를 구분합니다. 실제 단계가 없는 문제는 연속 정답 횟수에만 반영하고 단계는 유지합니다.

### 사진 유형 재검토와 대체 연습

학생이 사진에서 확인한 조건은 문제 유형을 검토할 때 원문에 포함합니다. 같은 입력 버전의 유형 재검토가 성공하면 기존 튜터 세션에서도 다음 조회부터 반영됩니다. 소문항, 잘라낸 영역, 선택한 표나 그림이 달라지면 이전 검토를 공유하지 않습니다.

AI 검토만 마친 세션에 `alternative_practice`가 있으면 기존 학습 경로의 다음 활동을 조회합니다. `next_action.alternative_practice`와 `next_action.available`이 모두 참이고 학생이 교체를 선택한 경우에만 기존 `POST /learning-paths/{id}/next`로 같은 단계의 새 검산 문항을 요청합니다. 이전 제출은 기록에 남으며 독립 성공과 복습 완료 횟수는 그대로 유지합니다. 교체 가능한 문제가 없으면 원래 풀이를 고쳐 다시 제출할 수 있습니다.

## 튜터 안내와 사진 참고 해설

새 튜터 응답의 `guidance`는 웹과 Android가 함께 사용합니다. `kind`로 안내의 표시 유형을, `next_hint_intent`로 다음 요청의 종류를 받습니다. 값이 `null`이면 해당 안내나 다음 힌트 버튼을 제공하지 않습니다. 이전 저장 응답은 기존 화면 규칙으로 표시합니다.

사진 참고 해설의 재사용은 동일한 문제 버전·소문항·모델과 프롬프트 설정에 한정합니다. 모델 설정이 달라지면 새 해설을 만들되, 같은 원문의 같은 소문항에서 도움을 받은 기록은 한 번만 집계합니다.

오프라인 검증은 `python -m pytest backend/tests/test_terra_crop_ocr.py backend/tests/test_web_problem_package.py backend/tests/test_visual_help_api.py`로 실행한다.

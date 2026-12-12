# 수학 사진과 손글씨 모델 비교

같은 사례에서 입력을 사진과 사람이 옮긴 텍스트로 나눠 실험한다. 출력 정답이
틀렸을 때 사진 판독, 수학 풀이, 학생 풀이 해석 중 어느 단계에서 오류가
나타났는지 비교할 수 있다. 이미지 파일은 변환 없이 읽어 동일한 PNG 바이트를
각 후보에 보낸다.

## 사례 준비

아래 형태로 `cases.json`을 만든다. PNG 경로는 이 파일의 위치를 기준으로
해석한다. 문제 텍스트에는 발문과 수식, 사진에 **명시된** 도형이나 그래프의
조건을 포함한다. 손글씨 텍스트에는 학생이 실제로 작성한 풀이만 줄 순서대로
옮기고, 지운 줄과 판독이 불가능한 부분은 구분해 표시한다. 정답과 채점 기준은
모델 입력에 들어가지 않도록 `case_id` 기준으로 별도 파일에 둔다.

```json
{
  "cases": [
    {
      "id": "linear-001",
      "problem_png": "images/linear-001.png",
      "problem_text": "방정식 2x = 8을 푸시오.",
      "handwriting_png": "images/linear-001-work.png",
      "handwriting_text": "1. 2x = 8\n2. x = 16"
    }
  ]
}
```

| 작업 | 모델에 보내는 자료 | 비교 항목 |
| --- | --- | --- |
| `photo_ocr` | 문제 PNG | 발문, 수식, 도형·그래프의 표기와 조건 |
| `photo_solve` | 문제 PNG | 문제 정답과 풀이의 수학적 타당성 |
| `gold_solve` | 사람이 확인한 문제 텍스트 | 같은 문항의 텍스트 조건 풀이 |
| `handwriting_read` | 학생 풀이 PNG | 수식, 줄 순서, 삭제된 줄, 판독 불확실성 |
| `handwriting_feedback` | 확인한 문제 텍스트와 학생 풀이 PNG | 풀이 진행 상태, 첫 오류 줄, 힌트 |
| `gold_feedback` | 확인한 문제 텍스트와 손글씨 전사본 | 같은 학생 풀이의 텍스트 조건 피드백 |
| `interpret_work` | 학생 풀이 전사본 | 학생이 쓴 식·연산의 원문 인용과 같은 검산기에서의 판정 변화 |
| `render_hint` | 매니페스트의 `hint_scope` | 서버가 정한 다음 행동을 추가 주장 없이 전달하는지 |

각 작업은 해당 입력이 있는 사례에만 실행된다. 사진과 확인된 문제 텍스트를
둘 다 갖춘 사례로 풀이를 짝지어 비교한다. 손글씨 피드백은 학생 풀이 PNG와
전사본을 둘 다 갖춘 사례로 비교한다. `gold_*`에서 쓰는 텍스트는 검증된 모델
**입력**이다.

`interpret_work`와 `render_hint`는 요청을 명시할 때만 실행한다. `interpret_work`의 모델은
문제나 정답을 받지 않는다. 서버는 확인 문제로 일반 풀이 원문, 원문에서 확인한 해석 후보,
기존 검산이 `unsupported_observation`일 때만 후보를 반영한 결과를 같은 검산기에 넣는다.
결과는 각각 `verifier_replay.baseline`, `always`, `selective`에 기록한다. 이 비교는 한 번의
제출을 재현하며 채점 결과를 저장하거나 실제 튜터 설정을 바꾸지 않는다. `render_hint`의
`hint_scope`는 서버가 허용한 한 단계의 행동과 근거만 담는다.

## 실행

저장소 루트에서 계획부터 확인한다. 기본 실행은 네트워크 연결과 파일 쓰기
없이 모델별 호출 개수만 보여 준다.

```bash
python backend/experiments/compare_math_models.py cases.json
```

```bash
python backend/experiments/compare_math_models.py backend/experiments/fixtures/tutor_pilot.json \
  --model sol --task interpret_work --task render_hint
```

외부 제공자에게 전송할 수 있는 합성 또는 사용 승인을 받은 사례만 골라
`--run`으로 실제 호출한다. API 키는 실행 환경의 `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`를 사용한다. 이름 `sol`, `terra`, `sonnet`은 각각
`gpt-6.2-sol`, `gpt-6.1-terra`, `claude-sonnet-5-5`를 지정한다.
`--task`를 반복 지정하면 호출 범위를 좁힐 수 있다.

```bash
python backend/experiments/compare_math_models.py cases.json \
  --run --model sol --model terra --model sonnet \
  --task photo_solve --task gold_solve --output solve-results.jsonl
```

로컬 서버를 비교할 때는 서버가 제공하는 모델 ID와 OpenAI 호환 URL을
지정한다. 아래 예시의 ID는 실제 서빙 설정에 맞춰 바꾼다. 로컬 서버가 인증을
요구하면 `DIDGO_MODEL_SERVER_API_KEY`를 사용한다.

```bash
python backend/experiments/compare_math_models.py cases.json \
  --run --model local --local-model YOUR_SERVED_MODEL_ID \
  --local-url http://127.0.0.1:18191/v1 --task photo_ocr \
  --output local-ocr-results.jsonl
```

현행 딛고 서비스의 통합 점수는 [하이브리드 OCR 실행 안내](qwen_beta/HYBRID_OCR.txt)에
따라 동일한 문제를 등록하고, 사진 업로드 → OCR 결과 확인 → 튜터 세션 경로에서
추가로 측정한다. 로컬 개별 모델과 실제 서비스 경로를 각각 기록하면 OCR
오류, 사용자 교정 효과와 튜터의 검증 결과를 따로 비교할 수 있다.

## 결과 읽기

새 JSONL 파일에 각 호출의 사례·작업·모델, SHA-256, 경과 시간, 설정된 추론
강도와 토큰 상한, 응답 상태를 기록한다. 성공 시 제공자 모듈이 추론 전용
내용을 제거한 가시 응답을 `raw_text`로, 제공자가 보고한 토큰 사용량을
`usage`로 남긴다. JSON 형식은 프롬프트에서 요청하며, 형식 위반도 평가
대상으로 기록한다. 실패 요청에는 오류 유형을 남기고 다음 요청을 계속 처리한다.
실패가 하나라도 있으면 프로세스는 종료 코드 1을 반환한다.

같은 문항에서 조건 정확도와 풀이 정확도를 함께 본다. 사진 풀이와 텍스트
풀이 결과가 다르면 `photo_ocr`의 누락·추가 조건을 함께 확인한다. 학생 풀이
피드백은 정오 및 미완성 판정, 첫 오류 줄, 근거 있는 힌트를 각각 채점한다.
상태별 실패율, 응답 시간 중앙값과 p95, 제공자별 비용을 같은 케이스 집합에서
비교한다. 제공자마다 추론 강도와 토큰 집계의 의미가 다르므로 설정과 실제
사용량을 함께 남긴다.

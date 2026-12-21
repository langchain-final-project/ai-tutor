# 문제 사진과 손글씨의 모델별 결과 비교

[실험 도구](README.md) · [학생 API와 OCR 릴리스](../../docs/setup/OCR_TEAM_SETUP.md)

같은 문제를 PNG 원본과 사람이 옮긴 텍스트로 각각 입력합니다. 두 결과를 대조하면 사진 판독, 문제 풀이, 학생 풀이 해석 중 어느 단계에서 오류가 생겼는지 좁힐 수 있습니다. 모델마다 같은 PNG 바이트를 사용합니다.

## 사례 준비

`cases.json`에서 PNG의 경로는 이 파일을 기준으로 지정합니다. 문제 텍스트에는 발문과 수식, 사진에 **명시된** 도형·그래프 조건을 넣습니다. 손글씨는 학생이 쓴 순서대로 옮기고 지운 줄과 읽을 수 없는 부분을 구분합니다. 정답과 채점 기준은 입력에 섞이지 않도록 사례 ID별로 별도 파일에 둡니다.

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

사진과 확인된 텍스트를 모두 준비한 사례에서 풀이와 피드백을 짝지어 비교합니다. 각 작업은 필요한 입력이 있는 사례에서만 실행됩니다. `gold_*`의 텍스트는 사람이 확인한 입력입니다.

다음 두 작업은 `--task`로 지정할 때만 실행합니다.

- `interpret_work`는 학생 전사본만 받습니다. 서버는 같은 검산기로 풀이 원문(`baseline`), 해석 후보를 항상 반영한 경우(`always`), 기존 검산이 `unsupported_observation`일 때만 반영한 경우(`selective`)를 비교합니다. 결과는 `verifier_replay`에 기록합니다. 실제 채점 기록과 튜터 설정은 그대로 유지합니다.
- `render_hint`의 `hint_scope`에는 서버가 허용한 한 단계의 행동과 근거만 넣습니다.

## 실행

저장소 루트에서 먼저 호출 계획을 봅니다. 기본 실행은 네트워크 요청이나 파일 쓰기 없이 모델별 호출 수만 보여 줍니다.

```bash
python backend/experiments/compare_math_models.py cases.json
```

```bash
python backend/experiments/compare_math_models.py backend/experiments/fixtures/tutor_pilot.json \
  --model sol --task interpret_work --task render_hint
```

외부 제공자에게 전송할 수 있는 합성 또는 사용 승인을 받은 사례만 골라
`--run`으로 실제 호출합니다. API 키는 실행 환경의 `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`를 사용합니다. 이름 `sol`, `terra`, `sonnet`은 각각
`gpt-6.2-sol`, `gpt-6.1-terra`, `claude-sonnet-5-5`를 지정합니다.
`--task`를 반복 지정하면 호출 범위를 좁힐 수 있습니다.

```bash
python backend/experiments/compare_math_models.py cases.json \
  --run --model sol --model terra --model sonnet \
  --task photo_solve --task gold_solve --output solve-results.jsonl
```

로컬 서버를 비교할 때는 서버가 제공하는 모델 ID와 OpenAI 호환 URL을
지정합니다. 아래 예시의 ID는 실제 서빙 설정에 맞춰 바꿉니다. 로컬 서버가 인증을
요구하면 `DIDGO_MODEL_SERVER_API_KEY`를 사용합니다.

```bash
python backend/experiments/compare_math_models.py cases.json \
  --run --model local --local-model YOUR_SERVED_MODEL_ID \
  --local-url http://127.0.0.1:18191/v1 --task photo_ocr \
  --output local-ocr-results.jsonl
```

실제 서비스 흐름은 [팀 OCR 실행 안내](../../docs/setup/OCR_TEAM_SETUP.md)에 따라 같은 문제를 등록한 뒤 사진 업로드, OCR 확인, 튜터 응답 순서로 측정합니다. 모델별 결과와 구분해 기록하면 학생이 수정한 부분과 튜터 검증의 영향을 따로 확인할 수 있습니다.

## 결과 읽기

새 JSONL 파일에 사례·작업·모델, SHA-256, 경과 시간, 추론 강도, 토큰 상한과 응답 상태를 기록합니다. 성공하면 사용자에게 보이는 응답은 `raw_text`, 제공자가 보고한 토큰 사용량은 `usage`에 남깁니다. JSON 형식을 지키지 않은 응답도 평가에 포함합니다. 요청에 실패해도 오류 유형을 기록하고 다음 요청을 처리합니다. 한 건이라도 실패하면 종료 코드는 1입니다.

- 사진과 텍스트의 풀이가 다르면 `photo_ocr`에서 누락되거나 추가된 조건을 먼저 확인합니다.
- 학생 피드백은 정오·미완성 판정, 첫 오류 줄과 힌트의 근거를 각각 평가합니다.
- 같은 사례 집합으로 상태별 실패율, 응답 시간 중앙값과 p95, 제공자별 비용을 비교합니다. 토큰 집계 방식이 다르므로 설정과 실제 사용량을 함께 남깁니다.

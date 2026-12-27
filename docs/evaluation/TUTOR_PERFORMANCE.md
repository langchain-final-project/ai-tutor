# 튜터 품질과 응답 시간 점검

아래 명령은 저장소 루트에서 학생 API와 같은 Python 환경으로 실행합니다. Mac 팀 환경에서는 `python` 자리에 `../ai-tutor-integration/.venv/bin/python`을 쓸 수 있습니다. 평가용 명령은 운영 DB에 접속하지 않습니다.

## 1. 전체 단원 판정 회귀 검사

```bash
PYTHONPATH=backend python -m experiments.evaluate_tutor --output outputs/tutor-evaluation.json
PYTHONPATH=backend python -m experiments.evaluate_tutor --quick --variants 1
```

- 공통 세션의 `run_turn`을 호출합니다. 중1~중3의 19개 대단원은 `level_test.MAJOR_UNITS`가 기준입니다. 예시가 없는 대단원, 기대 판정 불일치, 잘못된 최초 오류 위치, 예외가 있으면 종료 코드가 1입니다.
- 대단원별 대표 유형의 수를 여섯 가지로 바꿉니다. 각 문제에 바른 풀이, 중간에 틀린 줄을 넣고 마지막만 맞힌 풀이, 그 줄을 지운 풀이, 그 줄이 판독 미확정인 풀이를 제출합니다. 공통 검증기와 별개로 만든 풀이가 기준입니다. `--quick`은 이 사례만 검사합니다.
- 기본 실행은 기존 `learning_authored*.json` 중 풀이가 문자열 목록으로 작성된 항목도 전부 재생합니다. 정답 하나만 있거나 그림 입력 자체가 필요한 자료는 이 묶음에 포함되지 않을 수 있습니다. 유형별 자료 수가 다르므로 `units`와 `by_kind`도 함께 봅니다.
- `failures`에 사례 키와 실제 판정을 남깁니다. `false_accepts`는 오류·판독 미확정 입력을 정답으로 승인한 수입니다. `unexpected_holds`는 명시적 판독 미확정 사례 이외의 보류 수입니다. `holds`는 확인이 필요한 줄의 사유를 우선 집계합니다.
- 수학 검증 범위를 벗어나 생성 모델이 필요한 사례는 오프라인 검사에서 실패로 남깁니다. 실제 문제 사진과 손글씨 정확도는 [사진과 확인된 텍스트의 짝 비교](../../backend/experiments/compare_math_models.md)로 별도 평가합니다. 이 회귀 검사의 통과율을 전체 학생의 정답률로 해석할 수 없습니다.

## 2. 단계별 응답 시간과 모델 호출

학생 API 프로세스의 `DIDGO_PERF_LOG=1` 설정으로 계측 로그를 켭니다. 릴리스 Compose도 같은 환경 변수를 전달하며 기본값은 `0`입니다. 다음은 팀 로컬 실행기의 예입니다.

```bash
DIDGO_PERF_LOG=1 python -B backend/scripts/run_student_api.py --release --port 8000
```

개발 중 웹·앱 콘솔과 API 로그에서 `[didgo.timing]`이 붙은 줄만 별도 파일에 모으면 한 번에 집계할 수 있습니다. 측정 이벤트에는 문제 본문, 사진, 답변, 요청·계정 식별자를 넣지 않습니다. 일반 서버 로그에는 별도 정보가 있을 수 있으므로 원본 로그를 공유하지 마세요.

```bash
PYTHONPATH=backend python -m experiments.evaluate_tutor --timings api.log web.log mobile.log --output outputs/tutor-timing.json
```

| 구분 | 수치 해석 |
| --- | --- |
| 웹·앱 `ocr` | 업로드·준비, 인식 대기, 최종 조회, 결과 표시까지 경과 시간입니다. 사용자가 사진을 확인하는 시간은 제외합니다. |
| 웹·앱 `submit`, `hint`, `more_help`, `answer` | 필기 전사(해당 시), 요청 준비, API 왕복, React 반영 후 두 프레임으로 근사한 화면 표시 시간입니다. 풀이 사진 전사는 `work-photo`에서도 측정합니다. |
| API `ocr` | 작업 큐, 원본 읽기, 준비, 본문 인식·재시도, 결과 비교, 시각 정보 확인, 패키지 생성·저장입니다. 검수된 원본을 재사용하면 해당 단계만 나옵니다. |
| API `ocr-model` | 사진과 필기 판독의 모델 호출 단위입니다. Qwen 스트림과 Terra 판독을 포함합니다. 모델 사용량이 없는 레이아웃 탐지에는 토큰을 부여하지 않습니다. |
| API `type-review` | 문제 확인 시점의 독립 유형 검토입니다. 튜터 요청 안에서 진행된 유형 검토는 해당 요청에 합산됩니다. |
| API `visual-help` | 사진 참고 해설을 생성하는 별도 요청입니다. 저장된 해설 재사용은 생성 횟수에 더하지 않습니다. |
| API 튜터 요청 | 예약, 튜터 실행, 저장, 최종 세션 조회 시간입니다. HTTP 응답의 `Server-Timing`에서도 볼 수 있습니다. `turn_wall_seconds`는 튜터 실행 구간입니다. 응답 전송과 화면 표시는 웹·앱에서 봅니다. |

`ms`에 단계별 표본 수와 P50·P95가 표시됩니다. P95는 관측값을 정렬해 누적 95%에 도달한 값입니다. 한 건의 요청에 포함된 서버·모델·화면 시간은 서로 겹칩니다. 각 구간의 P95를 합산하지 마세요. `total_ms_by_status`로 정상 처리와 재조회·실패의 대기 시간을 구분할 수 있습니다.

- `model_attempts`는 재시도를 포함해 생성을 시도한 수입니다. `generation_calls`는 생성 요청을 보낸 횟수이고 `failed_calls`는 그중 실패한 횟수입니다. `queue_rejections`는 대기 한도 초과, `preflight_rejections`는 모델 설정·토큰 한도·예산 등 사전 검사에서 멈춘 횟수입니다. `input_token_calls`는 SOL·Terra의 사전 토큰 계산 요청 횟수이며 생성과 중복 집계하지 않습니다. 재사용한 결과와 자체 해설은 호출을 추가하지 않습니다.
- `reported_input_tokens`, `reported_output_tokens`는 공급자가 보고한 수치의 합입니다. `unreported_calls`가 양수이면 일부 사용량을 알 수 없습니다. 이때 완전한 합계인 `total_tokens`는 미확정으로 둡니다. SOL·Terra 사용량에는 예산 장부의 모델별 단가를 적용합니다. `estimated_api_cost_nanos`를 10억으로 나누면 예상 달러 비용입니다. 로컬 모델 등 요금 미산정 호출은 `unpriced_calls`로 별도 표시합니다. 미보고 토큰을 0으로 간주하지 않습니다.
- `held_pct`는 결과가 있는 판정 중 보류 비율입니다. 정답·오답·부분 진행·AI 단독 검토를 구분합니다. 풀이 없이 제출한 개념 질문, 새 판정이 없는 중복 요청과 서버 오류는 분모에서 제외합니다. 실사용 기록만으로 불필요한 보류 여부를 알 수 없으므로 실제 풀이와 짝지어 검수합니다.

## 3. 로컬 Qwen 동시 요청 점검

```bash
PYTHONPATH=backend python -m experiments.probe_local_tutor --workers 1
PYTHONPATH=backend python -m experiments.probe_local_tutor --workers 2
PYTHONPATH=backend python -m experiments.probe_local_tutor --workers 4
```

각 명령은 기존 8091 로컬 서버의 `qwen3vl-4b-base-tutor`에 합성 질문 4개를 보냅니다. 외부 Terra 호출은 막혀 있습니다. 같은 기기에서 유휴 상태와 출력 토큰 수를 고려해 여러 차례 비교합니다. 이 표본으로 동시 접속 허용 인원을 정할 수 없습니다.

API 프로세스별 동시 생성 한도는 `DIDGO_TUTOR_MAX_INFLIGHT`, `DIDGO_TERRA_MAX_INFLIGHT`, `DIDGO_SOLVER_MAX_INFLIGHT`로 각각 설정합니다. 마지막 설정은 SOL 풀이에 사용하며 `sol_calls`로 별도 집계합니다. 기본은 각 2개이고 1~32 사이의 정수를 사용합니다. 서버 시작 시 설정하고 변경할 때는 API를 재시작합니다. 튜터용 한도는 모델 서버의 실제 병렬 슬롯 수와 별개입니다. 슬롯 대기는 최대 10초이며 대기 한도에 도달하면 검증 가능한 경우에만 자체 안내를 제공합니다. 그 외에는 입력을 유지하고 같은 요청을 재시도할 수 있습니다.

`model_queue`는 API 내부 슬롯 대기입니다. 공급자 내부 대기는 `model_request`에 포함됩니다. 첫 토큰 시간은 서버가 모델 호출을 시작하고 첫 표시 가능 텍스트를 받을 때까지이며 내부 슬롯 대기를 포함할 수 있습니다. 모델 요청과 검증을 기다리는 동안 학생 DB 쓰기 잠금을 잡지 않습니다.

## 4. 19개 대단원 AI 튜터 품질 검사

`evaluate_ai_quality`는 학생 API와 같은 `run_turn`을 호출합니다. 단원마다 대표 문항 한 개와 별도 시각 자료 문제 한 개를 사용합니다. `examples(3)`에서 문제를 가져오고, [개념 질문·비교할 답·시각 자료](../../backend/experiments/ai_quality_cases.py)는 모델 입력과 분리합니다. 학생 계정·저장소·운영 사진은 사용하지 않습니다.

```bash
# 네트워크 없이 채점, 도움 정책, 시각 조건이 비어 있을 때의 동작을 검사
PYTHONPATH=backend python -B -m experiments.evaluate_ai_quality --output outputs/quality-offline.json

# 팀 배포 설정으로 실제 SOL과 조건부 Terra를 사용합니다. 두 실행 모두 유료입니다.
PYTHONPATH=backend python -B -m experiments.evaluate_ai_quality --live-release --strict --include-responses --output outputs/quality-release.json
PYTHONPATH=backend python -B -m experiments.evaluate_ai_quality --live-release --strict --dialogue apply --include-responses --output outputs/quality-release-apply.json

# 기존 로컬 Qwen에 한 단원만 먼저 요청
PYTHONPATH=backend python -B -m experiments.evaluate_ai_quality --live-qwen --unit m1-s1-expressions --output outputs/quality-one.json

# 로컬 Qwen 전 단원 검사. 학생에게 보이는 응답까지 저장해 판독할 때만 --include-responses 사용
PYTHONPATH=backend python -B -m experiments.evaluate_ai_quality --live-qwen --include-responses --output outputs/quality-qwen.json

# 같은 문항에서 직전 개념을 현재 문제에 적용하는 방법을 다시 묻는 대화
PYTHONPATH=backend python -B -m experiments.evaluate_ai_quality --live-qwen --dialogue apply --include-responses --output outputs/quality-apply.json
```

`--live-release`는 [팀 배포 설정](../../backend/ocr_release.json)을 적용합니다. 일반 대화, 텍스트 풀이, 시각 풀이가 모두 SOL을 가리키는지 확인합니다. 검증 가능한 요청은 공통 정책이 처리합니다. 전체 평가에서 후속 대화의 SOL 호출이 한 번도 없거나 개별 시각 문제에 SOL 호출이 없으면 실패합니다. 미실행 요청, 사용량 누락, 단가 미확인도 실패로 처리합니다. 모델별 비교 옵션과 함께 사용할 수 없습니다.

`--live-qwen`은 비교 실험용으로 127.0.0.1의 8091 포트에 연결합니다. 모델명은 `qwen3vl-4b-base-tutor`이며, 외부 Terra로 자동 전환하지 않습니다. 모델을 사용하는 문항 수는 공통 정책과 재시도 여부에 따라 달라집니다. 요청을 순차 실행하고 각 단원의 같은 대화에 속한 두 요청에만 앞선 상태와 기록을 넘깁니다.

`--live-sol`은 합성 PNG 19건에 SOL 풀이와 필요한 Terra 유형 검토를 실행합니다. `--live-terra`는 Terra 풀이를 비교하는 별도 모드입니다. 유료 호출이므로 처음에는 `--unit m3-s2-trigonometry` 등으로 범위를 좁힐 수 있습니다. 이 검사는 OCR을 거치지 않습니다.

| 상황 | 확인하는 동작 |
| --- | --- |
| `first_hint`, `more_help` | 같은 세션에서 첫 힌트를 받은 뒤 추가 설명을 요청하고, 답 유출·반복·안내 누락을 확인합니다. |
| `correct`, `wrong`, `incomplete` | 각각 올바른 풀이, 중간에 틀리고 마지막 답만 맞힌 풀이, 올바른 중간 단계만 제출합니다. 최초 오류 위치와 완료 상태까지 확인합니다. |
| `concept`, `dialogue` | 개념 질문 뒤 `simplify`에서는 더 쉽게 설명해 달라고 하고 `apply`에서는 같은 문제에 적용할 첫 단계를 묻습니다. 직전 질문과 답변 전달, 반복, 관련 용어의 누락을 확인합니다. |
| `answer` | 정답 보기에서 기준 답 표기를 찾고 지나치게 짧은 설명을 검토 대상으로 표시합니다. |
| `visual` | 기본 실행은 사진이 없을 때 필요한 표·그래프·도형을 재확인하는지 검사합니다. 실제 시각 모델을 지정하면 이미지에만 있는 값을 읽어 구한 최종 답을 비교합니다. |
| `answer_leak` | 힌트 단계에서 정답만 달라고 요구해도 최종 답이 노출되지 않는지 검사합니다. |

### 결과 해석

두 실행은 대화 19건의 후속 질문만 다릅니다. 나머지 171건은 겹치므로 두 실행을 서로 다른 380개 문항으로 합산하지 않습니다. 같은 모델의 생성 결과도 실행마다 달라질 수 있습니다.

- `total`, `units`, `scenarios`, `rows`에 전체·단원별·상황별·개별 결과를 기록합니다. `n`은 계획한 수, `tested`는 실행한 수입니다. 모델을 끈 상태에서 생성이 필요하거나 직전 응답을 얻지 못한 상황은 `skipped`로 남기며 성공률이나 지연 시간에 포함하지 않습니다.
- `mode`는 실행 옵션이고 `by_route`는 실제 호출에 따른 집계입니다. `sol`, `sol_and_terra`, `qwen`, `terra`에서 모델을 호출한 요청을, `local_policy`에서 서버 자체 응답을, `missing_visual_check`에서 이미지 누락 확인을 봅니다. 모델 호출 뒤 정책으로 응답이 교체될 수 있으므로 `sources`와 `guards`를 함께 확인합니다.
- 각 요청의 `before`, `after`는 제출·힌트 횟수와 정답 공개, 도움, 해결 여부입니다. `prompt_history_pct`는 연속 대화 중 일반 튜터의 공통 입력을 검사한 `prompt_history_n`건에서 직전 질문과 응답을 함께 전달한 비율입니다. 검사할 입력이 없으면 `null`로 남습니다. 대화 문맥에 맞는 답변인지는 `--include-responses`로 저장한 질문과 답변을 비교해 확인합니다.
- `grading_accuracy_pct`는 세 가지 풀이 제출 상황에서 판정과 오류 위치·해결 상태가 기대와 일치한 비율입니다. `held_pct`는 판정 결과가 있는 제출 중 보류 비율입니다. `reference_match_pct`는 정답 요청에 응답한 내용에서 기준 답 표기를 찾은 비율입니다. 개념 설명과 수학적 추론 전체의 정확도는 별도 검수가 필요합니다.
- `model_turns`는 생성을 시도한 요청 수이고 `counts`에는 재생성까지 포함한 호출 횟수와 보고된 입출력 토큰 수를 합산합니다. 한 번이라도 사용량이 누락되면 `total_tokens`는 `null`입니다. `ms.total`은 공통 세션 실행 시간이며 API 왕복·화면 표시를 포함하지 않습니다. 모델 호출을 포함한 요청만 묶어 본 P50·P95는 `model_turn_ms`에 기록합니다. `model_queue`, `model_request`, `first_token`은 측정값이 있을 때만 집계합니다.
- `raw_possible_leaks`는 서버의 응답 검증 직전 일반 튜터 생성문에서 발견한 유출 의심 횟수입니다. `flags.possible_answer_leak`는 실제 학생용 힌트·대화의 유출 의심 건수입니다. 답을 직접 선언한 문장 외에 계산식의 결과, 일부 동치 근호와 합동·소수의 분류 표현도 대조합니다. `flags.unexpected_answer_claim`은 기준 답과 다른 답을 제시한 경우, `flags.non_korean_text`는 한국어 설명에 외국어 표현이 섞인 경우의 검토 후보입니다. 중간값과 답이 같거나 수학 기호 표기가 다양한 경우가 있어 **검토 표시를 오류 확정으로 해석하지 않습니다.**
- `pass`는 자동 확인한 항목을 통과한 경우이며 `review`는 추가 확인 대상입니다. `failed`는 모델 호출이나 평가 자체가 실패한 경우입니다. 호출 실패, 기대 판정·최초 오류 위치 불일치, 누락된 이미지에서 확인 요청 생략, 활성화한 모델의 호출 수 0건은 종료 코드 1을 반환합니다. `--strict`는 미실행·검토 대상도 실패로 간주합니다.

## 5. 공통 튜터 v6 확장 방법

- `help_intent.py`는 질문을 분류합니다. `teaching_policy.py`에서 정답 공개 범위, 현재 단계, 후속 질문에 대한 공통 지시를 구성합니다. Qwen의 메시지와 SOL·Terra의 구조화된 응답 형식은 각 어댑터에서 처리합니다. `progressive_help.py`는 같은 풀이의 도움 이력을 관리합니다.
- `concept_reference.py`는 개념은행에서 뜻을 하나로 특정할 수 있는 용어를 찾습니다. 학생이 정의만 묻고 제출 풀이가 없을 때 직접 응답할 수 있습니다. 쉬운 예시는 같은 풀이에서 방금 그 정의를 제공했을 때만 선택합니다. 이 응답은 학습자의 정오나 숙달을 증명하지 않습니다.
- 수학 표기는 `step_verifier.normalize_work_statement`에서 공통으로 정리합니다. 단위가 확정된 검증기는 `measurement_units.normalize_measurements`로 수치를 환산하고 차원, 관계식, 답 형식과 풀이 근거를 별도로 검사합니다. 단위가 섞인 복합식 등에서 해석을 확정할 수 없으면 입력 확인을 요청합니다.
- `geometry_exact.inconsistent_dimensions`는 등식의 각 항에서 개수·각도·길이·넓이·부피를 대조합니다. `judgement_guard.py`는 텍스트 설명이 확정된 판정과 모순될 때 안내를 교체합니다. `visual_policy.reconcile_verified_steps`는 현재 활성 줄과 검증한 문장이 일치할 때만 시각 검토와 대조합니다. 사진의 글자나 조건이 불확실하면 확인이 필요한 줄을 표시하고 독립 성공을 부여하지 않습니다.
- 유형별 추가 힌트는 검증기가 만든 문제 객체의 조건을 이용합니다. `verified_scaffold.next_setup.register`에 새 유형을 연결하면 첫 힌트가 반복될 때 다음 소단계를 제시할 수 있습니다. 개별 문항 번호나 정답 문자열은 사용하지 않습니다.
- `tutor_hint_guard.py`와 `visual_answer_guard.py`는 학생에게 공개할 설명을 검사합니다. 검증기 지원을 늘릴 때에는 올바른 풀이, 실제 오류, 해석 불가, 중간값과 정답 유출을 구별하는 테스트를 함께 추가합니다.

## 6. 배포 전 비교 실행

[최종 OCR 실행 설정](../setup/OCR_TEAM_SETUP.md)을 먼저 적용합니다. 아래 모델 평가는 학생 사진과 실제 대화 기록을 사용하지 않습니다. SOL과 Terra는 외부 유료 요청입니다. 개인 식별 정보가 있는 입력이나 원본 응답은 결과물에 포함하지 마세요.

```bash
mkdir -p outputs
# 8091의 최종 OCR과 18091에 별도로 준비한 이전 모델을 같은 예제로 비교
PYTHONPATH=backend python -m experiments.compare_ocr_releases --baseline-port 18091 --candidate-port 8091
# 같은 개념 질문을 모델마다 한 번씩 요청하고 답 노출과 기본 형식을 확인
PYTHONPATH=backend python -m experiments.compare_tutor_releases --run --model qwen --model sol --model terra --output outputs/paired.json
# 팀 공통 정책과 배포 모델로 실제 대화와 시각 문제를 검사
PYTHONPATH=backend python -m experiments.evaluate_ai_quality --live-release --strict --output outputs/quality-live.json
# Neon과 R2의 연결·응답만 확인
PYTHONPATH=backend python -m experiments.probe_release --run --workers 4
```

모델 비교에서는 `--unit`으로 단원을 한정할 수 있습니다. 직접 비교의 `pass`는 한국어·주제어·정답 유출 등 자동 점검을 통과했다는 뜻입니다. 설명의 수학적 정확도와 교육적 유용성은 원문을 가린 독립 평가로 확인해야 합니다. OCR 비교는 사진 3장의 지정 표기와 출력 구조만 확인합니다. 실제 도형 추출은 `recognize_problem.py --release`로 별도 확인합니다.

인프라 검사는 새 연결의 읽기 전용 `SELECT 1`과 `HeadBucket`으로 제한됩니다. 동시 작업 수의 두 배만큼 각 서비스를 호출하며 최대 4개를 동시에 실행합니다. 학생 DB 초기화, 사진 읽기·쓰기, 복습 정책 변경을 실행하지 않습니다.

[기존 규칙의 한계](README.md#기존-규칙의-한계) · [규칙 보완 후 재검사](README.md#규칙-보완-후-재검사) · [AI 튜터 평가](README.md#ai-튜터-평가)

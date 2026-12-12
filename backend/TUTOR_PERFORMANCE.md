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
- 수학 검증 범위를 벗어나 생성 모델이 필요한 사례는 오프라인 검사에서 실패로 남깁니다. 실제 문제 사진과 손글씨 정확도는 [사진과 확인된 텍스트의 짝 비교](experiments/compare_math_models.md)로 별도 평가합니다. 이 회귀 검사의 통과율을 전체 학생의 정답률로 해석할 수 없습니다.

## 2. 단계별 응답 시간과 모델 호출

학생 API 프로세스의 `DIDGO_PERF_LOG=1` 설정으로 계측 로그를 켭니다. 사용 중인 팀 로컬 실행기의 예입니다.

```bash
DIDGO_PERF_LOG=1 bash .venv/team-local-8091/run.sh api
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
| API 튜터 요청 | 예약, 튜터 실행, 저장, 최종 세션 조회 시간입니다. HTTP 응답의 `Server-Timing`에서도 볼 수 있습니다. `turn_wall_seconds`는 튜터 실행 구간입니다. 응답 전송과 화면 표시는 웹·앱에서 봅니다. |

`ms`에 단계별 표본 수와 P50·P95가 표시됩니다. P95는 관측값을 정렬해 누적 95%에 도달한 값입니다. 한 건의 요청에 포함된 서버·모델·화면 시간은 서로 겹칩니다. 각 구간의 P95를 합산하지 마세요. `total_ms_by_status`로 정상 처리와 재조회·실패의 대기 시간을 구분할 수 있습니다.

- `generation_calls`는 검토 재시도를 포함한 생성 시도입니다. Terra의 사전 토큰 계산은 별도 생성으로 세지 않습니다. `queue_rejections`는 서버가 과부하로 모델에 보내지 못한 요청입니다. 재사용한 결과와 자체 해설은 호출을 추가하지 않습니다.
- `reported_input_tokens`, `reported_output_tokens`는 공급자가 보고한 수치의 합입니다. `unreported_calls`가 양수이면 일부 사용량을 알 수 없습니다. 이때 완전한 합계인 `total_tokens`는 미확정으로 둡니다. 비용이나 추정 토큰은 계산하지 않습니다.
- `held_pct`는 결과가 있는 판정 중 보류 비율입니다. 정답·오답·부분 진행·AI 단독 검토를 구분합니다. 풀이 없이 제출한 개념 질문, 새 판정이 없는 중복 요청과 서버 오류는 분모에서 제외합니다. 실사용 기록만으로 불필요한 보류 여부를 알 수 없으므로 실제 풀이와 짝지어 검수합니다.

## 3. 로컬 Qwen 동시 요청 점검

```bash
PYTHONPATH=backend python -m experiments.probe_local_tutor --workers 1
PYTHONPATH=backend python -m experiments.probe_local_tutor --workers 2
PYTHONPATH=backend python -m experiments.probe_local_tutor --workers 4
```

각 명령은 기존 8091 로컬 서버의 `qwen3vl-4b-base-tutor`에 합성 질문 4개를 보냅니다. 외부 Terra 호출은 막혀 있습니다. 같은 기기에서 유휴 상태와 출력 토큰 수를 고려해 여러 차례 비교합니다. 이 표본으로 동시 접속 허용 인원을 정할 수 없습니다.

API 프로세스별 동시 생성 한도는 `DIDGO_TUTOR_MAX_INFLIGHT`와 `DIDGO_TERRA_MAX_INFLIGHT`로 각각 설정합니다. 기본은 각 2개이고 1~32 사이의 정수를 사용합니다. 서버 시작 시 설정하고 변경할 때는 API를 재시작합니다. 튜터용 한도는 모델 서버의 실제 병렬 슬롯 수와 별개입니다. 슬롯 대기는 최대 10초이며 대기 한도에 도달하면 검증 가능한 경우에만 자체 안내를 제공합니다. 그 외에는 입력을 유지하고 같은 요청을 재시도할 수 있습니다.

`model_queue`는 API 내부 슬롯 대기입니다. 공급자 내부 대기는 `model_request`에 포함됩니다. 첫 토큰 시간은 서버가 모델 호출을 시작하고 첫 표시 가능 텍스트를 받을 때까지이며 내부 슬롯 대기를 포함할 수 있습니다. 모델 요청과 검증을 기다리는 동안 학생 DB 쓰기 잠금을 잡지 않습니다.

# learning_evidence.v1 — 실제 서버 기록의 공통 읽기 모델

## 구현 범위

기존 DB 테이블/열, 저장된 과거 기록, 공개 API/웹/앱 응답 계약을 변경하지 않는다. 마이그레이션과 별도 이벤트 서버도 필요하지 않다. 기존 tutor_sessions/tutor_turns의 소유권 검사가 적용된 내부 snapshot을 읽어 표준 dict로 투영한다. 입력 원본을 수정하지 않고 모델 호출·현재 시각 생성·숙련도 추정을 하지 않는다.

- `backend/app/tutor/learning_evidence.py`: `build_learning_evidence`, `performance_from_evidence`.
- `backend/app/db/tutor_sessions.py`: 소유권을 검사한 읽기 함수 `learning_evidence(connection, session_id=..., owner_id=...)`.
- `backend/app/tutor/adaptive_linear.py`: 기존 `performance(session)`을 공통 근거 분류의 호환 래퍼로 유지한다. 다른 adaptive 모듈의 기존 import도 같은 기준을 사용한다.
- `backend/app/db/learning_paths.py`: 그래프를 실제 검증한 뒤 같은 evidence에서 수행과 확인된 오류 개념을 읽는다. 새 생성 문항의 기존 `learning_context.adaptive` JSON 안에 사용한 evidence를 기록한다. 기존 DB 문항 fallback과 보충/복습 전이 규칙은 유지한다.

별도의 LangGraph 노드나 Neo4j 서비스를 추가한 것은 아니다. 표준 근거를 받는 별도 KG HTTP API를 만든 것도 아니다.

## 서버에서 읽는 방법

```python
from app.db.tutor_sessions import learning_evidence

evidence = learning_evidence(
    connection,
    session_id=session_id,
    owner_id=authenticated_user_id,
)
```

owner_id는 로그인한 서버 사용자에서 가져와야 한다. 클라이언트가 보낸 evidence나 독립 성공 선언을 이 함수의 근거로 사용하지 않는다. 함수는 진단 정보가 포함된 실제 DB snapshot을 소유권 확인 후 읽으며, 다른 학생의 세션은 기존 LookupError로 거부한다. 일반 공개 snapshot에는 evidence/내부 adaptive 정보가 추가되지 않는다.

## 형식과 의미

| 필드 | 실제 원천 및 의미 |
| --- | --- |
| schema_version | 고정 계약 이름 `learning_evidence.v1` |
| event_id / event_ids | 저장된 완료 이벤트 ID. ID가 없는 레거시 입력에는 ID를 만들어내지 않는다. |
| identity | 서버에서 전달한 학생 내부 ID, 저장된 세션/제출 ID |
| problem | 입력 버전, 세션 revision, 저장된 catalog_item_id, 입력 방식, 기록된 geometry_subquestion |
| mapping | 저장된 유형/개념 또는 선택 시 검증한 그래프 매핑. 분류 후보를 확정 개념으로 자동 승격하지 않는다. |
| activity | 저장된 path/activity/mode. review_round는 해당 시도에 저장된 값만 사용한다. 없는 레거시 DB 문항은 null이며 다음 복습 차수로 대체하지 않는다. |
| validity | snapshot의 is_current/can_submit. 완료되어 can_submit=false인 것과 입력 버전이 오래되어 is_current=false인 것을 혼동하지 않는다. |
| verification | 마지막 완료 submit의 검증 결과/지원 여부/오류 줄/확인 불가 줄/버전/입력 fingerprint. 이후 hint가 있어도 제출의 검증 결과와 섞지 않는다. |
| history | 완료 이벤트/submit 요청 수, state.attempts 원값, 오류 요청 수, 검증기 지원 오류 수, 판단 불가 요청 수, 첫 submit 정오/완료 상태, 과거 오류 기록 |
| help | 완료된 hint/more_help/answer 요청 수, 서버가 만든 힌트 응답 수, 기존 state.hint_count, 기존 도움·정답 공개 기록 |
| outcome | 기록된 solved/independent_verified/learning_status와 공통 규칙으로 계산한 performance |
| focus_concept_ids | 기존의 좁은 검증 규칙으로 확인된 오류 개념만 포함. 유형에 연결된 모든 개념을 취약 개념으로 넣지 않는다. |
| active_solve_seconds | null. 생성/응답 시간 또는 접속 간격을 실제 풀이 시간으로 바꾸지 않는다. |

현재 hint_display_count는 항상 null이다. 서버의 힌트 응답과 실제 화면 표시·읽음 확인은 다르며, 현재 기록에 후자의 수신 확인이 없기 때문이다. answer_revealed도 기존 서버의 답 공개 기록이며 화면 읽음 추적을 추가한 것은 아니다.

submit_count는 완료된 submit 요청의 수이고 recorded_attempt_count는 실제 저장된 state.attempts다. 질문만 보낸 submit 등의 경우 둘이 다를 수 있으므로 하나로 덮어쓰지 않는다. recorded_hint_count와 hint_response_count도 합산하지 않는다. 이전 이벤트가 일부 없는 레거시 상태의 도움 기록을 지우지 않는다.

## 매핑과 오류 확실성

저장된 분류 후보만 있으면 mapping.status는 provisional이며 concept_ids를 추측해 채우지 않는다. 저장된 생성 메타데이터 또는 현재 profile/그래프 검사로 확인한 개념을 사용하면 confirmed로 표시하고 source를 함께 기록한다. recorded_is_provisional은 원래 분류 기록 그대로 남아 있으므로 그래프 확인 결과와 구분할 수 있다.

원본 세션의 범용 읽기 함수는 없는 개념 ID를 새 연결표로 소급하여 만들지 않는다. 다음 생성 선택 단계에서는 현재 검증한 그래프의 concept_ids를 별도로 보강한다. 문항별 override의 기존 적용 정책을 변경하지 않았다.

마지막 제출이 정답이어도 이전 오류는 history.errors에 남는다. 각 오류는 저장된 event/step ID, 오류 코드, 검증 지원/확인 불가 정보로 구분한다. 오류 원인 개념은 근거가 없으면 unknown이며 빈 concept_ids다. 현재 KG가 사용하던 negative_distribution_error 규칙의 확인 결과만 같은 방식으로 m1.s1.u03.c007에 연결한다. 다른 오류의 세부 개념 진단을 새로 추측하지 않는다.

## 공통 수행 분류

| 값 | 기준 |
| --- | --- |
| unknown | 완료 submit이 없거나, 검증 가능한 완료/반복 오류 근거가 없음 |
| answer_seen | submit 기록이 있고 서버의 정답 공개 기록이 있음 |
| assisted | 기존 도움 기록, 힌트 응답 또는 완료된 명시적 도움 요청 기록이 있음 |
| independent | solved이며 마지막 submit이 검증기 지원·정답·완료, 오류와 도움 이력이 없음 |
| self_corrected | 같은 완료 조건을 충족했지만 이전 incorrect 제출이 있었고 도움은 없음 |
| repeated_error | 아직 검증 완료하지 못했고 incorrect 제출이 2회 이상임 |

기존 보수적인 도움 요청 정책을 유지한다. 예를 들어 완료된 hint 요청이 확인 질문 응답으로 끝나 실제 힌트는 없더라도 performance는 assisted로 유지하며, DTO에는 요청과 실제 힌트 응답을 구분해 기록한다. 실패/진행 중 요청은 완료 이벤트로 세지 않는다.

여러 번 제출한 올바른 중간식은 오류나 도움으로 보지 않는다. performance의 independent는 정식 독립/복습 단계의 state.independent_verified와 동일한 필드가 아니다. 연습에서 도움 없이 완료한 성과도 performance에는 independent일 수 있으며 공식 단계 완료 값은 원본 그대로 별도 유지한다.

## 지식그래프 및 난이도 연결

다음 문제를 고를 때 다음 순서로 처리한다.

1. 기존 원본/이전 시도와 검증된 생성 profile을 읽는다.
2. 공통 evidence를 한 번 만든다. 현재 원본과 다른 보충 유형의 시도라면 실제 해당 시도의 type_code를 기록한다.
3. performance_from_evidence로 난이도 조절 입력 result를 얻는다.
4. 같은 evidence의 focus_concept_ids를 그래프의 도달 가능한 개념과 대조한다.
5. 기존 단원별 policy/generate를 호출한다. 검증·중복 방지·DB fallback은 그대로다.
6. 새 생성 문제의 기존 adaptive JSON에 evidence를 저장한다. 공개 응답에서는 기존 adaptive 숨김 처리가 그대로 적용된다.

evidence에 현재 시각을 넣지 않으므로 같은 상태의 미리보기와 실제 생성이 불필요하게 달라지지 않는다. 저장하는 DTO에는 원본 풀이 텍스트, 정답/해설, 전체 snapshot/response를 넣지 않아 중첩 누적과 비공개 데이터 노출을 피한다. 과거 생성 문제에 이 필드가 없더라도 실제 저장된 세션/이벤트에서 읽을 수 있다.

새로운 숙련도 모델, 자동 힌트, 복습 횟수 연장, 난이도 정책 변경은 포함하지 않았다. 기존 1·3·7일/3회 종료 규칙을 유지한다.

## 검증 방법

임시 SQLite DB에서 다음을 검사한다.

- 공통 분류와 모든 adaptive 모듈의 호환 함수가 같은 결과를 반환하는지.
- 맞는 중간식 여러 번 제출, 직접 수정, 명시적 도움, 정답 공개, 검증 불가/미완료, 레거시 도움 기록.
- 요청/응답/화면 표시 정보 분리, 없는 시간·개념·이벤트 ID를 만들지 않는지.
- 마지막 정답과 과거 오류 구분, 확인된 오류 규칙만 KG focus에 사용하는지.
- 소유권 검사, 반복 읽기 시 테이블/스키마 불변, 공개 응답 비노출.
- 같은 request_id 재전송 시 이벤트와 도움 수가 늘지 않는지.
- 일차방정식·부등식·연립방정식·일차함수의 생성 및 도움 사용 복습 3회 종료.

실제 사용자 DB를 수정하거나 실행 중인 API를 재빌드하지 않는다.

검증 결과: 신규 근거/DB 통합 검사 29개와 기존 adaptive_linear·자동 힌트 방지 검사 31개, 총 60개가 분할 실행으로 통과했다. 실제 운영 DB가 아닌 임시 DB에서 확인했고 전체 백엔드 테스트 모음을 실행한 것은 아니다. `git diff --check`도 통과했다.

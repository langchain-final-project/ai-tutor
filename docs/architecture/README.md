# 딛고의 데이터 관계와 학습 흐름

[전체 시스템](../../README.md#architecture) · [문제은행](DATABASE.md) · [학생 DB](neon-student-storage.md) · [사진 저장](student-photo-r2.md)

## 학생이 확인한 문제를 기준으로 풀이 보존

한 학생이 같은 사진을 다시 읽거나 관리자가 문제를 교정해도 과거 풀이가 참조한 조건은 그대로 남아야 합니다. 학생이 확인한 문제의 버전과 그때 시작한 튜터 세션을 연결해 이전 문제와 새 교정본을 구분합니다.

```mermaid
erDiagram
    users ||--o{ auth_sessions : "로그인"
    users ||--o{ problem_submissions : "문제 등록"
    uploaded_problems o|--o| problem_submissions : "사진 첨부"
    problem_submissions ||--o{ problem_input_versions : "입력 수정"
    problem_input_versions ||--o{ tutor_sessions : "확정 버전으로 시작"
    tutor_sessions ||--o{ tutor_turns : "요청과 응답"
    tutor_sessions ||--o| learning_paths : "후속 학습 생성"
    learning_paths ||--o{ learning_activities : "연습과 복습 배정"
```

그림은 업무상 연결을 나타냅니다. `owner_id`로 조회하는 논리적 관계도 포함하며 모든 선이 DB 외래 키를 뜻하지는 않습니다.

| 학생이 하는 일 | 저장하는 정보 | 결정 기준 |
| --- | --- | --- |
| 촬영한 문제 확인 | 원본 사진과 `problem_input_versions` | 원본과 학생이 확정한 내용을 구분 |
| 풀이 제출 및 힌트 요청 | `tutor_sessions`, `tutor_turns` | 입력 버전과 요청 ID로 재시도 구분 |
| 유사 문제 풀이 | `learning_paths`, `learning_activities` | 도움 사용 여부와 검증한 풀이 근거로 다음 단계 선택 |

[PostgreSQL 스키마](../../backend/migrations/student_postgres.sql) · [인증 테이블](../../backend/app/db/auth.py) · [세션 저장](../../backend/app/db/tutor_sessions.py)

## 레벨테스트와 보충 학습

```mermaid
erDiagram
    users ||--o| level_test_progress : "현재 진도"
    users ||--o{ level_test_rounds : "응시"
    level_test_rounds ||--o{ level_test_round_requests : "중복 요청 연결"
    level_test_rounds ||--o| diagnostic_assessments : "제출 결과로 진단"
    level_test_rounds {
        string id PK
        string owner_id
        string state
        string snapshot_json
    }
    diagnostic_assessments {
        string id PK
        string owner_id
        int revision
        string state_json
    }
```

- **회차 고정** · 출제한 문제, 답안과 문항별 버전을 `snapshot_json`에 보관합니다. 학생마다 진행 중인 회차는 하나만 허용합니다.
- **결과 연결** · 레벨테스트에서 만든 진단은 회차 ID를 진단 ID로 사용합니다. 같은 트랜잭션에서 결과와 진단 근거를 저장합니다. 다른 경로의 독립 진단은 그림에서 생략했습니다.
- **보충 추천** · 판독 보류는 취약 유형 통계에서 제외합니다. 오답과 미응답은 유형별로 모아 개념 및 생성 가능한 연습 문제에 연결합니다.

[회차 저장](../../backend/app/db/level_tests.py) · [진단 기록](../../backend/app/db/diagnostics.py) · [두 기기에서 같은 문항을 수정한 예시](../features/LEVEL_TEST.md#두-기기에서-같은-문항을-수정할-때)

## 다음 문제를 고르는 기준

```mermaid
flowchart TB
    S["풀이 제출"] --> C{"확인한 결과"}
    C -->|판독 보류| R["학생이 입력 재확인"]
    C -->|첫 오류| H["해당 줄에 힌트"]
    R --> S
    H --> S
    C -->|원본 문제 완료| P["유사 문제 연습"]
    P --> I["새 문제 독립 풀이"]
    I -->|도움 없이 완료| D["첫 복습 예약"]
    I -->|도움을 받아 완료| A["도움 이력 기록"]
    A --> D
    D --> F["직전 단계 완료 후<br/>1일 → 3일 → 7일 간격"]
```

일반 연습에서 독립 풀이로 넘어가는 대표 경로입니다. 도움 없이 검증을 마친 경우에만 독립 성공으로 집계합니다. 각 복습 간격은 직전 단계의 완료 시점부터 계산합니다. 레벨테스트 보충 학습은 별도의 진단 진도로 관리합니다. [복습 정책](../setup/REVIEW_POLICY.md)에서 기존 기록과 정책 버전을 확인할 수 있습니다.

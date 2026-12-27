# 후속 학습과 복습 일정

[현재 정책](../../backend/app/tutor/learning_catalog.py)은 `didgo-learning-cycle-v24`입니다. [학습 경로](../../backend/app/db/learning_paths.py)가 활동 전환, 완료 기록, 다음 복습일을 관리합니다.

## 학생 흐름

| 완료한 활동 | 다음 활동 |
| --- | --- |
| 질문한 원본 문제 | 비슷한 새 문제로 연습(`practice`) |
| 연습 | 새 문제로 독립 풀이(`independent`) |
| 독립 풀이 | 완료 1일 뒤 1차 복습 |
| 1차 복습 | 완료 3일 뒤 2차 복습 |
| 2차 복습 | 완료 7일 뒤 3차 복습 |
| 3차 복습 | 해당 경로의 복습 종료 |

서버는 직전 활동의 실제 완료 시각에 UTC 기준으로 간격을 더하고 화면은 현지 시각으로 표시합니다. 원본 문제만 완료하면 복습을 예약하지 않습니다. 답·해설 열람, 오답, 판정 보류, 학생의 튜터링 종료는 풀이 완료에 포함하지 않습니다.

## 도움과 완료는 별도 기록

독립 풀이와 복습에서도 학생이 힌트를 요청할 수 있습니다. **도움을 받아도 풀이 검증을 완료하면 다음 일정으로 진행합니다.** 도움을 받은 풀이는 독립 성공에서 제외합니다. 복습을 한 회 마치면 도움 여부와 관계없이 `review_count`가 1 증가합니다. 독립 풀이 단계를 마친 시점에는 첫 복습만 예약합니다.

| 활동 | 도움 없이 검증 완료 | 도움을 받아 검증 완료 |
| --- | --- | --- |
| 독립 풀이 | `independent_pass` | `independent_assisted_complete` |
| 복습 | `review_pass` | `review_assisted_complete` |
| `independent_verified` | `true` | `false` |

도움·제출·검산 근거는 `learning_evidence.v1`에 남깁니다. 새 문항은 유형별 생성 규칙을 적용하고 생성에 실패하면 검수한 문항에서 선택합니다. 진단평가의 정오답과 유형별 연속 정답에 따른 진도는 별도로 관리합니다.

## 구현 위치

- [학습 API](../../backend/app/learning_api.py)는 `learning_paths.advance`로 다음 활동을 요청합니다. [앱 복습](../../backend/app/db/mobile_reviews.py)도 같은 경로의 일정과 완료 상태를 읽습니다.
- [도움 이력](../../backend/app/db/help_reviews.py)은 근거를 저장합니다. [이전 복습 진입점](../../backend/app/tutor/help_review_open.py)은 공통 학습 경로에 연결됩니다. [도움 분류](../../backend/app/tutor/review_planner.py)가 별도로 복습을 예약하지 않습니다.
- [웹 학습 패널](../../frontend/src/LearningPathPanel.tsx)과 [앱 질문 화면](../../mobile/src/screens/QuestionScreen.tsx)은 도움을 받아 검증을 마친 활동도 완료로 표시합니다.
- [학생 API](../../backend/app/submission_api.py)는 시작할 때 정책별 경로 수와 전환 대기 건수를 확인합니다. [전환 도구](../../backend/migrations/review_policy.py)는 운영자가 명시한 학생 DB만 처리합니다.

## 기존 DB 전환

서버를 다시 시작하거나 복습 화면을 열어도 정책은 자동으로 바뀌지 않습니다. `didgo-learning-cycle-v23`과 `help-review-1-3-7-v1`에 속한 경로는 조회할 수 있지만, 전환할 때까지 해당 경로의 다음 활동과 제출을 보류합니다. 대기 건수는 서버 로그에서 확인합니다. 알 수 없는 버전이나 상위 버전이 있으면 API 기동과 전환을 중단하고 해당 DB와 호환되는 서버 버전을 확인합니다.

기본 전환은 답안, 힌트, 이벤트, 활동 행과 복습 완료 횟수를 보존합니다. 이전 도움 정책의 예정일과 계획은 원본 세션의 `review_policy_migration`에 보관합니다.

| 기존 상태 | 전환 결과 |
| --- | --- |
| 원본 완료만으로 예약 | 예정일 해제 후 비슷한 문제부터 시작 |
| 이전 복습 진행 중 | 현재 시도 보존 후 완료 시 생략했던 연습·독립 활동 진행 |
| 이전 그림 문제의 AI 검토 완료 | `review_tutoring_complete`로 구분하고 수학 검산·독립 성공 집계에서 제외 |
| 복습 일부 완료 | 횟수를 유지하고 남은 차수만 진행 |
| 3차 복습까지 완료 | 종료 상태 유지 |
| 독립 활동을 도움과 함께 완료했으나 보충 단계로 이동 | 실제 완료 기록을 복구하고 당시 완료 시각으로 일정 계산 |

이미 전환한 경로는 다시 실행해도 개정 번호와 일정이 유지됩니다.

## 사전 검사와 복구 절차

API 가상환경을 활성화하고 저장소 루트에서 `cd backend`로 이동합니다. 아래 두 명령 중 대상에 맞는 하나만 선택합니다. SQLite 예시는 호스트의 기존 학생 DB 파일입니다. `--neon`은 현재 프로세스의 `NEON_DATABASE_URL`만 읽습니다. 비밀 값을 명령행 인수나 로그에 남기지 않습니다.

```bash
# 로컬 SQLite 파일의 버전과 대기 건수 조회
python -B -m migrations.review_policy --sqlite ../data/local/solution-flow.sqlite3
```

```bash
# Neon 학생 DB의 버전과 대기 건수 조회
python -B -m migrations.review_policy --neon
```

기본 동작은 읽기 전용입니다. `before`는 버전별 경로 수, `pending_before`는 전환 대상 수입니다. 대기 건수가 0이면 적용할 변경이 없습니다.

1. 공유 DB 적용 전에 격리된 복제본에서 전환과 복원을 모두 검증합니다. SQLite는 백업 API로 일관된 사본을 만듭니다. Neon은 복구 시점과 별도 검증용 브랜치를 확인합니다.
2. 이전 API와 새 API의 쓰기를 일시 중지합니다. 최신 복구 시점을 기록하고 대상, 경로 수, 진행 중인 활동, 완료 횟수, 예정일을 재확인합니다.
3. 검증한 대상에 한해 점검 명령 끝에 `--apply didgo-learning-cycle-v24`를 붙입니다. 한 트랜잭션에서 경로를 전환하고 건수가 맞지 않거나 오류가 나면 전부 되돌립니다.
4. `changed`가 점검한 건수와 일치하는지 확인합니다. 읽기 전용으로 다시 조회해 `pending_before`가 0인지 확인합니다. 진행 중인 활동 재개와 복습 일정까지 확인한 뒤 쓰기를 재개합니다.
5. 복원이 필요하면 쓰기를 중단한 상태에서 백업을 별도 DB로 복구합니다. 경로, 세션, 제출 기록과 복구 시점 이후의 변경분을 대조한 뒤 호환되는 API를 연결합니다. 운영 DB에 사본을 직접 덮어쓰거나 정책 버전만 낮추면 제출 기록과 일정이 어긋날 수 있습니다.

아래 검사는 `backend` 폴더에서 임시 SQLite를 사용해 백업, 오류 시 롤백, 복원, 재적용, 버전 혼재와 예약 재등록을 확인합니다. 공유 Neon의 복구는 별도 검증이 필요합니다.

```bash
python -B -m pytest -q tests/test_review_policy_restore.py tests/test_help_reviews.py tests/test_scheduled_geometry_reviews.py
```

## 기존 예정일을 유지하는 복습 재등록

검증 문항이 부족했던 유형을 보완한 뒤 기존 예약을 유지해야 한다면 운영자가 계정과 경로 번호를 지정해 `learning_paths.adopt_scheduled_reviews`를 호출합니다. 아직 시작하지 않은 예약에 한해 예정일과 완료 횟수를 그대로 유지합니다. 경로별 원본이 현재 버전이고 새 문항이 실제로 선택되는지 먼저 검사하며 이전 정책·일정·계획은 원본 상태의 `scheduled_review_enrollment`에 보관합니다.

이 등록은 기본 정책 전환 명령과 별도로 실행합니다. 과거 독립 활동, 정답, 완료 기록을 생성하지 않습니다. 학생이 새 복습 문항을 풀어 검증을 완료해야 횟수를 늘리고 다음 간격을 적용합니다.

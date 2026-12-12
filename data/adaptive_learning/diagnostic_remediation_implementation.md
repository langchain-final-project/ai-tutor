# 진단평가 보충 학습 연결

진단평가 문항 구성·출제·시험 화면·최초 채점은 다른 담당자의 영역이며 이번 구현에 포함하지 않는다.
등록된 서버 채점 결과를 받아 오답 유형의 보충 학습만 제공한다. 질문하기와 1~3차 복습의 규칙·테이블은 변경하지 않는다.

## 실행 준비

현재 학생 DB에 **새 diagnostic_assessments 테이블과 인덱스만 추가**한다. 기존 자료를 지우거나 덮어쓰지 않는다.
SQLite와 PostgreSQL의 기존 student_store 연결을 공용으로 사용한다. 실제 PostgreSQL 서버 실행 검사는 별도로 필요하다.
이 작업에서는 실제 사용자 DB 마이그레이션 및 Docker 재시작은 실행하지 않았다.

기존에 쓰던 Compose 설정과 같은 설정으로 실행:

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.solution-flow.yaml exec api python -m migrations.diagnostic_learning
```

환경의 NEON_DATABASE_URL / DIDGO_DATABASE / PostgreSQL DATABASE_URL을 기존 학생 서버와 같은 우선순위로 사용한다.
설정이 없으면 student_api와 같은 data/local/solution-flow.sqlite3을 사용한다. DB 파일을 새로 생성하지 않는다.
웹과 앱을 실행하면 ‘진단 보충’ 메뉴가 보인다. 실제 진단 결과가 등록되기 전에는 빈 상태가 정상이다.
처음 로그인할 때 시험을 강제로 시작하거나 임의 시험지를 만들지 않는다.

## 진단평가 담당자가 연결할 서버 함수

학생이 보내는 correct 값을 받는 공개 API는 제공하지 않는다. 반드시 **서버에서 채점한 결과**로 아래 함수를 호출한다.
assessment_id는 최초 등록 때 생성한 UUID를 재사용한다. 재시도 시 같은 결과면 기존 진행 상태를 그대로 반환한다.
다른 결과를 같은 ID로 덮어쓰지 않는다. 서버 채점이 수정되면 새로운 결과 ID와 별도 보충 이력을 만든다.

```python
from app.db.solution_records import solution_connection
from app.db.diagnostics import register_results

# owner_id: 인증된 학생 내부 ID
# assessment_id: 진단평가 결과의 안정적인 UUID
# results: 서버 채점 완료 자료에서 구성. 클라이언트 선언을 그대로 전달하지 않기.
with solution_connection(student_database, write=True) as connection:
    progress = register_results(
        connection,
        owner_id=owner_id,
        assessment_id=assessment_id,
        grade=1,
        semester=1,
        results=[
            {
                'item': {
                    'id': 'diagnostic-question-001',
                    'type_code': '7103047',
                    'type_name': '일차방정식의 풀이',
                    'unit': [1, 1, '03'],
                    'target_text': '2x+3=17',
                    'question_text': '다음 일차방정식을 풀어보세요.\n2x+3=17',
                    # 필요한 경우 검수된 geometry_image 자료 추가
                },
                'correct': False,
            },
        ],
    )
```

진단 문항이 문제은행 문항이면 해당 검수 문항의 메타데이터를 재사용할 수 있다.
별도 시험 문항이어도 기존 유형 코드·실제 학기·검증기가 읽을 수 있는 target_text가 필요하다.
모르는 유형을 모델로 추정하거나 학생이 틀린 풀이 단계를 만들어내지 않는다.
같은 유형을 여러 번 틀려도 유형별 보충 상태는 하나만 만든다.
자동 답 채점 미지원 유형은 unsupported_types에 남기며, 완료로 위장하지 않는다.
‘모두 정답’일 때는 보충 문제를 만들지 않는다.
진단평가 저장소가 아직 확정되지 않아 담당 서버의 최초 채점 완료 지점에 이 함수를 호출하는 최종 연결은 남아 있다.

## 보충 학습 규칙

- 오답 유형마다 level=1, streak=0으로 시작한다.
- 제출은 출제한 문제에 대해 한 번만 채점한다. 임의 유형이나 정오답을 클라이언트가 보내지 못한다.
- 정답: streak += 1, level 한 단계 상승. 오답: streak=0, level 한 단계 하락. 최저 1.
- 목표 단계는 1부터 시작하며 정답마다 한 단계 높인다. 생성 틀의 기존 profile 상승 규칙으로 기준 문제에서부터 단계별 profile을 다시 계산한다. 실제 출제 조건의 상한은 해당 생성 틀의 기존 정책을 따른다.
- 따라서 오답으로 내려갈 때 직전 숫자를 그대로 키우지 않고 원래 기준의 낮은 profile로 돌아간다.
- 기존 유형에서 더 높일 조건이 없으면 실제 effective_level은 유지한다. 단계 숫자를 실제보다 높게 표시하지 않는다.
- 서로 다른 새 문제 3개 연속 정답이면 해당 유형 completed=True. 완료 유형은 다시 출제하지 않는다.
- 여러 유형은 풀이한 문항 수가 적은 유형부터 순환한다. 각 유형의 streak와 level은 독립적이다.
- 힌트·풀이 줄·풀이 검증 독립성은 이 탭에서 사용하지 않는다. 기존 튜터의 도움 사용 정책은 그대로다.
- 새 문항 중복은 문제 키와 같은 진단/보충 이력의 문항으로 배제한다. 진단 문제 자체도 제외한다.

## 공통 지식그래프·문제 생성 재사용

기존 adaptive 모듈의 load_graph로 유형-개념-템플릿 연결을 검증한 후 profile/policy/generate를 사용한다.
기존 튜터의 performance나 review 정책을 수정하지 않고 별도의 답 채점 결과로 목표 단계를 결정한다.
생성 실패·미지원은 CatalogSelection의 같은 유형의 새 검수 DB 문항으로 대체한다. 중1-2는 기존처럼 DB 문항만 사용한다.
문제은행의 검수된 수학 본문을 사용하며 임의 숫자 교체나 LLM 출제는 하지 않는다.

DB 문항에는 현재 보정된 난이도 등급이 없다. 따라서 requested_level은 보존하되
**effective_level=null, basis=same_type_bank_unrated**로 표시한다.
이 경우 같은 유형의 새 문제 연속 정답은 기록할 수 있으나 실제 난이도 상승이 보장됐다고 주장하지 않는다.
정확한 DB 등급별 대체를 하려면 담당자가 검수한 유형별 문항 난이도 정보가 추가로 필요하다.
새 문항이 모두 소진되면 기록을 보존하고 보류한다. 이전 문제를 재사용해 연속 정답을 채우지 않는다.

## learning_evidence.v1

완료된 보충 답 제출을 events에 저장하고 기존 공통 builder의 envelope를 사용한다.
추가 필드는 evaluation_kind=answer_only, assessment(id,item_id,mode), answer_check(judgement,version)다.
답만 맞혔다고 독립 풀이 검증 성공으로 취급하지 않는다.
기존 outcome.performance=unknown, independent_verified=null을 유지하고, 이 탭만 answer_check를 읽어 다음 단계를 결정한다.
풀이 시간·실제 힌트 화면 표시 횟수 등 측정하지 않은 정보는 null이다.
서버 채점 결과·정답·생성 profile·학습 근거는 공개 스냅샷에서 제외한다. 화면에는 현재 문제와 진행 상태만 전달한다.

## API / 화면

- GET /diagnostics: 본인 보충 기록 목록
- GET /diagnostics/{id}: 본인 현재 진행 상태
- POST /diagnostics/{id}/next: expected_revision으로 다음 새 문항 발급
- POST /diagnostics/{id}/answers: request_id,item_id,expected_revision,answer로 답 제출
- GET /diagnostics/{id}/image: 본인의 현재 문항 원본 그림, private/no-store

학생이 진단 정오답을 위조해서 등록하는 POST /diagnostics는 없다.
웹 메뉴 진입은 #diagnostic, 앱은 하단 ‘진단 보충’이다. 목록·유형별 연속 정답·답 입력·다음 문제·보류/완료 상태가 있다.
앱과 웹 모두 서버의 같은 저장 상태를 사용한다. 재접속하면 기록을 이어서 열 수 있다.
응답을 못 받았을 때 같은 request_id로 재전송한다. 다른 답으로 동일 ID를 재사용하면 409다.
현재 문항/버전이 바뀌었으면 409 후 기록 새로고침으로 복구한다. 중복 요청은 streak를 증가시키지 않는다.

## 검증 범위

임시 SQLite에서 등록·소유권·API·답 채점·정책·중복 전송·유형별 상태·중복 문항 배제·소진·지원 불가를 검사한다.
기존 일차방정식·일차부등식·연립방정식·일차함수 생성 틀을 실제 호출하여 정답도 기존 검증기로 확인한다.
기존 learning_evidence·adaptive_linear·자동 힌트 방지 회귀 검사도 실행한다.
웹 빌드, 모바일 타입 검사와 lint를 실행한다. 실제 Android 에뮬레이터·PostgreSQL·팀 진단 서버와의 종단간 검사는 아직 실행하지 않았다.

검사 결과: 신규 보충 학습 검사 23개와 기존 공통 근거·일차방정식·자동 힌트 방지 검사 60개, 총 83개가 통과했다. 웹 프로덕션 빌드, 앱 TypeScript 검사와 lint, git diff --check도 통과했다.

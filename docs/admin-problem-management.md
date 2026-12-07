# 관리자 문제은행 관리

팀 API 명세 Google 시트(2026-12-03 확인)의 41·43·44행을 기준으로 구현한다.

- `/admin#problems`: 문제은행 검색·목록·상세. 본문·선택지, LaTeX 수식, 정답, 해설 수정은 상세에서만 제공한다.
- `/admin#problem-types`: 같은 문제은행을 검색하고 문항별 유형·난이도를 변경한다. 내용 수정은 상세 화면으로 연결한다.
- 추가·삭제, 전역 유형 이름 변경, 튜터 알고리즘 및 검색 캐시 변경은 이번 범위에 포함하지 않는다.

## API

모든 경로는 기존 관리자 세션 쿠키를 검사한다. 미로그인은 401, 일반 회원은 403이다.

| 메서드 | 경로 | 동작 |
| --- | --- | --- |
| GET | `/admin/problems` | `q`, `unit_id`, `topic_code`, `difficulty`, `cursor` 필터. `items`, `total`, `next_cursor` 반환 |
| GET | `/admin/problems/options` | 실제 DB의 단원·유형과 기존 DB 난이도 구분 반환 |
| GET | `/admin/problems/{problem_id}` | 문제 상세, `version`, `content_token`, `editable` 반환 |
| PATCH | `/admin/problems/{problem_id}` | `version`과 변경 필드만 전송. 최신 상세 반환 |

`difficulty`는 명세의 `low / medium / high`를 기존 DB의 `1 / 2 / 3`에 대응한다. `unit_id`는 기존 복합키를 `학년:학기:단원코드`로 표현한다. 유형은 해당 단원에 실제 등록된 `topic_code` 중에서 선택한다. 단원 자체 변경과 새로운 유형 등록은 제공하지 않는다.

수정 가능 필드는 `question_text`, `equation`, `answer`, `answer_text`, `topic_code`, `difficulty`다. 수식과 정답의 `null`은 해당 필드 지우기를 뜻한다. `content_token`을 보내면 관리자 API 밖에서 발생한 변경도 감지한다. 프런트는 항상 이 값을 함께 전송한다.

목록은 문제 ID 오름차순이며 `ADMIN_PAGE_SIZE` 설정을 따른다. 커서는 검색 조건에 묶인다. 409는 최신 내용을 다시 불러온 뒤 수정하며, 422는 입력 또는 필터 오류, 503은 DB 연결·쓰기 권한 오류다.

## 저장과 보호

학생 API와 동일한 문제은행 선택 규칙을 사용한다. Neon 사용 시 `NEON_DATABASE_URL`의 `public.questions/units/topics`, 로컬에서는 `DIDGO_TYPE_BANK_DATABASE` 또는 기존 기본 문제은행을 사용한다. 읽기 전용 연결을 수정하지 않고 관리자 쓰기 경로를 별도로 둔다.

첫 번째 유효한 변경을 저장하는 트랜잭션에서 `public.admin_problem_changes`(SQLite는 기본 스키마)를 생성한다. 조회나 API 시작만으로 문제은행 파일·테이블을 변경하지 않는다. DB 계정에는 문항 UPDATE와 이력 테이블 생성·조회·INSERT 권한이 필요하다. 읽기 전용 문제은행 파일/계정에서는 조회할 수 있지만 저장은 503으로 안내한다. 기존 배포가 SQLite 문제은행을 읽기 전용으로 마운트한다면 Neon 실행 설정을 사용하거나 별도의 쓰기 가능한 문제은행 사본이 필요하다.

수정 전·후 원문, 수정자 ID, 시각, 버전을 같은 트랜잭션에 저장한다. 실패하면 문항·버전·이력을 함께 되돌린다. SQLite 쓰기 잠금, PostgreSQL의 별도 문제은행 쓰기 잠금으로 같은 버전의 두 저장 중 하나만 성공한다. 학생 풀이·튜터 세션·OCR 입력 버전은 수정하지 않는다.

본문·수식·정답·해설 변경 시 기존 `review_status`를 `source_imported`(검수 필요)로 바꾼다. 관리자 저장은 수학적 정답 검증이나 추천 검수 통과를 뜻하지 않는다. 기존 튜터의 검수 목록·본문 해시 검사는 유지한다. OCR 공통 평가용 `benchmark_items` 문항은 원본 비교를 위해 조회만 제공한다.

사용자 요청에 따라 팀원의 튜터 유형 검색 캐시는 이번에 변경하지 않았다. PostgreSQL 문제은행의 유형·본문 변경을 실행 중인 튜터에도 읽히게 하려면 백엔드를 재시작해야 한다. 기존 풀이 재개는 저장된 내용을 유지한다. 추천용 검수 목록은 별도 재검수가 필요할 수 있다.

## 검증

`backend/tests/test_admin_problems.py`는 실제 관리자·학생 쿠키로 검색·페이지 이동, 권한, 검증 실패, 변경 이력, 버전 충돌, 외부 변경 감지, 평가 문항 보호 및 학생 저장소 불변을 검사한다. 운영 Neon 데이터를 테스트용으로 수정하지 않는다.

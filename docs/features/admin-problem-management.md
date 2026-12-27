# 관리자 문제은행 관리

[문제은행 선택 및 편집용 사본 준비](../architecture/DATABASE.md) · [관리자 화면](../../frontend/src/AdminProblemManagement.tsx) · [API 정의](../../backend/app/admin_problem_api.py)

관리자는 `/admin#problems`에서 문항을 검색하고 상세 화면에서 본문·선택지, 수식, 정답, 해설을 편집합니다. `/admin#problem-types`에서는 문항별 유형과 난이도를 변경합니다. 문항 추가·삭제, 단원 이동과 공통 유형 이름 변경은 지원하지 않습니다.

## 검색과 수정

모든 요청에 관리자 세션 쿠키가 필요합니다. 로그인하지 않으면 401, 일반 회원이면 403을 반환합니다.

| 요청 | 입력과 결과 |
| --- | --- |
| `GET /admin/problems` | `q`, `unit_id`, `topic_code`, `difficulty`, `cursor`로 조회하고 `items`, `total`, `next_cursor` 반환 |
| `GET /admin/problems/options` | 현재 문제은행에 등록된 단원·유형과 난이도 목록 |
| `GET /admin/problems/{problem_id}` | 문항 상세, `version`, `content_token`, `editable` |
| `PATCH /admin/problems/{problem_id}` | 버전과 변경 필드를 받아 최신 상세 반환 |

목록은 문제 ID 오름차순이며 `ADMIN_PAGE_SIZE`의 기본값은 25입니다. 검색 조건을 바꾸면 커서를 비우고 첫 페이지부터 다시 조회합니다. 단원은 `학년:학기:단원코드` 형식으로 지정하며 난이도 `low`, `medium`, `high`는 각각 DB의 `1`, `2`, `3`에 대응합니다.

수정할 때 `version`과 함께 `question_text`, `equation`, `answer`, `answer_text`, `topic_code`, `difficulty` 중 변경할 필드를 보냅니다. `equation`과 `answer`는 `null`로 지울 수 있습니다. 유형은 같은 단원의 기존 문항에 등록된 값 중에서 선택합니다.

[웹 클라이언트](../../frontend/src/adminProblemApi.ts)는 `content_token`도 전송합니다. 관리 API 외부에서 문항을 수정해 버전 번호가 그대로인 경우에도 조회 시점과의 차이를 감지합니다.

## 충돌과 원본 보호

- **409** — 버전이나 내용이 달라지면 최신 문항을 다시 불러와 수정합니다. 공통 OCR 평가 문항과 배포용 SQLite 원본에 대한 쓰기도 거부합니다. 원본 파일 보호와 `editable`로 표시하는 평가 문항 보호는 별도 검사입니다.
- **422** — 빈 본문, 다른 단원의 유형, 검색 조건과 맞지 않는 커서 등 요청 내용을 확인합니다.
- **503** — DB 연결과 쓰기 권한을 확인합니다. 문항 수정에는 `UPDATE`, 변경 이력에는 테이블 생성·조회·삽입 권한이 필요합니다.

[저장 처리](../../backend/app/db/admin_problems.py)는 SQLite의 `BEGIN IMMEDIATE` 또는 PostgreSQL의 트랜잭션 단위 잠금으로 동시 수정을 제어합니다. 첫 실제 변경 때 `admin_problem_changes` 테이블을 준비하고, 문항 수정과 함께 변경 전후 원문·수정자·시각·버전을 저장합니다. 실패하면 같은 트랜잭션에서 모두 되돌립니다. 기존 학생 풀이, 튜터 세션과 OCR 입력은 보존합니다.

## 변경이 반영되는 시점

본문·수식·정답·해설을 바꾸면 `review_status`가 `source_imported`로 돌아갑니다. 추천에 사용하려면 검수 목록과 본문 해시를 다시 확인해야 합니다.

[유형 검색기](../../backend/app/tutor/unit_type_matcher.py)는 다음 조회에서 PostgreSQL의 관리자 변경 이력 건수 또는 SQLite의 파일 수정 시각과 크기를 확인합니다. 값이 달라지면 캐시를 갱신하므로 **관리 API로 문항을 저장한 뒤 서버를 재시작할 필요가 없습니다.** 문제은행 연결 설정을 바꾸는 경우에는 API를 다시 시작합니다.

## 검증

저장소 루트에서 [관리자 문항 테스트](../../backend/tests/test_admin_problems.py)를 실행합니다. 권한, 검색과 페이지 이동, 동시 수정, 관리자 API 외부 변경, 평가 문항 보호와 학생 기록 보존을 검사합니다. PostgreSQL 검사는 별도의 빈 테스트 DB를 사용합니다.

```bash
python -m pytest -q backend/tests/test_admin_problems.py
```

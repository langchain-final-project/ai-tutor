# 관리자 OCR 검토

팀 [API 명세 Google 시트](https://docs.google.com/spreadsheets/d/151XbcSvQU5tmi1qFDCJnv_ScrpgUBJ1o5jjazsUXFRQ/edit)의 `API 명세` 46~47행에 제안된 목록·상세 경로를 기준으로 구현했다. 2026-12-02 확인 기준이다. 공유 시트 자체는 변경하지 않았다.

## 이번 구현 범위

- `/admin#ocr-failures`에서 사진 문제 목록과 상세 비교 제공.
- 목록은 제출 시각과 ID를 기준으로 최근순·오래된순 정렬. 기본 `ADMIN_PAGE_SIZE`는 기존 관리자 기능과 같은 25이며 환경변수로 조절.
- 현재 회원 이름의 부분 검색, 제출 시작일·종료일 검색을 수정 여부와 결합할 수 있다. 날짜는 한국 시간 기준이며 종료일 전체를 포함한다. 회원 정보가 없어진 기록은 유지하되 이름은 ‘회원 정보 없음’으로 표시한다.
- OCR 버전 1의 원문과 현재 최신 입력을 비교. OCR 재시도 중 가장 먼저 나온 결과가 아니라 학생에게 실제 제시한 원문이 기준이다.
- `is_modified`는 현재 텍스트 차이, `has_student_edit`는 학생 수정 버전 이력 유무다. 수정 후 원문으로 되돌린 문제는 각각 false / true다.
- 입력이나 OCR 원문이 없으면 `is_modified=null`. 전체 목록에서 ‘비교 준비 중’으로 표시하고 수정 있음·없음 필터에는 넣지 않는다.
- 학생 확인 전 입력도 조회할 수 있지만 화면에 ‘학생 확인 전’으로 구분한다. `confirmed_equation`이라는 명세 필드명을 유지하며, 실제 학생 확인 여부는 `confirmed_at`으로 판단한다. 두 텍스트 필드는 수식뿐 아니라 저장된 문제 본문 전체를 반환한다.
- 비교는 원문을 보존하는 텍스트 기준이며 LaTeX를 실행하거나 HTML로 해석하지 않는다. 큰 변경은 계산량을 제한하기 위해 연속 구간 단위로 강조할 수 있다.
- 학생 수정본은 비교 전용으로 유지한다. 별도 ‘AI 인식 결과 수정’에서 OCR 전체 항목을 편집·저장·취소한다. 편집 시작점은 AI 원문 또는 기존 관리자 교정본이며 학생 수정본을 자동으로 가져오지 않는다.
- 관리자 수정본은 `admin_ocr_corrections`에 저장자·시각·기준 학생 버전과 함께 새 revision으로 추가한다. 학생 입력 버전과 OCR 결과는 수정하지 않는다. 목록의 수정 여부 필터도 계속 학생 입력만 기준으로 한다.
- 학생 입력이 나중에 바뀌면 `admin_correction_stale=true`로 재확인을 안내한다.
- 2026-12-04 확장: 본문·수식·표·도형/그래프 조건·판독 불가와 실행별 전체 원본 JSON을 상세 조회한다. 모델이 실제 반환하여 DB에 저장된 모든 필드를 보존하며, 모델이 읽지 못했거나 저장 당시 누락한 정보까지 복원하는 기능은 아니다.

## API

모든 경로는 유효한 관리자 세션 쿠키를 요구한다. 미로그인 401, 학생 403. 원본 사진과 정상 JSON 응답은 `Cache-Control: private, no-store`를 사용한다.

### GET /admin/ocr-reviews

- `modified`: 선택적 boolean. true=현재 수정 있음, false=현재 원문과 같음. 생략하면 전체.
- `q`: 학생의 현재 회원 이름 부분 검색. 공백을 제거하고 SQL 와일드카드는 일반 문자로 처리한다.
- `date_from`, `date_to`: 선택적 YYYY-MM-DD. 한국 시간 자정을 UTC로 바꿔 시작일 이상, 종료일 다음 날 미만으로 검색한다. 역전된 날짜는 422.
- `sort`: newest(기본) 또는 oldest. 동일한 제출 시각은 ID로 순서를 고정한다.
- `cursor`: 다음 페이지의 시작점인 양의 제출 ID 문자열. 응답의 `next_cursor`를 사용한다.
- `status`: 명세의 제안 필드. `pending`만 지원한다. 관리자 수정본 저장과 별도의 검토 완료 상태 처리는 구분한다.
- 응답: `{items: AdminOcrReviewDetail[], next_cursor: string|null}`.

### GET /admin/ocr-reviews/{review_id}

사진 제출 ID를 `review_id` 문자열로 사용한다. 없는 ID 또는 사진이 아닌 제출은 404.

응답 필드:

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| review_id | string | 사진 제출 ID |
| created_at | string | 제출 시각 |
| original_filename | string | 원본 파일명 |
| student_name | string 또는 null | 현재 회원 이름 |
| recognized_equation | string 또는 null | 학생에게 제시한 OCR 원문 |
| confirmed_equation | string 또는 null | 현재 최신 학생 입력 |
| version_number | integer 또는 null | 현재 입력 버전 |
| confirmed_at | string 또는 null | 학생 확인 시각 |
| is_modified | boolean 또는 null | 현재 텍스트의 차이 여부 |
| has_student_edit | boolean | 학생 수정 이력 유무 |
| status | pending | 관리자 검토 완료 기능 추가 전의 상태 |
| failure_code | null | 오류 종류를 추정해서 생성하지 않음 |
| admin_corrected_text | string 또는 null | 최근 관리자 수정본 |
| admin_revision | integer | 관리자 수정본 버전. 없으면 0 |
| admin_corrected_at | string 또는 null | 관리자 수정 시각 |
| admin_corrected_by | string 또는 null | 수정한 관리자의 현재 회원 이름 |
| admin_correction_stale | boolean | 수정 당시 학생 입력이 현재 버전과 다른지 여부 |

### GET /admin/ocr-reviews/{review_id}/photo

관리자 권한을 검사한 뒤 기존 저장소의 원본 이미지 바이트를 반환한다. SQLite 사진과 PostgreSQL/R2 사진에 기존 조회 기능을 재사용한다. 공개 URL이나 저장소 자격증명은 반환하지 않는다. R2 조회 실패는 503으로 반환하며 텍스트 상세 조회는 별도로 유지된다.

### PATCH /admin/ocr-reviews/{review_id}

팀 명세 50행의 PATCH 경로에서, 이번에 요청한 관리자 수기 수정본 저장을 제공한다. 제안된 status/note 저장과는 별도 계약이다.

요청 필드:

- `content_text`: 수정한 문제 본문. 기존 `InputBody`의 문자열·길이 제한을 재사용하고 공백만 있는 본문은 거부한다.
- `expected_version_number`: 조회한 학생 입력 버전. OCR 입력이 아직 없으면 null.
- `expected_admin_revision`: 조회한 관리자 수정본 버전. 최초 저장은 0.
- `correction_document`: 선택적 `ocr-document-v1` 교정 문서. 아래 확장 계약 참고.
- `expected_ocr_result_id`: 문서 저장 시 필수인 기준 OCR 결과 ID 문자열. 아직 OCR이 없으면 명시적 null.

성공하면 갱신된 상세 정보를 반환한다. 현재 로그인한 관리자 ID를 서버에서 기록하며 요청에서 저장자를 지정할 수 없다. 학생 입력 버전이나 관리자 revision이 바뀌었으면 409로 저장을 거부한다. 프론트는 작성한 내용을 유지하고, 명시적으로 작성 취소·최신 내용 불러오기를 선택할 수 있게 한다. 401/403/404/422/503 오류 시에도 작성 내용은 유지된다.

`migrations/admin_ocr_corrections.py`는 SQLite와 PostgreSQL 각각의 기존 마이그레이션 기록에 체크섬을 남긴다. 학생 API 시작 시 한 번 적용하며 이미 적용된 경우 기존 수정 이력을 보존한다.

## 전체 OCR 교정 확장 (2026-12-04)

Google 시트의 46·47·50행을 다시 확인하고 기존 GET/PATCH 경로에 선택적 필드를 추가했다. 시트의 검토 완료(status/note) 제안은 이번 요청과 별개이며, 공유 시트 자체는 수정하지 않았다.

목록 응답은 기존 요약만 유지한다. 상세·저장 응답에는 다음 필드가 추가된다.

| 필드 | 내용 |
| --- | --- |
| ocr_source | 학생 최초 입력 버전이 참조한 OCR 결과. 학생 입력 전에는 최근 실행. 없으면 null |
| ocr_source_is_student_basis | 학생에게 제시한 결과를 기준으로 하는지 여부 |
| ocr_attempts | 실패·재시도를 포함한 전체 OCR 실행 목록 |
| ocr_document | 원본에서 만든 편집용 항목. 원본의 대체물이 아님 |
| admin_correction_document | 최신 전체 교정 문서. 이전 본문 전용 교정은 null |
| admin_correction_history | revision·관리자·시각·기준 OCR ID·교정 문서 전체 이력 |
| admin_ocr_source_stale | 교정의 기준 OCR과 현재 기준 OCR이 달라졌는지 여부 |

각 OCR 실행에는 id(문자열), model_name, model_version, pipeline_version, status, ocr_text, equation_latex, figure_text, error_message, created_at, **raw_response_json 원문 문자열 전체**를 반환한다.
raw_response_json은 필드 필터링·문자 수 잘라내기를 하지 않는다. Qwen/OmniEdu별 전사·채택 출처·불일치·선택 범위·회전·향후 추가 필드도 그대로 확인하고 내려받을 수 있다.
알려진 전사 항목은 읽기 편한 블록으로 보여주며, 미지원 구조와 모델별 원문은 실행 이력의 전체 JSON 및 중첩 전사 보기에서 확인한다.

교정 문서 구조:

```json
{
  "schema_version": "ocr-document-v1",
  "body": "관리자가 교정한 AI 본문·선택지",
  "blocks": [
    {
      "id": "항목별 고유 ID",
      "kind": "graph",
      "label": "그래프 조건",
      "text": "설명·축 눈금·범위 등 전사 내용 전체",
      "rows": [],
      "conditions": [],
      "formulas": [],
      "body_match": null
    }
  ]
}
```

`kind`: text/formula/table/figure/graph/unreadable/other. rows는 표에만 허용하며 직사각형 격자다. 빈칸과 셀 줄바꿈도 문자열로 보존한다.
본문과 `content_text`는 일치해야 한다. 문자열별 길이 검사는 기존 InputBody의 한도를 재사용한다. 여러 항목을 합친 문서 전체를 기존 단일 본문 한도로 잘라내지 않는다.
예상 학생 버전·관리자 revision·기준 OCR ID 중 달라진 것이 있으면 409이며 작성한 내용을 유지한다. 기존 본문 전용 PATCH도 계속 지원하며, 이미 전체 교정 문서가 있으면 표·도형·그래프 항목을 지우지 않고 본문만 갱신한다. 그 문서의 기준 OCR이 바뀌었다면 전체 재확인을 요구한다.

`admin_ocr_documents`는 기존 `admin_ocr_corrections` revision에 문서와 기준 OCR ID를 연결하는 새 테이블이다. 적용된 v1 SQL/체크섬은 변경하지 않고 별도 migration ID로 추가한다.
학생 입력·OCR 원본·회원 테이블은 덮어쓰지 않는다. 이전 관리자 본문 교정과 새 문서는 함께 조회되며 재시작 후 복원된다.

### 편집 화면

- 본문: 일반 텍스트. 학생 수정본은 별도 비교 영역에 표시한다.
- 수식: LaTeX 직접 입력·MathLive 수식 입력기·KaTeX 미리보기. 본문의 수식 구간이 유일하게 연결되어 있을 때 함께 바뀐다. 중복·분리된 수식은 잘못된 구간을 자동 교체하지 않고 관리자가 본문과 대조한다.
- 표: 셀·행·열 편집과 전사 텍스트 편집. 변환은 명시적으로 실행한다. 병합·복잡한 표를 임의로 평탄화하지 않는다. 지원하지 않는 구조는 전사 텍스트와 원본 JSON으로 유지한다.
- 도형/그래프: 설명 전체·조건·함수식 입력. 명시적 조건 중 기존 JSXGraph가 지원하는 형식만 미리보기한다. 미리보기 실패가 저장 누락이나 수학 검증 완료를 뜻하지 않는다.
- 원본 JSON과 모델 전사는 문자열로 표시한다. HTML/JavaScript/TikZ를 실행하지 않는다. 수식은 기존 trust=false 렌더러를 재사용한다.

### 개발 검증

- `backend/tests/test_admin_ocr_documents.py`: 긴 원문·미지 필드·모델별 전사·표 빈칸·재시도 기준·독립 교정 저장·이력·재시작·권한·세 버전 충돌·잘못된 입력.
- `frontend/tests/adminOcrDocument.test.cjs`: 수식 연결의 유일성, 표 빈칸/다중 줄/단일 열 보존, 병합·미지원 표 거부, 모든 모델 raw_text 보존.
- `frontend/tests/adminOcrApi.test.cjs`: 전체 문서와 기준 OCR ID 전달, 학생 입력을 쓰기 요청에 섞지 않는지 확인.
- `/tests/admin-ocr-review.html`: 모의 사진·문서로 편집·표·수식·그래프·정상 저장·409를 확인하는 개발 전용 fixture. 실제 API/DB로 요청하지 않는다. 제품 빌드 진입점에는 포함하지 않는다.
- 실제 브라우저 자동 검증은 로컬 Chrome 제어 미지원 및 Whale 창 연결 오류로 완료하지 못했다. 개발 fixture에서 수식 키보드·확대/축소·모바일 배치 확인이 추가로 필요하다.
- PostgreSQL의 새 테이블 SQL은 기존 어댑터를 사용하지만, 이번 변경의 실제 PostgreSQL 인스턴스 검증은 아직 수행하지 않았다.

## 제외한 기능

학생 풀이 기록에 수정본을 반영하는 기능, 검토 완료 상태 처리, OCR 재실행은 포함하지 않았다. 기존 학생 테이블과 OCR 실행 코드는 변경하지 않고 관리자 수정 이력 테이블만 추가했다.

## 검증

- `backend/tests/test_admin_ocr_reviews.py`: 관리자/학생/미로그인 접근, 원본 사진, 재시도 후 선택된 OCR 기준, 필터·페이지, 수정 복원, 결과 미준비, 잘못된 요청, 저장소 오류, 읽기 전후 기록 보존.
- `frontend/tests/ocrDiff.test.cjs`: 여러 부호 변경, 한글·LaTeX·공백·유니코드, 빈 텍스트, 큰 변경에서 두 원문의 보존.
- 관리자 저장 테스트: 원문 보존, revision 이력과 저장자 기록, 재시작 후 복원, 입력 검증, 학생·미로그인 접근 차단, 관리자·학생 버전 충돌, OCR 결과 생성 전 수기 입력.
- `frontend/tests/adminOcrApi.test.cjs`: 검색 요청과 관리자 PATCH 요청·충돌 오류 전달.

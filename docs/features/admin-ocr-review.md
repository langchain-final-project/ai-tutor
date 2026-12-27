# 관리자 OCR 검토

[검토 화면](../../frontend/src/AdminOcrReview.tsx) · [API 정의](../../backend/app/admin_ocr_api.py) · [원본과 교정 이력 조회](../../backend/app/db/admin_ocr_reviews.py) · [관리자 문제 관리](admin-problem-management.md)

관리자는 `/admin#ocr-failures`에서 원본 사진, AI가 읽은 문항, 학생이 입력한 문항을 나란히 비교합니다. `/admin#problem-candidates`에서는 업로드 문항의 분류 결과를 검토합니다. **관리자 교정본을 저장해도 학생 답안, OCR 원문과 문제은행 문항은 그대로 유지됩니다.**

## 화면에서 확인하는 세 가지 기록

| 기록 | 판단 기준 | 저장 결과 |
| --- | --- | --- |
| 학생 입력 | 처음 제시한 OCR 원문과 최신 학생 입력의 차이 | 학생 수정 이력과 확인 시각을 조회 |
| 관리자 교정본 | 원본 사진과 AI 판독 결과의 차이 | 별도 교정 이력에 새 버전 추가 |
| 학습용 검수본 | 사진과 대조한 본문·표·시각 자료·판독 불가 영역 | 지원하는 PostgreSQL 환경에서 검수본 보관 또는 학습 대기 등록 |

## 목록과 원문 대조

모든 요청에 관리자 세션 쿠키가 필요합니다. 로그인하지 않으면 401, 일반 회원이면 403을 반환합니다. 정상 JSON 응답과 사진에는 `Cache-Control: private, no-store`를 설정합니다.

`GET /admin/ocr-reviews`는 요약 목록 `items`와 다음 페이지 커서 `next_cursor`를 반환합니다. 페이지 크기는 `ADMIN_PAGE_SIZE`로 조정하며 기본값은 25입니다.

| 검색 조건 | 적용 방식 |
| --- | --- |
| `q` | 현재 회원 이름 부분 검색. 앞뒤 공백을 제거하고 SQL 와일드카드는 문자 그대로 비교 |
| `date_from`, `date_to` | 한국 시간 기준 `YYYY-MM-DD`. 시작일 자정부터 종료일 다음 날 자정 전까지 포함 |
| `modified` | `true`는 현재 텍스트가 다름, `false`는 같음. 생략하면 비교 대기 문항도 포함 |
| `status` | OCR 원문이 없고 마지막 인식이 실패한 경우 `failed`, 그 외에는 `pending` |
| `candidate_status` | 문제은행 후보의 분류 상태인 `unclassified` 또는 `classified` |
| `sort`, `cursor` | 제출 시각과 ID 기준 `newest` 또는 `oldest`. 기본은 최신순이며 다음 요청에 `next_cursor` 사용 |

`GET /admin/ocr-reviews/{review_id}`의 `review_id`는 사진 제출 ID입니다. 제출이 없거나 사진 제출이 아니면 404를 반환합니다. 회원 정보가 없어져도 제출 기록은 남습니다.

- `recognized_equation`은 학생에게 제시한 첫 OCR 입력, `confirmed_equation`은 최신 학생 입력의 **전체 본문**입니다. 학생이 실제로 확인했는지는 `confirmed_at`으로 판단합니다.
- `is_modified`는 현재 텍스트 차이, `has_student_edit`는 학생 수정 이력을 나타냅니다. 수정 후 원문으로 되돌리면 각각 `false`와 `true`입니다. 비교할 입력이 없으면 `is_modified`는 `null`입니다.
- `ocr_source`는 학생에게 제시한 입력이 참조한 OCR 실행입니다. OCR 원문이 없으면 가장 최근 실행을 사용합니다. `ocr_source_is_student_basis`로 두 경우를 구분합니다.
- `ocr_attempts`는 재시도와 실패까지 포함한 전체 실행 이력입니다. 모델·버전·본문·수식·도형 설명·오류와 저장된 `raw_response_json`을 확인할 수 있습니다. `ocr_model_attempts`는 최근 20회 실행에서 모델별 출력을 추립니다.
- 실패 문항의 상세 `failure_code`는 두 모델 모두 실패한 경우 `both_models_failed`, 반복 출력은 `repetition`, 길이 제한은 `output_truncated`, 그 외에는 `ocr_failed`입니다. 성공한 판독으로 간주해 학습 정답에 넣지 않습니다.

`GET /admin/ocr-reviews/{review_id}/photo`는 원본 이미지 바이트만 전송합니다. 공개 주소나 저장소 인증 정보를 노출하지 않습니다. [R2 사진 조회](../architecture/student-photo-r2.md)가 실패하면 503을 반환하며, 본문 상세는 별도로 조회할 수 있습니다.

## 관리자 교정본 저장

[편집 화면](../../frontend/src/AdminOcrFullReview.tsx)은 AI 원문 또는 기존 관리자 교정본에서 시작합니다. 학생 수정본은 비교용으로 표시합니다. `PATCH /admin/ocr-reviews/{review_id}`에 다음 값을 보냅니다.

| 필드 | 기준 |
| --- | --- |
| `content_text` | 공백만 있는 본문은 거부. 전체 문서를 보내면 `correction_document.body`와 동일해야 함 |
| `expected_version_number` | 조회한 학생 입력 버전인 `version_number`. 입력이 없으면 `null` |
| `expected_admin_revision` | 조회한 관리자 교정 버전인 `admin_revision`. 첫 저장은 0 |
| `correction_document` | 선택 입력인 `ocr-document-v1` 교정 문서 |
| `expected_ocr_result_id` | 전체 문서 저장 시 필수. `ocr_source.id`의 문자열 값 또는 실행이 없는 경우 명시적 `null` |

학생 입력·관리자 버전·기준 OCR 중 저장 기준이 달라졌다면 409를 반환합니다. 화면에 남은 작성 내용을 확인하고 최신 자료를 다시 불러와 대조합니다. `admin_correction_stale`은 기준 학생 입력, `admin_ocr_source_stale`은 교정 문서의 기준 OCR이 바뀌었다는 표시입니다.

저장 시 서버가 관리자 ID와 시각을 기록합니다. `admin_ocr_corrections`는 매번 새 교정 버전을 추가하고 `admin_ocr_documents`는 버전별 문서와 기준 OCR ID를 연결합니다. 본문만 갱신할 때도 기존 문서의 블록을 보존합니다. 기준 OCR이 바뀐 문서는 전체 재확인이 필요합니다.

[마이그레이션](../../backend/migrations/admin_ocr_corrections.py)은 SQLite와 PostgreSQL에 적용 이력과 체크섬을 남깁니다. 상세 응답의 `admin_correction_document`와 `admin_correction_history`에서 최신 문서와 이전 버전을 확인할 수 있습니다.

### 항목별 교정 예시

```json
{
  "schema_version": "ocr-document-v1",
  "body": "함수의 그래프가 지나는 두 점을 이용하여 기울기를 구하시오.",
  "blocks": [
    {
      "id": "graph-1",
      "kind": "graph",
      "label": "그래프 조건",
      "text": "직선이 두 점 A와 B를 지난다.",
      "rows": [],
      "conditions": ["A(0, 1)", "B(2, 5)"],
      "formulas": [],
      "body_match": null
    }
  ]
}
```

[교정 문서 규칙](../../backend/app/admin_ocr_document.py)은 각 항목의 고유 ID와 `kind`를 검사합니다. 각 문자열에 입력 길이 제한을 적용하며 여러 항목을 합쳐 한 본문으로 자르지 않습니다.

- **수식** — `formula`를 직접 입력하거나 수식 입력기를 사용합니다. 연결된 수식이 본문에 한 곳만 있으면 함께 수정하고, 중복 수식은 관리자가 본문과 대조합니다.
- **표** — `table`만 `rows`에 행과 열을 저장합니다. 행마다 같은 수의 셀이 필요합니다. 빈칸과 셀 안의 줄바꿈은 유지하고, 병합 셀 등 지원하지 않는 구조는 전사 텍스트와 원본 JSON으로 확인합니다.
- **도형과 그래프** — `figure`와 `graph`에는 설명 전체와 함께 점 좌표·길이·각도 등 조건과 함수식을 따로 적습니다.
- **기타 원문** — `text`, `unreadable`, `other`로 본문, 판독 불가 영역과 그 밖의 정보를 구분합니다. 원본 JSON과 모델 출력은 텍스트로 표시합니다.

## 학습용 검수본

상세 응답의 `ocr_training_available`이 참이면 학습용 검수 양식을 사용할 수 있습니다. [학습 자료 저장 코드](../../backend/app/db/admin_ocr_training.py)는 학생의 최신 입력 버전을 대조하고, 기존 검수본이 바뀐 경우 충돌을 검사합니다.

| 요청 | 저장 목적 |
| --- | --- |
| `POST /admin/ocr-reviews/{review_id}/reviewed-sections` | 네 항목의 검수본을 보관 |
| `POST /admin/ocr-reviews/{review_id}/training-samples` | 검수 자료를 학습 대기에 등록. 본문 전용 `final_text` 또는 `reviewed_sections` 중 하나만 전송 |

두 요청 모두 `expected_version_number`를 보냅니다. 네 항목을 저장할 때는 기존 검수본의 `expected_review_sample_id`도 함께 전달합니다. `reviewed_sections`에는 본문과 선택지 `body`, 표 `table`, 도형과 그래프 `visual`, 판독 불가 영역 `unreadable`을 입력합니다. 해당 내용이 없는 보조 항목에는 ‘없음’을 적습니다. 제목을 포함한 전체 검수본은 24,000자 이내입니다.

저장 결과에는 `sample_id`, `target_scope`와 `status`가 포함됩니다. 상태는 `draft`, `queued`, `trained`, `withdrawn`으로 구분합니다. `training_started`는 `false`이며, 이 요청으로 학습을 바로 시작하거나 학생 풀이를 변경하지 않습니다.

## 검증

저장소 루트에서 아래 명령을 실행합니다. 실제 PostgreSQL 연동 검사는 별도 테스트 DB를 사용합니다.

```bash
# 접근 권한, 원본 보존, 교정 충돌과 학습용 검수본 검사
python -m pytest -q backend/tests/test_admin_ocr_*.py

# 화면의 원문 비교, 항목 편집, 요청 데이터와 오류 처리 검사
node --test frontend/tests/adminOcr*.test.cjs frontend/tests/ocrDiff.test.cjs
```

[개발용 검토 화면](../../frontend/tests/admin-ocr-review.html)은 모의 사진과 응답으로 표·수식 편집과 저장 충돌을 확인합니다. 웹 개발 서버의 `/tests/admin-ocr-review.html`에서 열 수 있습니다.

# 웹 사진 OCR과 문제 자료 패키지

사진 업로드 → 기존 품질·문제 범위 확인 → `/submissions/{id}/ocr` →
레이아웃 검출·Qwen/OmniEdu 전체 문제 전사 → OCR 완료와 함께 문제 자료 메타데이터 저장 순서로 처리한다.
사진만 저장하고 아직 인식 범위를 확인하지 않은 상태에서는 모델을 호출하지 않는다.

OCR은 하이브리드 하나로 고정하며 모드 선택 환경변수는 사용하지 않는다.
Qwen 서버(`DIDGO_QWEN_URL`, `DIDGO_QWEN_MODEL`), OmniEdu 서버(`DIDGO_OMNIEDU_URL`,
`DIDGO_OMNIEDU_MODEL`)와 기존 CPU 레이아웃 모델을 사용한다. 기본 모델 주소는 둘 다 8091번 서버다.
Qwen 본문·선택지·수식과 OmniEdu 표·그림 설명을 합치되 불일치·판독 불가·원문을 보존한다.
이 OCR 요청에서 풀이 모델이나 자동 학습을 호출하지 않는다.
본문은 검수 전 후보이며 기존 학생 수정·확인 흐름을 유지한다.

`GET /submissions/{id}`의 `problem_package`에서 저장 상태를 확인한다.
검수 화면의 **문제 자료 다운로드** 또는 인증된 `GET /submissions/{id}/package`는
다음을 포함한 ZIP을 반환한다. 원본 사진은 기존 DB에 보관하고 ZIP은 요청 시 구성한다.

- `problem.txt`: 저장된 최신 입력 버전의 본문·선택지·수식
- `problem.json`: 문제 ID, 입력 버전·검수 상태, 이미지 좌표·해시·연결 정보
- `images/source.png`: 선택 영역·EXIF·방향 보정을 적용한 문제 원본
- `images/regions/`: 검출한 도형·그래프·표의 원본 픽셀 PNG
- `review.html`: 외부 요청 없는 원본·텍스트·그림 비교 화면

JSON 좌표는 선택 영역과 방향 보정이 끝난 OCR 이미지 기준이다. 원본 업로드의 해시와
선택 영역·회전도 기록한다. 모델이 생성한 그림 설명은 판독 후보이며 자동으로 검증된 수학 조건이 되지 않는다.
레이아웃 검출 불가 시 `source_only`와 경고를 기록하고 전체 문제 이미지를 보존한다.
검출이 성공해도 모든 그림을 찾았거나 OCR이 정확하다는 보장은 아니므로 원본 대조가 필요하다.

다운로드는 모델을 재호출하지 않는다. 수정 내용을 먼저 저장하면 새 TXT·입력 버전을
포함하며 기존 원본·잘라낸 이미지 해시는 유지된다. 확인 완료도 학습 정답 자동 승인을
뜻하지 않으며 패키지의 `training_eligible`은 `false`이다.
예전 OCR 결과에는 패키지가 없을 수 있고 이때 다운로드 API는 409를 반환한다.
다른 학생의 자료는 조회하거나 다운로드할 수 없다.

예전 독립 OCR CLI와 TikZ 실험은 `backup/didgo-ocr-all-methods-20261204` 브랜치에 보존한다.
현재 웹 패키지는 `web-problem-package-v1` 형식을 유지한다.

검증: `python -m pytest backend/tests/test_web_problem_package.py`
테스트는 합성 이미지·가짜 모델 응답으로 웹 연결·파일·좌표·권한을 검사한다.
실제 Qwen·레이아웃 모델의 인식 정확도 검증이나 운영 서버 배포를 대신하지 않는다.

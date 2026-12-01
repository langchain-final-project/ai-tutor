# Qwen 없이 CPU로 레이아웃과 그림 자르기 확인

`backend/scripts/inspect_problem_layout.py`는 웹에서 쓰는 `DocumentLayoutDetector`를
CPU로 실행한다. Qwen 서버·OCR TXT·학습 모델 없이 로컬 사진만 입력한다.
Python 환경에는 `backend/requirements-ocr.txt`와 `backend/requirements-orientation.txt`의
Paddle·Pillow 의존성이 필요하다.
이미 받은 `PP-DocLayout_plus-L` 모델을 사용하며 실행 중 다운로드하지 않는다.

1. 저장소 루트에서 사진 한 장을 검사한다. 모델 폴더에는 `inference.json`,
   `inference.yml`, `inference.pdiparams`가 있어야 한다.

   ```powershell
   python -X utf8 backend/scripts/inspect_problem_layout.py "문제사진.png" --model-dir ".venv/layout-model-cache/official_models/PP-DocLayout_plus-L" --expect-visual
   ```

2. 폴더 전체는 폴더 경로를 입력한다. PNG·JPEG·WebP를 하위 폴더까지 찾고,
   같은 모델을 재사용한다. 여러 파일·폴더를 함께 입력해도 된다.
   그림 없는 문제도 섞인 폴더에서는 `--expect-visual`을 생략한다.

   ```powershell
   python -X utf8 backend/scripts/inspect_problem_layout.py "data/finetune/images/중1" --model-dir ".venv/layout-model-cache/official_models/PP-DocLayout_plus-L"
   ```

3. 출력된 경로의 `index.html`을 브라우저에서 열고 각 사진의 검수 화면으로 들어간다.
   원본과 검출 박스, 잘라낸 그림을 비교해 점 이름·선·수치가 빠지거나 잘리지 않았는지 확인한다.

기본 결과 위치는 `.venv/layout-check/cpu-날짜-시간/`이다. `--output-dir`로 새 폴더를
지정할 수 있다. 기존 폴더를 덮어쓰거나 입력 사진 폴더 안에 결과를 저장하지 않는다.
원본 사진·라벨·DB는 수정하지 않는다.

- `index.html`, `summary.json`: 전체 검사 목록·성공한 파일 처리 수·실패·경고
- `image-0001/review.html`: 원본·검출 박스·잘라낸 이미지 비교
- `image-0001/images/`: 그림·그래프·표의 원본 픽셀 PNG
- `layout.json`, `layout-detection.json`, `detections.json`: 변환 좌표와 검출 원본 근거
- `layout-review.json`: 좌표·크기·SHA256·저장 후 픽셀 일치 검사 결과

같은 좌표 또는 크게 겹치는 그림 후보는 삭제하지 않고 경고한다. `--expect-visual`은
그림이 있는데 검출 결과가 0개인 경우를 경고한다. 선분 그림을 글자로 오분류하는 사례까지
자동으로 교정하지는 않는다. 구조 검사가 통과해도 `needs_review`로 남으며 사람이 비교해야 한다.
검수 화면 체크박스는 확인용이고 결과를 저장하거나 학습 자료로 승인하지 않는다.

EXIF 방향은 처리한다. 기본적으로 자동 방향 모델은 실행하지 않는다. 사진이 옆으로 누웠다면
`--rotation 90`처럼 반시계 방향 회전 각도를 지정하고 다시 확인한다.
`--strict`는 중복·그림 누락 경고도 종료 코드 1로 반환한다. 파일 처리나 검출 실패는
항상 코드 1이며, 잘못된 인자·로컬 모델 누락은 코드 2이다.

검증: `python -m pytest backend/tests/test_layout_review.py backend/tests/test_layout_conversion.py`

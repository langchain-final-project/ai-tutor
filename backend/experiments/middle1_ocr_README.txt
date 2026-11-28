중1 OCR → 이미지와 텍스트가 함께 있는 문제 패키지

실행 파일: backend/experiments/run_middle1_ocr.py
독립 구현: backend/experiments/middle1_ocr/
입력: 파인튜닝 작업/중1 (현재 90장)
새 결과: .venv/ocr-results/middle1_problem_bundle/

모델 역할
  PP-DocLayout_plus-L: 본문·수식·표·그림 위치 검출
  Qwen3-VL-4B-Instruct: 전체 본문·선택지의 기준 전사 + 잘라낸 본문 영역 전사 + 표 구조화
  PP-FormulaNet_plus-M: 잘라낸 수식 영역 전사
  OmniEdu-4B: 잘라낸 수직선·각·도형·그래프의 직접 표시 추출

CPU 모델은 기존 .venv/api312, GPU 모델은 기존 .venv/finetune에서 실행합니다.
모델 프로세스를 순서대로 종료하므로 두 VLM을 GPU에 동시에 올리지 않습니다.
추가 모델 다운로드나 유료 API 호출, 학습은 하지 않습니다.

핵심 차이
  1. 문제 사진의 본문을 흰색으로 가리지 않습니다.
  2. 전체 원본을 Qwen이 한 번 읽어 검출 누락에 대비한 기준 전사를 남깁니다.
  3. 실제로 잘라낸 본문·수식·표·그림 이미지도 모두 저장하고, 각각 좌표와 문제 ID를 연결합니다.
  4. 수식 전사가 본문 문자열과 일치하지 않아도 버리지 않습니다. 이미지와 판독 후보를 같은 문제 패키지에 넣습니다.
  5. 검출 순서는 임시 좌표 순서입니다. 원본과 기준 전사로 실제 읽는 순서를 확인해야 합니다.
  6. 수식 후보가 그림·표 안에 포함되면 주변 시각 자료와 연결하고 단독 수식으로 억지 해석하지 않습니다.
  7. 모델 출력은 모두 검수 전 후보이며, 추측·오인식·검출 누락이 없다고 보장하지 않습니다.

한 문제의 저장 구조
  problems/기본도형과작도_1/
    problem.json                  한 문제 객체: 원본·본문·영역·수식·표·좌표·모델 판독·이미지 연결
    problem.txt                   읽기 쉬운 통합 초안 (직접 수정 가능)
    review.html                   원본·본문·영역 이미지와 모델 판독을 함께 보는 화면
    layout.json                   검출 및 임시 읽기 순서
    images/source.png             EXIF 방향 처리한 전체 원본 사본
    images/layout_preview.png     검출 박스 표시
    images/regions/*.png          본문·수식·표·그림의 실제 잘린 이미지
    readings/*.json               모델별 원시 판독·시간·GPU 메모리·종료 상태
    raw/layout_model.json         영역 검출 모델 원시 결과

전체 결과 폴더의 index.html에서 문제별 검수 화면을 열 수 있습니다.
문제 패키지 안의 이미지 경로는 상대 경로이므로 문제 폴더 전체를 함께 이동할 수 있습니다.
원본 사진은 수정하지 않습니다. 새로운 자동 출력이 기존 problem.txt를 덮어쓰지 않습니다.

프로젝트 루트 PowerShell 명령

1) 파일·모델 경로 검사만 (모델 로딩·영역 검출·OCR 없음)
  .\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_middle1_ocr.py --all --check-only

2) 먼저 대표 4장의 영역만 검출하고 잘린 이미지 확인 (본문 인식 전)
  .\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_middle1_ocr.py --limit 4 --layout-only

3) 같은 대표 4장의 전체 OCR과 문제 패키지 생성
  .\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_middle1_ocr.py --limit 4

4) 중1 전체 실행. 완료된 영역은 재사용하고 미처리 부분만 실행
  .\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_middle1_ocr.py --all

특정 유형만 먼저 실행하고 같은 폴더에서 전체로 확대하기

기본도형과작도 20장 전체 OCR:
  .\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_middle1_ocr.py --topic 기본도형과작도 --all --output-dir .venv/ocr-results/middle1_topic_trial

그다음 중1 전체 90장 (같은 설정·폴더에서 완료된 20장은 재사용):
  .\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_middle1_ocr.py --all --output-dir .venv/ocr-results/middle1_topic_trial

영역 이미지 분리만 먼저 보려면 유형 명령에 --layout-only를 추가하세요.
--topic은 입력 목록을 좁히며, --all은 그 유형 범위의 모든 사진을 선택합니다.
원본 manifest는 중1 전체 90장을 유지하므로 같은 결과 폴더에서 전체로 확대할 수 있습니다.

코드·프롬프트·모델 설정을 바꾸면 결과를 섞지 않도록 --output-dir로 새 하위 폴더를 지정하세요.
예: --output-dir .venv/ocr-results/middle1_problem_bundle_trial2
진행 위치는 터미널과 status.json, 실행 기록은 logs/에서 확인합니다.
이전 실험보다 본문 영역별 인식도 추가되므로 호출 수가 늘어날 수 있습니다.

문제풀이 모델에 넘길 때

이미지 입력을 지원하는 모델용 메시지 JSON을 만들기:
  .\.venv\finetune\Scripts\python.exe -X utf8 backend/experiments/run_middle1_ocr.py --export ".venv/ocr-results/middle1_problem_bundle/problems/기본도형과작도_1"

생성 파일: 해당 문제 폴더의 solver_messages.json
  - messages 배열 한 개의 사용자 메시지에 같은 문제의 텍스트와 원본·본문·수식·표·그림 이미지를 연결합니다.
  - 이미지는 data:image/png;base64 형식이므로 파일 경로만 모델에 보내는 방식이 아닙니다.
  - 모델 이름·서버 주소는 포함하지 않습니다. 호출할 때 사용할 비전 모델을 별도로 설정합니다.
  - 모델의 이미지 수·해상도·컨텍스트 제한은 별도 확인해야 합니다. 이미지를 묵시적으로 누락하지 않습니다.
  - --max-images로 내보내기 한도를 지정할 수 있습니다. 기본 128개이며 초과하면 명확히 중단합니다.
  - export 명령은 실제 풀이 모델이나 API에 전송하지 않습니다.
  - problem.txt를 수정했다면 export는 수정한 파일을 읽습니다. 수정됐다는 이유만으로 검수 완료로 표시하지 않습니다.

Python 코드에서 메시지만 얻기:
  from pathlib import Path
  from middle1_ocr.core import solver_messages
  messages = solver_messages(Path("완료된 문제 폴더"))

이 import는 backend/experiments가 Python 경로에 있을 때 사용합니다.

현재 beta 연동 범위
  beta의 app/tutor/session_model.py는 현재 텍스트 메시지만 보냅니다.
  새 패키지와 멀티모달 메시지를 기존 튜터 API에 자동 연결하거나 전송하지 않습니다.
  이미지 입력을 받는 풀이 모델을 정하면 그 모델의 호출부에 messages를 연결할 수 있습니다.
  학생 확인과 실제 서비스의 confirmed/version 계약은 해당 서비스 연결 시 유지해야 합니다.

검증 범위
  테스트는 합성 이미지·가짜 판독 파일로 패키지 연결과 내보내기를 검사합니다.
  모델의 인식 정확도나 실제 OCR 성공을 이 테스트로 확인했다고 주장하지 않습니다.
  실제 OCR과 문제풀이 호출은 사용자가 터미널에서 명시적으로 실행합니다.

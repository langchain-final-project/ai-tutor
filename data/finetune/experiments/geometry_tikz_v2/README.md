# 기하 도형 재생성 실험 v2

원본 사진의 도형 영역을 입력하고 TikZ 정답 코드를 생성하는 GeoTikzBridge 실험입니다.
사진 전체를 OCR하는 서비스 모델의 교체나 문제 풀이 실험은 아닙니다.

- 기존 학습 6장 + 추가 10장 = 학습 16장.
- 기존 검증 3장(`plane_07`, `plane_09`, `solid_11`)을 유지합니다.
- 기존 최종 시험 4장(`basic_01`, `basic_06`, `basic_13`, `basic_20`)을 유지합니다.
- 원본 사진, v1 이미지·정답·manifest, 이전 체크포인트는 수정하지 않았습니다.
- 추가 자료는 원본을 보고 작성한 TikZ 정답 초안이며 모델 OCR 출력이 아닙니다.
- 원본과 렌더링 결과를 AI가 1차 대조했습니다. `human_reviewed=false`이며 사람의 최종 검수 완료로 표시하지 않습니다.
- 같은 파일의 중복은 해시로 검사하고, 숫자만 바꾼 문제인지 원본의 과제·그림 연결을 비교했습니다. 자동 해시 검사가 모든 유사 문제를 판별하는 것은 아닙니다.
- TikZ 좌표는 그림 배치 단위입니다. 문제에 없는 물리적 길이나 구할 각의 답을 새로 표시하지 않습니다.

추가 10장의 대조 화면은 [targets.html](targets.html), 최종 검수 기록용 목록은 [review.csv](review.csv)입니다.
`review.csv`는 검수 기록용이며 수정만으로 학습 라벨이나 manifest가 갱신되지는 않습니다.

## 학습 없이 설정 확인

프로젝트 루트 PowerShell에서 실행합니다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/expanded_pilot.py check
```

meta 모델로 모듈 구성·정답 토큰·데이터 경로와 해시를 확인합니다. GPU 가중치를 올리거나 forward/backward를 실행하지 않습니다.

## 사용자가 실행할 학습

GPU를 사용하는 OCR 서버를 종료한 뒤 실행합니다. 원기둥 1장 어댑터를 이어 학습하지 않고, 동일한 기본 모델에서 새 run으로 시작합니다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/expanded_pilot.py train
```

16장에 각각 30회 노출하는 총 480 optimizer 스텝으로 고정했습니다. 학습 이미지 수가 480장이라는 뜻은 아닙니다.
체크포인트는 0, 80, 160, 240, 320, 400, 480스텝에 저장합니다.
결과는 `.venv/geometry-tikz-runs/geotikzbridge_expanded_v2_<UTC 시각>/`에 별도 저장합니다.
필요한 GPU 메모리와 실행 시간은 실제 학습에서 확인해야 합니다. 준비 검사는 이 학습의 성공이나 성능 개선을 보장하지 않습니다.

중단 후에는 같은 데이터·모델·설정의 완전한 체크포인트에서 총 480스텝까지 재개할 수 있습니다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/expanded_pilot.py train --resume ".venv/geometry-tikz-runs/실제_run/checkpoint-000080"
```

## 완료 후 비교

실제 완료 폴더 경로를 넣습니다. 다음 명령은 학습하지 않고 기존 검증 3장에 대해 기본 모델과 학습 어댑터를 비교합니다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/expanded_pilot.py compare --checkpoint ".venv/geometry-tikz-runs/실제_run/checkpoint-000480"
```

숫자·문자·각 위치·선 연결·숨은선·근거 없는 추가·반복 생성을 원본과 대조합니다.
학습 손실이나 컴파일 성공만으로 개선을 판정하지 않습니다.
먼저 이 480스텝 run과 검증 3장의 비교 1회를 마치고 채택·보류를 결정합니다. 자동 추가 학습·모델 교체는 없습니다.
이는 3장짜리 소규모 검증이므로 중학교 전체 범위의 성능을 보장하지 않습니다.
최종 시험 4장은 모델·설정 선택이 끝난 뒤 명시적으로 요청할 때만 `--split test --final-test`로 실행합니다.

## 정답 수정 후 재준비

`labels/*.tex`의 수정본은 다음 준비 명령으로 덮어쓰지 않습니다. 해시·미리보기·토큰 검사는 갱신합니다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/expanded_pilot.py prepare
```

수정 후 렌더링을 실제로 대조하기 전에는 학습 준비 완료 상태로 표시하지 않습니다.
`--assistant-reviewed`는 AI가 실제로 원본과 렌더링 결과를 대조한 뒤에만 사용합니다. 이 옵션은 사람의 검수 승인을 의미하지 않습니다.
다른 PC에서는 원본 JPG 폴더를 `prepare --source-root "원본_폴더"`로 지정할 수 있습니다.
데이터가 바뀌었다면 이전 run을 재개하지 않고 새 run을 시작합니다.

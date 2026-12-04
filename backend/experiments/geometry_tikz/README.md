# 도형 사진 → TikZ 소량 파인튜닝

Qwen·OmniEdu OCR 서비스와 별도인 도형 재그리기 실험이다. 기존 OCR 코드, 검수 TXT, 기존 학습 manifest를 수정하지 않는다.

## 준비된 데이터

- `data/finetune/experiments/geometry_tikz_v1/manifest.json`
- 원본과 정답 그림 비교 `data/finetune/experiments/geometry_tikz_v1/targets.html`
- 사진에서 도형 영역을 잘라낸 PNG 13개와 새로 작성한 정답 `.tex` 13개.
- 학습 6장 `plane_01`, `plane_05`, `solid_05`, `solid_07`, `solid_09`, `solid_15`.
- 검증 3장 `plane_07`, `plane_09`, `solid_11`.
- 최종 시험 4장 `basic_01`, `basic_06`, `basic_13`, `basic_20`. 기존 05단원 시험 정책을 유지한다.
- 원기둥 두 문제 `solid_07`, `solid_15`는 같은 그룹으로 학습에만 배치한다.
- 정답은 모델의 틀린 출력을 복사한 것이 아니다. 원본 그림을 보고 직접 작성하고 렌더링 대조한 코드다.
- `assistant_render_reviewed`, `human_reviewed=false`로 기록한다. 사람 검수 완료 자료로 표시하지 않는다.
- 좌표는 그림 배치용 단위다. 사진에 없는 물리적 길이·각도 숫자나 풀이·정답을 추가하지 않는다.

## 현재 PC 환경

프로젝트 루트에서 실행한다. 활성화된 `api312` 대신 아래 Python을 명시한다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -m pip check
```

실험 전용 Python 3.12 환경의 torch 2.7.1+cu128, torchvision 0.22.1+cu128, transformers 4.37.2, accelerate 0.27.2, timm 1.0.11, peft 0.9.0을 사용한다. GeoTikzBridge는 bitsandbytes 0.50.2로 NF4를 사용한다. DeTikZify 1.3B 기본 가중치는 BF16으로 고정하고 LoRA만 학습한다.

이 PC에 이미 준비된 모델과 공식 소스를 사용한다. 다른 PC에서 Git만 받으면 `.venv/geometry-reconstruction/models`, 공식 소스, tokenizer 캐시와 전용 환경은 별도로 준비해야 한다. 모델 파일을 Git에 넣지 않는다.

## 1. 학습 전 확인

검사 명령은 학습하지 않는다. 전체 가중치를 GPU에 올리지 않는 meta 구성 검사다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 backend/experiments/geometry_tikz/train.py --model detikzify --check-only
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 backend/experiments/geometry_tikz/train.py --model geotikzbridge --check-only
```

`audits/`에 데이터 검사, 코드 검사, 각 모델의 LoRA 모듈 검사 결과가 있다. `verify.py`는 아주 작은 임의 가중치 모델로 CPU forward API를 검사하며 backward와 optimizer 업데이트를 실행하지 않는다. 실제 학습 모델의 GPU 메모리·backward 성공은 아래 3스텝에서 확인해야 한다.

## 2. 먼저 DeTikZify 3스텝

OCR 모델 서버 터미널에서 Ctrl+C로 서버를 종료한다. 프론트와 백엔드는 계속 켜둘 수 있다. GPU 한 개에서 두 학습을 동시에 실행하지 않는다.

다음은 실제 학습 명령이다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/train.py --model detikzify --stage smoke
```

원기둥, 각도 삼각형, 구멍이 있는 직육면체를 한 번씩 사용해 optimizer 3스텝을 수행한다. 성공 시 loss·grad_norm·adapter_changed·GPU 최대 메모리와 체크포인트 경로가 나온다. 데이터 수와 학습량이 작으므로 성능 개선을 의미하지 않는다.

DeTikZify 완료 후 별도로 GeoTikzBridge를 검사한다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/train.py --model geotikzbridge --stage smoke
```

GeoTikzBridge는 8GB에서의 실제 학습 가능 여부가 아직 검증되지 않았다. 같은 전처리의 고정 시각 특징을 먼저 계산한 뒤 시각 인코더·연결층을 CPU로 옮겨 GPU 메모리를 줄인다. 언어 모듈 LoRA만 학습한다. 여전히 메모리가 부족하면 오류와 마지막 완성 체크포인트를 확인하고 중단한다.

## 3. 시범 학습 통과 후 30스텝 파일럿

기본 모델에서 새 run으로 시작한다. smoke 어댑터를 자동으로 이어 학습하지 않는다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/train.py --model detikzify --stage pilot --steps 30
```

GeoTikzBridge도 smoke가 통과하면 `--model geotikzbridge`로 같은 명령을 실행한다. 학습 6장 전체를 사용한다. 30스텝 역시 소량 파일럿이며 일반화된 개선을 보장하지 않는다.

결과는 `.venv/geometry-tikz-runs/<모델>_<단계>_<시각>/`에 저장된다. 어댑터, optimizer·난수 상태, 데이터 해시·모델 버전·설정, 로그를 보존한다. 체크포인트 0은 업데이트 전 상태다. 저장 완료 전에 중단된 `.incomplete` 폴더는 재개 대상으로 사용하지 않는다.

같은 pilot run을 이어서 총 60스텝까지 실행하는 예시다. 경로를 실제 저장 경로로 바꾼다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/train.py --model detikzify --stage pilot --steps 60 --resume ".venv/geometry-tikz-runs/실제_run/checkpoint-000030"
```

`--steps`는 추가 스텝이 아니라 전체 목표 스텝이다. 모델·데이터·stage·학습률·버전이 바뀌면 새 run으로 시작한다. `training_state.pt`는 직접 생성한 신뢰할 수 있는 로컬 파일만 사용한다.

## 4. 같은 전처리로 기본 모델과 비교

학습 종료 후 실제 체크포인트 경로를 넣는다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/compare.py --checkpoint ".venv/geometry-tikz-runs/실제_run/checkpoint-000030"
```

기본값은 검증 3장이다. 같은 4비트/BF16 기본 가중치에서 어댑터를 끈 결과와 켠 결과를 비교한다. 입력은 원본 비율을 유지해 흰 여백을 넣는 384/448 정사각형이다. 앞선 13장 실험의 일부 다중 타일 전처리와 다르므로 학습 효과는 이번 비교 안에서 판단한다.

비교 폴더에 원본·정답·base·adapter 그림을 담은 `comparison.html`, 코드, 로그, `manual_review.csv`가 생긴다. 선 연결, 숫자·점 이름, 각도 위치, 숨은 모서리와 근거 없는 추가를 확인한다. loss나 컴파일 성공률만으로 개선을 판정하지 않는다. 자동 모델 교체는 하지 않는다.

설정과 체크포인트 선택이 끝난 뒤에만 최종 시험을 실행한다.

```powershell
.\.venv\geometry-reconstruction\envs\modern\Scripts\python.exe -B -X utf8 -u backend/experiments/geometry_tikz/compare.py --checkpoint ".venv/geometry-tikz-runs/실제_run/checkpoint-000030" --split test --final-test
```

05단원 결과를 반복해서 보고 학습 설정을 조정하지 않는다. 이 어댑터는 현재 Qwen·OmniEdu 서비스나 GGUF에 자동 적용되지 않는다.

학습·비교를 종료하고 웹 OCR을 다시 사용하려면 별도 터미널에서 기존 서버를 켠다.

```powershell
.\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py --enable-omniedu
```

## 정답을 수정한 경우

`labels/*.tex`는 덮어쓰지 않는다. 수정 후 `prepare.py`로 다시 렌더링하고 원본과 비교한다. 실제 검수 후에만 `prepare.py --reviewed`로 1차 검수 상태와 해시를 갱신한다. 데이터가 바뀌면 기존 run을 재개하지 않는다.

## 공식 참고

- https://github.com/potamides/DeTikZify/tree/main/examples — 현재 공식 예제는 v2 기준이므로 이 실험은 별도의 v1 로더를 사용한다.
- https://github.com/sjy-1995/GeoTikzBridge
- https://huggingface.co/docs/peft/v0.9.0/en/developer_guides/quantization

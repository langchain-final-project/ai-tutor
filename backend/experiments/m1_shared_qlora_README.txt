중1 공통 검수 자료로 Qwen·OmniEdu OCR 추가 학습
============================================

모델 서버를 실행하는 방법은 docs/setup/OCR_TEAM_SETUP.md에 있습니다.
이 문서는 기존 모델로 인식한 결과와 QLoRA 학습 후 결과를 비교할 때 사용합니다.
prepare와 check는 학습하지 않습니다. smoke는 실제로 3단계를 학습합니다.

1. 검수 자료와 분할
------------------
PowerShell에서 저장소 루트로 이동한 뒤 같은 창에서 아래 변수를 설정합니다.

$manifest = 'data/finetune/experiments/m1_shared_v2/manifest.json'
$selection = 'data/finetune/experiments/m1_shared_v2/final_selection.json'

기본 목록인 m1_shared_v1은 정답 6개를 수정하기 전의 해시를 보존합니다.
현재 정답과 일치하는 v2 목록을 --manifest로 지정합니다. 분할 기준은 같은 폴더의
split_final.csv에 있습니다. v2는 정답 6건의 해시를 갱신하고 v1의 분할을 유지합니다.
환경과 입력을 검증한 뒤 5절에서 본 학습을 시작합니다. 재개는 6절, 검증용 비교와
최종 평가는 7~8절의 순서를 따릅니다.
기존 실행의 체크포인트를 이어 쓰려면 당시 목록과 파일 해시가 모두 일치해야 합니다.

정답은 data/finetune/labels/중1/의 검수한 TXT를 사용합니다. 해시 검사는
목록과 파일의 일치 여부만 확인합니다. 문항의 숫자, 지수, 옳고 그름을 묻는 표현은
label_quality_flags.json과 review_training_data.html에서 원본과 대조합니다.

01~04: train 48, validation 12
05: test 20 (학습, 설정 조정, 모델 선택에 사용하지 않음)
06: excluded 10 (학습·평가에서 제외, 실제 파일도 실행에 불필요)
숫자 변형 및 유사 구성의 일부 가족을 보수적으로 같은 group_id로 묶었습니다.
그룹 정책은 manifest의 family_groups에 기록되어 있습니다.
이는 가능한 모든 의미적 변형을 수학적으로 판별했다는 보장은 아닙니다.

01~05 입력은 같은 PDF에서 추출한 300dpi 컬러 문제 PNG입니다.
위치: data/finetune/images/중1/
05의 정답 내용은 준비 검사, 토큰 검사, 모듈 검사에서 해석하지 않습니다.
단, 과거 2026-11-26 개발 실험에서 05의 16번이 사용된 기록이 있으므로
05 전체를 역사적으로 완전히 미사용한 최종 시험이라고 주장하지 않습니다.

2. 실행 위치와 환경
------------------
PowerShell의 프로젝트 루트에서 아래 명령을 실행합니다.
학습 Python: .\.venv\finetune\Scripts\python.exe
학습 환경의 패키지와 버전은 backend/requirements-finetune.txt에 있습니다.
GPU는 CUDA와 BF16을 지원해야 합니다. 두 모델은 순서대로 실행합니다.
GGUF, llama.cpp, FormulaNet, 웹앱 서버는 이 학습에서 사용하지 않습니다.

기본 Hugging Face 모델 폴더:
  .venv/finetune-models/Qwen3-VL-4B-Instruct
  .venv/finetune-models/Omni-Edu-4B
기준 revision은 코드의 MODELS와 각 실행의 run_config.json에 기록합니다.
네트워크 다운로드와 외부 업로드를 자동으로 하지 않습니다.

다른 환경에서 재현할 때 아래 입력 자료와 모델 폴더를 확인합니다.
  - data/finetune/labels/중1/의 01~05 TXT
  - data/finetune/images/중1/의 01~05 컬러 PNG
  - data/finetune/experiments/m1_shared_v2/manifest.json 및 split_final.csv
  - 위 두 Hugging Face 모델 폴더 (설치된 가상환경 자체는 새 PC에서 재구성)
manifest의 학습 입력 경로는 프로젝트 기준 상대 경로입니다.

3. CPU 검사 (GPU 모델을 올리지 않음)
----------------------------------
.\.venv\finetune\Scripts\python.exe -X utf8 -B backend/experiments/run_m1_qlora.py check --processors --modules --manifest $manifest

파일 존재·SHA256·그룹 누출·분할 수량·모델 revision을 검사합니다.
--processors: CPU에서 01~04 정답 길이를 검사합니다.
--modules: 실제 가중치 없이 meta 모델로 LoRA 모듈 이름을 검사합니다.
이 검사 통과는 GPU forward/backward 성공을 의미하지 않습니다.

4. 본 학습 전 3단계 시범 학습
-----------------------------------
먼저 Qwen:
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py smoke --model qwen --manifest $manifest

Qwen 프로세스가 종료된 다음 OmniEdu:
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py smoke --model omniedu --manifest $manifest

학습용 48개 안에서 긴 정답·큰 이미지 등을 포함해 3개를 고릅니다.
forward/backward, 유한한 손실, 기울기, 실제 어댑터 갱신, 저장을 검사합니다.
마지막 어댑터를 디스크에서 같은 기본 모델에 재로딩하여 가중치 일치와
추가 forward를 검사합니다. 별도 새 프로세스의 cold reload 검사와는 다릅니다.
result.json의 status=completed, reload_check.json의 status=passed를 확인하세요.
smoke 결과는 본 학습이나 최종 평가의 초기 어댑터로 재사용하지 않습니다.

5. 본 학습 (두 smoke를 모두 확인한 뒤)
-------------------------------------
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py train --model qwen --manifest $manifest

프로세스 종료 후:
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py train --model omniedu --manifest $manifest

각 명령은 새 기본 모델 + 새 LoRA에서 시작합니다.
기본 설정: NF4 4비트, double quantization, BF16, batch 1, r=4, alpha=8,
3 epochs(48 x 3 = 144 optimizer steps), learning rate=1e-4.
gradient checkpointing을 사용하고 학습 cache는 끕니다.
언어 모델 LoRA만 학습합니다. 이미지 인코더는 고정합니다.
OmniEdu는 일반 attention과 linear attention을 구분해 LoRA를 적용합니다.
고정된 이미지 인코더·입력 embedding·출력 head는 BF16으로 유지해 메모리를
절약하고, 텍스트 정규화 층 및 LoRA 정밀도는 임의로 낮추지 않습니다.
학습 전후 비교 양쪽에 같은 기본 모델 준비/정밀도 설정을 적용합니다.

입력 이미지 상한은 1,048,576 pixels, 최소는 65,536 pixels입니다.
정답 768 tokens, 전체 3072 tokens 상한이며 초과하면 자르지 않고 중단합니다.
이 수치는 8GB에서 성공한다는 보장이 아닙니다. 모델 구조와 이미지·정답
길이에 따라 메모리가 다르므로 smoke부터 실제 측정해야 합니다.
OOM 시 자동으로 해상도를 낮추거나 정답을 잘라 학습하지 않습니다.
다른 설정이 필요하면 글씨 판독을 확인하고 새 실험으로 시작하세요.
train에서 바꿀 수 있는 옵션 예시는 --epochs 3 --max-pixels 1048576 --learning-rate 0.0001입니다.

본 학습 명령에는 다음이 포함됩니다.
  1) 검증용 12문제의 학습 전 OCR
  2) 학습용 48문제만 학습
  3) 검증용 12문제의 학습 후 OCR
05 최종 시험은 실행하지 않습니다.

6. 결과와 중단 후 재개
---------------------
결과 폴더는 터미널에 출력됩니다.
  .venv/finetune-runs/m1_shared_<model>_<purpose>_<time>/

주요 파일:
  run_config.json                 모델·버전·분할 해시·학습 순서·설정
  manifest_snapshot.json          공통 데이터 메타데이터 스냅샷
  dataset_snapshot.jsonl          실제 학습/검증 정답 스냅샷 (05 정답 미포함)
  model_runtime.json              실제 GPU·양자화·학습 파라미터 수
  progress.json                   단계별 손실·기울기·시간·최대 메모리
  checkpoint-000001/              첫 단계 체크포인트
  checkpoint-000012/ ...          매 12단계 및 epoch 끝/마지막 저장
  checkpoint-000144/              기본 본 학습의 마지막 체크포인트
  base_validation.json            학습 전 검증 OCR
  adapter_validation.json         학습 후 검증 OCR
  comparison.html                 원본·정답·학습 전후 비교
  comparison.json                 지표와 원시 전후 출력
  review.csv                      본문·수식·숫자·부호·그림 오류 검토용
  result.json / failure.json      완료 또는 실패/중단 정보

optimizer, RNG와 진행 단계도 checkpoint의 training_state.pt에 저장합니다.
재개 예시 (아래 경로를 실제 체크포인트 경로로 바꿉니다):
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py train --model qwen --resume ".venv/finetune-runs/실제실행폴더/checkpoint-000048" --manifest $manifest

재개 결과는 새 continuation 폴더에 저장하며 이전 실행을 덮어쓰지 않습니다.
원본 TXT/이미지/manifest/학습 설정이 바뀌면 동일 실험 재개를 거부합니다.

7. 검증용 체크포인트 추가 비교
----------------------------
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py compare --model qwen --checkpoint ".venv/finetune-runs/실제실행폴더/checkpoint-000048" --manifest $manifest

compare는 01~04의 검증용 12문제만 사용합니다. 기본 설정의 본 학습을 마친 뒤에는
위 예시의 checkpoint-000048을 같은 실행의 checkpoint-000144로 바꿔 비교합니다.
CER은 표현 차이에도 영향을 받습니다. 숫자/부호 편집 거리는 진단용이며
수식의 수학적 동일성이나 그림 조건의 사실성을 자동 검증한 점수가 아닙니다.
comparison.html과 review.csv에서 누락·오인식·근거 없는 추가를 비교하세요.
학습 손실 감소만으로 OCR 개선을 결론 내리지 마세요.
최종 체크포인트를 자동으로 '성능이 가장 좋은 것'으로 선언하지 않습니다.

8. 최종 평가: 두 모델 선택을 먼저 고정
------------------------------------
검증 결과로 두 모델의 체크포인트와 설정을 선택한 뒤 실행합니다.
아래 실제실행폴더 부분을 각각의 실제 경로로 바꿔야 합니다.

.\.venv\finetune\Scripts\python.exe -X utf8 backend/experiments/run_m1_qlora.py lock-final --qwen-checkpoint ".venv/finetune-runs/Qwen실제실행폴더/checkpoint-000144" --omniedu-checkpoint ".venv/finetune-runs/OmniEdu실제실행폴더/checkpoint-000144" --manifest $manifest --output $selection

고정한 다음에만:
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py final --model qwen --manifest $manifest --selection $selection
.\.venv\finetune\Scripts\python.exe -X utf8 -u backend/experiments/run_m1_qlora.py final --model omniedu --manifest $manifest --selection $selection

각 final은 05의 20문제로 해당 모델의 기본/학습 후 출력을 비교합니다.
둘 모두 final_selection.json의 고정된 어댑터·설정·공통 분할을 사용합니다.
새 선택 파일을 만들어 반복 조정하면 그 데이터는 개발용으로 취급해야 합니다.
05는 기하 단원에 치우친 시험이므로 중학교 전체 OCR 성능의 대표값은 아닙니다.

9. 데이터 준비를 다른 PDF로 다시 해야 할 때만
------------------------------------------
이미 현재 manifest를 준비했다면 이 단계는 다시 실행할 필요가 없습니다.
다른 데이터나 PDF로 재준비할 때는 새 출력 폴더를 사용하세요.
PDF 준비에 필요한 pypdfium2는 backend/requirements-api.txt에 포함되어 있습니다.

.\.venv\api312\Scripts\python.exe -X utf8 -B backend/experiments/run_m1_qlora.py prepare --pdf "컬러원본.pdf" --output "새로운실험폴더"

이 준비기는 현재 중1 PDF의 1~16페이지, 두 열 문제 번호 배치에 맞춘 것입니다.
다른 판본/PDF에는 페이지 구성과 크롭을 먼저 점검해야 합니다.
기존 TXT·원본 JPG·분할 초안·manifest를 강제로 덮어쓰지 않습니다.

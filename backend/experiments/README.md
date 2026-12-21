# OCR 학습과 튜터 평가 도구

배포 모델의 구성과 실행 순서는 [OCR 실행 안내](../../docs/setup/OCR_TEAM_SETUP.md)를 따릅니다. 릴리스 설정과 이전 실험의 차이는 아래 표에서 확인할 수 있습니다.

| 목적 | 시작점 | 확인할 내용 |
| --- | --- | --- |
| 모델 서버 실행 | [실행기](serve_qwen_beta.py) · [서버 구현](qwen_beta/server.py) | `--release`로 팀 체크포인트 고정, `--check-only`로 모델 로딩 전 검증 |
| 중1 공통 자료로 추가 학습 | [훈련 절차](m1_shared_qlora_README.txt) · [실행기](run_m1_qlora.py) · [학습 모듈](m1_shared_ocr/) | Qwen·OmniEdu의 데이터 분할과 검수 기준, 학습 및 평가 |
| 문제 유형 분류 검증 | [원문 분류 평가](evaluate_raw_classifier.py) · [회귀 검사](audit_classification_regression.py) | 입력 변경에 따른 분류 결과와 회귀 사례 |
| 수학 풀이와 튜터 비교 | [모델 비교](compare_math_models.md) · [튜터 평가](evaluate_tutor.py) | [평가 방법과 결과](../../docs/evaluation/README.md)에 기록한 검증 범위 |

[Qwen·OmniEdu 하이브리드 실험](qwen_beta/HYBRID_OCR.txt)은 `--enable-omniedu`를 지정하는 이전 구성입니다. 기본 실행에서는 두 모델을 함께 쓰는 [자동 학습 제어기](qwen_beta/neon_auto_training.py)가 시작되지 않습니다. 관리자 교정 이력 저장과 학습 대기 자료 등록은 [OCR 검토 절차](../../docs/features/admin-ocr-review.md)에서 구분합니다.

[학습 의존성](../requirements-finetune.txt)은 [학생 API 환경](../README.md)과 분리합니다. 훈련 명령 중 `smoke`도 실제 학습을 수행하므로 데이터 분할과 출력 경로를 먼저 확인합니다.

# 딛고 문서 안내

[서비스 첫 화면](../README.md) · [팀 기여](contributions.md)

서비스 설계는 [시스템 구조](../README.md#architecture)에서, 구현 과정은 [사진 인식부터 다음 학습까지의 개발 기록](DEVELOPMENT.md)에서 살펴볼 수 있습니다. 직접 실행할 때는 [로컬 환경](setup/README.md)부터 시작합니다.

## 기술 선택과 실험

| 질문 | 실험과 근거 |
| --- | --- |
| 두 모델이 좌표의 부호를 다르게 읽으면 어떻게 처리할까? | [OCR 학습과 네 방식 비교, 본문·그림 분리](DEVELOPMENT.md#ocr-experiments) |
| 모델을 언제 부르고, 어떤 답변을 학생에게 보여 줄까? | [힌트 정책과 로컬 모델 6개 구성 비교](evaluation/README.md#local-tutor) |
| 같은 단원에서 틀린 두 학생에게 어떤 문제를 추천할까? | [추천 유형 160개에서 500개까지의 변경 기록](features/adaptive-learning.md#catalog-growth) |

## 설계와 저장

| 목적 | 문서 |
| --- | --- |
| 문제 입력에서 복습까지의 데이터 관계 | [학습 데이터 관계도](architecture/README.md) |
| 유형과 개념을 찾는 기준 | [문제은행과 조회 예제](architecture/DATABASE.md) |
| 학생 기록과 원본 사진 저장 | [Neon](architecture/neon-student-storage.md) · [Cloudflare R2](architecture/student-photo-r2.md) |
| 사진을 본문과 그림으로 분리 | [OCR 구성](setup/OCR_TEAM_SETUP.md) · [문제 패키지](features/WEB_PROBLEM_PACKAGE.md) |

## 기능별 안내

| 기능 | 문서 |
| --- | --- |
| 학생 웹과 Android | [기능 비교와 저장 범위](features/WEB_FEATURE_PARITY.md) · [계정 전환과 보호](features/WEB_FEATURE_PARITY.md#계정-전환과-보호) |
| 출제, 제출, 후속 학습 | [레벨테스트](features/LEVEL_TEST.md) · [문항별 진단 경로](features/DIAGNOSTIC_PATHS.md) |
| 개념 학습과 단원 연습 | [개념·예제와 학기별 시험](features/CONCEPTS.md) · [문항 생성 규칙](features/adaptive-learning.md) |
| 관리자 화면 | [OCR 검토](features/admin-ocr-review.md) · [문제 관리](features/admin-problem-management.md) |

## 실행과 검증

- [API·웹·앱 실행](setup/README.md) · [모델 설정과 환경별 명령](setup/local-development.md) · [OCR 학습과 실험](../backend/experiments/README.md)
- [복습 정책 전환과 복구](setup/REVIEW_POLICY.md) · [시연 점검표](evaluation/README.md#시연-점검표)
- [검증 결과 요약](../README.md#evidence) · [수학 판정 기준](evaluation/README.md#풀이-판정-기준) · [AI 튜터 품질](evaluation/README.md#ai-튜터-평가) · [웹·앱 통합 검증](evaluation/README.md#웹과-앱의-통합-검증)
- [검사 재현 방법](evaluation/README.md#재검증-방법) · [응답 시간과 성능 평가](evaluation/TUTOR_PERFORMANCE.md)

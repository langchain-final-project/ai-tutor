# 딛고 문서 안내

[서비스 첫 화면](../README.md) · [팀 기여](contributions.md)

처음 살펴본다면 **시스템 구조 → 풀이 검토 → 레벨테스트 → 평가 결과** 순서로 읽어 보세요. 직접 실행할 때는 [로컬 환경](setup/README.md)부터 시작합니다.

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
- [판정과 성능 평가 방법](evaluation/TUTOR_PERFORMANCE.md) · [12월 13일 검사](evaluation/README.md#12월-13일) · [12월 14일 검사](evaluation/README.md#12월-14일)
- [사진 인식부터 다음 학습까지의 개발 기록](DEVELOPMENT.md)

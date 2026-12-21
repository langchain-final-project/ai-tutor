# 딛고 서버

[프로젝트 홈](../README.md) · [구성별 실행](../docs/setup/README.md) · [데이터 관계도](../docs/architecture/README.md)

학생과 관리자의 권한을 확인하고 문제 인식, 풀이 검토, 진단 및 복습을 연결하는 FastAPI 서버입니다. 학생 웹과 Android는 같은 API를 사용합니다.

## 코드 읽는 순서

| 궁금한 점 | 진입점 | 확인할 기준 |
| --- | --- | --- |
| 요청한 학생과 기록 소유자가 같은가 | [학생 API](app/student_api.py) · [인증](app/auth.py) | 쿠키 세션, 권한, 계정 전환 |
| 사진이 어떻게 문제로 확정되는가 | [OCR 작업](app/ocr_jobs.py) · [사진 처리](app/ocr/pipeline.py) | 원본 이미지, 영역, 학생이 확인한 버전 |
| 첫 오류와 입력 확인을 어떻게 구별하는가 | [튜터 세션](app/tutor/session_service.py) · [줄별 판정](app/tutor/step_feedback.py) | 입력 출처, 수학적 검증, 도움 범위 |
| 어떤 문제를 다시 내는가 | [레벨테스트](app/tutor/level_test.py) · [진단](app/db/diagnostics.py) | 현재 진도, 유형별 수행 근거, 노출 이력 |
| 복습은 언제 시작하는가 | [학습 경로](app/db/learning_paths.py) · [복습 정책](../docs/setup/REVIEW_POLICY.md) | 독립 풀이 단계 또는 직전 복습의 완료 시점과 도움 이력 |

## 개발 환경

저장소 루트에서 Python 3.12 가상환경을 활성화한 후 실행합니다. 서버와 모델 학습은 의존성이 달라 각각의 환경을 사용합니다.

```bash
python -m pip install -e "./backend[test]" -r backend/requirements-api.txt
python -m pytest -q backend/tests/test_level_tests.py backend/tests/test_step_feedback.py
```

학생 API가 필요한 경우 [Docker로 실행](../docs/setup/README.md)하거나 [로컬 모델과 API 연결](../docs/setup/local-development.md)을 따릅니다. 배포 구성의 사전 검사는 서버를 시작하지 않습니다.

```bash
python backend/scripts/run_student_api.py --release --check-only
```

릴리스용 환경 변수, 모델 경로와 DB 설정이 누락되면 사전 검사가 실패합니다. 모델 파일과 API 키는 소스 저장소에서 제공하지 않습니다.

## 검증과 운영

- [문제은행 준비](../docs/architecture/DATABASE.md) · [학생 DB와 사진 저장](../docs/architecture/neon-student-storage.md) · [마이그레이션](migrations/README.md)
- [모델 버전](ocr_release.json) · [OCR 구성](../docs/setup/OCR_TEAM_SETUP.md) · [실험 도구](experiments/README.md)
- [판정 및 응답 시간 평가](../docs/evaluation/TUTOR_PERFORMANCE.md) · [검증 결과](../docs/evaluation/README.md)

전체 검사는 저장소 루트에서 `python -m pytest -q backend/tests`로 실행합니다. PostgreSQL 전용 통합 검사는 비어 있는 로컬 테스트 DB에서만 실행하세요.

[GitHub Actions](../.github/workflows/backend.yml)는 테스트 파일을 이름순으로 정렬해 8개 작업에 번갈아 배정합니다. 작업별 제한은 60분입니다. 첫 작업에서는 구문 검사와 서버 재시작 전후의 풀이·피드백 일치 여부도 확인합니다.

<p align="center">
  <img src="mobile/assets/didgo-launcher.png" width="92" alt="딛고 로고">
</p>

<h1 align="center">딛고 · DIDGO</h1>
<p align="center"><strong>어디서 틀렸는지 찾고, 다음 문제는 스스로 풀도록 돕는 중학 수학 AI 튜터</strong></p>
<p align="center">KDT 최종 프로젝트 · TEAM 111 · 4인 개발 · 2026.11 – 2026.12</p>
<p align="center">
  <a href="#screens">서비스 화면</a> ·
  <a href="#architecture">시스템 구조</a> ·
  <a href="#engineering">문제 해결</a> ·
  <a href="#evidence">검증</a> ·
  <a href="docs/contributions.md">팀 기여</a> ·
  <a href="#start">실행</a>
</p>

---

**같은 오답에도 필요한 힌트는 다릅니다.** 연립방정식 문제에서 인원수를 잘못 세운 학생에게는 두 수의 관계를, 식은 맞지만 부호를 놓친 학생에게는 두 식을 빼는 과정을 다시 묻습니다.

딛고는 학생이 확인한 문제와 풀이를 한 줄씩 대조합니다. 처음 틀린 줄을 고치면 비슷한 문제를 제시하고, 도움 없이 해결한 기록을 다음 복습에 반영합니다.

<a id="screens"></a>

## 한 문제에서 다음 학습까지

| 웹에서 학습 시작 | 태블릿에서 손글씨로 풀기 |
| :---: | :---: |
| [![딛고 웹 홈의 질문하기, 복습 노트, 개념 학습과 레벨테스트](docs/assets/web-home.jpg)](docs/assets/web-home.jpg) | [![원기둥과 구의 부피 문제를 보며 필기판에 식을 작성하는 모습](docs/assets/handwriting.png)](docs/assets/handwriting.png) |
| 오늘의 복습, 개념 학습, 실력 진단 중 선택 | 사진 속 문제와 내 풀이를 나란히 확인 |

| ① 문제 인식 | ② 풀이 검토 |
| :---: | :---: |
| [![촬영한 문제와 OCR이 읽은 수식 대조](docs/assets/ocr.png)](docs/assets/ocr.png) | [![확인된 줄과 추가 확인이 필요한 줄을 구분한 결과](docs/assets/step-feedback.png)](docs/assets/step-feedback.png) |
| 사진에서 읽은 문장과 수식을 학생이 확인·수정 | 검증한 줄, 첫 오류, 판독 보류를 구분 |
| **③ 레벨테스트** | **④ 오늘 할 학습** |
| [![현재 진도까지 출제된 레벨테스트 10문항](docs/assets/level-test.png)](docs/assets/level-test.png) | [![오늘 복습할 유형과 1·2·3차 복습 단계](docs/assets/review.png)](docs/assets/review.png) |
| 오답·미응답 유형을 확인하고 보충 문제로 이동 | 독립 풀이 이후 단계별로 예약한 새 문항에 도전 |

손글씨 화면에서는 정답 8을 구했고, 풀이 검토 화면에서는 같은 문제에 4를 입력했습니다. 이미지를 누르면 크게 볼 수 있습니다.

[단원별 개념과 예제 화면](docs/assets/concept.png) · [웹과 Android 기능 비교](docs/features/WEB_FEATURE_PARITY.md) · [관리자 OCR 검토](docs/features/admin-ocr-review.md)

<a id="architecture"></a>

## 시스템 구조

```mermaid
flowchart TB
    W["학생 웹 · React"] --> API
    M["Android · React Native"] --> API
    A["관리자 웹 · React"] --> API
    API["FastAPI · 세션과 권한 확인"]
    API --> O["사진과 수식 인식<br/>Qwen · Terra"]
    API --> T["풀이 검증과 힌트<br/>LangGraph · SOL"]
    API --> L["개인별 학습<br/>진단 · 지식그래프 · 복습"]
    O --> R[("Cloudflare R2<br/>문제 사진과 그림")]
    O --> DB
    T --> DB
    L --> DB
    DB[("Neon PostgreSQL<br/>문제은행 · 풀이 · 학습 이력")]
    classDef navy fill:#14294d,color:#fff,stroke:#14294d
    classDef yellow fill:#ffe469,color:#12254c,stroke:#d0ac21
    class W,M,A navy
    class API yellow
```

- **웹과 앱** · React와 TypeScript로 만든 튜터 화면을 Android 앱에 번들로 포함합니다. 사진 선택, 녹음, 인증은 네이티브 계층에서 처리합니다.
- **문제 인식** · PP-DocLayout으로 영역을 나눈 뒤 Qwen이 본문과 수식을 읽습니다. 그림 해석이 필요한 경우 Terra가 조건 후보를 보완합니다.
- **풀이 검토** · 수학 검증기가 식의 동치와 조건을 검사하고, 공통 튜터 정책이 도움 범위를 정합니다. 추가 설명이 필요하면 SOL을 호출합니다.
- **저장** · 팀 배포 구성은 Neon과 R2를 사용합니다. 로컬 학생 API는 SQLite로도 실행할 수 있습니다.

[데이터 관계도와 요청 흐름](docs/architecture/README.md) · [문제은행](docs/architecture/DATABASE.md) · [OCR 모델 구성](docs/setup/OCR_TEAM_SETUP.md)

<a id="engineering"></a>

## 구현 과정에서 해결한 문제

| 관찰한 문제 | 설계 및 구현 | 근거 |
| --- | --- | --- |
| 같은 점의 좌표를 두 모델이 `b`와 `−b`로 다르게 읽음 | 본문과 그림을 따로 읽고 학생이 원본과 대조할 수 있도록 조건의 출처를 보존 | [OCR 방식 비교](docs/DEVELOPMENT.md#같은-사진-12장으로-비교한-네-가지-방법) |
| 중간식이 틀려도 마지막 답은 맞을 수 있음 | 첫 오류에서 검토를 멈추고, 그 줄에 의존하는 뒷줄은 판정 보류 | [줄별 피드백](backend/app/tutor/step_feedback.py) |
| 사진을 다시 읽을 때 학생이 고친 풀이가 사라짐 | 줄마다 입력 출처를 구분하고 재인식 대상과 직접 수정한 내용을 분리 | [풀이 출처 판별](backend/app/tutor/step_source.py) |
| 두 기기에서 같은 시험을 풀면 나중 요청이 먼저 쓴 답을 덮어쓸 수 있음 | 문항 버전 비교 후 충돌하는 답을 학생이 선택. 제출은 미응답을 포함해 일괄 검증 | [회차 저장](backend/app/db/level_tests.py) |
| 힌트를 받아 푼 문제와 스스로 푼 문제를 같은 성취로 집계 | 도움 없이 푼 기록을 구분하고, 도움을 받아도 독립 풀이 단계의 검증을 마치면 복습 예약 | [학습 경로](backend/app/db/learning_paths.py) |

**레벨테스트 출제 예시** · 현재 단원 4문항, 누적 핵심 3문항, 선수 유형 3문항을 우선 배정합니다. 다음 회차에는 오답 유형 재확인, 미탐색 유형, 난이도 도전 순으로 4·3·3을 적용합니다. 후보가 부족할 때는 [재배분 규칙](docs/features/LEVEL_TEST.md)에 따라 조정합니다.

[풀이 기록과 진단 결과가 저장되는 방식](docs/architecture/README.md) · [두 기기에서 답이 달라진 경우](docs/features/LEVEL_TEST.md#두-기기에서-같은-문항을-수정할-때)

<a id="evidence"></a>

## 검증 기록

### 수학 검증기의 판정 변화

2026년 12월 13일과 14일, 같은 [수학 19문항](backend/experiments/fixtures/independent_math.json)에 정상 풀이와 오류 풀이를 하나씩 제출했습니다. OCR과 외부 모델을 끄고 텍스트로 검사한 결과, **기대한 판정과 일치한 풀이가 38건 중 18건에서 38건으로 늘었습니다.**

![정상 풀이 완료 7건에서 19건, 오류 검출 11건에서 19건으로 증가. 부분 판정 4건과 보류 16건은 각각 0건으로 감소](docs/assets/solution-verdicts.svg)

첫 검사에서 보류한 16건과 일부만 인정한 4건을 살펴보고 유형별 규칙을 보완했습니다. 가령 두 직각변의 길이가 본문에 있으면 [그림 없이도 빗변을 검산](docs/DEVELOPMENT.md#그림-없이-빗변을-검산한-사례)합니다.

두 검사에서 오답을 정답으로 인정한 경우는 각각 0건입니다. 같은 표본으로 규칙을 수정하고 재검사했으므로 새로운 문제에서의 정확도는 별도로 평가해야 합니다.

### 12월 14일 추가 검증

| 검증 대상 | 확인한 결과 |
| --- | --- |
| 중1~중3 수학 판정 | 2,020건 일치 · 정상 1,792건, 오답 114건, 판독 보류 114건 |
| 대단원 19개 튜터 시나리오 | 두 실행에서 각각 190건 수행, 최초 자동 통과 188건과 검토 대상 2건 |
| 풀이 판정·첫 오류 위치·완료 상태 | 두 실행에서 각각 57건 중 57건 일치 |

두 실행은 후속 질문 19건만 다르고 171건이 겹칩니다. 실제 학생의 학습 효과는 이 검사로 측정하지 않았습니다.

[판정 기준](docs/evaluation/README.md#풀이-판정-기준) · [재현 명령](docs/evaluation/README.md#재검증-방법) · [모델 평가와 한계](docs/evaluation/README.md#12월-14일) · [응답 시간 측정](docs/evaluation/TUTOR_PERFORMANCE.md)

<a id="start"></a>

## 실행과 개발

저장소 루트에서 Node.js 24와 npm으로 웹을 빌드할 수 있습니다. 아래 명령은 모델을 호출하지 않습니다.

```bash
npm --prefix frontend ci
npm --prefix frontend run build
```

로그인과 학습 기능에는 학생 API가 필요합니다. [로컬 실행 순서](docs/setup/README.md)에 따라 API를 먼저 시작하고 웹 또는 Android 앱을 연결하세요. 사진 인식과 생성형 힌트에는 별도 모델 설정이 필요하며 외부 API 사용료가 발생할 수 있습니다.

| 경로 | 안내 |
| --- | --- |
| [backend/](backend/README.md) | Python 3.12, FastAPI, OCR과 수학 검증, DB 마이그레이션 |
| [frontend/](frontend/README.md) | React, Vite, 학생 및 관리자 웹 |
| [mobile/](mobile/README.md) | React Native, Expo, Android와 공유 번들 |
| [data/](data/examples/README.md) | 문제은행, 학습 자료, 도형 문제 예시 |
| [docs/](docs/README.md) | 시스템 설계, 기능별 문서, 실행 방법, 평가 및 [개발 기록](docs/DEVELOPMENT.md) |

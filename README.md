<p align="center">
  <img src="mobile/assets/didgo-launcher.png" width="92" alt="딛고 로고">
</p>

<h1 align="center">딛고 · DIDGO</h1>
<p align="center"><strong>어디서 틀렸는지 찾고, 다음 문제는 스스로 풀도록 돕는 중학 수학 AI 튜터</strong></p>
<p align="center">KDT 최종 프로젝트 · TEAM 111 · 4인 개발</p>
<p align="center">
  <a href="#screens">서비스 화면</a> ·
  <a href="#architecture">시스템 구조</a> ·
  <a href="#engineering">기술 선택과 실험</a> ·
  <a href="#evidence">통합 검증</a> ·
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

## 기술 선택과 실험

### 1. 사진 인식 · 같은 좌표를 두 모델이 다르게 읽으면?

반비례 그래프에서 Qwen은 한 점의 세로 좌표를 `b`로, OmniEdu는 `−b`로 읽었습니다. 다른 점 `(6, 4)`은 OmniEdu만 찾았습니다. **각 값이 원본의 어느 위치에서 나왔는지** 학생이 확인할 수 있도록 인식 방식을 바꿨습니다.

```mermaid
flowchart LR
    A["기존<br/>기본 모델 비교"] --> B["1차<br/>추가 학습과<br/>입력 조정"]
    B --> C["2차<br/>네 방식 비교"]
    C --> D["3차<br/>두 판독을 병합하고<br/>충돌 표시"]
    D --> E["4차<br/>본문과 그림을<br/>분리해 인식"]
    classDef navy fill:#14294d,color:#fff,stroke:#14294d
    classDef yellow fill:#ffe469,color:#12254c,stroke:#d0ac21
    class A navy
    class E yellow
```

**1차**에서 추가 학습한 두 모델은 잘라낸 도형의 26°를 각각 25°와 36°로 읽었습니다. 학습할 때처럼 문제 전체를 입력하도록 바꾸고, **2차**에서는 같은 사진 12장을 네 방식으로 읽었습니다. 사람이 검수한 좌표·길이·표의 값 등 42개 조건을 기준으로 비교했습니다.

| 2차 비교 방식 | 일치 | 오인식 | 누락 | 충돌 |
| --- | ---: | ---: | ---: | ---: |
| 기본 Qwen | 23 | 6 | 13 | 0 |
| Qwen + FormulaNet + OmniEdu | 26 | 5 | **2** | 9 |
| Qwen으로 영역 재판독 | 21 | 3 | 18 | 0 |
| Qwen + OmniEdu | **28** | 3 | 8 | 3 |

Qwen과 OmniEdu 조합은 기본 Qwen보다 도형 조건을 4개 더 맞혔지만 그래프 조건은 1개 덜 맞혔습니다. **3차**에서는 판독이 다르면 두 원문을 모두 남기고 충돌을 표시했습니다.

**4차 배포 구성**에서는 PP-DocLayout으로 영역을 찾고 Qwen이 본문·수식·표를, Terra가 그림을 검토합니다. 학생이 원본과 대조해 확정한 조건으로 풀이를 시작합니다.

[실험별 실패 사례와 배포 근거](docs/DEVELOPMENT.md#ocr-experiments) · [문제 확인 화면](docs/features/WEB_PROBLEM_PACKAGE.md) · [재인식 때 직접 고친 줄 보존](backend/app/tutor/step_source.py)

### 2. AI 튜터 · 언제 모델을 부르고, 어떤 답변을 보여 줄까?

학생이 `2x + 6 = 12`에서 `2x = 18`로 넘어갔다면 “양변에서 6을 빼면 오른쪽에는 얼마가 남을까?”라고 되물을 수 있습니다. 이처럼 오류를 특정할 수 있는 상황부터 공통 규칙으로 힌트를 제공했습니다.

![모델 호출은 기준 45회, 1차 42회, 2차 27회. 별도 응답 평가에서 중대 오류는 모델 원문 11건, 학생에게 표시한 답변 2건](docs/assets/tutor-policy.svg)

| 단계 | 확인한 내용과 설계 결정 |
| --- | --- |
| 기존 → 1차 | Qwen3 4B Instruct를 사용하는 튜터에 같은 상황 18개를 세 번씩 제시했습니다. 상수항 부호 오류를 규칙으로 처리하자 모델 호출이 45회에서 42회로 줄었습니다. |
| 2차 | 분배법칙과 나눗셈 등 다섯 상황을 추가해 모델 호출을 **27회로 줄였습니다(기존 대비 40% 감소)**. |
| 3차 | 별도 실험에서 모델 이름을 가리고 로컬 모델 6개 구성의 답변을 9건씩 검토했습니다. 계산 실수·잘못된 오류 지적·힌트의 정답 노출이 있는 답변은 출력 검증 후 **11건에서 2건**으로 줄었습니다. |
| 4차 · 배포 | 수학 검증기가 [처음 틀린 줄](backend/app/tutor/step_feedback.py)을 찾고 그 줄에 의존하는 뒷줄은 보류합니다. 추가 설명은 SOL이, 그림과 유형 검토는 Terra가 맡습니다. |

[모델별 점수와 남은 오류 2건](docs/evaluation/README.md#local-tutor) · [배포 구성의 응답 품질](docs/evaluation/README.md#ai-튜터-평가) · [응답 시간 측정](docs/evaluation/TUTOR_PERFORMANCE.md)

### 3. 맞춤 학습 · 같은 단원에서 틀린 두 학생에게 어떤 문제를 줄까?

연립방정식 문장제에서 반복해서 틀린 단계를 기준으로 보충 문제를 다르게 골랐습니다. 보충과 독립 풀이, 세 번의 복습까지 이어가려면 같은 유형에서도 매번 새 문제를 제공할 수 있어야 합니다.

```mermaid
flowchart TB
    S["연립방정식 문장제"] --> A["학생 A · 총금액을 식으로 옮길 때 오류"]
    S --> B["학생 B · 한 문자를 없앨 때 부호 오류"]
    A --> P["조건 두 개로 식 세우기"]
    B --> Q["가감법으로 한 문자 소거하기"]
    P --> I["각자 새 문항으로 독립 풀이"]
    Q --> I
    I --> R["직전 단계 완료 후 1일 → 3일 → 7일 간격으로 복습"]
    classDef navy fill:#14294d,color:#fff,stroke:#14294d
    classDef yellow fill:#ffe469,color:#12254c,stroke:#d0ac21
    class S navy
    class P,Q yellow
```

**중학교 수학 24개 단원**에서 1·2차에는 대수와 도형, 통계 탐구 유형을 늘렸습니다. 3차에는 오류와 도움 이력을 지식그래프 기반 추천에 연결했고, 4차에는 도형 3유형에 복습 문항 42개를 추가했습니다.

![기존부터 4차까지 지원 유형은 160개, 222개, 305개, 497개, 500개. 추천 항목은 917건에서 3,239건, 직접 연결한 개념은 137개에서 293개로 확대](docs/assets/catalog-growth.svg)

추천 항목 3,239건에 사용한 원본은 중복을 제외하면 3,204개입니다. [가상 학생 두 명의 통합 테스트](backend/tests/test_personalized_learning_flow.py)에서는 시간을 앞당겨 각자 서로 다른 원본 5개를 받고 재로그인 후에도 복습 예약이 유지되는지 확인했습니다.

[단계별 커밋과 집계 기준](docs/features/adaptive-learning.md#catalog-growth) · [레벨테스트 4·3·3 출제와 재배분](docs/features/LEVEL_TEST.md) · [학습 기록과 추천의 관계](docs/architecture/README.md)

<a id="evidence"></a>

## 서비스 신뢰성과 통합 검증

### 수학 검증기의 판정 변화

[별도 출제한 19문항](backend/experiments/fixtures/independent_math.json)에 정상 풀이와 오류 풀이를 하나씩 준비했습니다. OCR과 외부 모델을 끄고 같은 텍스트를 제출했을 때 **기대와 일치한 판정이 38건 중 18건에서 38건으로 늘었습니다.**

![정상 풀이 완료 7건에서 19건, 오류 검출 11건에서 19건으로 증가. 부분 판정 4건과 보류 16건은 각각 0건으로 감소](docs/assets/solution-verdicts.svg)

처음 보류한 16건과 일부만 인정한 4건을 검토해 유형별 규칙을 보완했습니다. 예를 들어 두 직각변의 길이가 본문에 있으면 [그림 없이 빗변을 검산](docs/DEVELOPMENT.md#그림-없이-빗변을-검산한-사례)합니다. 두 검사 모두 오답을 정답으로 인정한 경우는 0건입니다. 규칙을 고칠 때 사용한 표본이므로 새 문항에 대한 정확도는 별도로 평가해야 합니다.

### 판정부터 웹·앱 이어 풀기까지

| 검증 대상 | 확인한 결과 |
| --- | --- |
| [수학 검증기](docs/evaluation/README.md#풀이-판정-기준) | 중1~중3 대단원 19개에서 **2,020건 모두 기대와 일치**했습니다. 정답 1,792건, 오답 114건, 판독 보류 114건입니다. |
| [배포 튜터의 응답 품질](docs/evaluation/README.md#ai-튜터-평가) | 두 번의 평가에서 각각 190건 중 188건이 최초 자동 검사를 통과했습니다. 풀이 57건은 두 번 모두 판정·첫 오류 위치·완료 상태가 일치했습니다. |
| [문제은행과 원본 이미지](backend/scripts/check_bank_assets.py) | 중1~중3 문항 30,339건의 원본 연결을 확인했습니다. 검사한 이미지 33,649개에서 손상을 발견하지 못했습니다. |
| [웹과 Android의 학습 기록](docs/evaluation/README.md#웹과-앱의-통합-검증) | Chrome에서 시작한 일차방정식을 Android 에뮬레이터에서 풀고 서버를 재시작했습니다. 웹에 두 줄의 풀이와 완료 상태, 다음 문제가 남았습니다. |
| [저장 실패와 계정 전환](docs/features/WEB_FEATURE_PARITY.md#답안-저장과-복구) | 자동 검사로 저장 응답 유실 시 답안 복구, 두 기기의 답안 충돌 처리, 다른 계정으로 바뀐 탭의 요청 차단을 확인했습니다. |

튜터 평가 두 번은 171건이 겹칩니다. 매번 검토 대상으로 남은 2건은 사람이 의미를 확인한 뒤 평가 기준을 보완해 저장된 응답으로 다시 검사했습니다. 실제 학생의 학습 효과는 측정하지 않았습니다.

[평가 조건과 재현 명령](docs/evaluation/README.md#재검증-방법) · [웹·앱 시연 점검표](docs/evaluation/README.md#시연-점검표) · [두 기기에서 답이 달라진 경우](docs/features/LEVEL_TEST.md#두-기기에서-같은-문항을-수정할-때)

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

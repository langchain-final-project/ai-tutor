# 딛고 웹

[프로젝트 홈](../README.md) · [로컬 실행](../docs/setup/README.md) · [웹과 앱 기능 비교](../docs/features/WEB_FEATURE_PARITY.md)

React, TypeScript, Vite 기반의 학생 및 관리자 웹입니다. 학생은 문제 사진을 확인하고 풀이를 제출합니다. 관리자는 문제은행과 OCR 교정 기록을 검토합니다.

![학생 홈에서 복습, 질문, 레벨테스트를 선택하는 화면](../docs/assets/web-home.jpg)

## 실행

Node.js 24와 npm을 준비하고 [학생 API](../docs/setup/README.md)를 먼저 시작합니다. 아래 명령은 저장소 루트 기준입니다.

```bash
npm --prefix frontend ci
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

[학생 홈](http://127.0.0.1:5173/home) · [로그인](http://127.0.0.1:5173/login) · [관리자](http://127.0.0.1:5173/admin)

[Vite 프록시](vite.config.ts)는 `/api` 요청을 기본적으로 `127.0.0.1:8000`으로 전달합니다. 다른 포트를 쓰면 루트 설정의 `API_PORT`를 확인하세요. 별도 서버는 프론트엔드 설정의 `DIDGO_API_ORIGIN`으로 지정할 수 있습니다.

## 기능별 파일

| 기능 | 주요 코드 |
| --- | --- |
| 로그인, 화면 전환과 계정 보호 | [진입점](src/main.tsx) · [학생 홈](src/HomePage.tsx) · [세션 관리](src/web-session.ts) |
| 문제 인식 및 학생 확인 | [사진 검토](src/ProblemReviewPage.tsx) · [OCR 진행 상태](src/api/ocrStream.ts) |
| 질문하기와 줄별 피드백 | [튜터 작업 화면](src/TutorWorkspace.tsx) · [필기판](src/components/TutorHandwritingPad.tsx) |
| 레벨테스트 | [회차와 결과](src/LevelTestScreen.tsx) · [답안 임시 저장과 충돌 처리](src/useLevelTestRound.ts) |
| 단원 연습과 기록 | [개념·예제와 학기별 시험](../docs/features/CONCEPTS.md) · [내 학습](src/WebLearning.tsx) |
| 관리자 검토 | [관리 화면](src/AdminPage.tsx) · [OCR 검토 절차](../docs/features/admin-ocr-review.md) |

## 저장이 끊겼을 때

웹 레벨테스트는 서버가 확인하지 않은 답만 탭의 `sessionStorage`에 보관합니다. 같은 계정으로 같은 탭에서 회차를 다시 열면 복구된 내용을 검토할 수 있습니다. 다른 기기의 저장 버전이 앞서면 어느 답을 유지할지 학생에게 묻습니다. 탭을 닫거나 브라우저가 저장소 접근을 차단한 경우에는 복구를 보장할 수 없습니다.

다른 탭에서 계정이 바뀌면 이전 화면을 닫습니다. 서버도 요청한 계정과 쿠키의 실제 계정을 대조하므로 웹과 서버를 함께 갱신하고 기존 탭을 새로고침하세요.

## 검사

```bash
node --test frontend/*.test.mjs frontend/tests/*.test.cjs frontend/tests/*.test.mjs
npm --prefix frontend run build
```

Android가 공유하는 화면을 변경했다면 [모바일 번들 갱신과 검사](../mobile/README.md)까지 진행합니다.

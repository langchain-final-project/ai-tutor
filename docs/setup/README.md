# 딛고 실행 가이드

[프로젝트 홈](../../README.md) · [백엔드](../../backend/README.md) · [웹](../../frontend/README.md) · [Android](../../mobile/README.md)

저장소 루트에서 실행합니다. 웹과 앱은 Node.js 24와 npm, 컨테이너는 Docker Compose를 사용합니다. API를 직접 실행할 때는 [Python 3.12 개발 환경](local-development.md)을 준비합니다.

| 확인할 범위 | 실행 방법 |
| --- | --- |
| 웹 빌드와 개념 콘텐츠 검사 | 아래 **처음 실행할 때**의 npm 명령만 실행 |
| 회원가입, 레벨테스트, 학습 기록 | **로컬 학생 API** → **화면 연결** |
| 사진 인식과 모델 힌트 | [OCR 릴리스](OCR_TEAM_SETUP.md) → **화면 연결** |
| Mac의 기존 Qwen·OmniEdu 조합 비교 | [Mac 실험 환경](LOCAL_MAC_HYBRID.md#기존-하이브리드-실험) |
| Android 전용 계정과 데이터 분리 | [미리보기 DB](android-preview.md) |

## 처음 실행할 때

```bash
npm --prefix frontend ci
npm --prefix frontend run test:concepts
npm --prefix frontend run build
```

Android를 개발하면 `npm --prefix mobile ci`도 실행합니다. 앱의 공유 튜터 번들을 다시 만들 때는 두 프로젝트의 의존성이 모두 필요합니다.

학생 API를 연결할 때는 운영체제에 맞는 명령으로 [환경 설정 예시](../../.env.example)를 복사합니다. 기존 `.env`가 있으면 필요한 항목만 비교해 추가합니다.

```bash
# macOS와 Linux
test -f .env || cp .env.example .env
```

```powershell
# Windows PowerShell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

**로컬 SQLite를 쓸 때는** 예시의 PostgreSQL 주소를 지우고 `DATABASE_URL`, `NEON_DATABASE_URL`, `DIDGO_STUDENT_R2_*`를 비웁니다. 셸에 같은 이름의 변수가 남아 있는지도 확인합니다. 기존 계정과 기록을 유지하려면 사용하던 Compose 프로젝트 이름과 DB 볼륨을 확인합니다.

## 로컬 학생 API

[기본 구성](../../compose.yaml)에 [학생용 구성](../../compose.solution-flow.yaml)을 더하면 SQLite에 학생 기록을 저장하고 저장소의 문제은행을 읽기 전용으로 연결합니다. 사진 인식은 이전 `qwen-omniedu` 조합입니다. **배포 모델을 실행할 때는 이 단계를 건너뛰고 [릴리스 절차](OCR_TEAM_SETUP.md)를 따릅니다.** 두 구성을 함께 적용하지 않습니다.

```bash
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
```

[API 상태](http://127.0.0.1:8000/health)에서 기본 포트의 응답을 확인합니다. 모델 연결과 학생 사진 저장은 별도로 검증합니다. 백엔드를 수정했다면 같은 명령으로 이미지를 다시 빌드합니다.

## 화면 연결

```bash
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

[학생 웹](http://127.0.0.1:5173/home)을 엽니다. [Vite 프록시](../../frontend/vite.config.ts)는 `/api` 요청을 기본적으로 로컬 `API_PORT` 포트로 전달합니다. 프런트엔드에 `DIDGO_API_ORIGIN`을 설정했다면 해당 주소가 우선합니다.

[Android 실행 안내](../../mobile/README.md)에 따라 앱에 같은 학생 API 주소를 연결합니다. 기기에서 `127.0.0.1`로 개발 PC에 연결하려면 포트 전달이 필요합니다. 웹과 앱이 같은 학습 기록을 보려면 두 환경에서 동일한 DB를 사용하는 API와 같은 학생 계정으로 접속해야 합니다.

## 종료

개발 서버는 터미널에서 Ctrl+C로 종료합니다. 로컬 학생 API를 내릴 때는 실행에 사용한 Compose 파일을 그대로 지정합니다. DB 볼륨을 보존하려면 `-v`를 붙이지 않습니다.

```bash
docker compose -f compose.yaml -f compose.solution-flow.yaml down
```

[서버 개발과 모델 비교](local-development.md) · [복습 정책 전환과 복구](REVIEW_POLICY.md) · [태블릿 웹 확인](../evaluation/README.md#태블릿-웹-확인) · [시연 점검표](../evaluation/README.md#시연-점검표)

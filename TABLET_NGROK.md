# 태블릿에서 로컬 웹 확인

현재 유지하는 방식은 **Qwen OCR로 본문·수식과 원본 크롭 이미지를 저장하고,
확인된 본문과 원본 그림을 튜터 단계에서 Terra에 전달**하는 흐름이다.
OCR 자체에서 Terra 조건 추출을 자동 실행하는 이전 실험 경로와 구분한다.

태블릿에서는 ngrok이 표시한 HTTPS 주소 뒤에 `/home`을 붙여 접속하고 기존 계정으로 로그인한다.
PC, Qwen 서버, 백엔드, 프론트엔드, ngrok을 계속 실행해야 한다.
ngrok 안내 화면이 나타나면 Visit Site를 누른다. 로컬 주소와 공개 주소의 로그인 세션은 별도다.
공개 연결에는 사용자가 명시적으로 동의했으며 기존 앱의 로그인 보호를 유지한다.

## PowerShell 터미널 1: Qwen 서버 (8091)

```powershell
cd "C:\Users\gkoh\.vscode\KDT\ai-tutor"
& .\.venv\finetune\Scripts\python.exe -B -X utf8 -u backend/experiments/serve_qwen_beta.py
```

## 터미널 2: 백엔드 API (8000)

```powershell
cd "C:\Users\gkoh\.vscode\KDT\ai-tutor"
& .\.venv\api312\Scripts\python.exe -B -X utf8 -u backend/scripts/run_student_api.py
```

기존 `.env`의 DB·키 설정을 사용한다. 비밀값을 채팅이나 공개 설정에 복사하지 않는다.

## 터미널 3: 프론트엔드 (5173)

```powershell
cd "C:\Users\gkoh\.vscode\KDT\ai-tutor"
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

## 터미널 4: ngrok

이미 실행 중인 터널이 있으면 중복 실행하지 않는다. 새로 실행할 때는:

```powershell
cd "C:\Users\gkoh\.vscode\KDT\ai-tutor"
& .\.venv\ngrok\ngrok.exe http http://127.0.0.1:5173 --host-header=localhost:5173 --inspect=false
```

인증은 기존 `%LOCALAPPDATA%/ngrok/ngrok.yml`을 사용한다. 인증 토큰은 실행 명령에 넣지 않는다.
5173 웹 주소의 `/api` 요청은 Vite 프록시를 통해 8000으로 전달된다. Qwen 8091은 직접 공개하지 않는다.
`--host-header`는 Vite에 로컬 호스트 헤더를 전달하므로 모든 호스트를 허용하는 설정이 필요 없다.

현재 터널의 HTTPS 주소는 PC에서 `http://127.0.0.1:4040/api/tunnels`로 확인할 수 있다.
백그라운드 실행 PID는 `.venv/ngrok/tablet.pid`, 로그는 `.venv/web-logs/ngrok-tablet.*.log`에 있다.
현재 공개 주소는 `.venv/ngrok/tablet-connection.json`에 저장한다. 재실행하면 주소가 달라질 수 있다.
태블릿 웹 연결 점검에는 유료 모델을 호출하지 않는다. 실제 Terra 튜터 사용에는 기존 예산 제한을 적용한다.

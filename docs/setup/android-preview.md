# Android 전용 미리보기 DB

[앱 개발 환경](../../mobile/README.md)을 준비한 뒤, 기존 계정과 분리해 가입·로그인·학습 저장을 확인할 때 사용합니다. [미리보기 구성](../../mobile/compose.preview.yaml)은 `didgo-mobile-preview` 프로젝트의 전용 SQLite 볼륨에 기록하며 Neon과 R2에 연결하지 않습니다. 웹에서 쓰던 계정과 기록을 확인하려면 [같은 학생 API](README.md#화면-연결)를 사용합니다.

## 실행

저장소 루트의 Windows PowerShell에서 실행합니다.

```powershell
docker compose -f mobile/compose.preview.yaml up -d --build --wait
$env:EXPO_PUBLIC_API_URL = 'http://127.0.0.1:8011'
powershell -ExecutionPolicy Bypass -File mobile/scripts/android.ps1
```

개발 빌드가 기기에 설치돼 있다면 마지막 명령에 `-SkipBuild`를 붙여 다시 빌드하는 단계를 생략할 수 있습니다. [실행 스크립트](../../mobile/scripts/android.ps1)가 기기의 8011번 포트를 개발 PC에 연결합니다.

앱에서 회원가입하거나 저장소 루트에서 `python mobile/scripts/create-preview-user.py`로 테스트 계정을 만듭니다. 이 스크립트는 로컬 미리보기 API에만 가입 요청을 보냅니다.

## 종료

개발 서버를 Ctrl+C로 종료한 뒤 같은 PowerShell에서 아래 명령을 실행합니다. 볼륨은 유지하고 현재 셸의 미리보기 주소를 해제합니다. 기존 API 주소를 직접 지정해 사용했다면 그 값으로 다시 설정합니다.

```powershell
docker compose -f mobile/compose.preview.yaml down
Remove-Item Env:EXPO_PUBLIC_API_URL -ErrorAction SilentlyContinue
```

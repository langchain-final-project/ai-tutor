# 딛고 Android

[프로젝트 홈](../README.md) · [웹과 앱의 기능 비교](../docs/features/WEB_FEATURE_PARITY.md) · [단원 연습과 시험](../docs/features/CONCEPTS.md)

React Native와 Expo Router로 만든 학생 앱입니다. 로그인과 레벨테스트, 학습 기록은 네이티브 화면에서 처리하고 사진 검토와 튜터는 앱에 포함된 웹 코드를 사용합니다.

| 수식과 손글씨 입력 | 줄별 풀이 확인 |
| --- | --- |
| ![필기판으로 계산하는 화면](../docs/assets/handwriting.png) | ![풀이 검증 결과와 확인 요청](../docs/assets/step-feedback.png) |

## 실행 준비

- Node.js 24, Android Studio, Android SDK와 에뮬레이터 또는 개발용 Android 기기
- [학생 API](../docs/setup/README.md)와 동일한 계정. 앱의 API 주소에는 `/api`를 붙이지 않습니다.
- API 키, DB 비밀번호, 모델 인증 정보는 서버 환경에만 보관합니다.

Windows PowerShell에서 저장소 루트를 기준으로 실행합니다.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix mobile ci
$env:EXPO_PUBLIC_API_URL = 'http://127.0.0.1:8000'
npm.cmd --prefix mobile run android
```

[실행 스크립트](scripts/android.ps1)는 연결된 기기를 찾고 `adb reverse`로 개발 포트를 연결합니다. 연결된 기기가 없을 때 기본 가상 기기 이름은 `Pixel_8_2`입니다. 별도 이름을 쓰려면 마지막 명령 대신 아래 명령을 사용합니다.

```powershell
powershell -ExecutionPolicy Bypass -File mobile/scripts/android.ps1 -AvdName '가상기기이름'
```

이미 설치한 개발 빌드로 화면만 다시 확인할 때는 `-SkipBuild`를 사용할 수 있습니다. 기기에서 API로 직접 연결한다면 해당 기기에서 접근할 수 있는 주소를 지정하세요. 배포 앱은 HTTPS를 사용합니다.

## 네이티브와 공유 화면

| 구분 | 역할 | 구현 |
| --- | --- | --- |
| 기기 화면 | 로그인, 진단, 학습 기록, 화면 이동 | [경로](src/app/) · [레벨테스트](src/level-test/) · [내 학습](src/learning/) |
| 튜터 | 앱 안의 웹 화면과 기기 사이에서 사진, 음성, 요청을 전달 | [브리지](tutor-web/bridge.js) · [전송 규칙](src/tutor-web/protocol.ts) |
| 단원 연습 | 개념과 시험 콘텐츠를 오프라인 번들로 제공 | [빌드 스크립트](scripts/build-practice-web.mjs) |

## 공유 번들 갱신과 검사

공유 소스가 바뀌면 해당 빌드 명령을 실행하고 생성 파일과 검증 목록을 함께 확인합니다. 생성 파일은 직접 편집하지 않습니다.

```bash
npm --prefix mobile run build:tutor
npm --prefix mobile run build:practice
npm --prefix mobile test
npm --prefix mobile run test:practice-render
npm --prefix mobile run typecheck
npm --prefix mobile run lint
```

튜터 빌드는 텍스트의 줄바꿈을 LF로 정규화하고 경로 순서를 고정합니다. Windows와 macOS에서 실제 내용이 같은 파일은 같은 해시를 갖습니다.

[분리된 테스트 DB](../docs/setup/android-preview.md) · [실기기 검증 절차](../docs/evaluation/README.md#시연-점검표)

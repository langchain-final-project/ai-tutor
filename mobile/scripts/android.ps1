param(
  [switch]$SkipBuild,
  [string]$AvdName = 'Pixel_8_2'
)
$ErrorActionPreference = 'Stop'
$env:REACT_NATIVE_PACKAGER_HOSTNAME = '127.0.0.1'
if (-not $env:EXPO_PUBLIC_API_URL) { $env:EXPO_PUBLIC_API_URL = 'http://127.0.0.1:8000' }
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not $env:ANDROID_HOME) { $env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$studioJdk = 'C:\Program Files\Android\Android Studio\jbr'
if (Test-Path -LiteralPath $studioJdk) { $env:JAVA_HOME = $studioJdk }
$adb = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
$emulator = Join-Path $env:ANDROID_HOME 'emulator\emulator.exe'
if (-not (Test-Path -LiteralPath $adb)) { throw 'Android SDK를 찾지 못했어요. Android Studio에서 SDK를 설치해 주세요.' }

function Get-ConnectedDevice {
  $line = & $adb devices | Select-String '^\S+\s+device$' | Select-Object -First 1
  if ($line) { return ($line.Line -split '\s+')[0] }
  return $null
}

& $adb start-server
if ($LASTEXITCODE -ne 0) { throw 'Android 연결 서비스를 시작하지 못했어요.' }
$deviceId = Get-ConnectedDevice
if (-not $deviceId) {
  $offline = & $adb devices | Select-String '^\S+\s+offline$'
  if ($offline) {
    & $adb reconnect offline
    $reconnectUntil = (Get-Date).AddSeconds(12)
    do {
      Start-Sleep -Seconds 2
      $deviceId = Get-ConnectedDevice
    } while (-not $deviceId -and (Get-Date) -lt $reconnectUntil)
    if (-not $deviceId) {
      throw '에뮬레이터가 offline 상태예요. Android Studio의 Device Manager에서 해당 기기를 종료하고 Cold Boot로 다시 켠 뒤 실행해 주세요. Wipe Data는 누르지 마세요.'
    }
  }
}
if (-not $deviceId) {
  if (-not (Test-Path -LiteralPath $emulator)) { throw 'Android Emulator가 설치되어 있지 않아요.' }
  $avds = @(& $emulator -list-avds)
  if ($LASTEXITCODE -ne 0 -or -not $avds.Count) { throw 'Android Studio의 Device Manager에서 가상 기기를 먼저 만들어 주세요.' }
  if ($avds -notcontains $AvdName) { throw "가상 기기 '$AvdName'을 찾지 못했어요. -AvdName 옵션으로 설치된 기기를 지정해 주세요." }
  Start-Process -FilePath $emulator -ArgumentList '-avd', $AvdName -WindowStyle Hidden
  $connectUntil = (Get-Date).AddSeconds(180)
  do {
    Start-Sleep -Seconds 2
    $deviceId = Get-ConnectedDevice
  } while (-not $deviceId -and (Get-Date) -lt $connectUntil)
  if (-not $deviceId) { throw '3분 안에 에뮬레이터가 연결되지 않았어요. Device Manager에서 기기 상태를 확인해 주세요.' }
}

Write-Host "Android 기기 준비 중: $deviceId"
$bootUntil = (Get-Date).AddSeconds(180)
do {
  $bootStatus = & $adb -s $deviceId shell getprop sys.boot_completed 2>$null
  if ($LASTEXITCODE -eq 0 -and ($bootStatus -join '').Trim() -eq '1') { break }
  if ((Get-Date) -ge $bootUntil) { throw '에뮬레이터 부팅이 완료되지 않았어요. Cold Boot 후 다시 실행해 주세요.' }
  Start-Sleep -Seconds 2
} while ($true)

foreach ($port in @(8000, 8011, 8081)) {
  & $adb -s $deviceId reverse "tcp:$port" "tcp:$port"
  if ($LASTEXITCODE -ne 0) { throw "앱과 PC의 $port 포트를 연결하지 못했어요. 에뮬레이터 연결을 확인해 주세요." }
}
if ($SkipBuild) {
  $installed = & $adb -s $deviceId shell pm path com.didgo.student
  if ($LASTEXITCODE -ne 0 -or -not ($installed -match '^package:')) {
    throw '이 기기에 딛고 앱이 없어요. 처음 한 번은 -SkipBuild 없이 실행해 주세요.'
  }
  & npx.cmd expo start --dev-client --localhost --port 8081
} else {
  & npx.cmd expo run:android --device $deviceId --port 8081
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

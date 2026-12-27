param([int]$Port = 5173)
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "../.."))
$ngrokExe = Join-Path $projectRoot ".venv/ngrok/ngrok.exe"
if (-not (Test-Path -LiteralPath $ngrokExe)) { throw "ngrok.exe is missing: $ngrokExe" }
& $ngrokExe http "http://127.0.0.1:$Port" --host-header="localhost:$Port" --inspect=false

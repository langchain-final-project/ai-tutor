param(
    [ValidateSet('detikzify', 'geotikzbridge')]
    [string]$Model = 'detikzify',
    [ValidateSet('smoke', 'pilot')]
    [string]$Stage = 'smoke',
    [int]$Steps = 0,
    [string]$Resume = ''
)

$ErrorActionPreference = 'Stop'
$geometryRoot = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$geometryPython = Join-Path $geometryRoot '.venv/geometry-reconstruction/envs/modern/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $geometryPython)) {
    throw 'The isolated geometry environment is missing. See README.md.'
}
$geometryArgs = @('-B', '-X', 'utf8', '-u', (Join-Path $PSScriptRoot 'train.py'), '--model', $Model, '--stage', $Stage)
if ($Steps -gt 0) { $geometryArgs += @('--steps', "$Steps") }
if ($Resume) { $geometryArgs += @('--resume', $Resume) }
Push-Location $geometryRoot
try {
    & $geometryPython @geometryArgs
    $geometryExit = $LASTEXITCODE
}
finally {
    Pop-Location
}
exit $geometryExit

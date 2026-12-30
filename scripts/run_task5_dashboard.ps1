param(
    [ValidateRange(1,65535)][int]$Port = 8525,
    [string]$Models = "artifacts/runs/task5_forecast_20261223_1615",
    [string]$LiveRoot = "artifacts/runs/gd62"
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$saved = @{}
foreach ($key in @("PYTHONPATH","PYTHONDONTWRITEBYTECODE","OMP_NUM_THREADS","MKL_NUM_THREADS","OPENBLAS_NUM_THREADS")) {
    $saved[$key] = [Environment]::GetEnvironmentVariable($key)
}
Push-Location -LiteralPath $repo
try {
    $python = Join-Path $repo ".venv\Scripts\python.exe"
    $modelDir = (Resolve-Path -LiteralPath $Models).Path
    $streamDir = (Resolve-Path -LiteralPath $LiveRoot).Path
    $deps = Join-Path $modelDir "deps"
    $env:PYTHONPATH = "$repo;$deps"
    $env:PYTHONDONTWRITEBYTECODE = "1"
    $env:OMP_NUM_THREADS = "1"
    $env:MKL_NUM_THREADS = "1"
    $env:OPENBLAS_NUM_THREADS = "1"
    Write-Host "Plaza Monitor - http://127.0.0.1:$Port/"
    & $python -B -u -X utf8 -m dashboard.task5 --port $Port --models $modelDir --live-root $streamDir
    if ($LASTEXITCODE) { throw "Cannot start Task 5 dashboard" }
} finally {
    foreach ($key in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($key, $saved[$key], "Process")
    }
    Pop-Location
}

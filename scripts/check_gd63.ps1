param([string]$Out = ('artifacts/runs/gd63/run_' + (Get-Date -Format yyyyMMdd_HHmmss)))
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$oldUTF = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    $python = '.\.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $Out) { throw 'Choose a new run directory.' }
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health'
    if ($health.model -ne 'plaza-yolo26n-v7.pt') { throw 'Check V7 service.' }
    & $python -m evaluation.gd63_source $Out
    if ($LASTEXITCODE) { throw 'Source failed.' }
    & $python -m evaluation.check_camera_replay "$Out/delivery.json" *> "$Out/source-check.log"
    if ($LASTEXITCODE) { throw 'Check source-check.log.' }
    & $python -u -m workers.inference_worker --report "$Out/delivery.json" --out "$Out/worker" --publish-events --dashboard --trace
    if ($LASTEXITCODE) { throw 'Inference failed.' }
    foreach ($phase in @('fault','restart')) {
        & .\scripts\run_gd35.ps1 -Recovery $phase -Out $Out *> "$Out/$phase.log"
        if ($LASTEXITCODE) { throw "Check $phase.log." }
    }
    & $python -m evaluation.check_gd63 $Out
    if ($LASTEXITCODE) { throw 'Verification failed.' }
    Write-Host "Verified $Out/report.json"
} finally {
    $env:PYTHONUTF8 = $oldUTF
    Pop-Location
}

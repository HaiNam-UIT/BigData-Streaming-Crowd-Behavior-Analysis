# Two rounds, reversed to reduce ordering bias. Keep trials sequential.
param(
    [int]$StartTick = 4670,
    [int]$Ticks = 240,
    [string]$Out = ('artifacts/runs/gd3_benchmark_' + (Get-Date -Format yyyyMMdd_HHmmss))
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    if (Test-Path -LiteralPath $Out) { throw "Choose a new directory. Already exists: $Out" }
    $python = '.\.venv\Scripts\python.exe'
    $null = Get-Command nvidia-smi
    $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health'
    foreach ($index in @(1, 2)) {
        $round = Join-Path $Out "r$index"
        $modes = @('full','spark','worker')
        $counts = @(1,3,7)
        if ($index -eq 2) {
            [array]::Reverse($modes)
            [array]::Reverse($counts)
        }
        foreach ($mode in $modes) {
            if ($mode -eq 'worker') {
                & $python -m evaluation.benchmark_gd3 --out $round --mode worker --counts 7 --start $StartTick --ticks $Ticks
                if ($LASTEXITCODE) { throw 'Worker baseline failed' }
            } else {
                $selected = if ($mode -eq 'spark') { @(7) } else { $counts }
                & .\scripts\run_gd35.ps1 -Benchmark $mode -Counts $selected -Out $round -StartTick $StartTick -Ticks $Ticks
            }
        }
    }
    & $python -m evaluation.report_gd3 $Out --matrix
    if ($LASTEXITCODE) { throw 'Benchmark verification failed' }
    Write-Host "Results: $Out/report.json"
} finally {
    Pop-Location
}

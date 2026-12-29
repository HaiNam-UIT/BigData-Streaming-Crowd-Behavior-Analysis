# Run against the local V7 service and live dashboard. Use a fresh output folder.
param(
    [int]$StartTick = 1200,
    [int]$Ticks = 820,
    [string]$Out = ('artifacts/runs/gd62_' + (Get-Date -Format yyyyMMdd_HHmmss)),
    [string]$Chrome = "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$browser = $null
$oldUtf = $env:PYTHONUTF8
try {
    if ((Test-Path -LiteralPath $Out) -or $StartTick % 100 -or $StartTick -lt 0 -or
        $Ticks -lt 120 -or ($StartTick + $Ticks) -gt 20983) {
        throw 'Choose a new folder and a valid interval aligned to a 10 s boundary.'
    }
    $python = '.\.venv\Scripts\python.exe'
    $env:PYTHONUTF8 = '1'
    $null = Get-Command nvidia-smi
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health'
    if ($health.model -ne 'plaza-yolo26n-v7.pt') { throw 'Check AI service and V7 model.' }
    $null = Invoke-WebRequest -Uri 'http://127.0.0.1:8507/' -UseBasicParsing
    $folder = (New-Item -ItemType Directory -Path $Out).FullName
    $runs = Join-Path $folder 'r1'
    $profile = Join-Path $folder 'browser'
    $browser = Start-Process -FilePath $Chrome -PassThru -WindowStyle Hidden -ArgumentList @(
        '--headless=new', '--disable-gpu', '--no-first-run', '--disable-background-networking',
        '--no-default-browser-check', '--window-size=1440,1180', ('--user-data-dir="' + $profile + '"'),
        'http://127.0.0.1:8507/'
    )
    # This historical comparison uses the HTTP service. H needs raw local GPU frames.
    & .\scripts\run_gd35.ps1 -Benchmark full -Dashboard -Counter E -Counts 1,3,7 -StartTick $StartTick -Ticks $Ticks -Out $runs
    if ($LASTEXITCODE) { throw 'Live trials failed' }
    foreach ($file in Get-ChildItem "$runs/*/delivery.json") {
        & $python -m evaluation.check_camera_replay $file.FullName
        if ($LASTEXITCODE) { throw "Invalid delivery: $file" }
    }
    & $python -m evaluation.report_gd62 $runs
    if ($LASTEXITCODE) { throw 'Live verification failed' }
    Write-Host "Report: $runs/report.json"
} finally {
    if ($browser -and !$browser.HasExited) { $browser.Kill() }
    $env:PYTHONUTF8 = $oldUtf
    Pop-Location
}

# On-host V7 benchmark. Existing services: Kafka and PostgreSQL, as for GD6.2.
param(
    [int[]]$Counts = @(7,3,1),
    [int]$StartTick = 1200,
    [int]$Ticks = 820,
    [int]$Trigger = 5,
    [switch]$Overlap,
    [switch]$Preseek,
    [ValidateSet(640,768,960)][int]$GpuSize = 640,
    [ValidateSet('H','E','legacy')][string]$Counter,
    [int]$Port = 8517,
    [string]$Out = ('artifacts/runs/task4_' + (Get-Date -Format yyyyMMdd_HHmmss)),
    [string]$Chrome = "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$server = $null
$browser = $null
$settings = @{}
try {
    if ($Counter -eq 'H' -and ($Counts.Count -ne 1 -or $Counts[0] -ne 7)) {
        throw 'Use -Counts 7 with -Counter H. Omit -Counter to run H on seven cameras and E on smaller sets.'
    }
    if ($Counts -contains 7 -and (!$Counter -or $Counter -eq 'H') -and $GpuSize -ne 640) {
        throw 'H requires -GpuSize 640. Use -Counter E to compare other resolutions.'
    }
    $base = (Resolve-Path 'artifacts/runs').Path + '\'
    $target = [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $Out))
    if (!$target.StartsWith($base, [StringComparison]::OrdinalIgnoreCase) -or
        (Test-Path -LiteralPath $target) -or $StartTick % 100 -or $StartTick -lt 0 -or
        $Ticks -lt 120 -or ($StartTick + $Ticks) -gt 20983 -or $Trigger -lt 1 -or
        $Counts.Count -eq 0 -or ($Counts | Where-Object { $_ -notin @(1,3,7) })) {
        throw 'Use a fresh directory under artifacts/runs and a valid GD6.2 range.'
    }
    $folder = (New-Item -ItemType Directory -Path $target).FullName
    $runs = Join-Path $folder 'r1'
    $python = '.\.venv\Scripts\python.exe'
    $url = "http://127.0.0.1:$Port/"
    $envs = @{PYTHONUTF8='1';PYTHONDONTWRITEBYTECODE='1';YOLO_OFFLINE='true';YOLO_AUTOINSTALL='false'
        YOLO_CONFIG_DIR=(Join-Path $folder 'yolo');MPLCONFIGDIR=(Join-Path $folder 'mpl')
        OMP_NUM_THREADS='1';OPENBLAS_NUM_THREADS='1';MKL_NUM_THREADS='1'}
    foreach ($name in $envs.Keys) {
        $settings[$name] = [Environment]::GetEnvironmentVariable($name,'Process')
        [Environment]::SetEnvironmentVariable($name,$envs[$name],'Process')
    }
    $server = Start-Process -FilePath $python -ArgumentList @('-m','evaluation.task4_dashboard',
        ('"' + $runs + '"'),'--port',$Port) -WindowStyle Hidden -PassThru -RedirectStandardError "$folder\site.log"
    $ready = $false
    for ($i=0; $i -lt 60; $i++) {
        if ($server.HasExited) { throw "See $folder\site.log" }
        try {
            $null = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
            $ready = $true
            break
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (!$ready -or $server.HasExited) { throw 'Dashboard failed to start' }
    $browser = Start-Process -FilePath $Chrome -PassThru -WindowStyle Hidden -ArgumentList @(
        '--headless=new','--disable-gpu','--no-first-run','--disable-background-networking',
        '--no-default-browser-check','--window-size=1440,1180',('--user-data-dir="' + $folder + '\browser"'), $url)
    $options = @{}
    if ($Counter) { $options.Counter = $Counter }
    & .\scripts\run_gd35.ps1 -Benchmark full -LocalGpu -Preseek:$Preseek -Overlap:$Overlap -GpuSize $GpuSize -Dashboard -Counts $Counts -StartTick $StartTick -Ticks $Ticks -Trigger $Trigger -Out $runs @options
    if ($LASTEXITCODE) { throw 'Live trials failed' }
    foreach ($file in Get-ChildItem "$runs/*/delivery.json") {
        & $python -m evaluation.check_camera_replay $file.FullName
        if ($LASTEXITCODE) { throw 'Invalid delivery' }
    }
    & $python -m evaluation.task4_report $runs
    if ($LASTEXITCODE) { throw 'Audit failed' }
} finally {
    foreach ($proc in @($browser, $server)) {
        if ($proc -and !$proc.HasExited) { $proc.Kill() }
    }
    foreach ($name in $settings.Keys) { [Environment]::SetEnvironmentVariable($name,$settings[$name],'Process') }
    Pop-Location
}

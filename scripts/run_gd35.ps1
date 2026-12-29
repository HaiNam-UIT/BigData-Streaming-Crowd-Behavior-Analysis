# Run from a PowerShell prompt with SPARK_HOME pointing to Spark 3.5.8 (Scala 2.12).
param(
    [string[]]$Session,
    [ValidateSet('full','spark')][string]$Benchmark,
    [int[]]$Counts = @(1,3,7),
    [int]$StartTick = 4670,
    [int]$Ticks = 240,
    [string]$Out = 'artifacts/runs/gd3_5',
    [int]$Watermark = 90,
    [int]$Trigger = 5,
    [switch]$Live,
    [switch]$Store,
    [switch]$Dashboard,
    [ValidateSet('H','E','legacy')][string]$Counter,
    [switch]$LocalGpu,
    [switch]$Overlap,
    [switch]$Preseek,
    [ValidateSet(640,768,960)][int]$GpuSize = 960,
    [ValidateSet('fault','restart')][string]$Recovery,
    [int]$LiveSeconds = 0
)
$ErrorActionPreference = 'Stop'
if ($Store -and !$PSBoundParameters.ContainsKey('Out')) { $Out = 'artifacts/runs/gd3_6' }
$root = Split-Path -Parent $PSScriptRoot
$submit = Join-Path $env:SPARK_HOME 'bin/spark-submit.cmd'
$python = Join-Path $root '.venv/Scripts/python.exe'
if (!(Test-Path $submit) -or !(Test-Path $python)) {
    throw 'Check SPARK_HOME and .venv'
}
$ivy = Join-Path $HOME '.ivy2/jars'
$files = @(
    'org.apache.commons_commons-pool2-2.11.1.jar'
    'org.apache.kafka_kafka-clients-3.4.1.jar'
    'org.apache.spark_spark-sql-kafka-0-10_2.12-3.5.8.jar'
    'org.apache.spark_spark-token-provider-kafka-0-10_2.12-3.5.8.jar'
) | ForEach-Object { Join-Path $ivy $_ }
$options = @('--master', 'local[2]', '--driver-memory', '768m', '--conf', 'spark.ui.enabled=false',
             '--conf', 'spark.ui.showConsoleProgress=false')
if ($files | Where-Object { !(Test-Path -LiteralPath $_) }) {
    $options += @('--packages', 'org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.8')
} else {
    $options += @('--driver-class-path', ($files -join ';'))
}
$params = @('streaming/crowd_stream_job.py', '--out', $Out, '--watermark', $Watermark,
            '--trigger', $Trigger, '--session') + $Session
if ($Store) { $params += '--store' }
if ($Live) { $params += '--live' }
if ($LiveSeconds) { $params += @('--live-seconds', $LiveSeconds) }
if ($Recovery) {
    if (!$PSBoundParameters.ContainsKey('Out') -or $Session -or $Benchmark) { throw 'Specify only -Recovery and -Out.' }
    $params = @('evaluation/gd63_spark.py', '--out', $Out, '--phase', $Recovery)
} elseif ($Benchmark) {
    if (!$PSBoundParameters.ContainsKey('Out')) { throw 'Specify an output directory for the benchmark.' }
    $params = @('evaluation/benchmark_gd3.py', '--out', $Out, '--mode', $Benchmark,
                '--start', $StartTick, '--ticks', $Ticks, '--counts') + $Counts
    if ($Dashboard) { $params += '--dashboard' }
    if ($Dashboard -and $Counter) { $params += @('--counter', $Counter) }
    if ($Dashboard -and !$PSBoundParameters.ContainsKey('GpuSize')) { $GpuSize = 640 }
    if ($LocalGpu) {
        $params += @('--local-gpu', '--trigger', $Trigger, '--gpu-imgsz', $GpuSize)
        if ($Overlap) { $params += '--overlap' }
        if ($Preseek) { $params += '--preseek' }
    }
} elseif (!$Session) {
    throw 'Specify -Session or -Benchmark'
}
$oldPath = $env:PYTHONPATH
$oldPython = $env:PYSPARK_PYTHON
$oldDriver = $env:PYSPARK_DRIVER_PYTHON
$oldIP = $env:SPARK_LOCAL_IP
Push-Location -LiteralPath $root
try {
    $env:PYTHONPATH = $root
    $env:PYSPARK_PYTHON = $python
    $env:PYSPARK_DRIVER_PYTHON = $python
    $env:SPARK_LOCAL_IP = '127.0.0.1'
    & $submit @options @params
    if ($LASTEXITCODE) { throw "Spark exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
    $env:PYTHONPATH = $oldPath
    $env:PYSPARK_PYTHON = $oldPython
    $env:PYSPARK_DRIVER_PYTHON = $oldDriver
    $env:SPARK_LOCAL_IP = $oldIP
}

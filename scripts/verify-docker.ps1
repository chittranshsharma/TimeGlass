# Run after enabling virtualization and restarting Docker Desktop.
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $taskRoot
try {
    $taskDocker = (Get-Command docker -ErrorAction SilentlyContinue).Source
    if (-not $taskDocker) { $taskDocker = Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe' }
    if (-not (Test-Path -LiteralPath $taskDocker)) { throw 'Docker CLI not found.' }
    & $taskDocker info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker engine is unavailable; enable virtualization and start Docker Desktop.' }
    & $taskDocker compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose configuration failed.' }
    & $taskDocker build --target runner -t timeglass-runner:0.1.0 .
    if ($LASTEXITCODE -ne 0) { throw 'Runner image build failed.' }
    & .venv\Scripts\python.exe scripts\verify_docker.py
    if ($LASTEXITCODE -ne 0) { throw 'Live Docker verification failed.' }
    Write-Output 'Runner checks passed. Core Compose startup is separate: stop native services, then docker compose up --build -d.'
} finally { Pop-Location }

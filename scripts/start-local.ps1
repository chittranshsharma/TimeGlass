param([switch]$Build)
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $taskRoot
try {
    $taskPython = Join-Path $taskRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $taskPython)) { throw 'Run uv sync --frozen first.' }
    $taskPg = Join-Path $taskRoot '.tools\pgsql\bin\pg_ctl.exe'
    $taskPgData = Join-Path $taskRoot '.tools\pgdata'
    if ((Test-Path -LiteralPath $taskPg) -and (Test-Path -LiteralPath $taskPgData)) {
        & $taskPg status -D $taskPgData *> $null
        if ($LASTEXITCODE -ne 0) {
            & $taskPg start -D $taskPgData -o '-h 127.0.0.1 -p 55432' -l (Join-Path $taskRoot '.tools\postgres.log') -w
            if ($LASTEXITCODE -ne 0) { throw 'Portable PostgreSQL did not start.' }
        }
    }
    & $taskPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed. Check .env and PostgreSQL.' }
    if ($Build -or -not (Test-Path -LiteralPath 'src\timeglass\web\index.html')) {
        & pnpm build
        if ($LASTEXITCODE -ne 0) { throw 'Dashboard build failed.' }
    }
    $taskLogDir = Join-Path $taskRoot '.timeglass\logs'
    New-Item -ItemType Directory -Force $taskLogDir | Out-Null
    foreach ($taskRole in @('serve', 'worker')) {
        $taskExisting = Get-CimInstance Win32_Process | Where-Object {
            $_.Name -eq 'python.exe' -and $_.CommandLine -like ('*' + $taskPython + '*') -and
            $_.CommandLine -match ('-m timeglass.cli ' + $taskRole + '(\s|$)')
        }
        if (-not $taskExisting) {
            Start-Process -FilePath $taskPython -ArgumentList @('-m','timeglass.cli',$taskRole) -WorkingDirectory $taskRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskLogDir "$taskRole.out.log") -RedirectStandardError (Join-Path $taskLogDir "$taskRole.err.log") | Out-Null
        }
    }
    $taskReady = $false
    for ($taskAttempt=0; $taskAttempt -lt 20; $taskAttempt++) {
        try {
            $taskHealth = Invoke-RestMethod 'http://127.0.0.1:8765/ready' -TimeoutSec 2
            if ($taskHealth.database) { $taskReady=$true; break }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    if (-not $taskReady) { throw 'API did not become ready. See .timeglass/logs.' }
    Write-Output 'Timeglass: http://127.0.0.1:8765 - API and worker running locally. AI is optional.'
} finally { Pop-Location }

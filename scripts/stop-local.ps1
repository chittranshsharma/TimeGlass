$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$taskPython = Join-Path $taskRoot '.venv\Scripts\python.exe'
$taskProcesses = @(Get-CimInstance Win32_Process)
$taskParents = @($taskProcesses | Where-Object {
    $_.Name -eq 'python.exe' -and $_.CommandLine -like ('*' + $taskPython + '*') -and
    $_.CommandLine -match '-m timeglass.cli (serve|worker)(\s|$)'
})
foreach ($taskParent in $taskParents) {
    $taskChildren = @($taskProcesses | Where-Object {
        $_.ParentProcessId -eq $taskParent.ProcessId -and $_.Name -eq 'python.exe' -and
        $_.CommandLine -match '-m timeglass.cli (serve|worker)(\s|$)'
    })
    foreach ($taskChild in $taskChildren) { Stop-Process -Id $taskChild.ProcessId -ErrorAction SilentlyContinue }
    Stop-Process -Id $taskParent.ProcessId -ErrorAction SilentlyContinue
}
Write-Output 'Stopped only this checkout API/worker processes. PostgreSQL and stored data were preserved.'

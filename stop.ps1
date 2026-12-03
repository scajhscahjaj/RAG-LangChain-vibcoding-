$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$listeners = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue

if (-not $listeners) {
    Write-Host "项目当前没有运行，8000 端口未发现监听进程。" -ForegroundColor Yellow
    exit 0
}

$stopped = @()
$skipped = @()
foreach ($processId in ($listeners | Select-Object -ExpandProperty OwningProcess -Unique)) {
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $processId"
    $commandLine = [string]$processInfo.CommandLine
    $isProjectServer = (
        $commandLine -match "uvicorn" -and
        $commandLine -match "app\.main:app" -and
        $commandLine -match [regex]::Escape($ProjectRoot)
    )
    if ($isProjectServer) {
        Stop-Process -Id $processId -Force
        $stopped += $processId
    } else {
        $skipped += $processId
    }
}

if ($stopped.Count -gt 0) {
    Write-Host "商品知识库系统已停止。进程号：$($stopped -join ', ')" -ForegroundColor Green
}
if ($skipped.Count -gt 0) {
    Write-Host "以下进程占用 8000 端口但不属于本项目，未执行停止：$($skipped -join ', ')" -ForegroundColor Red
    exit 1
}

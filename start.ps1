$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "尚未安装依赖，请先运行 .\setup.ps1"
}

$env:PYTHONPATH = Join-Path $ProjectRoot "backend"
$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    Write-Host "系统已经在运行：http://127.0.0.1:8000" -ForegroundColor Yellow
    Write-Host "如需停止，请运行 .\stop.ps1 或双击 stop.bat。" -ForegroundColor Yellow
    exit 0
}

$frontendIndex = Join-Path $ProjectRoot "frontend\dist\index.html"
if (-not (Test-Path $frontendIndex)) {
    Write-Host "前端尚未构建，正在构建..." -ForegroundColor Yellow
    Push-Location frontend
    try {
        & npm.cmd run build
    } finally {
        Pop-Location
    }
}

Write-Host ""
Write-Host "=============================================" -ForegroundColor DarkCyan
Write-Host " 商品知识库智能问答系统" -ForegroundColor Cyan
Write-Host " 访问地址：http://127.0.0.1:8000" -ForegroundColor Green
Write-Host " 接口文档：http://127.0.0.1:8000/api/docs" -ForegroundColor Green
Write-Host " 停止服务：按 Ctrl+C" -ForegroundColor Gray
Write-Host "=============================================" -ForegroundColor DarkCyan
Write-Host ""

& ".venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

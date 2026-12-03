$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "[1/5] 检查 Python 和 Node.js..."
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "未找到 Python。请先安装 Python 3.12 或 3.13。"
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "未找到 Node.js。请先安装 Node.js 20 或更高版本。"
}

Write-Host "[2/5] 创建 Python 虚拟环境..."
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
}

Write-Host "[3/5] 安装后端依赖..."
$PipIndex = if ($env:PIP_INDEX_URL) { $env:PIP_INDEX_URL } else { "https://pypi.org/simple" }
Write-Host "使用 pip 源：$PipIndex"
& ".venv\Scripts\python.exe" -m pip install --upgrade pip --index-url $PipIndex
& ".venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt" --index-url $PipIndex

Write-Host "[4/5] 安装前端依赖..."
Push-Location frontend
try {
    & npm.cmd install --cache ".npm-cache" --registry="https://registry.npmmirror.com"
} finally {
    Pop-Location
}

Write-Host "[5/5] 构建前端..."
Push-Location frontend
try {
    & npm.cmd run build
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "安装完成。运行 .\start.ps1 启动系统。" -ForegroundColor Green
Write-Host "默认管理员：admin / 123456" -ForegroundColor Yellow

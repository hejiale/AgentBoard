$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"
$pythonw = Join-Path $backendDir ".venv\Scripts\pythonw.exe"

# AgentBoard 数据目录：默认放 D 盘，可用 AGENTBOARD_HOME 覆盖
if (-not $env:AGENTBOARD_HOME) {
  $env:AGENTBOARD_HOME = "D:\AgentBoardData"
}

if (-not (Test-Path $python)) {
  Write-Host "==> 安装后端依赖 (uv sync --all-extras)"
  uv sync --project $backendDir --all-extras
}

if (-not (Test-Path (Join-Path $frontendDir "dist\index.html"))) {
  Write-Host "==> 构建前端 (首次启动需要几十秒)"
  if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
    pnpm --dir $frontendDir install
  }
  pnpm --dir $frontendDir build
}

$existing = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($existing) {
  Write-Host "==> AgentBoard 已在运行（端口 8787）"
  exit 0
}

Write-Host "==> 启动 AgentBoard 桌面客户端"
if (Test-Path $pythonw) {
  Start-Process -FilePath $pythonw `
    -ArgumentList "-m", "agentboard", "gui", "--port", "8787", "--strict-port" `
    -WorkingDirectory $backendDir
} else {
  Start-Process -FilePath $python `
    -ArgumentList "-m", "agentboard", "gui", "--port", "8787", "--strict-port" `
    -WorkingDirectory $backendDir -WindowStyle Hidden
}

$ready = $false
for ($i = 0; $i -lt 80; $i++) {
  try {
    Invoke-RestMethod -Uri "http://127.0.0.1:8787/api/health" -TimeoutSec 1 | Out-Null
    $ready = $true
    break
  } catch {
    Start-Sleep -Milliseconds 500
  }
}

if (-not $ready) {
  Write-Host "启动失败，查看 $env:AGENTBOARD_HOME\logs\agentboard.log"
  exit 1
}

Write-Host "==> 客户端已启动（关闭窗口即可退出）"
Write-Host "    日志: $env:AGENTBOARD_HOME\logs\agentboard.log"
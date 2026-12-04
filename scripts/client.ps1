$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"
$pythonw = Join-Path $backendDir ".venv\Scripts\pythonw.exe"
. (Join-Path $PSScriptRoot "_home.ps1")

$dataHome = Get-AgentBoardHome

if (-not (Test-Path -LiteralPath $python)) {
  Write-Host "==> 安装后端依赖 (uv sync --all-extras)"
  uv sync --project $backendDir --all-extras
}

$existing = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($existing) {
  try {
    $session = Invoke-RestMethod -Uri "http://127.0.0.1:8787/api/session" -TimeoutSec 2
  } catch {
    Write-Host "==> 端口 8787 已被其他程序占用，请先释放端口"
    exit 1
  }

  $clientProcess = Get-Process AgentBoard -ErrorAction SilentlyContinue
  if ($clientProcess) {
    Write-Host "==> AgentBoard 客户端已在运行（端口 8787，数据目录 $($session.dataDir)）"
    Write-Host "    如需应用新代码，请先关闭客户端窗口，再重新运行 client.ps1"
    exit 0
  }

  Write-Host "==> 检测到已运行的 AgentBoard 后端（端口 8787，版本 $($session.appVersion)），直接打开桌面窗口"
  if (Test-Path -LiteralPath $pythonw) {
    Start-Process -FilePath $pythonw `
      -ArgumentList "-m", "agentboard", "gui", "--attach", "--port", "8787" `
      -WorkingDirectory $backendDir
  } else {
    Start-Process -FilePath $python `
      -ArgumentList "-m", "agentboard", "gui", "--attach", "--port", "8787" `
      -WorkingDirectory $backendDir -WindowStyle Hidden
  }
  exit 0
}

# Only rebuild when no instance is serving the old dist; otherwise Vite's
# emptyOutDir would delete assets the running window still references.
if (Test-AgentBoardFrontendStale $frontendDir) {
  Write-Host "==> 构建前端（源码有更新或还没有 dist）"
  if (-not (Test-Path -LiteralPath (Join-Path $frontendDir "node_modules"))) {
    pnpm --dir $frontendDir install
  }
  pnpm --dir $frontendDir build
  if ($LASTEXITCODE -ne 0) {
    throw "前端构建失败，请查看上面的输出"
  }
}

Write-Host "==> 启动 AgentBoard 桌面客户端"
if (Test-Path -LiteralPath $pythonw) {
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
  Write-Host "启动失败，查看 $dataHome\logs\agentboard.log"
  exit 1
}

Write-Host "==> 客户端已启动（关闭窗口即可退出）"
Write-Host "    日志: $dataHome\logs\agentboard.log"
Write-Host "    前端构建时间可在侧边栏底部查看"
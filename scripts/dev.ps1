$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"
. (Join-Path $PSScriptRoot "_home.ps1")

if (-not (Test-Path -LiteralPath $python)) {
  Write-Host "==> 安装后端依赖 (uv sync --all-extras)"
  uv sync --project $backendDir --all-extras
}

if (-not (Test-Path -LiteralPath (Join-Path $frontendDir "node_modules"))) {
  Write-Host "==> 安装前端依赖 (pnpm install)"
  pnpm --dir $frontendDir install
}

$dataHome = Get-AgentBoardHome
$preferredPort = 8787
$backendPort = $preferredPort
$existing = Get-NetTCPConnection -LocalPort $preferredPort -State Listen -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($existing) {
  try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$preferredPort/api/health" -TimeoutSec 1
  } catch {
    $health = $null
  }
  if ($health -and $health.status -eq "ok") {
    Write-Host "==> AgentBoard 已在运行（端口 $preferredPort）。开发模式请先关闭已有实例。"
    exit 0
  }
  $backendPort = Get-AgentBoardFreePort ($preferredPort + 1)
  Write-Host "==> 端口 $preferredPort 被其他程序占用，开发后端改用 $backendPort"
}

# Vite reads this so its /api proxy follows the actual backend port.
$envFile = Join-Path $frontendDir ".env.local"
"AGENTBOARD_BACKEND_URL=http://127.0.0.1:$backendPort" |
  Set-Content -LiteralPath $envFile -Encoding ASCII

$browsers = @(
  "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
  "C:\Program Files\Microsoft\Edge\Application\msedge.exe",
  "C:\Program Files\Google\Chrome\Application\chrome.exe"
)
$browser = $browsers | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

Write-Host "==> 数据目录 $dataHome"
Write-Host "==> 启动 AgentBoard 后端 :$backendPort（--reload）"
$backend = Start-Process -PassThru -WindowStyle Hidden -FilePath $python `
  -ArgumentList "-m", "agentboard", "serve", "--port", "$backendPort", "--strict-port", "--reload" `
  -WorkingDirectory $backendDir

$opener = $null
try {
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    try {
      Invoke-RestMethod -Uri "http://127.0.0.1:$backendPort/api/health" -TimeoutSec 1 | Out-Null
      $ready = $true
      break
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  if (-not $ready) {
    throw "后端 20 秒内没有就绪，查看 $dataHome\logs\agentboard.log"
  }

  if ($browser) {
    $opener = Start-Job -ScriptBlock {
      param($exe)
      for ($i = 0; $i -lt 60; $i++) {
        try {
          $client = New-Object System.Net.Sockets.TcpClient
          $client.Connect("127.0.0.1", 5199)
          $client.Close()
          Start-Process -FilePath $exe -ArgumentList "http://127.0.0.1:5199" | Out-Null
          return
        } catch {
          Start-Sleep -Milliseconds 500
        }
      }
    } -ArgumentList $browser
  } else {
    Write-Host "==> 未找到 Edge / Chrome，请手动打开 http://127.0.0.1:5199"
  }

  Write-Host "==> 前端 dev server :5199 （Ctrl+C 结束）"
  pnpm --dir $frontendDir dev
}
finally {
  if ($opener) {
    Stop-Job $opener -ErrorAction SilentlyContinue
    Remove-Job $opener -Force -ErrorAction SilentlyContinue
  }
  if ($backend -and -not $backend.HasExited) {
    # uvicorn --reload starts a child worker; kill the whole tree.
    taskkill /PID $backend.Id /T /F | Out-Null
  }
}
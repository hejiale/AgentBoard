$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"

# AgentBoard 数据目录：默认放 D 盘，可用 AGENTBOARD_HOME 覆盖
if (-not $env:AGENTBOARD_HOME) {
  $env:AGENTBOARD_HOME = "D:\AgentBoardData"
}

if (-not (Test-Path $python)) {
  Write-Host "==> 安装后端依赖 (uv sync --all-extras)"
  uv sync --project $backendDir --all-extras
}

if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
  Write-Host "==> 安装前端依赖 (pnpm install)"
  pnpm --dir $frontendDir install
}

$browsers = @(
  "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
  "C:\Program Files\Microsoft\Edge\Application\msedge.exe",
  "C:\Program Files\Google\Chrome\Application\chrome.exe"
)
$browser = $browsers | Where-Object { Test-Path $_ } | Select-Object -First 1

Write-Host "==> 启动 AgentBoard 后端 :8787"
$backend = Start-Process -PassThru -WindowStyle Hidden -FilePath $python `
  -ArgumentList "-m", "agentboard", "serve", "--port", "8787", "--strict-port" `
  -WorkingDirectory $backendDir

$opener = $null
try {
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    try {
      Invoke-RestMethod -Uri "http://127.0.0.1:8787/api/health" -TimeoutSec 1 | Out-Null
      $ready = $true
      break
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  if (-not $ready) { throw "后端 20 秒内没有就绪，查看 $env:AGENTBOARD_HOME\logs\agentboard.log" }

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
    Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
  }
}
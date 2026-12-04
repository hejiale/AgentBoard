$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root "dist-client\AgentBoard\AgentBoard.exe"
$buildScript = Join-Path $PSScriptRoot "build-client.ps1"
. (Join-Path $PSScriptRoot "_home.ps1")
$dataHome = Get-AgentBoardHome

$running = Get-Process AgentBoard -ErrorAction SilentlyContinue
if ($running) {
  Write-Host "==> Closing running AgentBoard"
  $running.CloseMainWindow() | Out-Null
  Start-Sleep -Seconds 4
  $running.Refresh()
  if (-not $running.HasExited) {
    Stop-Process -Id $running.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
  }
}

# WebView2 children can outlive the main process and keep the install dir busy.
$webviews = Get-CimInstance Win32_Process |
  Where-Object {
    $_.Name -eq "msedgewebview2.exe" -and
    $_.CommandLine -like "*AgentBoard.exe*"
  }
foreach ($webview in $webviews) {
  Stop-Process -Id $webview.ProcessId -Force -ErrorAction SilentlyContinue
}
if ($webviews) {
  Start-Sleep -Seconds 2
}

& $buildScript

if (-not (Test-Path $exe)) {
  throw "build finished but client executable is missing: $exe"
}

Write-Host "==> Starting AgentBoard"
Start-Process -FilePath $exe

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
  throw "AgentBoard started but /api/health did not become ready. Check logs under $dataHome\logs."
}

Write-Host "Rebuilt and restarted: $exe"
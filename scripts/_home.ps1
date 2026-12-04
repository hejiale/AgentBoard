# Shared helpers for local scripts. Keep resolution in sync with
# backend/agentboard/config.py::_default_home / read_launcher_home.

function Get-AgentBoardHome {
  if ($env:AGENTBOARD_HOME) { return $env:AGENTBOARD_HOME }

  $base = $env:LOCALAPPDATA
  if (-not $base) { $base = $env:APPDATA }

  if ($base) {
    $launcher = Join-Path $base "AgentBoard\launcher.json"
    if (Test-Path -LiteralPath $launcher) {
      try {
        $data = Get-Content -LiteralPath $launcher -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($data.home) { return [string]$data.home }
      } catch {
        # ignore a broken launcher and fall back to defaults
      }
    }
  }

  if (Test-Path "D:\") { return "D:\AgentBoardData" }
  if ($base) { return (Join-Path $base "AgentBoard") }
  return (Join-Path $HOME ".agentboard")
}

function Get-AgentBoardFreePort {
  param([int]$Start = 8787, [int]$Count = 20)
  for ($port = $Start; $port -lt $Start + $Count; $port++) {
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $listener) { return $port }
  }
  throw "端口 $Start-$($Start + $Count - 1) 都被占用，请先释放端口"
}

function Test-AgentBoardFrontendStale {
  param([string]$FrontendDir)
  $index = Join-Path $FrontendDir "dist\index.html"
  if (-not (Test-Path -LiteralPath $index)) { return $true }

  $built = (Get-Item -LiteralPath $index).LastWriteTimeUtc
  $inputs = @(
    "src",
    "index.html",
    "package.json",
    "pnpm-lock.yaml",
    "vite.config.ts",
    "tailwind.config.js",
    "postcss.config.js",
    "tsconfig.json"
  )
  foreach ($item in $inputs) {
    $path = Join-Path $FrontendDir $item
    if (-not (Test-Path -LiteralPath $path)) { continue }
    if ((Get-Item -LiteralPath $path).PSIsContainer) {
      $newer = Get-ChildItem -LiteralPath $path -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTimeUtc -gt $built } |
        Select-Object -First 1
      if ($newer) { return $true }
    } elseif ((Get-Item -LiteralPath $path).LastWriteTimeUtc -gt $built) {
      return $true
    }
  }
  return $false
}
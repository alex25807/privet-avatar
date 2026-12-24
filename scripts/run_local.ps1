$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$frontendDir = Join-Path $projectRoot "frontend"
$pythonExe = Join-Path $projectRoot ".venv\\Scripts\\python.exe"

function Get-NpmCommand() {
  $cmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }

  $cmd = Get-Command npm -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }

  $fallback = Join-Path $env:USERPROFILE "AppData\\Local\\Programs\\nodejs\\npm.cmd"
  if (Test-Path $fallback) { return $fallback }

  return $null
}

function Get-NodeCommand([string]$npmPath) {
  $cmd = Get-Command node.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }

  $cmd = Get-Command node -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }

  if ($npmPath) {
    $npmDir = Split-Path -Parent $npmPath
    $nodeNearNpm = Join-Path $npmDir "node.exe"
    if (Test-Path $nodeNearNpm) { return $nodeNearNpm }
  }

  $fallback = Join-Path $env:USERPROFILE "AppData\\Local\\Programs\\nodejs\\node.exe"
  if (Test-Path $fallback) { return $fallback }

  return $null
}

function Test-PortBusy([int]$port) {
  $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $port)
  try {
    $listener.Start()
    $listener.Stop()
    return $false
  }
  catch {
    return $true
  }
}

function Stop-ListenerOnPort([int]$port) {
  $lines = netstat -ano | Select-String ":$port" | ForEach-Object { $_.ToString() }
  foreach ($line in $lines) {
    if ($line -match "LISTENING\s+(\d+)$") {
      $procId = [int]$Matches[1]
      try {
        Stop-Process -Id $procId -Force -ErrorAction Stop
      }
      catch {
        # ignore non-owned or already-terminated processes
      }
    }
  }
}

if (-not (Test-Path $pythonExe)) {
  throw "Virtual env not found: $pythonExe"
}

$npmCmd = Get-NpmCommand
if (-not $npmCmd) {
  throw "npm not found. Install Node.js LTS or add npm.cmd to PATH."
}
$nodeExe = Get-NodeCommand $npmCmd
if (-not $nodeExe) {
  throw "node.exe not found. Install Node.js LTS or add node.exe to PATH."
}

$nodeDir = Split-Path -Parent $nodeExe
if ($env:Path -notlike "*$nodeDir*") {
  $env:Path = "$nodeDir;$env:Path"
}

# -- Local no-Docker overrides --------------------------------------------------
# These are set EXPLICITLY so stale session vars from previous runs never win.
$env:PYTHONPATH               = $projectRoot
$env:DATABASE_URL             = "sqlite:///$projectRoot/local-dev.db"
# Telegram: enable real polling if token is configured (not a placeholder).
$env:TELEGRAM_STUB_MODE       = "false"
# AI: use OpenAI if key present, otherwise fall back to mock.
$botToken = (Get-Content "$projectRoot\.env" -ErrorAction SilentlyContinue |
  Where-Object { $_ -match "^TELEGRAM_BOT_TOKEN=" }) -replace "^TELEGRAM_BOT_TOKEN=",""
if (-not $botToken -or $botToken -match "replace_me|YOUR_") {
  $env:TELEGRAM_STUB_MODE = "true"
  Write-Host "TELEGRAM_STUB_MODE=true (no real token found)"
} else {
  Write-Host "TELEGRAM_STUB_MODE=false - bot long-polling will start"
}
$aiKey = (Get-Content "$projectRoot\.env" -ErrorAction SilentlyContinue |
  Where-Object { $_ -match "^AI_API_KEY=" }) -replace "^AI_API_KEY=",""
if ($aiKey -and $aiKey -notmatch "replace_me|YOUR_|^$") {
  $env:AI_PROVIDER = "openai"
} else {
  $env:AI_PROVIDER = "mock"
}
$videoKey = (Get-Content "$projectRoot\.env" -ErrorAction SilentlyContinue |
  Where-Object { $_ -match "^VIDEO_API_KEY=" }) -replace "^VIDEO_API_KEY=",""
if ($videoKey -and $videoKey -notmatch "replace_me|YOUR_|^$") {
  $env:VIDEO_PROVIDER = "heygen"
} else {
  $env:VIDEO_PROVIDER = "demo"
}
Write-Host "AI_PROVIDER=$($env:AI_PROVIDER)  VIDEO_PROVIDER=$($env:VIDEO_PROVIDER)"
$env:HEYGEN_FREE_TIER_MODE    = "false"
$env:FREE_TIER_AVATAR_LIMIT   = "3"
$env:FREE_TIER_VOICE_LIMIT    = "8"
$env:PREVIEW_VIDEO_ENABLED    = "true"
$env:WEB_PAYMENT_AUTO_CONFIRM = "true"
$env:VITE_ENABLE_DEMO_TTS     = "true"

# Auto-release old dev listeners to keep one-command flow stable.
if (Test-PortBusy 8000) { Stop-ListenerOnPort 8000 }
if (Test-PortBusy 5173) { Stop-ListenerOnPort 5173 }
Start-Sleep -Milliseconds 300

if (Test-PortBusy 8000) { throw "Port 8000 is still busy. Close conflicting app and retry." }
if (Test-PortBusy 5173) { throw "Port 5173 is still busy. Close conflicting app and retry." }

Write-Host "Using DATABASE_URL=$($env:DATABASE_URL)"
Write-Host "Running migrations..."
& $pythonExe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) {
  throw "Migration failed with exit code $LASTEXITCODE"
}

Write-Host "Skipping demo assets pre-download (runtime fallback enabled)."

Write-Host "Starting backend on http://localhost:8000 ..."
$backend = Start-Process `
  -FilePath $pythonExe `
  -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000" `
  -WorkingDirectory $projectRoot `
  -PassThru

try {
  # Wait up to 15 seconds for backend to become healthy before starting frontend.
  $healthUrl = "http://localhost:8000/health"
  $ready = $false
  for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Seconds 1
    if ($backend.HasExited) {
      throw "Backend process exited unexpectedly (code: $($backend.ExitCode))."
    }
    $resp = $null
    try { $resp = Invoke-RestMethod $healthUrl -ErrorAction Stop } catch { $resp = $null }
    if ($resp -and $resp.status -eq "ok") { $ready = $true; break }
  }
  if (-not $ready) {
    Write-Host "WARNING: backend health check timed out - starting frontend anyway."
  } else {
    Write-Host "Backend ready."
  }

  if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
    Write-Host "Installing frontend dependencies..."
    & $npmCmd install --prefix $frontendDir
    if ($LASTEXITCODE -ne 0) {
      throw "npm install failed with exit code $LASTEXITCODE"
    }
  }

  Write-Host "Starting frontend on http://localhost:5173 ..."
  Write-Host "Press Ctrl+C to stop both services."
  & $npmCmd --prefix $frontendDir run dev -- --host 0.0.0.0 --port 5173 --strictPort
  if ($LASTEXITCODE -ne 0) {
    throw "Frontend exited with code $LASTEXITCODE"
  }
}
finally {
  if ($backend -and -not $backend.HasExited) {
    Write-Host "Stopping backend..."
    Stop-Process -Id $backend.Id -Force
  }
}

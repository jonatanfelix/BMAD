$ErrorActionPreference = 'Stop'

# Autostart BMAD + OpenClaw (WSL) at Windows logon.
# - Starts BMAD UI (Flask) + BMAD worker (runner.py) if not already running.
# - Kicks WSL so OpenClaw gateway/service is up.

$python = 'C:\Users\jonatan\AppData\Local\Programs\Python\Python312\python.exe'
$bmadRoot = 'D:\BMAD'

function Find-ProcByCommandLineLike($needle) {
  $needleEsc = [string]$needle
  $needleEsc = $needleEsc.Replace('\', '\\').Replace("'", "''")
  $query = "name='python.exe' and CommandLine like '%$needleEsc%'"
  $out = & wmic.exe process where $query get ProcessId /value 2>$null
  return @($out | Where-Object { $_ -match '^ProcessId=\d+$' })
}

function Start-PythonIfMissing($scriptRelPath, $cmdPatternLike, $logBaseName) {
  $scriptPath = Join-Path $bmadRoot $scriptRelPath
  if (!(Test-Path $scriptPath)) { throw "Missing: $scriptPath" }

  $existing = Find-ProcByCommandLineLike $cmdPatternLike
  if ($existing.Count -gt 0) {
    return
  }

  $logsDir = Join-Path $bmadRoot 'runtime\logs'
  New-Item -ItemType Directory -Force -Path $logsDir | Out-Null
  $outLog = Join-Path $logsDir ($logBaseName + '.out.log')
  $errLog = Join-Path $logsDir ($logBaseName + '.err.log')

  Start-Process -WindowStyle Hidden -WorkingDirectory $bmadRoot -FilePath $python -ArgumentList @('-u', $scriptPath) -RedirectStandardOutput $outLog -RedirectStandardError $errLog | Out-Null
}

# 1) BMAD services
Start-PythonIfMissing 'ui\app.py' 'd:\bmad\ui\app.py' 'backend'
Start-Sleep -Milliseconds 500
Start-PythonIfMissing 'runner.py' 'd:\bmad\runner.py' 'worker'
Start-Sleep -Milliseconds 500
Start-PythonIfMissing 'modules\telegram_service.py' 'd:\bmad\modules\telegram_service.py' 'telegram'
Start-Sleep -Milliseconds 500
Start-PythonIfMissing 'automation\worker_watchdog.py' 'd:\bmad\automation\worker_watchdog.py' 'worker_watchdog'
Start-Sleep -Milliseconds 500
Start-PythonIfMissing 'automation\youtube_autotrigger.py' 'd:\bmad\automation\youtube_autotrigger.py' 'youtube_autotrigger'
Start-Sleep -Milliseconds 500
Start-PythonIfMissing 'automation\telegram_progress_forwarder.py' 'd:\bmad\automation\telegram_progress_forwarder.py' 'telegram_progress'

# 2) OpenClaw (WSL)
# Trigger WSL + ensure gateway is started.
try {
  & wsl.exe -e bash -lc ". ~/.nvm/nvm.sh 2>/dev/null || true; openclaw gateway start >/dev/null 2>&1 || true; openclaw cron status >/dev/null 2>&1 || true"
} catch {
  # Don't fail autostart if WSL isn't ready yet.
}

# 3) Watch for OpenClaw provider limits and resume cron
try {
  $watcher = Join-Path $bmadRoot 'automation\openclaw_limit_resume_watch.ps1'
  $existing = Find-ProcByCommandLineLike 'openclaw_limit_resume_watch.ps1'
  if ($existing.Count -eq 0 -and (Test-Path $watcher)) {
    Start-Process -WindowStyle Hidden -FilePath powershell.exe -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File', $watcher) | Out-Null
  }
} catch {
  # ignore
}

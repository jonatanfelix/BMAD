param(
  [Parameter(Position=0, Mandatory=$true)]
  [ValidateSet('start','stop','status','submit','approve')]
  [string]$Action,

  [string]$Url,
  [string]$Provider = 'gemini_cli',
  [string]$Niche = 'auto',
  [string]$YouTubeProfile = $null,
  [switch]$SkipSubs,

  [string]$JobId,
  [string]$ApprovedClipsJson = $null
)

$ErrorActionPreference = 'Stop'

function Get-BmadRoot {
  return 'D:\BMAD'
}

function Get-PythonExe($root) {
  # Prefer system Python (matches BMAD start.bat behavior).
  # BMAD's venv may exist but not have dependencies installed.
  return 'python'
}

function Find-BmadProcessIds($root, $needle) {
  $escapedRoot = [Regex]::Escape($root)
  $pattern = "$escapedRoot.*$needle"
  $procs = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match 'python(\.exe)?' -and $_.CommandLine -match $pattern
  }
  return @($procs | ForEach-Object { $_.ProcessId })
}

function Start-Component($pythonExe, $root, $relScript, $logName) {
  $scriptPath = Join-Path $root $relScript
  if (!(Test-Path $scriptPath)) { throw "Missing script: $scriptPath" }

  $logsDir = Join-Path $root 'runtime\logs'
  New-Item -ItemType Directory -Force -Path $logsDir | Out-Null
  $logOut = Join-Path $logsDir ($logName + '.out.log')
  $logErr = Join-Path $logsDir ($logName + '.err.log')

  $ids = Find-BmadProcessIds $root ([Regex]::Escape($relScript))
  if ($ids.Count -gt 0) {
    Write-Output "already_running $relScript pids=$($ids -join ',')"
    return
  }

  $argList = @('-u', $scriptPath)
  $p = Start-Process -FilePath $pythonExe -ArgumentList $argList -WindowStyle Hidden -PassThru -RedirectStandardOutput $logOut -RedirectStandardError $logErr
  Write-Output "started $relScript pid=$($p.Id) out=$logOut err=$logErr"
}

function Stop-Component($root, $relScript) {
  $ids = Find-BmadProcessIds $root ([Regex]::Escape($relScript))
  if ($ids.Count -eq 0) {
    Write-Output "not_running $relScript"
    return
  }
  foreach ($id in $ids) {
    try {
      Stop-Process -Id $id -Force
      Write-Output "stopped $relScript pid=$id"
    } catch {
      Write-Output "stop_failed $relScript pid=$id err=$($_.Exception.Message)"
    }
  }
}

function Probe-Backend($port) {
  try {
    $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 -Uri "http://127.0.0.1:$port/hello_debug"
    return $r.StatusCode -eq 200
  } catch {
    return $false
  }
}

function Get-BackendPort($root) {
  $pFile = Join-Path $root 'runtime\dashboard_port.txt'
  if (Test-Path $pFile) {
    $txt = (Get-Content -Raw -Path $pFile).Trim()
    if ($txt -match '^\d+$') { return [int]$txt }
  }
  return 5000
}

function Ensure-BackendUp($root) {
  $port = Get-BackendPort $root
  for ($i=0; $i -lt 30; $i++) {
    if (Probe-Backend $port) { return $port }
    Start-Sleep -Milliseconds 500
  }
  return $port
}

function Submit-Job($port, $url, $provider, $niche, $profile, $skipSubs) {
  $payload = @{ url = $url; provider = $provider; niche = $niche }
  if ($profile) { $payload.youtube_profile = $profile }
  if ($skipSubs) { $payload.skip_subs = $true }

  $json = ($payload | ConvertTo-Json -Compress)
  return Invoke-RestMethod -TimeoutSec 10 -Uri "http://127.0.0.1:$port/submit" -Method Post -ContentType 'application/json' -Body $json
}

function Approve-Job($port, $jobId, $approvedClipsJson) {
  $uri = "http://127.0.0.1:$port/api/jobs/$jobId/approve"
  if ($approvedClipsJson) {
    $body = @{ approved_clips = (ConvertFrom-Json $approvedClipsJson) } | ConvertTo-Json -Compress
    return Invoke-RestMethod -TimeoutSec 10 -Uri $uri -Method Post -ContentType 'application/json' -Body $body
  }
  return Invoke-RestMethod -TimeoutSec 10 -Uri $uri -Method Post -ContentType 'application/json' -Body '{}'
}

$root = Get-BmadRoot
$pythonExe = Get-PythonExe $root

switch ($Action) {
  'start' {
    Start-Component $pythonExe $root 'ui\app.py' 'backend.log'
    Start-Sleep -Seconds 1
    Start-Component $pythonExe $root 'runner.py' 'worker.log'
    Start-Sleep -Seconds 1
    Start-Component $pythonExe $root 'modules\telegram_service.py' 'telegram.log'
    Start-Sleep -Seconds 1
    Start-Component $pythonExe $root 'automation\worker_watchdog.py' 'worker_watchdog.log'
    Start-Sleep -Seconds 1
    Start-Component $pythonExe $root 'automation\tiktok_autotrigger.py' 'tiktok_autotrigger.log'
    Start-Sleep -Seconds 1
    Start-Component $pythonExe $root 'automation\youtube_autotrigger.py' 'youtube_autotrigger.log'

    $port = Ensure-BackendUp $root
    $ok = Probe-Backend $port
    $okText = 'false'
    if ($ok) { $okText = 'true' }
    Write-Output "backend_port $port"
    Write-Output ("backend_ok " + $okText)
  }
  'stop' {
    Stop-Component $root 'automation\youtube_autotrigger.py'
    Stop-Component $root 'automation\tiktok_autotrigger.py'
    Stop-Component $root 'automation\worker_watchdog.py'
    Stop-Component $root 'modules\\telegram_service.py'
    Stop-Component $root 'runner.py'
    Stop-Component $root 'ui\\app.py'
  }
  'status' {
    $port = Get-BackendPort $root
    $ok = Probe-Backend $port
    $okText = 'false'
    if ($ok) { $okText = 'true' }
    $b = (Find-BmadProcessIds $root 'ui\\app.py')
    $w = (Find-BmadProcessIds $root 'runner.py')
    $t = (Find-BmadProcessIds $root 'modules\\telegram_service.py')
    $wd = (Find-BmadProcessIds $root 'automation\\worker_watchdog.py')
    $tt = (Find-BmadProcessIds $root 'automation\\tiktok_autotrigger.py')
    $yt = (Find-BmadProcessIds $root 'automation\\youtube_autotrigger.py')
    Write-Output "backend_port $port"
    Write-Output ("backend_ok " + $okText)
    Write-Output "backend_pids $($b -join ',')"
    Write-Output "worker_pids $($w -join ',')"
    Write-Output "telegram_pids $($t -join ',')"
    Write-Output "worker_watchdog_pids $($wd -join ',')"
    Write-Output "tiktok_autotrigger_pids $($tt -join ',')"
    Write-Output "youtube_autotrigger_pids $($yt -join ',')"
  }
  'submit' {
    if (!$Url) { throw 'Url is required for submit' }
    $port = Ensure-BackendUp $root
    if (!(Probe-Backend $port)) { throw "BMAD backend not reachable on port $port" }
    (Submit-Job $port $Url $Provider $Niche $YouTubeProfile $SkipSubs) | ConvertTo-Json -Compress | Write-Output
  }
  'approve' {
    if (!$JobId) { throw 'JobId is required for approve' }
    $port = Ensure-BackendUp $root
    if (!(Probe-Backend $port)) { throw "BMAD backend not reachable on port $port" }
    (Approve-Job $port $JobId $ApprovedClipsJson) | ConvertTo-Json -Compress | Write-Output
  }
}

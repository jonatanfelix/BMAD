$ErrorActionPreference = 'Continue'

param(
  [string]$CronId = '6547dc1d-4e56-4777-8034-6761807e9f11',
  [int]$PollSec = 300,
  [int]$SlackSec = 60
)

# Watches OpenClaw session logs for provider rate-limit reset time.
# When the reset time has passed, re-enables the cron job.
# This does not use any LLM calls.

function Get-ResetEpoch {
  try {
    $out = & wsl.exe -e bash -lc @'
python3 - <<"PY"
import glob, json, os, re, time

paths = glob.glob("/home/jonatan/.openclaw/agents/main/sessions/*.jsonl")
paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)

reset_ts = None
pat = re.compile(r"limit will reset at\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})")

for p in paths[:30]:
  try:
    with open(p, "r", encoding="utf-8", errors="ignore") as f:
      for line in f:
        if "errorMessage" not in line or "limit will reset at" not in line:
          continue
        try:
          o = json.loads(line)
        except Exception:
          continue
        msg = (o.get("message") or {}).get("errorMessage")
        if not msg:
          continue
        m = pat.search(msg)
        if not m:
          continue
        s = m.group(1)
        # parse as local time string; treat as local
        try:
          import datetime
          dt = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
          reset_ts = int(dt.timestamp())
        except Exception:
          pass
  except Exception:
    pass
  if reset_ts:
    break

print(reset_ts or 0)
PY
'@
    return [int]($out.Trim())
  } catch {
    return 0
  }
}

while ($true) {
  $reset = Get-ResetEpoch
  $now = [int][DateTimeOffset]::Now.ToUnixTimeSeconds()

  if ($reset -gt 0 -and ($now -lt ($reset + $SlackSec))) {
    $sleepFor = ($reset + $SlackSec) - $now
    if ($sleepFor -gt 0) {
      Start-Sleep -Seconds $sleepFor
    }
  }

  try {
    & wsl.exe -e bash -lc ". ~/.nvm/nvm.sh 2>/dev/null || true; openclaw cron enable $CronId" | Out-Null
  } catch {
    # ignore
  }

  Start-Sleep -Seconds $PollSec
}

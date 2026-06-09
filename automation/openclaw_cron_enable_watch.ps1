$ErrorActionPreference = 'Continue'

param(
  [string]$CronId = '6547dc1d-4e56-4777-8034-6761807e9f11',
  [int]$IntervalSec = 900
)

# Poll-enable the OpenClaw cron job without using the LLM.
# This is useful when the model provider temporarily rate-limits the agent runs.

while ($true) {
  try {
    & wsl.exe -e bash -lc ". ~/.nvm/nvm.sh 2>/dev/null || true; openclaw cron enable $CronId" | Out-Null
    # If enable succeeded, exit.
    exit 0
  } catch {
    # ignore
  }
  Start-Sleep -Seconds $IntervalSec
}

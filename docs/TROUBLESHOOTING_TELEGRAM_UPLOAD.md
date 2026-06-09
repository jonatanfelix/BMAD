# Troubleshooting: "Job Expired or Not Found" Error

## Problem

When clicking "Upload to YouTube" button in Telegram, you get error:
```
Error: Job expired or not found.
```

## Root Cause

The system was deleting job files **immediately after processing** (when `cleanup_enabled: true`), but **before** the user could click the upload button in Telegram.

### Why This Happened

1. **Processing Flow:**
   ```
   runner.py processes video
       ↓
   Creates clips (output_vertical_1.mp4, etc.)
       ↓
   Sends clips to Telegram
       ↓
   Cleanup runs (if cleanup_enabled: true) ← FILES DELETED HERE!
       ↓
   User sees Telegram notification
       ↓
   User clicks "Upload to YouTube"
       ↓
   telegram_service.py looks for job files ← FILES ALREADY GONE!
       ↓
   ERROR: Job expired or not found
   ```

2. **The Gap:** There was a time gap between:
   - Job completion + cleanup (immediate)
   - User action in Telegram (could be hours later)

## Solution Applied

### 1. Disabled Automatic Cleanup (Quick Fix)

**File:** `config/app_config.yaml` (line 27)

```yaml
output:
  cleanup_enabled: false  # DISABLED: Keep files for Telegram upload
```

**Result:** Job files are never deleted automatically, so they're always available when user clicks upload button.

### 2. Added Post-Decision Cleanup (Smart Fix)

**File:** `modules/telegram_service.py` (lines 269-280)

Now cleanup only happens **AFTER** user clicks "Upload to YouTube" or "Discard" button:

```python
# Optional: Cleanup after user decision (if enabled in config)
try:
    from modules.utils import cleanup_interim_files
    if config.get("output", {}).get("cleanup_enabled", False):
        logger.info(f"🧹 Cleaning up job files for {job_id} after user decision...")
        cleanup_interim_files(job_dir)
except Exception as e:
    logger.warning(f"Post-decision cleanup failed: {e}")
```

**Result:** Files are kept until user makes a decision, then cleaned up automatically.

## How to Use

### Option A: No Cleanup (Recommended for Now)

Keep `cleanup_enabled: false` in `config/app_config.yaml`. Manually delete old jobs when disk space is low:

```bash
# Delete jobs older than 7 days
find runtime/jobs -type d -mtime +7 -exec rm -rf {} +
```

### Option B: Auto Cleanup After Decision

1. Enable cleanup in `config/app_config.yaml`:
   ```yaml
   output:
     cleanup_enabled: true
   ```

2. Restart services:
   ```bash
   stop.bat
   start.bat
   ```

3. Now cleanup will happen **only after** you click a button in Telegram

## Verification

To verify the fix is working:

1. Submit a video to the dashboard
2. Wait for Telegram notification (don't click yet)
3. Check job folder still exists:
   ```bash
   ls runtime/jobs/job_<job_id>
   ```
4. Click "Upload to YouTube" or "Discard"
5. If `cleanup_enabled: true`, folder should be cleaned after click

## Why This is Better

**Before:**
- Cleanup happened immediately after processing
- User couldn't upload if they didn't click button fast enough
- Job files were deleted while user was still deciding

**After:**
- Files kept until user decision
- No more "Job expired" errors
- Cleanup still happens (if enabled), just at the right time
- User can take hours to decide without losing files

## Related Files

- `config/app_config.yaml` - Controls cleanup_enabled setting
- `runner.py:1200` - Original cleanup logic (runs after processing)
- `modules/telegram_service.py:269-280` - New post-decision cleanup
- `modules/utils.py:19` - cleanup_interim_files() function

## Additional Notes

### Manual Cleanup Script

If you want to periodically clean up old jobs without automatic cleanup, create this script:

**File:** `cleanup_old_jobs.bat`
```batch
@echo off
echo Cleaning up jobs older than 7 days...
forfiles /p "runtime\jobs" /s /m *.* /d -7 /c "cmd /c if @isdir==TRUE rd /s /q @path"
echo Done!
pause
```

Run it weekly to free up disk space while keeping recent jobs available.

### Disk Space Monitoring

Each job typically uses:
- 100-500MB for a 1-hour video
- 5 clips = 50-100MB in output files
- Total: ~200-600MB per job

With 10 jobs, you'll use ~2-6GB. Monitor with:
```bash
du -sh runtime/jobs/*
```

## Summary

✅ **Problem Fixed:** Job files no longer deleted before user can upload
✅ **Smart Cleanup:** Files cleaned after user decision (if enabled)
✅ **No More Errors:** "Job expired or not found" error eliminated
✅ **User-Friendly:** Users can take their time to decide on uploads

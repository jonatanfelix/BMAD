# Telegram YouTube Upload Integration

## Overview

This feature allows you to **upload videos directly to YouTube from Telegram** by clicking the "✅ Upload to YouTube" button when approving clips.

**Before this update:**
- Clicking "Upload to YouTube" only marked the clip as approved
- You had to manually run upload commands separately

**After this update:**
- Clicking "Upload to YouTube" triggers automatic upload to YouTube
- Get instant feedback with YouTube URL when upload completes
- Full error handling for authentication, file issues, and upload failures

---

## How It Works

### 1. **User Flow**

```
Pipeline runs → Clip sent to Telegram → User clicks "Upload to YouTube" → Automatic upload → YouTube URL sent back
```

### 2. **Technical Flow**

**telegram_service.py:**
```
User clicks button
    ↓
Callback handler (handle_query)
    ↓
Write decision.json (approve)
    ↓
Check video file exists
    ↓
Initialize YouTubeUploader
    ↓
Check authentication
    ↓
Load transcript
    ↓
Generate SEO metadata (Groq LLM)
    ↓
Upload to YouTube API
    ↓
Send result to Telegram (URL or error)
```

---

## Features

### ✅ **Automatic Upload**
- Click button → video uploads immediately
- No manual commands needed

### 📊 **SEO Metadata Generation**
- Uses Groq LLM to generate:
  - **Title:** Clickbait/curiosity-inducing (< 60 chars)
  - **Description:** 2-3 sentence summary + CTA
  - **Tags:** 5-8 relevant tags
- Falls back to defaults if SEO fails

### 🔔 **User Feedback**
- **Progress:** "⏳ Uploading to YouTube... Please wait..."
- **Success:** YouTube URL + Video ID + Privacy status
- **Errors:** Detailed error messages (auth, file not found, quota, etc.)

### 🛡️ **Error Handling**
- ❌ Video file not found
- ❌ YouTube not authenticated
- ❌ Quota exceeded (YouTube API limits)
- ❌ Network errors
- ❌ SEO generation failures (uses defaults)

---

## Configuration

### 1. **YouTube Authentication**

**Before using this feature, you MUST authenticate YouTube:**

```bash
python authenticate_youtube.py
```

This will:
1. Open browser for OAuth login
2. Save credentials to `config/youtube_credentials.json`

### 2. **app_config.yaml**

```yaml
youtube:
  enabled: true
  client_secret_path: config/client_secret.json
  credentials_path: config/youtube_credentials.json
  privacy_status: public  # or "private", "unlisted"
  category_id: "22"       # People & Blogs
  auto_tags:
    - "#shorts"
    - "#viral"
  
  # Multi-profile support (optional)
  active_profile: default  # or email address
  profiles:
    javierphantom31@gmail.com: config/youtube_credentials_javierphantom31gmailcom.json
```

### 3. **Environment Variables**

`.env`:
```bash
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
GROQ_API_KEY=your_groq_api_key  # For SEO generation
```

---

## Usage

### **Step 1: Run Pipeline**

```bash
python runner.py https://youtube.com/watch?v=VIDEO_ID
```

### **Step 2: Receive Clip in Telegram**

Bot sends video with buttons:
- ✅ **Upload to YouTube**
- ❌ **Discard**

### **Step 3: Click "Upload to YouTube"**

**What happens:**
1. Bot sends: "⏳ Uploading to YouTube... Please wait..."
2. Video uploads (20s - 2 minutes depending on size)
3. Bot sends success message:
   ```
   ✅ Upload Success!
   
   📹 Title: [Generated Title] #shorts
   🔗 URL: https://youtube.com/shorts/VIDEO_ID
   🆔 Video ID: Xy12Ab3_cde
   🔒 Privacy: public
   ```

### **Step 4: Video is Live on YouTube**

Open the URL → video is live!

---

## Error Messages

### 1. **Video File Not Found**

```
❌ Upload Error

Video file tidak ditemukan: output_vertical_1.mp4
```

**Fix:** Ensure clip rendering completed successfully.

### 2. **YouTube Not Authenticated**

```
❌ YouTube Not Authenticated

Profile: default
Run: python authenticate_youtube.py
```

**Fix:** Run authentication script to get OAuth credentials.

### 3. **Upload Failed (Quota Exceeded)**

```
❌ Upload Failed

HttpError 403: quotaExceeded
```

**Fix:** Wait 24 hours for quota reset (10,000 units/day limit).

### 4. **Upload Error (Generic)**

```
❌ Upload Error

[Error details]
```

**Fix:** Check logs in `remote_bot.log` for detailed error trace.

---

## Logs

### **Telegram Service Logs**

`remote_bot.log`:
```
2026-02-07 15:30:45 - TelegramService - INFO - 📩 Callback: approve:job_1738472:1 from username
2026-02-07 15:30:45 - TelegramService - INFO - ✅ Decision written to runtime/jobs/job_1738472/clip_1_decision.json
2026-02-07 15:30:48 - TelegramService - INFO - ✅ YouTube Upload Success: https://youtube.com/shorts/Xy12Ab3_cde
```

### **Check for Errors**

```bash
tail -f remote_bot.log | grep ERROR
```

---

## Multi-Profile Support

Upload to different YouTube channels:

### **1. Configure Profiles**

`app_config.yaml`:
```yaml
youtube:
  active_profile: javierphantom31@gmail.com
  profiles:
    javierphantom31@gmail.com: config/youtube_credentials_javierphantom31gmailcom.json
    another@gmail.com: config/youtube_credentials_anothergmailcom.json
```

### **2. Authenticate Each Profile**

```bash
python authenticate_youtube.py javierphantom31@gmail.com
python authenticate_youtube.py another@gmail.com
```

### **3. Switch Profiles**

Change `active_profile` in config and restart telegram_service.py.

---

## Performance

### **Upload Time**
- **30s video:** ~20-40 seconds
- **60s video:** ~40-90 seconds

**Factors:**
- Network speed
- Video file size (bitrate)
- YouTube API load

### **SEO Generation Time**
- **With transcript:** ~2-5 seconds (Groq API)
- **Without transcript:** Uses defaults instantly

---

## Architecture

### **Code Location: telegram_service.py**

**Lines 143-256:** YouTube upload integration

**Key Components:**
1. **File Validation** (lines 152-160)
   - Check if `output_vertical_{clip_idx}.mp4` exists

2. **Authentication Check** (lines 163-176)
   - Verify YouTube OAuth credentials valid
   - Show error if not authenticated

3. **SEO Generation** (lines 184-208)
   - Load transcript from `transcript_{clip_idx}.json`
   - Call Groq LLM via SEOGenerator
   - Fallback to defaults if fails

4. **Upload** (lines 210-219)
   - Call `YouTubeUploader.upload_video()`
   - Resumable upload with retry logic

5. **Result Feedback** (lines 222-248)
   - Success: Show YouTube URL
   - Failure: Show error message

### **Dependencies**

**modules/youtube_uploader.py:**
- OAuth authentication (multi-profile)
- Resumable upload
- Retry logic for network errors

**modules/seo_generator.py:**
- Groq LLM integration
- JSON response parsing
- Fallback error handling

**modules/llm_provider.py:**
- GroqProvider class
- API key management
- Rate limiting / timeout handling

---

## Troubleshooting

### **Problem: Button doesn't trigger upload**

**Check:**
1. Is `telegram_service.py` running?
   ```bash
   ps aux | grep telegram_service
   ```

2. Check logs:
   ```bash
   tail -50 remote_bot.log
   ```

3. Restart service:
   ```bash
   pkill -f telegram_service
   python modules/telegram_service.py
   ```

### **Problem: Upload timeout**

**Symptoms:** "Uploading..." message never completes

**Fixes:**
1. Check network connection
2. Check YouTube API status: https://downdetector.com/status/youtube/
3. Restart telegram_service.py
4. Check logs for timeout errors

### **Problem: SEO generation fails**

**Symptoms:** Default title like "Viral Clip 1 #shorts"

**Fixes:**
1. Verify GROQ_API_KEY in `.env`
2. Check Groq API quota: https://console.groq.com/
3. Check transcript file exists: `transcript_{clip_idx}.json`
4. Check logs for Groq API errors

### **Problem: Quota exceeded**

**Symptoms:** "quotaExceeded" error

**Explanation:**
- YouTube API: 10,000 units/day
- 1 upload = ~1,600 units
- **Max uploads/day:** ~6 videos

**Fixes:**
1. Wait 24 hours for quota reset (midnight Pacific Time)
2. Use multiple YouTube profiles (separate quotas)
3. Request quota increase from Google: https://console.cloud.google.com/

---

## Advanced: Background Upload (Future Enhancement)

**Current limitation:** Telegram bot waits for upload to complete (can timeout if upload > 2 minutes)

**Proposed solution:**

1. **Write upload_request_{clip_idx}.json** when button clicked
2. **Separate worker process** watches for these files
3. **Worker uploads video** and sends Telegram notification
4. **Bot responds instantly** without waiting

**Implementation:**

`upload_worker.py`:
```python
import time
import json
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

class UploadRequestHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.src_path.endswith('.json') and 'upload_request' in event.src_path:
            self.process_upload(event.src_path)
    
    def process_upload(self, file_path):
        # Load request
        data = json.loads(Path(file_path).read_text())
        
        # Upload video
        result = uploader.upload_video(...)
        
        # Send Telegram notification
        bot.send_message(chat_id, f"✅ Upload Success: {result['url']}")
        
        # Delete request file
        Path(file_path).unlink()

# Start watching
observer = Observer()
observer.schedule(UploadRequestHandler(), path='runtime/jobs', recursive=True)
observer.start()
```

**Benefits:**
- No timeout issues
- Queue multiple uploads
- Retry failed uploads automatically

---

## Testing

### **Test 1: Happy Path**

```bash
# 1. Run pipeline
python runner.py https://youtube.com/watch?v=VIDEO_ID

# 2. Wait for Telegram message
# 3. Click "Upload to YouTube"
# 4. Verify success message with URL
# 5. Open URL → video should be live
```

**Expected:**
- ✅ Upload completes in < 2 minutes
- ✅ Success message with YouTube URL
- ✅ Video is live and playable

### **Test 2: Not Authenticated**

```bash
# 1. Remove credentials file
rm config/youtube_credentials.json

# 2. Run pipeline
python runner.py https://youtube.com/watch?v=VIDEO_ID

# 3. Click "Upload to YouTube"
```

**Expected:**
- ❌ Error message: "YouTube Not Authenticated"
- ❌ Instructions to run authentication

### **Test 3: Video File Missing**

```bash
# 1. Run pipeline
python runner.py https://youtube.com/watch?v=VIDEO_ID

# 2. Manually delete video file
rm runtime/jobs/job_*/output_vertical_*.mp4

# 3. Click "Upload to YouTube"
```

**Expected:**
- ❌ Error message: "Video file tidak ditemukan"

### **Test 4: Quota Exceeded**

```bash
# 1. Upload 7+ videos in one day
# 2. Click "Upload to YouTube" on 7th video
```

**Expected:**
- ❌ Error message: "quotaExceeded"

### **Test 5: SEO Fallback**

```bash
# 1. Remove GROQ_API_KEY from .env
# 2. Run pipeline
python runner.py https://youtube.com/watch?v=VIDEO_ID

# 3. Click "Upload to YouTube"
```

**Expected:**
- ✅ Upload succeeds with default title
- 📹 Title: "Viral Clip 1 #shorts"

---

## Metrics

Track upload success rate:

```bash
# Success rate
grep "YouTube Upload Success" remote_bot.log | wc -l
grep "YouTube Upload Failed" remote_bot.log | wc -l

# Average upload time
grep "YouTube Upload Success" remote_bot.log | tail -10

# Common errors
grep "Upload Error" remote_bot.log | cut -d: -f5 | sort | uniq -c | sort -nr
```

---

## Future Improvements

### 1. **Upload Queue System**
- Queue multiple uploads
- Process in background
- Retry failed uploads

### 2. **Upload Progress Bar**
- Show percentage complete
- Estimated time remaining

### 3. **Smart Scheduling**
- Upload at optimal times (YouTube algorithm)
- Schedule future publish time

### 4. **Analytics Integration**
- Track video performance
- Send daily reports to Telegram

### 5. **Thumbnail Generation**
- Auto-generate thumbnail from clip
- Add text overlay
- Upload with video

---

## Summary

✅ **What was added:**
- Direct YouTube upload from Telegram button
- Automatic SEO metadata generation
- Comprehensive error handling
- User feedback messages

✅ **What works:**
- Upload on button click
- Multi-profile support
- Quota error handling
- Authentication checks

✅ **What's tested:**
- Happy path (upload succeeds)
- Error cases (auth, file missing, quota)
- SEO fallback (no API key)

✅ **What's documented:**
- User flow
- Technical architecture
- Configuration
- Troubleshooting

---

**Last Updated:** February 7, 2026  
**Author:** OpenCode  
**Version:** 1.0

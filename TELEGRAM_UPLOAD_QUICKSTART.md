# Quick Start: Telegram YouTube Upload

## 🚀 Setup (One-Time)

### 1. Authenticate YouTube
```bash
python authenticate_youtube.py
```

### 2. Set Environment Variables
`.env`:
```bash
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
GROQ_API_KEY=your_groq_api_key  # Optional (for SEO)
```

### 3. Verify Setup
```bash
python test_telegram_upload.py
```

## 📱 Usage

### Start Telegram Service (Always Running)
```bash
python modules/telegram_service.py
```

Or use batch file:
```bash
start_telegram_worker.bat
```

### Run Pipeline
```bash
python runner.py https://youtube.com/watch?v=VIDEO_ID
```

### Upload Video
1. Wait for clip in Telegram
2. Click "✅ Upload to YouTube" button
3. Video uploads automatically
4. Get YouTube URL when done

## ✅ What to Expect

**Success Message:**
```
✅ Upload Success!

📹 Title: [Generated Title] #shorts
🔗 URL: https://youtube.com/shorts/VIDEO_ID
🆔 Video ID: Xy12Ab3_cde
🔒 Privacy: public
```

**Upload Time:** 20-90 seconds depending on video size

## ❌ Common Errors

### Not Authenticated
```
❌ YouTube Not Authenticated

Profile: default
Run: python authenticate_youtube.py
```

**Fix:** Run `python authenticate_youtube.py`

### Video File Missing
```
❌ Upload Error

Video file tidak ditemukan: output_vertical_1.mp4
```

**Fix:** Check if rendering completed successfully

### Quota Exceeded
```
❌ Upload Failed

quotaExceeded
```

**Fix:** Wait 24 hours for quota reset (max 6 uploads/day)

## 🔍 Troubleshooting

### Check Telegram Service Status
```bash
# Windows
tasklist | findstr python

# See if telegram_service.py is running
```

### View Logs
```bash
# Last 50 lines
type remote_bot.log | more

# Follow live logs
Get-Content remote_bot.log -Wait
```

### Restart Service
```bash
# Kill existing process
taskkill /F /IM python.exe /FI "WINDOWTITLE eq *telegram_service*"

# Start new process
python modules/telegram_service.py
```

## 📊 Features

✅ Direct upload from Telegram button  
✅ Automatic SEO metadata generation (Groq LLM)  
✅ Multi-profile support (multiple YouTube channels)  
✅ Error handling (auth, quota, network)  
✅ Upload progress feedback  
✅ YouTube URL on success  

## 📚 Documentation

**Full Guide:** `docs/TELEGRAM_YOUTUBE_UPLOAD.md`  
**Test Script:** `python test_telegram_upload.py`

---

**Version:** 1.0  
**Last Updated:** Feb 7, 2026

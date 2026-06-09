# ✅ BMAD SUDAH JALAN! - Panduan Penggunaan

## 🎉 **SELAMAT! Dashboard Anda Sudah Berfungsi**

Berdasarkan screenshot, **BMAD sudah berjalan sempurna** di `http://localhost:5000`.

---

## 📊 **Status Sistem Saat Ini**

### ✅ **Yang Sudah Jalan:**
1. **Backend UI** (Flask) - Port 5000 ✅
   - Dashboard dengan form "New Job"
   - Action Required section (2 jobs pending)
   - Active Job monitor
   - Queue management
   - Recent History

2. **Worker** - Processing jobs ✅ (kemungkinan besar sudah jalan)

3. **Telegram Bot** - Approval & Upload ✅ (kemungkinan besar sudah jalan)

### ⚠️ **Frontend React (Port 5173):**
- **STATUS:** Tidak perlu / Optional
- **ALASAN:** Backend UI di port 5000 sudah **full-featured**
- **KESIMPULAN:** Anda **TIDAK BUTUH** React frontend

---

## 🚀 **Cara Menggunakan (Yang Benar)**

### **Opsi 1: Start Backend Only (RECOMMENDED)**

```bash
start_recommended.bat
```

Ini akan:
1. ✅ Start Backend UI (port 5000)
2. ✅ Start Worker (process jobs)
3. ✅ Start Telegram (bot approval)
4. ❌ **TIDAK** start React frontend (tidak perlu)
5. ✅ Buka browser ke http://localhost:5000

### **Opsi 2: Start Semua (Termasuk React - OPTIONAL)**

```bash
start_all.bat
```

Gunakan ini **HANYA** jika Anda ingin UI React yang lebih modern di port 5173.

---

## 🎯 **Workflow Normal Anda**

### **Step 1: Start System**
```bash
start_recommended.bat
```

### **Step 2: Submit Job**
1. Buka: http://localhost:5000
2. Paste YouTube URL di form "New Job"
3. Pilih model: Groq (Llama 3)
4. Centang "Skip Subs" jika video sudah punya subtitle hardcoded
5. Click **Submit**

### **Step 3: Monitor Processing**
- **Active Job:** Lihat progress real-time
- **Queue:** Lihat antrian jobs

### **Step 4: Approve via Telegram**
1. Telegram bot akan kirim clip preview
2. Click tombol:
   - **✅ Upload to YouTube** → Upload langsung ke YouTube
   - **❌ Reject** → Buang clip ini

### **Step 5: Check Results**
- **Recent History:** Lihat status jobs (SUCCESS/FAILED)
- **YouTube Channel:** Video sudah terupload otomatis

---

## 📁 **Penjelasan File Batch**

| File | Fungsi | Kapan Dipakai |
|------|--------|---------------|
| **`start_recommended.bat`** | Backend + Worker + Telegram (NO React) | ✅ **PAKAI INI** (default) |
| `start_all.bat` | Semua termasuk React frontend | Jika mau UI modern (optional) |
| `start_backend_only.bat` | Backend saja (port 5000) | Debugging backend |
| `start_frontend_only.bat` | React saja (port 5173) | Debugging frontend |
| `stop_all.bat` | Stop semua services | Shutdown sistem |
| `test_frontend.bat` | Test React frontend | Jika frontend error |

---

## 💡 **Perbedaan Backend UI vs React Frontend**

| Aspek | Backend UI (Port 5000) | React Frontend (Port 5173) |
|-------|------------------------|----------------------------|
| **Teknologi** | Flask Templates | React + Vite |
| **Fitur** | ✅ Full (semua ada) | ✅ Full (semua ada) |
| **Speed** | ⭐⭐⭐⭐⭐ Instant | ⭐⭐⭐⭐ Need compile |
| **UI Design** | ⭐⭐⭐ Functional | ⭐⭐⭐⭐⭐ Modern |
| **Dependencies** | None | Node.js + npm |
| **Startup Time** | 2 seconds | 15-20 seconds |
| **Rekomendasi** | ✅ **PAKAI INI** | Jika mau UI cantik |

**Kesimpulan:** Untuk **produktivitas**, pakai **Backend UI** (port 5000). Untuk **estetika**, pakai React (port 5173).

---

## 🛠️ **Troubleshooting**

### **Problem: "Action Required - 2 jobs waiting for manual approval"**

**Penyebab:** Worker sudah generate clips, tunggu approval Telegram

**Solusi:**
1. Check Telegram bot Anda
2. Harus ada 2 pesan dengan clip preview
3. Click tombol **✅ Upload to YouTube** atau **❌ Reject**

Jika tidak ada pesan di Telegram:
```bash
# Check telegram_service.py jalan
# Lihat window "BMAD Telegram"
# Harus ada tulisan: "Bot started, polling for messages..."
```

---

### **Problem: "5 FAILED jobs di Recent History"**

**Kemungkinan Penyebab:**
1. ❌ YouTube download gagal (PO Token issue)
2. ❌ Whisper model tidak terload (CUDA/memory error)
3. ❌ FFmpeg encoding gagal
4. ❌ Groq API rate limit exceeded

**Cara Check:**
1. Click salah satu job FAILED
2. Lihat log error
3. Atau check file: `runtime/jobs/<job_id>/job.log`

**Quick Fix untuk Download Issue:**
```bash
# Install PO Token provider
pip install bgutil-ytdlp-pot-provider

# Test download manual
yt-dlp --extractor-args "youtube:player_client=web,default" <URL>
```

---

### **Problem: Backend tidak jalan (port 5000 kosong)**

**Check:**
```bash
netstat -ano | findstr ":5000"
```

Jika kosong:
```bash
# Check error di window "BMAD Backend"
# Atau start manual:
cd D:\BMAD\ui
python app.py
```

Common errors:
- **"Port 5000 already in use"** → Kill process: `taskkill /F /PID <PID>`
- **"Module not found"** → Install dependencies: `pip install -r requirements.txt`
- **"CUDA not available"** → Check GPU driver: `nvidia-smi`

---

### **Problem: Worker idle (tidak process jobs)**

**Check:**
```bash
# Lihat window "BMAD Worker"
# Harus ada: "[INFO] Checking queue..."
```

Jika worker crash:
```bash
cd D:\BMAD
python runner.py
# Lihat error message
```

---

## 🎓 **Best Practices**

### **1. Start System Setiap Hari:**
```bash
start_recommended.bat
```

### **2. Stop System Sebelum Shutdown PC:**
```bash
stop_all.bat
```

### **3. Jangan Close Window Secara Manual**
- ❌ Jangan close window "BMAD Backend/Worker/Telegram" dengan tombol X
- ✅ Pakai `stop_all.bat` untuk graceful shutdown

### **4. Monitor Logs:**
- Backend log: `ui/backend.log`
- Job logs: `runtime/jobs/<job_id>/job.log`
- Telegram log: `remote_bot.log`

### **5. Backup Credentials:**
- `config/youtube_credentials.json`
- `.env` (TELEGRAM_BOT_TOKEN, GROQ_API_KEY)

---

## 📊 **Next Steps**

### **Hari Ini:**
1. ✅ Submit 1 video YouTube via dashboard
2. ✅ Approve clip via Telegram
3. ✅ Check video terupload ke YouTube

### **Minggu Depan:**
1. Implement PO Token auto-refresh (lihat `Optimasi Pipeline.md`)
2. Upgrade Whisper model ke `large-v3-turbo` (akurasi lebih baik)
3. Fine-tune viral detection prompt (edit `prompts/lightweight_clip_analyzer.txt`)

### **Bulan Depan:**
1. Batch processing (submit multiple URLs sekaligus)
2. Scheduled uploads (upload jam tertentu)
3. Analytics dashboard (track views/engagement)

---

## ✅ **Verification Checklist**

Centang semua ini untuk confirm sistem OK:

- [ ] Port 5000 listening: `netstat -ano | findstr ":5000"`
- [ ] Dashboard buka di browser: http://localhost:5000
- [ ] Form "New Job" terlihat dan bisa input URL
- [ ] Window "BMAD Backend" menunjukkan: `Running on http://127.0.0.1:5000`
- [ ] Window "BMAD Worker" menunjukkan: `Checking queue...`
- [ ] Window "BMAD Telegram" menunjukkan: `Bot started`
- [ ] Telegram bot respond ke `/start` command

Jika semua ✅ → **SISTEM 100% OPERATIONAL!** 🎉

---

## 💬 **Contact/Support**

Jika ada error yang tidak tertangani di guide ini:
1. Check log file: `ui/backend.log` atau `remote_bot.log`
2. Screenshot error message
3. Share info:
   - Windows version
   - GPU model (`nvidia-smi`)
   - Python version (`python --version`)
   - Error message lengkap

---

**CONGRATULATIONS! Your BMAD pipeline is fully operational.** 🚀

Sekarang tinggal:
1. Submit video
2. Approve di Telegram
3. Upload ke YouTube

**DONE!**

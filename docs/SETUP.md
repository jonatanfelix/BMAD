# SETUP.md — BMAD Installation Guide

Step-by-step dari nol sampai Shorts pertama lo. Estimasi: **10-15 menit.**

---

## 1. Prasyarat

Pastiin udah ke-install:
- **Python 3.12+** — `python3 --version`
- **FFmpeg** — `ffmpeg -version`
- **git** — `git --version`

### Install FFmpeg kalau belum ada:

**Windows:**
```powershell
winget install ffmpeg
```

**Linux (Ubuntu/Debian):**
```bash
sudo apt update && sudo apt install ffmpeg -y
```

**macOS:**
```bash
brew install ffmpeg
```

---

## 2. Clone & Virtual Environment

```bash
git clone https://github.com/jonatanfelix/BMAD.git
cd BMAD
python3 -m venv venv
source venv/bin/activate   # Linux/Mac
# venv\Scripts\activate    # Windows
```

---

## 3. Install Dependencies

```bash
pip install -r requirements.txt
```

> **Note:** Kalau install `sentence-transformers` gagal (butuh torch ~2GB), skip dulu — BMAD fallback ke Groq API.
> Buat development tanpa GPU:
> ```bash
> pip install -r requirements.txt --no-deps
> pip install faster-whisper ffmpeg-python yt-dlp groq google-genai python-telegram-bot flask flask-socketio
> ```

---

## 4. Dapatkan API Keys (Gratis — 5 menit)

### Groq API (Viral Detection)
1. Buka https://console.groq.com
2. Login → API Keys → **Create API Key**
3. Copy key-nya

### Gemini API (Reranking + SEO)
1. Buka https://aistudio.google.com
2. API Keys → **Create API Key**
3. Copy key-nya

### Telegram Bot (Approval Notifications)
1. Buka Telegram → chat [@BotFather](https://t.me/BotFather)
2. Kirim `/newbot` → ikuti instruksi
3. Copy token bot-nya

---

## 5. Konfigurasi

```bash
# Copy template konfigurasi
cp .env.example .env
cp config/app_config.example.yaml config/app_config.yaml
```

### Edit `.env`:
```bash
nano .env
```
Isi:
```
GROQ_API_KEY=gsk_your_key_here
GEMINI_API_KEY=AIza_your_key_here
TELEGRAM_BOT_TOKEN=123456:ABC_your_token_here
TELEGRAM_CHAT_ID=your_telegram_user_id
```

### Edit `config/app_config.yaml`:
```bash
nano config/app_config.yaml
```
Default value udah aman. Paling custom:
- `device: cpu` (ganti ke `cuda` kalau punya NVIDIA GPU)
- `encoder: libx264` (ganti ke `h264_nvenc` buat GPU)

---

## 6. Uji Coba Pertama

Download & proses 1 video YouTube:

```bash
python runner.py \
  --youtube_url "https://www.youtube.com/watch?v=dQw4w9WgXcQ" \
  --job_id my_first_test \
  --niche auto
```

**Apa yang terjadi:**
1. Download video (~30 detik)
2. Transcribe audio (~15 detik)
3. AI deteksi momen viral (~5 detik)
4. Render 1-3 klip vertikal (~30 detik)
5. Kirim preview ke Telegram lo
6. Lo approve dari Telegram → auto-upload ke YouTube

---

## 7. Full Automation (Cron / Daemon)

Buat jalan 24/7:

```bash
# Linux/Mac
./start.sh

# Windows — manual (belum ada script)
python runner.py --autotrigger --niche auto
```

Web dashboard tersedia di: **http://localhost:5000**

---

## 8. Troubleshooting

### "No module named X"
```bash
pip install X
```
Atau install ulang full: `pip install -r requirements.txt`

### "FFmpeg not found"
Pastiin FFmpeg terdaftar di PATH. Test: `ffmpeg -version`.
Kalau dari WSL, install via `sudo apt install ffmpeg`.

### "CUDA out of memory"
Ganti `device: cpu` di `app_config.yaml`.

### "403 Forbidden" dari YouTube
`cookies.txt` expired. Export ulang dari browser extension.

### "Quota exceeded" dari Groq/Gemini
Rate limit free tier kena. Tunggu 1 menit, atau upgrade ke tier berbayar.

### Telegram gak kirim notif
Cek `TELEGRAM_CHAT_ID` bener. Dapetin dari [@userinfobot](https://t.me/userinfobot).

### "runner.py terlalu besar"
Iya, 3,126 baris. Ini known issue — refactor direncanakan. Untuk sekarang, baca dari atas ke bawah:
- `main()` → entry point
- `process_job()` → orchestrator utama
- Sisanya modular functions yang bakal dipisah.

---

## Butuh Bantuan?

- **Bug report:** [GitHub Issues](https://github.com/jonatanfelix/BMAD/issues)
- **Diskusi:** buka issue dengan label `discussion`
- **Kontribusi:** PR welcome — baca `CONTRIBUTING.md` (coming soon)

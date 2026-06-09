<p align="center">
  <img src="https://img.shields.io/badge/status-v0.1.0%20beta-orange" alt="v0.1.0 Beta">
  <img src="https://img.shields.io/badge/cost-$0%2Fmonth-success" alt="$0/month">
  <img src="https://img.shields.io/badge/tests-93%20passing-blue" alt="93 Tests">
  <img src="https://img.shields.io/badge/license-MIT-yellow" alt="MIT">
</p>

# 🎬 BMAD — Batch Moment Auto-Detector

**Your personal AI video editor that works 24/7 — for free.**

BMAD watches long-form YouTube content, finds the most viral moments, and turns them into perfectly edited vertical shorts. Then it uploads them. Then it **learns** which ones perform best. All automatically.

> *One cron job. A few API keys. Then it runs.*

---

## 🤖 What It Actually Does

You give BMAD a YouTube channel. It does **everything else**:

```
📥 NEW VIDEO PUBLISHED
  ↓
⬇️ Auto-download (yt-dlp)
  ↓
🧠 Smart Pipeline V2 analyzes 1+ hour of content
  ├── ASR Streaming transcribes speech (faster-whisper)
  ├── Semantic Chunking groups ideas by meaning
  ├── Embedding Engine detects topic shifts
  ├── Candidate Scorer ranks viral potential
  │   ├── Hook strength
  │   ├── Emotional impact
  │   ├── Shareability
  │   ├── Broad audience fit
  │   └── Inside-joke / low-context filter
  └── Gemini Reranker picks top 3-5 clips
  ↓
✂️ Clip extraction + vertical render (1080×1920)
  ↓
💬 Animated subtitles burned in (karaoke-style ASS)
  ↓
📝 AI generates viral title + description + hashtags
  ↓
📱 Sent to your Telegram for one-tap approval
  ↓
🚀 Uploaded to YouTube Shorts (OAuth)
  ↓
📊 Performance tracked (views, velocity, engagement)
  ↓
🧠 Feedback loop learns what works → better picks next time
```

**End result:** 3-5 ready-to-post Shorts per video. Every day. Automatically.

---

## 💸 The $0 Secret

BMAD exploits free-tier APIs like a boss:

| Service | What It Does | Cost |
|---------|-------------|------|
| **Groq** | Viral moment detection (llama-3.3-70b) | Free (30 req/min) |
| **faster-whisper** | Speech-to-text (local GPU/CPU) | Free (offline) |
| **Silero VAD** | Voice activity detection | Free (offline) |
| **Gemini API** | Clip reranking + SEO generation | Free tier |
| **FFmpeg** | Video rendering | Free (open source) |
| **YouTube API** | Upload | Free (your quota) |

**Total: $0.00/month** on free-tier APIs for personal use. Heavy usage may hit rate limits — upgrade only if needed. No mandatory paid subscriptions.

---

## ⚡ Speed

Processing a **52-minute podcast** end-to-end:

| Stage | Time |
|-------|------|
| Download | ~30s |
| VAD + Audio Analysis | ~2s |
| Smart Sampling (210s transcribed) | ~13s |
| Full Transcription (270s) | ~15s |
| Viral Detection (LLM) | ~3s |
| Clip Render (×2) | ~40s |
| SEO Generation | ~10s |
| **Total pipeline** | **~2 minutes** |

That's 2 minutes of compute for 2 hours of content processed. On a laptop.

---

## 🧠 Self-Improving

BMAD is the only open-source Shorts tool with a **closed feedback loop**:

1. **Collects** YouTube metrics (views, view velocity, engagement rate)
2. **Classifies** each upload as winner / neutral / loser
3. **Analyzes** what pre-publish features correlate with wins
4. **Recommends** weight adjustments to the scoring algorithm
5. **Persists** everything to SQLite for long-term learning

> It gets better the more you use it — learning from real performance data.

---

## 🎯 Niches Supported

| Niche | Best Length | What It Looks For |
|-------|------------|-------------------|
| 🎙️ **Podcast** | 45-90s | Kontroversi, rahasia, "ternyata..." |
| 😂 **Comedy** | 15-45s | Punchlines, ngakak, jokes |
| 📚 **Educational** | 30-90s | "Cara...", tips, fakta mengejutkan |
| 📖 **Storytelling** | 60-120s | Cerita, pengalaman, kisah |
| 🛠️ **Tutorial** | 30-90s | Langkah-langkah, how-to |
| 💪 **Motivational** | 20-60s | Semangat, inspirasi, bangkit |
| 🤖 **Auto** | 30-90s | Deteksi otomatis tanpa niche |

Optimized for **Bahasa Indonesia** content. Works for English too with config tweak.

---

## 🚀 Quick Start

### Prerequisites
- Python 3.12+
- FFmpeg
- 3 free API keys (5 menit bikin)

```bash
# 1. Clone
git clone https://github.com/jonatanfelix/BMAD.git && cd BMAD

# 2. Install
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 3. Get free API keys (5 minutes)
#    - Groq:     https://console.groq.com → API Keys
#    - Gemini:   https://aistudio.google.com → API Key
#    - Telegram: chat @BotFather → /newbot

# 4. Configure
cp .env.example .env
cp config/app_config.example.yaml config/app_config.yaml
# Edit both files — fill in your keys

# 5. Run once
python runner.py \
  --youtube_url "https://www.youtube.com/watch?v=VIDEO_ID" \
  --job_id my_first_test \
  --niche podcast

# 6. Go fully automatic
#    Set up a cron job or use the built-in autotrigger:
./start.sh     # Starts web dashboard + worker + Telegram bot
```

Now it runs forever — auto-discovers new videos from your channels, processes them, asks approval via Telegram, uploads on schedule.

---

## 🖥️ Web Dashboard

BMAD includes a real-time web UI (Flask + SocketIO):

```
http://localhost:5000
```

- 📊 Live job progress with streaming logs
- ✅ One-click clip approval/rejection
- 📋 Queue management
- 📈 Job history
- ⚙️ Upload schedule control

---

## 🏗️ Architecture

```
BMAD/
├── runner.py                     # Main orchestrator (3,126 lines — targeted for refactor)
├── modules/
│   ├── smart_pipeline_v2.py      # V2: text-first AI pipeline
│   ├── candidate_scorer.py       # Viral potential scoring + audience fit
│   ├── gemini_reranker.py        # Final AI selection
│   ├── packaging_v2/             # SEO generation (hexagonal architecture)
│   ├── selection_feedback/       # Performance-learning loop
│   └── legacy/                   # V1 fallback (sliding window)
├── ui/                           # Flask web dashboard
├── bmad_mcp/                     # SQLite DB layer
├── config/                       # YAML configs
├── prompts/                      # LLM prompt templates
└── tests/                        # 93 test modules
```

## 🧪 Testing

```bash
pytest tests/ -x -q   # 93 tests, all green
```

TDD-driven. Pipeline stages, scoring algorithms, SEO generation, quota management, upload scheduling, selection feedback — all covered.

---

## 💻 Cross-Platform

| | Windows | Linux | macOS |
|---|---------|-------|-------|
| ✅ Works | ✅ | ✅ | ✅ |
| Default | CPU + libx264 | CPU + libx264 | CPU + libx264 |
| GPU | h264_nvenc (NVIDIA) | h264_nvenc (NVIDIA) | videotoolbox |

Change `hardware:` in `app_config.yaml` to enable GPU acceleration.

---

## 📦 Stack

`Python` `faster-whisper` `FFmpeg` `yt-dlp` `Silero VAD` `Gemini` `Groq` `GLM` `SQLite` `Flask` `SocketIO` `Telegram Bot API` `sentence-transformers`

---

## 🗺️ Roadmap

- [x] Smart Pipeline V2 (semantic, context-aware)
- [x] $0 cost operation
- [x] Cross-platform (Win/Linux/Mac)
- [x] Selection feedback loop
- [x] Web dashboard
- [x] Telegram approval
- [x] Multi-niche support
- [ ] Setup wizard (web-based config)
- [ ] Docker image
- [ ] Multi-language subtitle
- [ ] TikTok/Reels native upload
- [ ] A/B testing titles

---

## ⚠️ Requirements for Full Automation

| Component | Purpose | How to Get |
|-----------|---------|------------|
| Groq API key | Viral detection (LLM) | [console.groq.com](https://console.groq.com) — free |
| Gemini API key | Clip reranking + SEO | [aistudio.google.com](https://aistudio.google.com) — free |
| Telegram bot | Approval notifications | [@BotFather](https://t.me/BotFather) — free |
| `cookies.txt` | YouTube download (Netscape) | Export from browser extension |
| `client_secret.json` | YouTube upload (OAuth) | [Google Cloud Console](https://console.cloud.google.com) |

---

## ⚠️ Disclaimer

BMAD automates YouTube Shorts creation — you are responsible for:
- Following [YouTube's Terms of Service](https://www.youtube.com/t/terms)
- Respecting copyright on source videos
- Obtaining necessary permissions for content you don't own
- Complying with local laws on automated uploads

This tool is designed for **content you own or have permission to use**. Don't re-upload other people's videos.

---

## 📄 License

MIT — do whatever you want. Just don't blame us if your channel blows up.

---

<p align="center">
  <b>Built for Indonesian creators. Works for everyone.</b><br>
  <sub>From raw podcast to viral Shorts — without touching a video editor.</sub>
</p>

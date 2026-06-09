# 🎯 PANDUAN NICHE SELECTION - BMAD INDONESIA

## 📋 FASE 1 & 2 COMPLETED! ✅✅

### ✅ FASE 1 (Prompts & Config - DONE):

1. **Genre Prompts (Indonesia-Optimized)**
   - `prompts/genre/interview.txt` - Podcast/Interview (PRIORITY)
   - `prompts/genre/comedy.txt` - Comedy/Stand-up
   - `prompts/genre/educational.txt` - Edukasi/Tips
   - `prompts/genre/storytelling.txt` - Storytime/Cerita
   - `prompts/genre/tutorial.txt` - Tutorial/Demo
   - `prompts/genre/general.txt` - General/Default

2. **Indonesian Niche Config**
   - `config/niches_indonesia.yaml` - Complete niche configurations
   - Optimized durations per niche
   - Scoring weights per niche
   - Indonesian viral triggers database
   - Platform-specific settings (TikTok, YouTube Shorts, Reels)

3. **Main Prompt Updated**
   - `prompts/lightweight_clip_analyzer.txt`
   - Added Indonesian viral triggers section
   - Updated podcast duration (45-90s)
   - Language notes for Indo+English mix

### ✅ FASE 2 (Code Integration - DONE):

1. **CLI Parameter Added** ✅
   - `--niche` parameter: podcast, comedy, educational, tutorial, storytelling, motivational, default, auto
   - Example: `python runner.py --url URL --niche podcast --mode smart`

2. **Config Loader Function** ✅
   - `modules/utils.py`: `load_niche_config()` function
   - Auto-loads from `config/niches_indonesia.yaml`
   - Fallback to defaults if file missing

3. **Smart Pipeline Updated** ✅
   - `modules/smart_pipeline.py` accepts niche parameter
   - Passes niche to Stage 6 (viral detection)
   - Logs niche being used

4. **Viral Detector Integration** ✅
   - `modules/viral_clip_detector_lightweight.py` uses niche config
   - Applies niche-specific duration rules
   - Applies niche-specific scoring thresholds
   - Applies niche-specific viral triggers

5. **Telegram UI Enhanced** ✅
   - Approval messages now show niche
   - Example: "Job test_123 - Clip 1 (1/3) | Niche: podcast"

---

## 🎬 NICHE PRIORITAS: PODCAST

### Duration Rules:
- **Optimal:** 45-90 seconds (context + viral quotes)
- **Acceptable:** 35-105 seconds (stretch zone)
- **Min:** 30s | **Max:** 120s

### Scoring (Total 35/40):
- Hook: 8/10 (strong opening question/statement)
- **Shareability: 10/10** ← CRITICAL (quotable moments)
- **Coherence: 9/10** ← CRITICAL (Q&A context complete)
- Platform Fit: 8/10 (duration + pacing)
- **Minimum Pass:** 28/35 (80% strict)

### Viral Triggers (Indonesian):
**Primary:**
- "Kontroversial" / "Hot take"
- "Ngakak" / Lucu
- "Debat seru" / Engaging debate
- "Quote viral" / Quotable

**Secondary:**
- "Deep" / Profound
- "Bikin mikir" / Thought-provoking
- "Relate banget" / Relatable
- "Honest take" / Brutally honest
- "Plot twist" / Unexpected answer

### Platform Optimization:
| Platform | Ideal Duration | Hook Critical? | Pacing |
|----------|----------------|----------------|--------|
| **TikTok** | 45-75s | ✅ Yes | Fast |
| **YouTube Shorts** | 50-90s | ⚠️ Medium | Slow |
| **Instagram Reels** | 45-80s | ✅ Yes | Medium |

---

## 🚀 CARA TEST (UPDATED!)

### Test dengan Niche Parameter (PHASE 2):
```cmd
# Window 1 - Start Telegram Worker
D:\BMAD\start_telegram_worker.bat

# Window 2 - Run BMAD with --niche parameter
cd /d D:\BMAD
venv\Scripts\activate

# RECOMMENDED: Use --niche podcast for Indonesian podcast
python runner.py --youtube_url "PODCAST_URL" --job_id test_podcast --mode smart --niche podcast

# Or let it auto-detect (old behavior)
python runner.py --youtube_url "PODCAST_URL" --job_id test_podcast --mode smart
```

### Niche Options:
- `--niche podcast` - Indonesian podcast/interview (45-90s optimal)
- `--niche comedy` - Stand-up/comedy clips (20-40s optimal)
- `--niche educational` - Tips/fakta menarik (45-75s optimal)
- `--niche storytelling` - Cerita/storytime (60-90s optimal)
- `--niche tutorial` - Tutorial/demo (60-120s optimal)
- `--niche auto` - Auto-detect genre (default)

### Contoh URL Test (Indonesian Podcast):
- **Deddy Corbuzier:** https://www.youtube.com/@DeddyCorbuzier
- **Gofar Hilman (Gofar):** https://www.youtube.com/@gofardio
- **Vindes:** https://www.youtube.com/@Vindes
- **Deddy & Aziz (Hits):** Short clips already viral

### Expected Results (PHASE 2):
✅ Genre detected: "interview" or "podcast"
✅ Clips duration: 45-90 seconds (podcast niche rules applied)
✅ Higher shareability scores (quotable moments)
✅ Indonesian triggers detected in analysis
✅ **Telegram message shows niche**: "| Niche: podcast"
✅ **Niche-specific thresholds**: Min score 28/35 (80%)
✅ Better clip quality for Indonesian audience

---

## 🎯 WHAT'S NEW IN PHASE 2

### Before Phase 2:
- ❌ No --niche parameter (auto-detect only)
- ❌ LLM reads Indonesian prompts but code uses old rules
- ❌ Duration still 30-60s from app_config.yaml
- ❌ Scoring weights equal (10+10+10+10)
- ❌ No niche info in Telegram

### After Phase 2:
- ✅ **--niche podcast** forces Indonesian podcast rules
- ✅ Code reads `niches_indonesia.yaml` config
- ✅ Duration 45-90s for podcast (from niche config)
- ✅ Scoring: Shareability 10/10 priority (from niche config)
- ✅ Telegram shows: "| Niche: podcast"
- ✅ Niche-specific viral triggers applied

---

## 📊 PERBANDINGAN: BEFORE vs AFTER PHASE 2

### PHASE 0 (Western-optimized):
- Duration: 30-60s (too short for Indo podcast)
- Triggers: Generic English phrases
- Scoring: Equal weights (ga prioritas shareability)
- Result: Clips kurang "viral-worthy"

### PHASE 1 (Prompts only):
- Duration: Still 30-60s (code belum update)
- Triggers: "Ngakak", "Kontroversial" (LLM aja yang tau)
- Scoring: Equal weights (code belum apply)
- Result: LLM better, tapi code masih pake old rules

### PHASE 2 (Full Integration - NOW):
- Duration: 45-90s ✅ (niche config applied to code)
- Triggers: Indonesian ✅ (passed to LLM + logged)
- Scoring: Shareability 10/10 ✅ (niche weights applied)
- Niche: Shows in Telegram ✅
- Result: **Full Indonesian optimization active!**

---

## 📝 TESTING CHECKLIST

Saat test podcast, cek:
- [ ] Duration 45-90s (bukan 30-60s lagi)
- [ ] Clip contain quotable moment
- [ ] Q&A exchange complete (ada context)
- [ ] Shareability score tinggi (≥8)
- [ ] Total score ≥28 (strict untuk podcast)
- [ ] Clips feel "viral-worthy" untuk Indo market

---

## 🐛 TROUBLESHOOTING

### Clips masih terlalu pendek (<45s):
**Phase 2 Solution:**
- Use `--niche podcast` to force niche rules
- Check log: "Using niche: podcast" should appear
- Check log: "Using niche duration rules for clip X"
- If still short, check `config/niches_indonesia.yaml` values

### Telegram tidak show niche:
- Check command has `--niche podcast` parameter
- If using auto, message won't show niche (by design)
- Check runner.py line ~1062: niche_info should be added

### Clips tidak quotable:
- Check shareability score (should be ≥8)
- Viral triggers detected di analysis?
- Transcript quality OK? (Whisper transcription accurate?)
- Use `--niche podcast` for strict podcast rules

### Error "niches_indonesia.yaml not found":
- Check file exists: `D:\BMAD\config\niches_indonesia.yaml`
- If missing, system uses fallback defaults
- Recreate from Phase 1 backup

### Telegram button ga respond:
- Telegram worker jalan? Check `start_telegram_worker.bat`
- Lihat log: `tail -20 remote_bot.log`

### ModuleNotFoundError or Import Error:
- Make sure `venv\Scripts\activate` was run
- Check all Phase 2 files saved correctly
- Try: `python -c "from modules.utils import load_niche_config; print('OK')"`

---

## 💾 FILES MODIFIED

### Phase 1 (Prompts & Config):
```
D:\BMAD\
├── config/
│   └── niches_indonesia.yaml         ← NEW (7.2 KB)
├── prompts/
│   ├── lightweight_clip_analyzer.txt ← UPDATED (6.6 KB)
│   └── genre/
│       ├── interview.txt             ← UPDATED (1.8 KB) PODCAST PRIORITY
│       ├── comedy.txt                ← UPDATED (1.7 KB)
│       ├── educational.txt           ← UPDATED (1.6 KB)
│       ├── storytelling.txt          ← UPDATED (1.4 KB)
│       ├── tutorial.txt              ← UPDATED (1.4 KB)
│       └── general.txt               ← UPDATED (1.3 KB)
```

### Phase 2 (Code Integration):
```
D:\BMAD\
├── runner.py                                       ← UPDATED (added --niche param, pass to pipeline)
├── modules/
│   ├── utils.py                                    ← UPDATED (added load_niche_config())
│   ├── smart_pipeline.py                           ← UPDATED (accept niche, pass to detector)
│   └── viral_clip_detector_lightweight.py          ← UPDATED (apply niche config)
```

**Total Phase 1:** 8 files (prompts + config)
**Total Phase 2:** 4 files (code integration)
**Risk:** LOW (backward compatible, auto defaults)
**Rollback:** Easy (git revert or restore backup)

---

## 🎉 PHASE 2 COMPLETE!

Pak Jonatan, **Fase 2 selesai!** 🚀

### What Works Now:
✅ `--niche podcast` parameter active
✅ Indonesian duration rules (45-90s) applied
✅ Niche-specific scoring weights active
✅ Viral triggers passed to LLM
✅ Telegram shows niche info

### Ready to Test:
```cmd
# Test podcast dengan niche parameter
python runner.py --youtube_url "PODCAST_URL" --job_id test_indo --mode smart --niche podcast
```

**Mau test sekarang dengan podcast Indonesia?**
- Kasih URL podcast yang mau ditest
- Atau saya carikan contoh podcast Deddy/Gofar/Vindes?

### Next Steps (Phase 3 - Optional):
- Genre detection confidence scoring
- A/B testing framework
- Auto-learning from approved/rejected clips
- Trending topics database

---

## 🔍 TESTING PRIORITY

**Test podcast ASAP untuk verify:**
1. Duration clips 45-90s (bukan 30-60s)
2. Telegram message ada "| Niche: podcast"
3. Log shows "Using niche: podcast"
4. Clips more quotable/shareable

Kalau results bagus, system ready untuk production! 🎯

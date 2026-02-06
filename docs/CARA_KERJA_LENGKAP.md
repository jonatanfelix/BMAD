# 🎬 Cara Kerja Lengkap BMAD - Download YouTube Sampai Upload YouTube

**Dokumentasi Teknis:** Alur kerja end-to-end sistem BMAD (Batch Moment Auto-Detector)  
**Versi:** 3.1.0  
**Terakhir Update:** 2026-02-07

---

## 📋 Daftar Isi

1. [Overview Sistem](#overview-sistem)
2. [Arsitektur Lengkap](#arsitektur-lengkap)
3. [Detail Setiap Stage](#detail-setiap-stage)
4. [Teknologi yang Digunakan](#teknologi-yang-digunakan)
5. [Flow Data](#flow-data)
6. [Konfigurasi](#konfigurasi)
7. [Error Handling](#error-handling)

---

## 🎯 Overview Sistem

BMAD adalah sistem otomasi lengkap yang mengubah video YouTube panjang (podcast, interview, tutorial) menjadi klip viral pendek (Shorts/Reels) dan otomatis upload kembali ke YouTube.

**Proses End-to-End:**
```
YouTube URL → Download → Analisis → Ekstraksi → Transkripsi → 
Subtitle → Rendering → Approval → Upload YouTube
```

**Durasi Total:** ~2-5 menit untuk video 52 menit (tergantung hardware)

---

## 🏗️ Arsitektur Lengkap

```
┌─────────────────────────────────────────────────────────────────────┐
│                      BMAD FULL PIPELINE                             │
│                                                                     │
│  INPUT: YouTube URL                                                 │
│    ↓                                                                │
│  [STAGE 0] DOWNLOAD VIDEO                                          │
│    • Tool: yt-dlp (primary) + pytubefix (fallback)                │
│    • Output: input.mp4 + info.json                                 │
│    • Durasi: ~30s - 2 menit (tergantung bandwidth)                 │
│    ↓                                                                │
│  [STAGE 1] AUDIO EXTRACTION                                        │
│    • Tool: FFmpeg                                                  │
│    • Output: audio_full.wav (16kHz mono)                           │
│    • Durasi: ~5-10s                                                 │
│    ↓                                                                │
│  [STAGE 2] SMART PIPELINE - 6 SUB-STAGES                           │
│    ├─ Stage 2.1: VAD Segmentation (Silero VAD)                    │
│    │   • Deteksi suara, buang silence                              │
│    │   • Output: List speech segments                              │
│    ├─ Stage 2.2: Audio PreFilter (Loudness Analysis)              │
│    │   • Bagi video jadi 10 section                                │
│    │   • Analisis loudness untuk 180 kandidat                      │
│    │   • Output: Top 10-20 kandidat terurut                        │
│    ├─ Stage 2.3: Smart Sampling (Whisper)                         │
│    │   • Transkripsi 3 sample (7s) per kandidat                    │
│    │   • Total: ~210s audio ditranskripsi                          │
│    │   • Output: Sample transcripts + metrics                      │
│    ├─ Stage 2.4: Top-N Selection (Scoring)                        │
│    │   • Hitung combined_score (word_density + loudness + pause)   │
│    │   • Pilih Top 5 pemenang                                      │
│    │   • Output: 5 winners dengan timestamp absolut                │
│    ├─ Stage 2.5: Full Transcription (Whisper Batched)            │
│    │   • Transkripsi lengkap 5 winners (~270s total)              │
│    │   • Model: faster-whisper small (Indonesian)                  │
│    │   • Output: Full transcript dengan word-level timestamp       │
│    └─ Stage 2.6: Viral Detection (Groq LLM)                       │
│        • Analisis transcript dengan AI (llama-3.3-70b)             │
│        • Niche-specific rules (podcast, comedy, educational)       │
│        • Output: 2-3 viral clips dengan start/end timestamp        │
│    • Total Durasi: ~33s                                             │
│    ↓                                                                │
│  [STAGE 3] CLIP EXTRACTION                                         │
│    • Tool: FFmpeg                                                  │
│    • Extract klip dari timestamp yang diberikan Stage 2.6          │
│    • Output: input_clipped_1.mp4, input_clipped_2.mp4, ...        │
│    • Durasi: ~5s per clip                                          │
│    ↓                                                                │
│  [STAGE 4] CLIP TRANSCRIPTION                                      │
│    • Tool: faster-whisper batched                                  │
│    • Transkripsi ulang setiap klip untuk subtitle                  │
│    • Output: transcript_1.json, transcript_2.json, ...            │
│    • Durasi: ~10s per clip                                         │
│    ↓                                                                │
│  [STAGE 5] SUBTITLE GENERATION                                     │
│    • Format: ASS (Advanced SubStation Alpha)                       │
│    • Style: Karaoke/Highlight dengan warna rainbow                 │
│    • Animasi: Kata per kata dengan highlight                       │
│    • Output: subs_1.ass, subs_2.ass, ...                          │
│    • Durasi: ~2s per clip                                          │
│    ↓                                                                │
│  [STAGE 6] VERTICAL RENDERING                                      │
│    • Tool: FFmpeg + h264_nvenc (GPU encoding)                     │
│    • Format: 1080x1920 (9:16 vertical)                            │
│    • Mode: FIT_BLUR (video di tengah, blur background)            │
│    • Burn-in subtitle dari ASS file                                │
│    • Output: output_vertical_1.mp4, ...                           │
│    • Durasi: ~15-20s per clip                                      │
│    ↓                                                                │
│  [STAGE 7] TELEGRAM APPROVAL (Optional)                           │
│    • Kirim preview klip ke Telegram Bot                            │
│    • User approve/reject lewat inline button                       │
│    • Distributed worker mode (multi-user support)                  │
│    • Durasi: Tergantung user (bisa skip jika disabled)            │
│    ↓                                                                │
│  [STAGE 8] SEO METADATA GENERATION                                │
│    • Tool: Groq LLM (llama-3.3-70b)                               │
│    • Generate title, description, tags dari transcript             │
│    • Output: JSON metadata untuk YouTube API                       │
│    • Durasi: ~3s                                                   │
│    ↓                                                                │
│  [STAGE 9] YOUTUBE UPLOAD                                          │
│    • Tool: Google YouTube Data API v3                              │
│    • OAuth 2.0 authentication (per-user credentials)               │
│    • Upload dengan resumable upload (chunk 1MB)                    │
│    • Privacy: public/private/unlisted (configurable)               │
│    • Output: Video ID + YouTube Shorts URL                         │
│    • Durasi: ~20s - 2 menit (tergantung ukuran file & bandwidth)  │
│    ↓                                                                │
│  OUTPUT: YouTube Shorts URL(s)                                     │
│    • https://youtube.com/shorts/{video_id}                         │
│    • Ready to share!                                                │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 📦 Detail Setiap Stage

### **STAGE 0: Download Video**

**File:** `modules/downloader_v2.py`

**Cara Kerja:**
1. **Primary Method (yt-dlp):**
   - Download dengan format terbaik: `bestvideo[ext=mp4]+bestaudio[ext=m4a]`
   - Save ke `runtime/jobs/{job_id}/input.mp4`
   - Generate metadata JSON (`info.json`) otomatis
   - Progress logging setiap 10%

2. **Fallback Method (pytubefix):**
   - Trigger jika yt-dlp error 403 Forbidden
   - Pilih stream progressive MP4 tertinggi
   - Generate metadata manual dari PyTube object

3. **Error Handling:**
   - Retry 3x dengan exponential backoff
   - Cleanup partial files sebelum retry
   - Disk space check (minimum 500MB)

**Teknologi:**
- **yt-dlp:** YouTube downloader dengan support 1000+ situs
- **pytubefix:** Lightweight Python library khusus YouTube
- **FFmpeg:** Audio extraction

**Output:**
```
runtime/jobs/{job_id}/
├── input.mp4           # Video downloaded (360p-1080p)
└── info.json           # Metadata (title, duration, uploader, dll)
```

**Contoh info.json:**
```json
{
  "id": "l8qHTPQXDrg",
  "title": "Podcast Episode #123",
  "duration": 3106,
  "upload_date": "20240115",
  "description": "Ini adalah podcast tentang...",
  "webpage_url": "https://www.youtube.com/watch?v=l8qHTPQXDrg"
}
```

---

### **STAGE 1: Audio Extraction**

**File:** `modules/audio_extractor.py`

**Cara Kerja:**
```python
ffmpeg -i input.mp4 -vn -ar 16000 -ac 1 -c:a pcm_s16le audio_full.wav
```

**Parameter Penting:**
- `-vn`: No video (audio only)
- `-ar 16000`: Sample rate 16kHz (optimal untuk Whisper)
- `-ac 1`: Mono channel (stereo tidak perlu untuk transkripsi)
- `-c:a pcm_s16le`: PCM codec 16-bit (lossless)

**Kenapa 16kHz?**
- Whisper model dilatih dengan 16kHz
- Ukuran file lebih kecil (50% dari 44.1kHz)
- Kualitas cukup untuk speech recognition

**Output:**
```
runtime/jobs/{job_id}/
└── audio_full.wav      # ~150MB untuk video 52 menit
```

---

### **STAGE 2: Smart Pipeline (6 Sub-Stages)**

**File:** `modules/smart_pipeline.py`

Ini adalah jantung sistem BMAD - mencari viral moment dengan efisien tanpa transkripsi seluruh video.

---

#### **Sub-Stage 2.1: VAD Segmentation**

**Tool:** Silero VAD (Voice Activity Detection)

**Cara Kerja:**
1. Load model Silero VAD (PyTorch)
2. Scan audio setiap 30ms
3. Deteksi apakah ada suara atau silence (threshold: 0.5)
4. Merge segment yang jaraknya < 1 detik
5. Buang segment < 2 detik

**Contoh Output:**
```python
vad_segments = [
    {'start': 0.0, 'end': 15.3},      # Speech 0-15s
    {'start': 17.2, 'end': 145.8},    # Speech 17-145s
    {'start': 150.1, 'end': 310.5},   # Speech 150-310s
    # ... total 311 segments untuk video 52 menit
]
```

**Fallback:**
- Jika VAD error → Gunakan full audio sebagai 1 segment

**Teknologi:**
- **Silero VAD:** Pre-trained PyTorch model (8MB)
- **Torch Audio:** Audio processing

---

#### **Sub-Stage 2.2: Audio PreFilter (Loudness Analysis)**

**File:** `modules/moment_selector.py`

**Cara Kerja:**
1. **Bagi video jadi sections:**
   - Video 52 menit (3106s) → 10 sections
   - Section 0: 0-310s
   - Section 1: 310-620s
   - ...
   - Section 9: 2795-3106s

2. **Generate kandidat per section:**
   - Window sizes: 15s, 20s, 30s, 45s, 60s, 90s
   - Positions: start, middle, end
   - Total: 10 sections × 6 windows × 3 positions = **180 candidates**

3. **Analisis loudness:**
   ```python
   # Ekstrak audio segment dengan FFmpeg
   ffmpeg -i audio_full.wav -ss {start} -t {duration} temp.wav
   
   # Hitung RMS (Root Mean Square) loudness
   loudness = calculate_rms(temp.wav)
   ```

4. **Ranking:**
   - Sort berdasarkan loudness (tinggi ke rendah)
   - Ambil Top 10-20 kandidat

**Output:**
```python
prefilter_candidates = [
    {
        'start': 2174.5,
        'end': 2264.5,
        'duration': 90.0,
        'loudness': 0.82,  # Normalized 0-1
        'section': 7
    },
    {
        'start': 2705.8,
        'end': 2795.8,
        'loudness': 0.75,
        'section': 8
    },
    # ... 10-20 candidates total
]
```

**Teknologi:**
- **FFmpeg:** Audio segment extraction
- **NumPy:** RMS calculation
- **SciPy:** Signal processing (optional)

---

#### **Sub-Stage 2.3: Smart Sampling (Whisper)**

**File:** `modules/smart_transcriber.py`

**Cara Kerja:**
1. **Triple Sampling** untuk setiap kandidat:
   - Sample 1: Detik 0-7 (start)
   - Sample 2: Detik 36-43 (middle, untuk kandidat 90s)
   - Sample 3: Detik 83-90 (end)

2. **Transkripsi setiap sample:**
   ```python
   from faster_whisper import WhisperModel
   
   model = WhisperModel("small", device="cuda")
   segments, info = model.transcribe(
       audio_sample_path,
       language="id",
       beam_size=5
   )
   ```

3. **Hitung metrics:**
   - **Word Density:** Jumlah kata / durasi (kata per detik)
   - **Speech Pace:** Durasi per kata (detik per kata)
   - **Pause Coherence:** Rata-rata jeda antar kata

4. **Aggregate metrics:**
   ```python
   candidate['metrics'] = {
       'word_density': mean([s1_wd, s2_wd, s3_wd]),
       'speech_pace': mean([s1_sp, s2_sp, s3_sp]),
       'pause_coherence': std([s1_pause, s2_pause, s3_pause])
   }
   ```

**Total Transkripsi:**
- 10 kandidat × 3 samples × 7s = **210 detik** (~3.5 menit audio)
- Jauh lebih efisien daripada transkripsi 52 menit penuh!

**Teknologi:**
- **faster-whisper:** CTranslate2-optimized Whisper
- **Model:** small (244MB) - optimal untuk Indonesian
- **CUDA:** GPU acceleration (10x lebih cepat dari CPU)

---

#### **Sub-Stage 2.4: Top-N Selection (Scoring)**

**File:** `modules/smart_pipeline.py`

**Cara Kerja:**
1. **Hitung combined score:**
   ```python
   combined_score = (
       word_density * 0.3 +
       loudness * 0.5 +
       pause_coherence * 0.2
   )
   ```

2. **Normalisasi setiap metric:**
   - Word density: 0-1 (normalize by max)
   - Loudness: Sudah normalized dari Stage 2.2
   - Pause coherence: 0-1 (inverse normalized - pause rendah lebih baik)

3. **Sort & Filter:**
   ```python
   sorted_candidates = sorted(
       candidates,
       key=lambda x: x['combined_score'],
       reverse=True
   )
   top_5_winners = sorted_candidates[:5]
   ```

**Contoh Output:**
```python
winners = [
    {
        'start': 2174.5,
        'end': 2264.5,
        'combined_score': 0.464,  # Rank #1
        'metrics': {
            'word_density': 3.2,   # 3.2 kata/detik
            'loudness': 0.82,
            'pause_coherence': 0.15
        }
    },
    {
        'start': 2705.8,
        'end': 2795.8,
        'combined_score': 0.411,  # Rank #2
        # ...
    },
    # ... 5 winners total
]
```

**Kenapa Top 5?**
- Balance antara kualitas dan efisiensi
- Lebih dari 5 → terlalu banyak LLM calls (mahal)
- Kurang dari 5 → mungkin miss viral moment

---

#### **Sub-Stage 2.5: Full Transcription**

**File:** `modules/smart_transcriber.py`

**Cara Kerja:**
1. **Extract audio untuk setiap winner:**
   ```bash
   ffmpeg -i audio_full.wav -ss 2174.5 -t 90 winner_1.wav
   ```

2. **Transkripsi dengan BatchedInferencePipeline:**
   ```python
   from faster_whisper import BatchedInferencePipeline
   
   pipeline = BatchedInferencePipeline(
       model=model,
       device="cuda",
       compute_type="float16"
   )
   
   segments, info = pipeline.transcribe(
       winner_1.wav,
       language="id",
       batch_size=16,
       word_timestamps=True
   )
   ```

3. **Adjust timestamps ke ABSOLUTE:**
   ```python
   for segment in segments:
       # Whisper returns relative time (0-90s)
       # Convert to absolute time (2174.5-2264.5s)
       segment['start'] = segment['start'] + candidate_start_time
       segment['end'] = segment['end'] + candidate_start_time
   ```

**Contoh Output:**
```json
{
  "winner_1": {
    "transcript": {
      "segments": [
        {
          "start": 2174.50,
          "end": 2176.20,
          "text": "Gue akan mengatakan",
          "words": [
            {"word": "Gue", "start": 2174.50, "end": 2174.80},
            {"word": "akan", "start": 2174.85, "end": 2175.20},
            {"word": "mengatakan", "start": 2175.25, "end": 2176.20}
          ]
        },
        {
          "start": 2176.20,
          "end": 2178.80,
          "text": "suatu yang kontroversi",
          "words": [...]
        }
      ]
    }
  }
}
```

**Total Transkripsi:**
- 5 winners × 90s avg = **450 detik** (~7.5 menit audio)
- Dengan batching: ~15 detik runtime

**Teknologi:**
- **BatchedInferencePipeline:** 3x lebih cepat dari sequential
- **Word-level timestamps:** Untuk subtitle animasi
- **VAD filter:** Auto-skip silence dalam segment

---

#### **Sub-Stage 2.6: Viral Detection (LLM)**

**File:** `modules/viral_clip_detector_lightweight.py`

**Cara Kerja:**

1. **Prepare Input untuk LLM:**
   ```python
   # Gabung semua transcript dari 5 winners
   transcript_segments = []
   for winner in winners:
       for seg in winner['transcript']['segments']:
           transcript_segments.append({
               'start': seg['start'],
               'end': seg['end'],
               'text': seg['text']
           })
   
   # Format untuk prompt
   formatted_transcript = "\n".join([
       f"[{seg['start']:.2f}s - {seg['end']:.2f}s] {seg['text']}"
       for seg in transcript_segments
   ])
   ```

2. **Load Niche-Specific Rules:**
   ```yaml
   # config/niches_indonesia.yaml
   podcast:
     duration:
       optimal: [45, 90]
       acceptable: [30, 120]
     viral_triggers:
       primary: [kontroversi, rahasia, ternyata]
       secondary: [fakta, sebenarnya]
     thresholds:
       minimum_total_score: 28
       hook_strength: 6
   ```

3. **Build Prompt:**
   ```python
   # Load base prompt
   base_prompt = open('prompts/lightweight_clip_analyzer.txt').read()
   
   # Add niche rules
   niche_rules = f"""
   NICHE: Podcast
   OPTIMAL DURATION: 45-90 seconds
   VIRAL TRIGGERS: kontroversi, rahasia, ternyata
   MINIMUM SCORE: 28
   """
   
   # Add genre-specific prompt
   genre_prompt = open('prompts/genre/interview.txt').read()
   
   # Combine
   full_prompt = f"{base_prompt}\n\n{niche_rules}\n\n{genre_prompt}\n\nTRANSCRIPT:\n{formatted_transcript}"
   ```

4. **Call Groq API:**
   ```python
   from groq import Groq
   
   client = Groq(api_key=os.getenv("GROQ_API_KEY"))
   
   # Check cache first
   cache_key = hashlib.md5(f"{job_id}::{prompt}".encode()).hexdigest()
   if cache_key in llm_cache:
       response = llm_cache[cache_key]
   else:
       response = client.chat.completions.create(
           model="llama-3.3-70b-versatile",
           messages=[{"role": "user", "content": full_prompt}],
           temperature=0.1,
           max_tokens=2000
       )
       llm_cache[cache_key] = response.choices[0].message.content
   ```

5. **Parse LLM Response:**
   ```python
   # LLM mengembalikan JSON
   clips_data = json.loads(response)
   
   # Contoh response:
   {
     "clips": [
       {
         "clip_id": 1,
         "start_time": 2174.5,
         "end_time": 2234.5,
         "duration": 60.0,
         "scores": {
           "hook_strength": 8.5,
           "shareability": 9.0,
           "emotional_impact": 7.5,
           "watch_retention": 8.0
         },
         "total_score": 41.0,
         "reasoning": {
           "hook": "Pembukaan dengan kontroversi langsung",
           "shareability": "Topik relatable untuk audience 18-35",
           "emotion": "Surprise + curiosity tinggi"
         }
       }
     ]
   }
   ```

6. **Timestamp Validation:**
   ```python
   # CRITICAL: Validasi timestamp LLM
   for clip in clips_data:
       start_time = clip['start_time']
       
       # Check apakah dalam range input
       min_input = min(seg['start'] for seg in transcript_segments)
       max_input = max(seg['end'] for seg in transcript_segments)
       
       if not (min_input <= start_time <= max_input):
           logger.warning(f"⚠️ TIMESTAMP VALIDATION FAILED")
           logger.warning(f"   LLM returned {start_time}s")
           logger.warning(f"   Expected {min_input}s - {max_input}s")
           
           # Fallback: gunakan first segment
           clip['start_time'] = transcript_segments[0]['start']
           clip['end_time'] = clip['start_time'] + 60.0
   ```

**Cache Isolation:**
```python
# Fix Bug: Cache collision prevention
cache_key = hashlib.md5(f"{job_id}::{prompt}".encode()).hexdigest()

# Setiap job_id punya cache terpisah
# Video A (job_id=test1) → cache entry "abc123..."
# Video B (job_id=test2) → cache entry "def456..."
```

**Output:**
```json
{
  "viral_clips": [
    {
      "clip_id": 1,
      "start_time": 2174.5,
      "end_time": 2234.5,
      "duration": 60.0,
      "scores": {...},
      "total_score": 41.0
    },
    {
      "clip_id": 2,
      "start_time": 2705.8,
      "end_time": 2765.8,
      "duration": 60.0,
      "scores": {...},
      "total_score": 38.5
    }
  ]
}
```

**Teknologi:**
- **Groq API:** LLM inference (llama-3.3-70b-versatile)
- **Free Tier:** 30 RPM, 14400 TPM
- **Cost:** $0 (gratis!)
- **Cache:** 24h TTL, auto-cleanup

---

### **STAGE 3: Clip Extraction**

**File:** `runner.py` (inline FFmpeg command)

**Cara Kerja:**
```python
# Untuk setiap viral clip dari Stage 2.6
for clip in viral_clips:
    start = clip['start_time']
    duration = clip['duration']
    output = f"runtime/jobs/{job_id}/input_clipped_{clip['clip_id']}.mp4"
    
    # FFmpeg command
    cmd = [
        'ffmpeg', '-y',
        '-ss', str(start),
        '-i', 'input.mp4',
        '-t', str(duration),
        '-c', 'copy',  # Copy codec (no re-encoding)
        output
    ]
    subprocess.run(cmd)
```

**Kenapa `-c copy`?**
- Copy stream tanpa re-encoding
- 100x lebih cepat (instant)
- Lossless (kualitas sama persis)

**Keyframe Problem:**
- `-c copy` hanya bisa cut di keyframe
- Jika `start_time=2174.5s` tidak di keyframe → FFmpeg akan cut di keyframe terdekat (misal 2174.0s)
- Error margin: ±0.5 detik (acceptable untuk viral clips)

**Output:**
```
runtime/jobs/{job_id}/
├── input_clipped_1.mp4    # Clip 1: 2174.5-2234.5s
├── input_clipped_2.mp4    # Clip 2: 2705.8-2765.8s
└── input_clipped_3.mp4    # Clip 3: 1865.4-1925.4s
```

---

### **STAGE 4: Clip Transcription**

**File:** `modules/transcriber.py`

**Cara Kerja:**
```python
from faster_whisper import WhisperModel

model = WhisperModel("small", device="cuda")

for clip_path in clip_paths:
    segments, info = model.transcribe(
        clip_path,
        language="id",
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={
            'threshold': 0.5,
            'min_speech_duration_ms': 250
        }
    )
    
    # Save transcript
    transcript = {
        'language': info.language,
        'duration': info.duration,
        'segments': [
            {
                'start': seg.start,
                'end': seg.end,
                'text': seg.text,
                'words': [
                    {
                        'word': w.word,
                        'start': w.start,
                        'end': w.end,
                        'probability': w.probability
                    }
                    for w in seg.words
                ]
            }
            for seg in segments
        ]
    }
    
    json.dump(transcript, open(f'transcript_{clip_id}.json', 'w'))
```

**Kenapa Transkripsi Ulang?**
- Stage 2.5 transkripsi 90s window (lebih besar dari clip final 60s)
- Timestamp dari Stage 2.5 mungkin tidak match persis dengan clip yang sudah di-cut
- Transkripsi ulang memastikan word-level timestamps akurat untuk subtitle

**Word-level Timestamps:**
```json
{
  "segments": [
    {
      "start": 0.0,
      "end": 1.7,
      "text": "Gue akan mengatakan",
      "words": [
        {"word": "Gue", "start": 0.0, "end": 0.3, "probability": 0.98},
        {"word": "akan", "start": 0.35, "end": 0.7, "probability": 0.95},
        {"word": "mengatakan", "start": 0.75, "end": 1.7, "probability": 0.92}
      ]
    }
  ]
}
```

**Teknologi:**
- **faster-whisper:** Same as Stage 2
- **VAD Filter:** Auto-skip silence
- **Batch processing:** Parallel transcription untuk multiple clips

---

### **STAGE 5: Subtitle Generation**

**File:** `modules/subtitle_generator.py`

**Cara Kerja:**

1. **Group Words into Phrases:**
   ```python
   words_per_phrase = 4  # Configurable
   
   phrases = []
   current_phrase = []
   
   for word in transcript['words']:
       current_phrase.append(word)
       
       if len(current_phrase) >= words_per_phrase:
           phrases.append({
               'text': ' '.join([w['word'] for w in current_phrase]),
               'start': current_phrase[0]['start'],
               'end': current_phrase[-1]['end'],
               'words': current_phrase
           })
           current_phrase = []
   ```

2. **Generate ASS File:**
   ```python
   # ASS Header
   ass_content = """[Script Info]
Title: BMAD Subtitle
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,60,&H00FFFF,&HFFFFFF,&H000000,&H80000000,1,0,0,0,100,100,0,0,1,5,0,2,10,10,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
   
   # Add Dialogue Lines
   for phrase in phrases:
       start_time = format_time(phrase['start'])  # HH:MM:SS.CC
       end_time = format_time(phrase['end'])
       text = phrase['text'].upper()
       
       # Karaoke effect (word-by-word highlight)
       karaoke_text = ""
       for i, word in enumerate(phrase['words']):
           duration = int((word['end'] - word['start']) * 100)  # Centiseconds
           karaoke_text += f"{{\\k{duration}}}{word['word']} "
       
       ass_content += f"Dialogue: 0,{start_time},{end_time},Default,,0,0,0,,{karaoke_text}\n"
   ```

3. **Advanced Styling (Rainbow Colors):**
   ```python
   # Rainbow color palette
   colors = [
       '&H0000FF',  # Red
       '&H00A5FF',  # Orange
       '&H00FFFF',  # Yellow
       '&H00FF00',  # Green
       '&HFF0000',  # Blue
       '&HFF00FF',  # Purple
   ]
   
   # Assign color per phrase
   for i, phrase in enumerate(phrases):
       color = colors[i % len(colors)]
       # Use {\c} tag untuk override color
       text = f"{{\\c{color}}}{phrase['text']}"
   ```

**Contoh Output ASS:**
```ass
[Events]
Dialogue: 0,0:00:00.00,0:00:01.70,Default,,0,0,0,,{\k30}GUE {\k35}AKAN {\k95}MENGATAKAN 
Dialogue: 0,0:00:01.70,0:00:03.80,Default,,0,0,0,,{\k40}SUATU {\k30}YANG {\k80}KONTROVERSI 
```

**Karaoke Effect:**
- `{\k30}` = Highlight kata selama 0.30 detik
- Warna berubah dari secondary (putih) ke primary (cyan) saat highlight
- Effect seperti subtitle TikTok/CapCut

**Teknologi:**
- **ASS Format:** Advanced SubStation Alpha (support animasi kompleks)
- **FFmpeg:** Burn subtitle ke video

---

### **STAGE 6: Vertical Rendering**

**File:** `modules/renderer.py`

**Cara Kerja:**

1. **Detect Aspect Ratio:**
   ```python
   # Probe video dengan FFmpeg
   cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', 
          '-show_streams', 'input_clipped_1.mp4']
   info = json.loads(subprocess.check_output(cmd))
   
   width = info['streams'][0]['width']
   height = info['streams'][0]['height']
   aspect_ratio = width / height
   
   # Horizontal: 16:9 (1.78), 4:3 (1.33)
   # Vertical: 9:16 (0.56)
   # Square: 1:1 (1.0)
   ```

2. **Choose Rendering Mode:**
   ```python
   if aspect_ratio > 1.5:
       # Horizontal video → FIT_BLUR mode
       mode = "FIT_BLUR"
   elif aspect_ratio < 0.7:
       # Already vertical → CROP mode
       mode = "CROP"
   else:
       # Square/Portrait → SCALE mode
       mode = "SCALE"
   ```

3. **FIT_BLUR Mode (Most Common):**
   ```bash
   # Step 1: Create blurred background (9:16)
   ffmpeg -i input_clipped_1.mp4 \
       -vf "scale=1080:1920:force_original_aspect_ratio=increase,
            crop=1080:1920,
            boxblur=20:5" \
       -c:v h264_nvenc \
       background.mp4
   
   # Step 2: Overlay original video di tengah
   ffmpeg -i background.mp4 -i input_clipped_1.mp4 \
       -filter_complex "
           [1:v]scale=1080:-1[scaled];
           [0:v][scaled]overlay=(W-w)/2:(H-h)/2[video];
           [video]ass=subs_1.ass[final]
       " \
       -map "[final]" -map 1:a \
       -c:v h264_nvenc -preset fast -b:v 5M \
       -c:a aac -b:a 192k \
       output_vertical_1.mp4
   ```

**Filter Breakdown:**
- `scale=1080:1920:force_original_aspect_ratio=increase`: Resize + crop untuk background blur
- `boxblur=20:5`: Gaussian blur dengan radius 20px
- `scale=1080:-1`: Resize original video (maintain aspect ratio)
- `overlay=(W-w)/2:(H-h)/2`: Center overlay
- `ass=subs_1.ass`: Burn subtitle dari ASS file

4. **GPU Encoding (h264_nvenc):**
   ```bash
   -c:v h264_nvenc \
   -preset fast \           # Balance speed vs quality
   -b:v 5M \                # Bitrate 5 Mbps (optimal untuk Shorts)
   -maxrate 6M \
   -bufsize 12M \
   -profile:v high \
   -rc vbr \                # Variable bitrate
   -rc-lookahead 20 \
   -spatial-aq 1 \          # Spatial AQ (kualitas lebih baik)
   -aq-strength 8
   ```

**Kenapa h264_nvenc?**
- GPU encoding (NVIDIA)
- 10-15x lebih cepat dari CPU (libx264)
- Kualitas hampir sama dengan CPU
- Required: NVIDIA GPU dengan NVENC support

**Fallback ke CPU:**
```python
if nvenc_available:
    encoder = "h264_nvenc"
else:
    encoder = "libx264"
    preset = "veryfast"  # Faster preset untuk CPU
```

**Output:**
```
runtime/jobs/{job_id}/
├── output_vertical_1.mp4    # 7.9 MB, 60s, 1080x1920
├── output_vertical_2.mp4    # 11 MB, 60s, 1080x1920
└── output_vertical_3.mp4    # 15 MB, 90s, 1080x1920
```

**Teknologi:**
- **FFmpeg:** Video processing
- **h264_nvenc:** NVIDIA GPU encoding
- **ASS Filter:** Subtitle rendering

---

### **STAGE 7: Telegram Approval (Optional)**

**File:** `modules/telegram_bot.py`

**Cara Kerja:**

1. **Send Clip to Telegram:**
   ```python
   from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
   
   bot = Bot(token=os.getenv("TELEGRAM_BOT_TOKEN"))
   chat_id = os.getenv("TELEGRAM_CHAT_ID")
   
   # Send video
   with open('output_vertical_1.mp4', 'rb') as video:
       message = bot.send_video(
           chat_id=chat_id,
           video=video,
           caption=f"🎬 Clip #{clip_id}\n"
                   f"⏱ Duration: {duration}s\n"
                   f"📊 Score: {total_score}/100\n\n"
                   f"Approve untuk upload ke YouTube?",
           supports_streaming=True,
           width=1080,
           height=1920
       )
   ```

2. **Add Inline Buttons:**
   ```python
   keyboard = [
       [
           InlineKeyboardButton("✅ Approve", callback_data=f"approve_{job_id}_{clip_id}"),
           InlineKeyboardButton("❌ Reject", callback_data=f"reject_{job_id}_{clip_id}")
       ],
       [
           InlineKeyboardButton("⏭ Skip for Now", callback_data=f"skip_{job_id}_{clip_id}")
       ]
   ]
   
   reply_markup = InlineKeyboardMarkup(keyboard)
   bot.edit_message_reply_markup(
       chat_id=chat_id,
       message_id=message.message_id,
       reply_markup=reply_markup
   )
   ```

3. **Handle Callback:**
   ```python
   def button_callback(update, context):
       query = update.callback_query
       data = query.data  # "approve_test123_1"
       
       action, job_id, clip_id = data.split('_')
       
       if action == "approve":
           # Update state.json
           state = json.load(open(f'runtime/jobs/{job_id}/state.json'))
           state['clips'][clip_id]['approved'] = True
           json.dump(state, open(f'runtime/jobs/{job_id}/state.json', 'w'))
           
           # Update message
           query.edit_message_caption(
               caption=f"✅ Clip #{clip_id} APPROVED\n"
                       f"Will be uploaded to YouTube."
           )
       
       elif action == "reject":
           state['clips'][clip_id]['approved'] = False
           # ...
   ```

4. **Distributed Worker Mode:**
   ```python
   # Multiple users can approve clips simultaneously
   # Each user has their own Telegram chat_id
   # State is managed in state.json with locking
   
   import fcntl
   
   with open('state.json', 'r+') as f:
       fcntl.flock(f, fcntl.LOCK_EX)  # Exclusive lock
       state = json.load(f)
       state['clips'][clip_id]['approved'] = True
       f.seek(0)
       json.dump(state, f)
       fcntl.flock(f, fcntl.LOCK_UN)  # Release lock
   ```

**State Management:**
```json
{
  "job_id": "test123",
  "status": "awaiting_approval",
  "clips": {
    "1": {
      "path": "output_vertical_1.mp4",
      "approved": true,
      "telegram_message_id": 12345,
      "approved_at": "2026-02-07T10:30:00",
      "approved_by": "user123"
    },
    "2": {
      "approved": false,
      "rejected_reason": "Low quality"
    }
  }
}
```

**Teknologi:**
- **python-telegram-bot:** Official Telegram Bot API wrapper
- **InlineKeyboard:** Interactive buttons
- **File locking:** Concurrent access control

---

### **STAGE 8: SEO Metadata Generation**

**File:** `modules/seo_generator.py`

**Cara Kerja:**

1. **Extract Transcript:**
   ```python
   transcript_text = ""
   for segment in transcript['segments']:
       transcript_text += segment['text'] + " "
   ```

2. **Build LLM Prompt:**
   ```python
   prompt = f"""
   You are a YouTube Shorts viral growth expert.
   Generate HIGHLY ENGAGING metadata for a short video based on this transcript:
   
   TRANSCRIPT:
   "{transcript_text[:1500]}"
   
   CONTEXT: Indonesian podcast clip, audience 18-35 tahun
   
   Requirements:
   1. TITLE: < 60 chars, MUST be clickbait/curiosity inducing. Include #shorts.
   2. DESCRIPTION: 2-3 sentences summary + Call to Action. Include 3 relevant hashtags.
   3. TAGS: 5-8 relevant comma-separated tags.
   
   OUTPUT FORMAT (JSON ONLY):
   {{
       "title": "...",
       "description": "...",
       "tags": ["..."]
   }}
   """
   ```

3. **Call Groq API:**
   ```python
   response = groq_client.chat.completions.create(
       model="llama3-8b-8192",  # Faster model untuk SEO
       messages=[{"role": "user", "content": prompt}],
       temperature=0.7,  # Slightly creative
       response_format={"type": "json_object"}
   )
   
   metadata = json.loads(response.choices[0].message.content)
   ```

4. **Merge dengan Auto Tags:**
   ```python
   # From config/app_config.yaml
   auto_tags = config['youtube']['auto_tags']  # ['#shorts', '#viral']
   
   # Add to metadata
   for tag in auto_tags:
       if tag not in metadata['tags']:
           metadata['tags'].append(tag)
   ```

**Contoh Output:**
```json
{
  "title": "Ternyata Ini Rahasia Sukses yang Jarang Dibahas! #shorts",
  "description": "Podcast episode kali ini membahas rahasia sukses yang jarang diungkap oleh orang-orang hebat. Menurut lo gimana? Comment di bawah!\n\n#shorts #viral #podcast",
  "tags": [
    "shorts",
    "viral",
    "podcast",
    "motivasi",
    "sukses",
    "rahasia",
    "indonesia",
    "tips"
  ]
}
```

**Fallback (jika LLM error):**
```python
def fallback_metadata(title, transcript):
    return {
        "title": f"🔥 {title[:50]} #shorts",
        "description": f"{transcript[:100]}...\n\n#shorts #viral",
        "tags": ["shorts", "viral", "video"]
    }
```

**Teknologi:**
- **Groq API:** LLM untuk SEO generation
- **llama3-8b-8192:** Model lebih cepat (3s response)
- **JSON mode:** Guaranteed JSON output

---

### **STAGE 9: YouTube Upload**

**File:** `modules/youtube_uploader.py`

**Cara Kerja:**

#### **9.1: OAuth Authentication**

1. **First Time Setup:**
   ```bash
   # User menjalankan authentication script
   python authenticate_youtube.py
   ```

2. **OAuth Flow:**
   ```python
   from google_auth_oauthlib.flow import InstalledAppFlow
   
   flow = InstalledAppFlow.from_client_secrets_file(
       'config/client_secret.json',  # Download dari Google Cloud Console
       scopes=[
           'https://www.googleapis.com/auth/youtube.upload',
           'https://www.googleapis.com/auth/youtube.readonly'
       ]
   )
   
   # Buka browser untuk user login
   credentials = flow.run_local_server(
       port=8080,
       prompt='consent',
       success_message='YouTube connected! You can close this window.'
   )
   
   # Save credentials
   with open('config/youtube_credentials.json', 'w') as f:
       f.write(credentials.to_json())
   ```

3. **Subsequent Runs:**
   ```python
   from google.oauth2.credentials import Credentials
   
   # Load saved credentials
   credentials = Credentials.from_authorized_user_file(
       'config/youtube_credentials.json',
       scopes=SCOPES
   )
   
   # Refresh if expired
   if credentials.expired and credentials.refresh_token:
       credentials.refresh(Request())
       # Save updated credentials
       with open('config/youtube_credentials.json', 'w') as f:
           f.write(credentials.to_json())
   ```

**Multi-User Support:**
```yaml
# config/app_config.yaml
youtube:
  profiles:
    javierphantom31@gmail.com: config/youtube_credentials_javierphantom31gmailcom.json
    user2@gmail.com: config/youtube_credentials_user2gmailcom.json
```

```python
# Usage
uploader = YouTubeUploader(config, profile="javierphantom31@gmail.com")
```

---

#### **9.2: Video Upload**

1. **Prepare Upload Request:**
   ```python
   from googleapiclient.discovery import build
   from googleapiclient.http import MediaFileUpload
   
   youtube = build('youtube', 'v3', credentials=credentials)
   
   # Video metadata
   body = {
       'snippet': {
           'title': metadata['title'],
           'description': metadata['description'],
           'tags': metadata['tags'],
           'categoryId': '22'  # People & Blogs
       },
       'status': {
           'privacyStatus': 'public',  # or 'private', 'unlisted'
           'selfDeclaredMadeForKids': False
       }
   }
   
   # Prepare file for upload
   media = MediaFileUpload(
       'output_vertical_1.mp4',
       mimetype='video/mp4',
       resumable=True,
       chunksize=1024*1024  # 1MB chunks
   )
   ```

2. **Resumable Upload:**
   ```python
   request = youtube.videos().insert(
       part='snippet,status',
       body=body,
       media_body=media
   )
   
   response = None
   while response is None:
       status, response = request.next_chunk()
       
       if status:
           progress = int(status.progress() * 100)
           if progress % 20 == 0:
               logger.info(f"   Upload Progress: {progress}%")
   ```

3. **Retry Logic:**
   ```python
   retry_count = 0
   max_retries = 3
   
   while retry_count <= max_retries:
       try:
           status, response = request.next_chunk()
           break  # Success
       except HttpError as e:
           if e.resp.status in [500, 502, 503, 504]:
               # Server error - retry
               retry_count += 1
               time.sleep(2 ** retry_count)  # Exponential backoff
           else:
               raise  # Other errors - fail immediately
   ```

4. **Get Video URL:**
   ```python
   video_id = response['id']
   video_url = f"https://youtube.com/shorts/{video_id}"
   
   logger.info(f"✅ Upload Complete: {video_url}")
   
   return {
       'success': True,
       'video_id': video_id,
       'url': video_url
   }
   ```

---

#### **9.3: Scheduled Publishing**

```python
# Upload as private, schedule publish later
from datetime import datetime, timedelta

publish_at = (datetime.now() + timedelta(hours=24)).isoformat() + 'Z'

body = {
    'snippet': {...},
    'status': {
        'privacyStatus': 'private',
        'publishAt': publish_at  # ISO 8601 format
    }
}
```

---

#### **9.4: Error Handling**

**Common Errors:**

1. **Quota Exceeded (403):**
   ```python
   # YouTube API has daily quota (10,000 units)
   # Upload costs ~1600 units
   # Max ~6 uploads per day
   
   if error.resp.status == 403 and 'quotaExceeded' in error.content:
       logger.error("❌ YouTube API quota exceeded. Try again tomorrow.")
   ```

2. **Invalid Video (400):**
   ```python
   # Video tidak memenuhi requirements YouTube
   # - Minimum duration: 1s
   # - Maximum duration: 60s untuk Shorts
   # - Supported formats: MP4, MOV, AVI, etc.
   
   if error.resp.status == 400:
       logger.error(f"❌ Invalid video: {error.content}")
   ```

3. **Network Timeout:**
   ```python
   try:
       response = request.next_chunk()
   except socket.timeout:
       logger.warning("⚠️ Upload timeout, retrying...")
       # Resumable upload akan continue dari chunk terakhir
   ```

---

**Teknologi:**
- **Google YouTube Data API v3:** Official YouTube API
- **OAuth 2.0:** User authentication
- **Resumable Upload:** Handle large files + network issues
- **Exponential Backoff:** Retry strategy

---

## 🛠️ Teknologi yang Digunakan

### **Download & Video Processing**

| Tool | Fungsi | Alternatif |
|------|--------|-----------|
| **yt-dlp** | YouTube downloader (primary) | youtube-dl |
| **pytubefix** | YouTube downloader (fallback) | pytube |
| **FFmpeg** | Video/audio processing, encoding | HandBrake |
| **FFprobe** | Video metadata detection | MediaInfo |

### **AI & Machine Learning**

| Tool | Model | Fungsi |
|------|-------|--------|
| **faster-whisper** | small (244MB) | Speech-to-text (Indonesian) |
| **Silero VAD** | silero_vad (8MB) | Voice activity detection |
| **Groq API** | llama-3.3-70b-versatile | Viral clip detection |
| **Groq API** | llama3-8b-8192 | SEO metadata generation |
| **h264_nvenc** | NVIDIA GPU encoder | Video encoding |

### **Libraries & Frameworks**

```python
# requirements.txt
faster-whisper==1.0.0       # Whisper transcription
torch==2.1.0                # PyTorch (untuk VAD)
groq==0.4.0                 # Groq API client
yt-dlp==2023.12.30         # YouTube downloader
pytubefix==4.0.0           # Fallback downloader
python-telegram-bot==20.0   # Telegram bot
google-auth-oauthlib==1.0.0 # YouTube OAuth
google-api-python-client==2.0.0  # YouTube API
pyyaml==6.0                # Config parser
python-dotenv==1.0.0       # Environment variables
```

### **Hardware Requirements**

**Minimum:**
- CPU: Intel i5 / AMD Ryzen 5
- RAM: 8GB
- Storage: 50GB free
- Network: 10 Mbps

**Recommended:**
- CPU: Intel i7 / AMD Ryzen 7
- RAM: 16GB
- GPU: NVIDIA GTX 1060 6GB (untuk NVENC)
- Storage: 100GB SSD
- Network: 50 Mbps

**GPU Acceleration:**
```python
# Check CUDA availability
import torch
if torch.cuda.is_available():
    device = "cuda"
    encoder = "h264_nvenc"
else:
    device = "cpu"
    encoder = "libx264"
```

---

## 🔄 Flow Data

### **File Structure per Job**

```
runtime/jobs/{job_id}/
├── input.mp4                    # [STAGE 0] Downloaded video (360p-1080p)
├── info.json                    # [STAGE 0] Video metadata
├── audio_full.wav               # [STAGE 1] Extracted audio (16kHz mono)
├── moments.json                 # [STAGE 2.6] Viral clips metadata
├── input_clipped_1.mp4          # [STAGE 3] Extracted clip 1
├── input_clipped_2.mp4          # [STAGE 3] Extracted clip 2
├── transcript_1.json            # [STAGE 4] Clip 1 transcript
├── transcript_2.json            # [STAGE 4] Clip 2 transcript
├── subs_1.ass                   # [STAGE 5] Clip 1 subtitle
├── subs_2.ass                   # [STAGE 5] Clip 2 subtitle
├── output_vertical_1.mp4        # [STAGE 6] Final clip 1 (1080x1920)
├── output_vertical_2.mp4        # [STAGE 6] Final clip 2 (1080x1920)
├── state.json                   # Job state & approval status
└── job.log                      # Detailed logs
```

### **Data Flow Diagram**

```
YouTube URL
    ↓
[Download] → input.mp4 (500MB)
    ↓
[Extract Audio] → audio_full.wav (150MB)
    ↓
[Smart Pipeline]
    ├─ [VAD] → vad_segments (in-memory)
    ├─ [PreFilter] → 180 candidates → Top 10 (in-memory)
    ├─ [Sampling] → sample transcripts (in-memory)
    ├─ [Selection] → Top 5 winners (in-memory)
    ├─ [Transcription] → full_transcripts (in-memory)
    └─ [Viral Detection] → moments.json (10KB)
    ↓
[Clip Extraction] → input_clipped_*.mp4 (3 files × 15MB = 45MB)
    ↓
[Transcription] → transcript_*.json (3 files × 5KB = 15KB)
    ↓
[Subtitle Gen] → subs_*.ass (3 files × 2KB = 6KB)
    ↓
[Rendering] → output_vertical_*.mp4 (3 files × 10MB = 30MB)
    ↓
[Telegram] → Send to user (optional)
    ↓
[SEO Gen] → metadata (in-memory)
    ↓
[YouTube Upload] → Upload 3 files → Get 3 URLs
    ↓
YouTube Shorts URLs
```

### **Total Disk Usage**

```
Input:
- input.mp4: 500MB
- audio_full.wav: 150MB

Intermediate:
- input_clipped_*.mp4: 45MB
- transcript_*.json: 15KB
- subs_*.ass: 6KB

Output:
- output_vertical_*.mp4: 30MB

Total: ~725MB per job
```

**Cleanup Strategy:**
```python
# Opsi 1: Cleanup setelah upload sukses
if upload_success and config['output']['cleanup_enabled']:
    os.remove('input.mp4')
    os.remove('audio_full.wav')
    os.remove('input_clipped_*.mp4')
    # Keep output_vertical_*.mp4 dan transcript

# Opsi 2: Cleanup setelah 7 hari
import time
job_age = time.time() - os.path.getctime(job_dir)
if job_age > 7 * 24 * 3600:  # 7 days
    shutil.rmtree(job_dir)
```

---

## ⚙️ Konfigurasi

### **config/app_config.yaml**

```yaml
# YouTube Configuration
youtube:
  enabled: true
  client_secret_path: config/client_secret.json
  privacy_status: public  # public, private, unlisted
  category_id: '22'       # People & Blogs
  auto_tags:
    - '#shorts'
    - '#viral'
  profiles:
    user1@gmail.com: config/youtube_credentials_user1.json
    user2@gmail.com: config/youtube_credentials_user2.json

# Telegram Configuration
telegram:
  enabled: true
  bot_token: ${TELEGRAM_BOT_TOKEN}
  chat_id: ${TELEGRAM_CHAT_ID}

# Smart Pipeline Settings
settings:
  smart_mode:
    enabled: true
    sampling:
      sample_duration: 7     # 7 detik per sample
      positions: 3           # start, middle, end
      num_candidates: 10     # Kandidat awal
      top_n: 5              # Finalis

    metrics_weights:
      loudness: 0.5
      word_density: 0.3
      pause_coherence: 0.2

  # LLM Configuration
  llm:
    provider: "groq"
    rate_limit:
      max_calls: 25         # Groq free tier
      window_hours: 2
    cache:
      enabled: true
      ttl_hours: 24

  # Subtitle Settings
  subtitle_generation:
    enabled: true
    words_per_phrase: 4
    rendering:
      style: highlight
      font: Arial
      font_size: 60
      primary_color: '&H00FFFF'  # Cyan
      outline_width: 5

# Hardware Settings
hardware:
  device: cuda              # cuda or cpu
  ffmpeg_encoder: h264_nvenc  # h264_nvenc or libx264
```

### **Niche Configuration**

**File:** `config/niches_indonesia.yaml`

```yaml
podcast:
  name: "Podcast & Interview"
  duration:
    optimal: [45, 90]       # 45-90s ideal
    acceptable: [30, 120]   # 30-120s acceptable
  
  viral_triggers:
    primary:
      - kontroversi
      - rahasia
      - ternyata
    secondary:
      - fakta
      - sebenarnya
  
  thresholds:
    minimum_total_score: 28
    hook_strength: 6
    shareability: 7
  
  weights:
    hook_strength: 0.30
    shareability: 0.35
    emotional_impact: 0.20
    watch_retention: 0.15

comedy:
  duration:
    optimal: [15, 34]
  viral_triggers:
    primary: [lucu, ngakak, kocak]
  thresholds:
    minimum_total_score: 30

educational:
  duration:
    optimal: [45, 90]
  viral_triggers:
    primary: [cara, tips, tutorial]
  thresholds:
    minimum_total_score: 25
```

### **Environment Variables**

**File:** `.env`

```bash
# Groq API (Free Tier)
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxxx

# Telegram Bot
TELEGRAM_BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
TELEGRAM_CHAT_ID=987654321

# Optional: Google Cloud
GOOGLE_APPLICATION_CREDENTIALS=config/client_secret.json
```

---

## 🚨 Error Handling

### **Download Errors**

**Error 403 Forbidden:**
```python
# Otomatis fallback ke pytubefix
try:
    download_with_ytdlp(url)
except HTTPError403:
    logger.warning("yt-dlp blocked, using fallback...")
    download_with_pytubefix(url)
```

**Insufficient Disk Space:**
```python
import shutil
free_space = shutil.disk_usage('.').free
if free_space < 500 * 1024 * 1024:  # 500MB
    raise OSError(f"Need 500MB, only {free_space/1024/1024:.1f}MB available")
```

---

### **Transcription Errors**

**CUDA Out of Memory:**
```python
try:
    model = WhisperModel("small", device="cuda")
except RuntimeError:
    logger.warning("CUDA OOM, falling back to CPU...")
    model = WhisperModel("small", device="cpu")
```

**Language Detection Failed:**
```python
segments, info = model.transcribe(audio, language="id")
if info.language != "id":
    logger.warning(f"Detected {info.language}, expected Indonesian")
    # Re-transcribe dengan force language
    segments, info = model.transcribe(audio, language="id", task="transcribe")
```

---

### **Upload Errors**

**Quota Exceeded:**
```python
try:
    upload_result = uploader.upload_video(...)
except HttpError as e:
    if 'quotaExceeded' in str(e):
        logger.error("YouTube quota exceeded. Wait until tomorrow.")
        # Save to queue untuk retry besok
        save_to_retry_queue(video_path, metadata)
```

**Network Timeout:**
```python
# Resumable upload otomatis handle
# Jika network terputus, upload continue dari chunk terakhir
try:
    status, response = request.next_chunk()
except socket.timeout:
    # Retry dari chunk terakhir
    pass  # Resumable upload handles this
```

---

## 📊 Performance Benchmarks

**Test Video:** 52 menit podcast (3106 detik)

| Stage | Durasi | CPU Usage | GPU Usage | Disk I/O |
|-------|--------|-----------|-----------|----------|
| Download | 1m 30s | 10% | 0% | 50 MB/s write |
| Audio Extract | 8s | 30% | 0% | 100 MB/s read/write |
| Smart Pipeline | 33s | 60% | 80% | 20 MB/s |
| Clip Extract | 5s | 20% | 0% | 80 MB/s |
| Transcription | 30s | 40% | 90% | 10 MB/s |
| Subtitle Gen | 2s | 15% | 0% | 1 MB/s |
| Rendering | 45s | 20% | 95% | 60 MB/s |
| Upload | 40s | 5% | 0% | 10 MB/s upload |
| **TOTAL** | **4m 13s** | - | - | - |

**Hardware:** Intel i7-10700K, RTX 3060 12GB, 32GB RAM, SSD

---

## 🎓 Tips & Best Practices

### **1. Optimisasi Kecepatan**

**Gunakan GPU:**
```yaml
hardware:
  device: cuda
  ffmpeg_encoder: h264_nvenc
```

**Batch Processing:**
```python
# Process multiple videos parallel
import concurrent.futures

with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
    futures = [executor.submit(process_video, url) for url in urls]
    results = [f.result() for f in futures]
```

---

### **2. Optimisasi Kualitas**

**Gunakan Niche-Specific Config:**
```bash
python runner.py --niche podcast  # Bukan --niche auto
```

**Adjust Threshold:**
```yaml
clip_detection:
  thresholds:
    minimum_total_score: 30  # Lebih strict = kualitas lebih tinggi
```

---

### **3. Cost Optimization**

**Cache Agresif:**
```yaml
llm:
  cache:
    ttl_hours: 72  # 3 hari (default: 24)
```

**Limit LLM Calls:**
```yaml
sampling:
  top_n: 3  # Hanya 3 finalis (default: 5)
```

---

### **4. Multi-User Setup**

**Per-User Credentials:**
```yaml
youtube:
  profiles:
    user1@gmail.com: config/credentials_user1.json
    user2@gmail.com: config/credentials_user2.json
```

**Usage:**
```bash
python runner.py \
  --youtube_url "..." \
  --youtube_profile user1@gmail.com
```

---

## 🔗 Resources

**Documentation:**
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [Groq API Docs](https://console.groq.com/docs)
- [YouTube Data API](https://developers.google.com/youtube/v3)
- [FFmpeg Docs](https://ffmpeg.org/documentation.html)
- [Telegram Bot API](https://core.telegram.org/bots/api)

**BMAD Internal:**
- `README.md` - Main documentation
- `docs/EDGE_CASE_TESTING.md` - Testing guide
- `docs/CACHE_OPTIMIZATION.md` - Cache strategy
- `config/niches_indonesia.yaml` - Niche rules

---

**Terakhir Update:** 2026-02-07  
**Versi:** 3.1.0  
**Status:** Production-ready

---

## 📞 Support

**Troubleshooting:**
1. Check `runtime/jobs/{job_id}/job.log` untuk error details
2. Run `python scripts/cleanup_cache.py` untuk clear cache
3. Verify `.env` untuk API keys
4. Check hardware requirements (GPU, disk space)

**Common Issues:**
- Download error 403 → Otomatis fallback ke pytubefix
- CUDA OOM → Reduce batch_size atau gunakan CPU
- YouTube quota exceeded → Wait 24 hours atau gunakan profile lain
- Telegram approval timeout → Set `telegram.enabled: false` untuk skip

---

**Happy Viral Clipping! 🚀**

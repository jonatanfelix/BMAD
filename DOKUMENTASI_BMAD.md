# Dokumentasi Struktur Repositori BMAD

Dokumen ini berisi peta lengkap dari repositori **BMAD (Batch Moment Auto-Detector)** beserta penjelasan detail dari setiap folder dan file, terutama setelah dilakukannya arsitektur *clean-up* pada sesi audit.

## 📁 Struktur Root Direktori
Di bawah ini adalah file dan folder yang berada di level utama (root) dari folder `d:\BMAD`:

### File Eksekusi & Konfigurasi (Root)
| Nama File | Deskripsi |
|-----------|-----------|
| `runner.py` | **(PENTING)** Skrip utama (orchestrator) yang menjalankan seluruh *pipeline* BMAD (mulai dari download, ekstraksi audio, hingga render final). |
| `start.bat` | Skrip Batch Windows untuk menjalankan Dashboard UI dan Worker Bot secara bersamaan. |
| `stop.bat` | Skrip Batch Windows untuk mematikan semua proses Python (UI & Worker) yang sedang berjalan. |
| `demo_bmad.py` | Skrip demo/uji coba untuk mensimulasikan proses tertentu tanpa harus menjalankan UI. |
| `requirements.txt` | Daftar dependency library Python (seperti `yt-dlp`, `sentence-transformers`, `ffmpeg-python`, dll) yang dibutuhkan BMAD. |
| `README.md` | Dokumentasi *entry-point* standar yang menjelaskan cara instalasi dan penggunaan dasar program. |
| `.env` & `.env.example` | File untuk menyimpan *environment variables* (seperti API Keys) secara aman tanpa di-commit ke Git. |

### Folder Utama
| Nama Folder | Deskripsi |
|-------------|-----------|
| **`modules/`** | Berisi seluruh kode internal dan fungsi-fungsi pintar untuk memproses video menjadi *shorts*. (Detail ada di bagian bawah). |
| **`config/`** | Menyimpan seluruh konfigurasi global aplikasi (seperti `app_config.yaml`, `niches_indonesia.yaml`, dan *client secret* Google/YouTube). |
| **`ui/`** | Berisi *source code* untuk Web Dashboard (Flask/Gradio) yang digunakan untuk memantau status antrian dan job. |
| **`runtime/`** | Direktori tempat penyimpanan *data live*. Semua video yang sedang diproses (folder `jobs/`), antrian (`queue.txt`), dan *database* status tersimpan di sini. |
| **`prompts/`** | Kumpulan template teks yang digunakan untuk LLM (saat ini mayoritas masih memegang file untuk *legacy V1 pipeline*). |
| **`docs/`** | Arsip lengkap berbagai macam dokumentasi (MarkDown, PDF tutorial, hasil riset, bug report, dsb) untuk dibaca oleh developer/user. |
| **`archive/`** | Folder *storage* untuk menyimpan ratusan skrip tes, *debug*, dan file-file rusak/usang yang tidak lagi dipakai di *production* tetapi sayang jika dihapus. |
| **`tests/`** | Direktori resmi untuk menyimpan skrip pengecekan (*unit testing* maupun *end-to-end testing*). |
| **`venv/`** | Folder *Virtual Environment* Python yang menyimpan paket *library* yang di-*install* lewat `pip`. |

---

## 🛠 `modules/` (Core Logic)
Folder ini adalah isi "otak" dari sistem BMAD. Modul dibagi ke dalam beberapa tahap alur kerja.

### 1. Smart Pipeline V2 (Core Extraction)
File-file ini bekerja saat sistem mencari **"Momen Viral"**:
- **`smart_pipeline_v2.py`** : Mengatur urutan masuk keluarnya data pada *Smart Pipeline V2*. (Menggabungkan ASR, Chunker, dan LLM).
- **`asr_streamer.py`** : Bertanggung jawab mengubah audio menjadi teks bahasa Indonesia memanfaatkan model `Faster-Whisper`.
- **`semantic_chunker.py`** : Memotong baris-baris *subtitle* yang kepanjangan menjadi potongan-potongan bermakna (*semantic*).
- **`embedding_engine.py`** : Model spesifik bahasa (seperti Multilingual E5) yang digunakan untuk mendeteksi pergeseran topik dan mengelompokkan kalimat berdasarkan maknanya.
- **`candidate_builder.py`** : Membangun batasan kasar *start-end* kandidat momen menggunakan teknik SAP (Semantic Anchor Points).
- **`candidate_scorer.py`** : Mesin logika *heuristik* tanpa-AI yang menyeleksi kandidat jelek (membuang teks rumpang, transisi jelek, dan kepadatan kata rendah).
- **`gemini_reranker.py`** : Tahap *final judge*. Meminta AI Gemini untuk menyeleksi 8 kandidat terbaik menjadi 3-5 klip viral teratas.

### 2. Multi-Media & Video Processing
File pembantu yang berurusan dengan file fisik (MP4, MP3, ASS):
- **`downloader_v2.py`** : Mesin *download* dari YouTube/Twitch menggunakan `yt-dlp` (dengan *fallback* ke `pytubefix`).
- **`audio_extractor.py`** : Mengekstrak audio bersih `.wav` dari video panjang menggunakan `ffmpeg`.
- **`subtitle_generator.py`** : Mencetak teks menjadi *subtitle burned-in* berformat `.ass` yang bisa memiliki gaya animasi (karaoke).
- **`multi_clip_generator.py`** : Mengekstrak potongan video kecil-kecil (klip) dari video mentah panjang berdasarkan data *timestamp* dari `gemini_reranker`.
- **`renderer.py`** : Proses penyatuan akhir (*Render*). Meng-crop kanvas horizontal ke vertikal 9:16 (TikTok ratio), menempelkan subtitle, dan fitur lainnya (seperti *blurred background*).
- **`ffmpeg_utils.py`** | Fungsi-fungsi utilitas untuk memeriksa probabilitas/durasi/format video.
- **`audio_probe.py`** | Mesin pengecek spasial RMS Audio. (Berguna untuk menentukan secara otomatis posisi pembicara di video agar *crop* bisa dinamis `Kiri`/`Kanan`).
- **`framing_analyzer.py` & `decision.py`** : Penentu strategi framing 9:16 (apakah akan di fit & blur, crop left/right/center).

### 3. Integrasi & Komunikasi
- **`telegram_bot.py` & `telegram_service.py`** : Bot Telegram (untuk pengiriman notifikasi, minta *approval* klip, hingga sistem *command* `/upload`).
- **`youtube_uploader.py`** : Sistem otomatisasi *upload* video vertikal (Shorts) langsung ke kanal YouTube melalui OAuth2.
- **`youtube_transcript*.py`** : Metode *fallback* untuk menarik *transcript* bawaan YouTube jika dirasa *Faster-Whisper* tidak dibutuhkan.
- **`seo_generator.py`** : Modul LLM yang secara otomatis membuat Judul pendek yang viral, dan Deskripsi lengkap beserta HashTag.

### 4. Sistem Basis
- **`queue_manager.py`** : Mengatur antrian *download/proses* layaknya kasir. Bertugas *mem-pop* `queue.txt` satu-persatu dan mencegah tabrakan data (*race condition*).
- **`config.py`** : Mengambil pembacaan konfigurasi dari dalam `app_config.yaml`.
- **`utils.py`** : Kumpulan *helper* acak (seperti fungsi merapikan teks, mengecek sistem *directories*, atau menghapus *cache* kotor).
- **`socket_logger.py`** : Memancarkan (brodcast) log tulisan *progress processing* agar bisa dibaca langsung di Web Dashboard UI secara *real-time*.

### 5. `legacy/` (Sistem V1 Lawas)
Sisa-sisa *file* dari generasi pertama (V1) yang menggunakan metode potong *sliding window*. Masih disimpan di `./modules/legacy` sebagai *safety fallback* (digunakan jika V2 gagal total).
- `smart_pipeline.py`
- `llm_provider.py`
- `moment_selector.py`
- `gemini_ranker.py`
- `transcriber.py` & `smart_transcriber.py`
- `vad_processor.py`

---

## ⚙️ `config/` (Konfigurasi Aplikasi)
Semua perizinan dan variabel kustom BMAD diatur dalam folder ini.
- **`app_config.yaml`** : Jantung konfigurasi BMAD. Anda bisa mengganti Provider AI (Groq/Gemini), mengatur warna dan gaya font subtitle, strategi rendering auto crop, hingga settingan token Telegram.
- **`niches_indonesia.yaml`** : Daftar pemetaan subjek/topik video. Digunakan agar BMAD dapat menulis Prompt LLM yang spesifik sesuai konteks tipe kontennya (Misal konten Komedi, Edukasi, vs Gaming).
- **`client_secret.json`** : Rahasia Aplikasi (*OAuth Credential*) dari sistem Google Console untuk mengautentikasi upload ke YouTube.
- **`youtube_credentials_*.json`** : Token Otorisasi aktif (Tersimpan otomatis setelah user login Google di browser). BMAD mensupport *multi-account*, sehingga akan ada file spesifik setiap kanal.

---

## 🤔 Pertanyaan Sering Ditanayakan:
1. **Di mana BMAD menyimpan MP4 hasil jadinya?**
   Semua file mentah *download* maupun file *jadi* (output) tersimpan berlapis-lapis dan diamankan per nama klip/tanggal di alam **`/runtime/jobs/`**. File yang sukses biasanya akan ada tulisannya `output_vertical_*.mp4`.

2. **Gimana cara baca ERROR kenapa bot-nya nyangkut?**
   Bot Telegram menyangkut atau diam? Coba baca pada log utamanya yang tertulis di web, atau cek `remote_bot.log` di root directory. Bila antrian mandek, BMAD mungkin mendeteksi file korup dan mengisinya di **`/runtime/deadletter.txt`**.

3. **Cara menghapus file usang hasil render lama?**
   BMAD punya opsi pembersihan otomatis tiap sesi, letaknya di `app_config.yaml` > `output.cleanup_enabled: true`.

***
*Dokumentasi ini otomatis dibuat pada evaluasi BMAD V2 — Smart Pipeline System.*

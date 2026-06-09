# **Laporan Riset Komprehensif: Arsitektur Tingkat Lanjut untuk Segmentasi Video Otomatis Berbasis Konteks dan Optimasi Viralitas Algoritmik**

## **Ringkasan Eksekutif**

Evolusi konten video berdurasi pendek pada platform seperti TikTok, YouTube Shorts, dan Instagram Reels telah menciptakan kebutuhan mendesak akan otomatisasi cerdas dalam proses penyuntingan video (*video clipping*). Pengembang perangkat lunak kini berlomba menciptakan "autoclipper" yang mampu mengekstraksi segmen bernilai tinggi dari konten berdurasi panjang. Namun, hambatan teknis utama yang sering dihadapi—sebagaimana dialami dalam kasus pengembangan sistem Anda—adalah kegagalan logika penentuan durasi yang bersifat statis. Fenomena di mana sistem "selalu memilih durasi awal" dan mengabaikan parameter konteks merupakan indikator klasik dari kegagalan arsitektur dalam memproses data non-linear.

Laporan ini menyajikan analisis mendalam dan solusi teknis untuk mentransformasi logika *autoclipper* dari pendekatan deterministik (berbasis waktu tetap) menuju pendekatan probabilistik dan semantik (berbasis makna). Fokus utama laporan ini adalah memecahkan masalah logika "nicleny" (kemungkinan merujuk pada variabel atau fungsi logika internal yang gagal beradaptasi) melalui implementasi *Semantic Merging*, *Dynamic Time Warping*, dan *Virality Scoring* berbasis Large Language Model (LLM). Selain itu, laporan ini menguraikan strategi teknis untuk memastikan output memenuhi standar algoritma "For You Page" (FYP) tahun 2026, yang memprioritaskan tingkat penyelesaian (*completion rate*) dan retensi mikro.

Analisis ini didasarkan pada tinjauan ekstensif terhadap repositori kode, makalah riset pemrosesan bahasa alami (NLP), dan dokumentasi algoritma media sosial terkini, memberikan panduan langkah demi langkah untuk membangun sistem yang tidak hanya memotong video, tetapi juga memahami isinya.

## ---

**1\. Patologi Teknis Kegagalan Logika "Fixed Duration"**

Masalah yang Anda hadapi, di mana *autoclipper* cenderung memilih segmen awal video dan mengabaikan parameter durasi dinamis, adalah manifestasi dari apa yang dalam rekayasa perangkat lunak disebut sebagai *bias deterministik* dalam pemrosesan data sekuensial. Untuk memperbaikinya, kita harus terlebih dahulu membedah akar penyebab kegagalan ini pada tingkat kode dan logika.

### **1.1 Analisis Kegagalan Heuristik "Start Bias"**

Dalam pengembangan *autoclipper* generasi pertama, pengembang sering menggunakan *sliding window* (jendela geser) sederhana untuk memindai transkrip atau sinyal audio. Logika dasarnya sering kali berbunyi: "Cari segmen dengan energi audio tinggi \> Ambil ![][image1] detik setelahnya."

Kegagalan logika ini terjadi karena struktur naratif konten berdurasi panjang (seperti podcast atau webinar) biasanya menempatkan perkenalan energi tinggi di awal video. Jika algoritma Anda diprogram untuk mencari "kandidat terbaik" dan berhenti segera setelah menemukan kandidat yang memenuhi ambang batas minimum (*satisficing*), maka algoritma tersebut akan selalu terjebak di menit-menit awal. Ini adalah masalah **Optimasi Lokal vs. Global**.

* **Logic Loop Premature Exit:** Dalam banyak skrip Python yang bermasalah, loop pencarian sering kali memiliki perintah break yang dieksekusi segera setelah kriteria minimal terpenuhi. Karena intro video sering kali memenuhi kriteria dasar (wajah jelas, audio bersih), sistem mengambilnya dan mengabaikan sisa video.  
* **Parameter Override:** Anda menyebutkan "parameternya sudah ada." Kegagalan injeksi parameter sering terjadi ketika fungsi pembungkus (wrapper) memiliki nilai *default* yang secara tidak sengaja menimpa input dinamis, atau ketika logika validasi menganggap durasi dinamis sebagai "out of bounds" (di luar batas) karena kesalahan konversi tipe data (misalnya, membandingkan float timestamp dengan int frame count).2

### **1.2 Ketidakmampuan Kontekstual (Context Blindness)**

Masalah kedua adalah ketidakmampuan sistem untuk memahami batas semantik. Jika Anda menetapkan parameter "target durasi 60 detik," sistem yang naif akan memotong tepat di detik ke-60, tanpa mempedulikan apakah kalimat pembicara sudah selesai atau belum.

Ini menciptakan "nicleny" *logic failure* yang Anda sebutkan: sistem mencoba menjadi "rapi" (nice/clean) dengan mematuhi batasan waktu yang kaku, tetapi justru menghasilkan klip yang terpotong secara brutal. Riset menunjukkan bahwa algoritma pemotongan yang tidak menyelaraskan *cut point* dengan akhir kalimat atau jeda napas akan secara drastis menurunkan metrik retensi penonton, karena otak manusia mendeteksi ketidaklengkapan sintaksis sebagai gangguan.3

### **1.3 Dampak pada Algoritma FYP**

Platform seperti TikTok dan YouTube Shorts menggunakan *Completion Rate* sebagai sinyal utama kualitas.4 Klip yang dimulai atau diakhiri secara sembarangan karena logika durasi yang kaku akan menyebabkan penonton melakukan *scroll* sebelum video selesai.

**Tabel 1: Perbandingan Logika Statis vs. Dinamis**

| Fitur Logika | Pendekatan Statis (Current Issue) | Pendekatan Dinamis (Proposed Solution) |
| :---- | :---- | :---- |
| **Pemicu Potongan** | Waktu (misal: setiap 60 detik) | Topik (misal: akhir paragraf semantik) |
| **Bias Posisi** | Berat ke Awal (Start Bias) | Terdistribusi Rata (Global Scoring) |
| **Penanganan Durasi** | Kaku (Fixed Window) | Elastis (Adaptive Window) |
| **Risiko Retensi** | Tinggi (Terpotong tengah kalimat) | Rendah (Menyelesaikan pemikiran) |
| **Kompleksitas** | Rendah (![][image2] linear scan) | Tinggi (![][image3] semantic analysis) |

Solusi untuk masalah ini bukan sekadar mengubah satu baris kode, melainkan mengadopsi arsitektur **Semantic Chunking** dan **Global Virality Scoring**.

## ---

**2\. Fondasi Teoretis Segmentasi Semantik (Semantic Segmentation)**

Untuk memperbaiki logika durasi agar "menyesuaikan topik," kita harus meninggalkan pemrosesan berbasis waktu dan beralih ke pemrosesan berbasis makna. Ini melibatkan penggunaan *Natural Language Processing* (NLP) untuk membagi transkrip menjadi blok-blok logis sebelum video dipotong.

### **2.1 Konsep Semantic Chunking**

*Semantic Chunking* adalah metode memecah teks panjang menjadi segmen-segmen berdasarkan kesamaan makna, bukan berdasarkan jumlah kata atau detik.5 Logika ini bekerja dengan asumsi bahwa pembicara dalam video akan bertahan pada satu sub-topik untuk jangka waktu tertentu sebelum berpindah ke sub-topik berikutnya.

Dalam implementasi Python, ini biasanya dilakukan dengan mengonversi setiap kalimat dalam transkrip menjadi **Vector Embedding**. Embedding adalah representasi numerik dari makna kalimat dalam ruang multi-dimensi.

### **2.2 Matematika Pergeseran Topik (Topic Shift Detection)**

Inti dari penyesuaian durasi dinamis adalah mendeteksi kapan topik berubah. Ini dilakukan dengan menghitung **Cosine Similarity** antara kalimat yang berurutan.

Formula Cosine Similarity didefinisikan sebagai:

![][image4]  
Dimana ![][image5] dan ![][image6] adalah vektor embedding dari dua kalimat berurutan.

* Jika ![][image7] (misal 0.7), maka kalimat B adalah kelanjutan dari kalimat A. Sistem harus menggabungkannya menjadi satu klip.  
* Jika ![][image8], maka telah terjadi pergeseran topik. Ini adalah titik potong (*cut point*) alami.6

Dengan menerapkan logika ini, durasi klip tidak lagi ditentukan oleh parameter statis "60 detik," melainkan oleh seberapa lama pembicara mempertahankan koherensi topik tersebut. Jika topik dibahas selama 45 detik, klip berdurasi 45 detik. Jika 90 detik, klip berdurasi 90 detik. Ini secara langsung menjawab kebutuhan Anda agar durasi "menyesuaikan topik."

### **2.3 Peran Jendela Konteks (Context Window) dalam LLM**

Penggunaan Large Language Model (LLM) seperti GPT-4o atau Claude 3.5 Sonnet sangat krusial dalam tahap ini. Namun, LLM memiliki kelemahan inheren yang disebut "Lost in the Middle" phenomenon, di mana model cenderung lebih memperhatikan informasi di awal dan akhir prompt, serta melupakan bagian tengah.

Jika Anda memasukkan seluruh transkrip 1 jam ke dalam LLM sekaligus, besar kemungkinan LLM hanya akan mengembalikan klip dari 5 menit pertama, yang menjelaskan mengapa *autoclipper* Anda "selalu memilih durasi awal." Solusinya adalah memecah transkrip menjadi jendela-jendela yang lebih kecil (misalnya, per 10 menit) dengan *overlap* (tumpang tindih) 2 menit, memprosesnya secara independen, dan kemudian mengagregasi hasilnya.7

## ---

**3\. Implementasi Teknis: Pipeline Transkripsi Presisi Tinggi**

Sebelum logika durasi dapat diperbaiki, data mentah (transkrip) harus memiliki akurasi waktu yang sempurna. Kesalahan kecil dalam *timestamp* transkrip akan menyebabkan video terpotong sebelum kata terakhir diucapkan, merusak kualitas output.

### **3.1 Masalah "Drift" pada Whisper AI**

OpenAI Whisper adalah standar industri untuk transkripsi, tetapi model dasarnya sering mengalami "timestamp drift" (pergeseran waktu) pada file audio yang panjang. Whisper memprediksi timestamp berdasarkan token teks, bukan sinyal akustik langsung, yang bisa menyebabkan ketidakakuratan hingga beberapa detik.8

Untuk aplikasi *autoclipper* level produksi, Anda tidak boleh menggunakan model Whisper standar mentah-mentah. Anda harus menggunakan varian yang mendukung penyelarasan tingkat kata (*word-level alignment*).

### **3.2 Solusi: Dynamic Time Warping (DTW)**

Solusi yang terbukti valid adalah menggunakan pustaka seperti whisper-timestamped atau layanan seperti Gladia API yang mengimplementasikan algoritma **Dynamic Time Warping (DTW)**. DTW memetakan urutan fonem yang diprediksi oleh model teks kembali ke gelombang audio fisik untuk menemukan posisi waktu yang eksak.8

**Implementasi Kode (Konseptual):**

Python

import whisper\_timestamped as whisper

\# Gunakan model dengan penyelarasan DTW untuk presisi kata  
audio \= whisper.load\_audio("video\_input.mp4")  
model \= whisper.load\_model("medium", device="cuda")

\# Output JSON akan berisi timestamp untuk SETIAP KATA, bukan hanya kalimat  
result \= whisper.transcribe(model, audio, language="id")

\# Struktur data ini memungkinkan kita memotong tepat di milidetik yang benar  
for segment in result\['segments'\]:  
    for word in segment\['words'\]:  
        print(f"Kata: {word\['text'\]}, Mulai: {word\['start'\]}, Selesai: {word\['end'\]}")

Dengan data granular ini, logika durasi Anda memiliki landasan yang kuat untuk membuat keputusan pemotongan yang presisi, menghindari potongan yang "menggantung."

## ---

**4\. Algoritma "Semantic Merging": Solusi Masalah Durasi**

Bagian ini adalah inti solusi untuk masalah "selalu memilih durasi awal." Kita akan mengganti logika loop sederhana dengan algoritma **Semantic Merging**.

### **4.1 Logika Penggabungan Kalimat**

Alih-alih memindai video dari detik 0 hingga akhir dan mengambil potongan pertama yang bagus, kita melakukan pra-pemrosesan teks secara global.

1. **Segmentasi Awal:** Pecah seluruh transkrip menjadi kalimat-kalimat berdasarkan tanda baca (titik, tanda tanya).  
2. **Vektorisasi:** Ubah setiap kalimat menjadi vektor embedding.  
3. **Pengelompokan (Clustering):**  
   * Iterasi melalui kalimat-kalimat.  
   * Bandingkan kalimat ![][image9] dengan kalimat ![][image10].  
   * Jika kemiripan tinggi, gabungkan mereka menjadi satu "Blok Semantik".  
   * Jika kemiripan rendah, tutup blok saat ini dan mulai blok baru.  
4. **Filter Durasi Dinamis:**  
   * Setelah semua blok terbentuk, ukur durasi waktu setiap blok (Timestamp Kata Terakhir \- Timestamp Kata Pertama).  
   * Terapkan parameter pengguna *di sini*. Jika pengguna menetapkan min\_duration=30s, buang blok yang lebih pendek dari 30 detik (atau gabungkan dengan blok tetangga).  
   * Inilah langkah yang memastikan parameter durasi Anda benar-benar "didengar" oleh sistem.9

### **4.2 Mengatasi Bias Awal (Global Optimization)**

Setelah Anda memiliki daftar "Blok Semantik" dari seluruh video, jangan langsung memprosesnya. Lakukan **Global Scoring**.

Berikan skor pada *setiap* blok berdasarkan kriteria viralitas (akan dibahas di Bagian 6). Kemudian, urutkan blok-blok tersebut berdasarkan skor tertinggi ke terendah (![][image11]), bukan berdasarkan urutan waktu (![][image12]).

**Perbaikan Logika Python:**

Python

\# JANGAN LAKUKAN INI (Logika Lama/Salah):  
for clip in clips:  
    if is\_good(clip):  
        return clip  \# Ini menyebabkan sistem selalu mengambil klip bagus pertama di awal video

\# LAKUKAN INI (Solusi Valid):  
all\_candidates \=  
for clip in semantic\_blocks:  
    score \= analyze\_virality(clip)  
    all\_candidates.append((clip, score))

\# Urutkan berdasarkan skor, ambil yang terbaik di manapun posisinya  
all\_candidates.sort(key=lambda x: x, reverse=True)  
best\_clips \= all\_candidates\[:5\] 

Perubahan sederhana dalam struktur kontrol ini—dari *early exit* menjadi *global sort*—adalah kunci untuk memecahkan masalah bias durasi awal.10

## ---

**5\. Rekayasa Prompt LLM untuk Ekstraksi Viral (Prompt Engineering)**

Setelah kita memiliki blok semantik, kita perlu memastikan bahwa isinya menarik. Di sinilah peran "AI Agent" masuk. Kita tidak bisa hanya meminta LLM untuk "cari bagian lucu." Kita harus memberikan instruksi struktural yang ketat.

### **5.1 Kerangka Kerja "Hook-Context-Value-CTA"**

Konten viral di TikTok dan Shorts memiliki anatomi yang spesifik. Prompt Anda harus memaksa LLM untuk memvalidasi apakah sebuah segmen memiliki anatomi ini.

**Struktur Prompt yang Disarankan:**

"Analisis segmen teks berikut. Identifikasi apakah segmen ini memiliki struktur narasi viral:

1. **Hook (0-3 detik):** Kalimat pembuka yang mengejutkan, berupa pertanyaan, atau pernyataan kontroversial.  
2. **Context:** Penjelasan singkat yang memberikan latar belakang.  
3. **Value/Payoff:** Inti pesan, punchline, atau solusi dari masalah.  
4. **CTA (Opsional):** Ajakan bertindak.

Jika segmen ini tidak memiliki Hook yang kuat, bisakah Anda menemukan kalimat di dalam segmen ini yang bisa dijadikan Hook? Jika ya, berikan timestamp baru yang dimulai dari Hook tersebut."

Pendekatan ini memungkinkan durasi menjadi dinamis berdasarkan konten. Jika LLM menemukan bahwa "Hook" sebenarnya ada di tengah paragraf, ia akan menyarankan pemangkasan awal video, menjadikan klip lebih padat dan langsung pada intinya.11

### **5.2 Mencegah Halusinasi Timestamp**

Salah satu tantangan terbesar menggunakan LLM adalah kecenderungannya mengarang angka (*hallucination*). LLM tidak "melihat" waktu; mereka hanya melihat token teks.

Untuk solusi valid yang terbukti: **Jangan biarkan LLM menghitung waktu.** Sebaliknya, sertakan ID unik untuk setiap kalimat dalam prompt Anda (misalnya, Kalimat teks...). Minta LLM untuk mengembalikan Start\_ID dan End\_ID. Kemudian, gunakan kode Python Anda untuk mencocokkan ID tersebut kembali ke database timestamp Whisper yang presisi. Ini memisahkan tugas "pemahaman makna" (tugas LLM) dari "kalkulasi waktu" (tugas Python), menghilangkan risiko durasi yang tidak akurat.13

## ---

**6\. Metrik Viralitas dan Penilaian Komposit (Virality Scoring)**

Agar output "bagus" dan memicu FYP, kita perlu metrik objektif untuk menilai kualitas klip sebelum di-render. Mengandalkan intuisi LLM saja sering kali tidak konsisten. Solusi terbaik adalah menggunakan **Multimodal Scoring**.

### **6.1 Analisis Energi Audio (Audio Energy Variance)**

Klip viral jarang sekali monoton. Mereka memiliki dinamika suara—teriakan, tawa, atau penekanan intonasi.

Menggunakan pustaka Python librosa, kita dapat menghitung **Root Mean Square (RMS) Energy** dari setiap segmen.

* Hitung varians energi dalam klip.  
* Segmen dengan varians tinggi (banyak naik turun) biasanya lebih emosional dan menarik daripada segmen dengan energi datar.15  
* Integrasikan skor ini ke dalam seleksi akhir: ![][image13].

### **6.2 Deteksi Tawa dan Reaksi**

Untuk konten komedi atau podcast, deteksi tawa adalah indikator emas. Anda dapat melatih model klasifikasi audio sederhana (atau menggunakan model pre-trained seperti YAMNet) untuk mendeteksi suara tawa. Segmen yang diikuti oleh tawa audiens atau pembicara lain hampir pasti merupakan *highlight* yang valid. Penambahan logika ini akan secara drastis meningkatkan kualitas output dibandingkan seleksi acak.16

### **6.3 Skor Sentimen Magnitudo**

Bukan hanya sentimen positif/negatif yang penting, tetapi **magnitudo**\-nya. Komentar yang sangat marah atau sangat gembira lebih viral daripada komentar netral. Gunakan analisis sentimen (seperti VADER atau model Transformer) untuk memberikan bobot lebih pada segmen dengan skor sentimen ekstrem.17

## ---

**7\. Optimasi Algoritma Platform (FYP TikTok & Shorts)**

Target Anda adalah "memicu FYP." Ini bukan magis, melainkan matematika. Algoritma TikTok tahun 2026 sangat bergantung pada sinyal retensi spesifik.

### **7.1 Metrik Kunci: Completion Rate & Rewatch Rate**

Riset menunjukkan bahwa video berdurasi 30-60 detik memerlukan **Completion Rate \> 40-60%** untuk didorong ke audiens yang lebih luas.18

* **Implikasi pada Autoclipper:** Sistem harus secara agresif membuang bagian yang lambat. Terapkan algoritma "Silence Removal" yang ketat (menghapus jeda \> 0.3 detik) untuk meningkatkan *Information Density* (kepadatan informasi per detik). Video yang padat lebih mungkin ditonton sampai habis.

### **7.2 Loopability (Kemampuan Diulang)**

Algoritma TikTok menyukai video yang diputar ulang (*loop*).

* **Teknik:** Coba cari segmen di mana kalimat terakhir secara tematik menyambung ke kalimat pertama. Atau, secara teknis, pastikan frame akhir tidak *fade out* ke hitam, tetapi memotong langsung (*hard cut*) agar transisi kembali ke awal terasa mulus.19

### **7.3 Metadata SEO (YouTube Shorts)**

Untuk YouTube Shorts, teks adalah kunci penemuan (*discovery*). Autoclipper Anda harus menggunakan LLM untuk menghasilkan Judul, Deskripsi, dan Hashtag yang kaya kata kunci berdasarkan transkrip klip tersebut. Judul yang dihasilkan harus memicu rasa ingin tahu (misalnya, "Rahasia yang Disembunyikan Para Ahli...") untuk meningkatkan *Click-Through Rate* (CTR) dari *Shorts Shelf*.20

**Tabel 2: Parameter Teknis untuk Optimasi FYP**

| Parameter | TikTok / Reels | YouTube Shorts |
| :---- | :---- | :---- |
| **Durasi Ideal** | 15 \- 45 detik | 40 \- 59 detik |
| **Struktur Caption** | Di tengah/bawah, font besar | Di bawah, kontras tinggi |
| **Pemicu Algoritma** | Rewatch Rate, Shares | Session Time, Retention |
| **Safe Zone** | Hindari tepi kanan (ikon) & bawah | Hindari kuadran bawah (judul) |

## ---

**8\. Arsitektur Teknis dan Stack Teknologi**

Untuk membangun solusi ini, Anda memerlukan arsitektur yang mampu menangani pemrosesan berat secara paralel. Skrip Python tunggal (script.py) tidak akan cukup untuk skala produksi.

### **8.1 Stack yang Direkomendasikan**

Berdasarkan analisis repositori GitHub terkemuka yang menangani masalah serupa 21:

* **Backend:** Python **FastAPI**. Framework ini asinkron (*async*) dan sangat cepat, cocok untuk menangani request upload video.  
* **Task Queue:** **Celery** dengan **Redis**. Pemrosesan video (transkripsi, pemotongan) memakan waktu lama. Anda tidak boleh memblokir *main thread*. Kirim tugas ke Celery worker di latar belakang.  
* **Transkripsi:** faster-whisper (implementasi CTranslate2 dari Whisper) yang 4x lebih cepat dari Whisper asli dan hemat memori GPU.  
* **Pemrosesan Video:** **FFmpeg**. Hindari moviepy untuk tugas berat karena manajemen memorinya buruk. Panggil FFmpeg langsung melalui subprocess untuk performa maksimal dan kontrol presisi atas *encoding*.22

### **8.2 Alur Kerja Data (Data Pipeline)**

1. **Ingest:** Terima URL YouTube/File Upload \-\> Validasi \-\> Kirim ID ke antrian Celery.  
2. **Worker 1 (Audio):** Ekstrak audio \-\> Transkripsi (Whisper DTW) \-\> Simpan JSON Transkrip.  
3. **Worker 2 (Logic):** Muat JSON \-\> Semantic Chunking \-\> LLM Scoring \-\> Pilih Top 5 Segmen (Start/End Timestamps).  
4. **Worker 3 (Render):** Download Video \-\> Crop 9:16 (Face Detection) \-\> Potong Segmen \-\> Burn Subtitle \-\> Output File.

Pemisahan tugas ini memastikan bahwa jika proses rendering gagal, Anda tidak perlu mengulang transkripsi yang mahal.

## ---

**9\. Pasca-Pemrosesan Visual dan Retensi (Visual Post-Processing)**

Sebuah klip dengan durasi yang tepat masih bisa gagal jika visualnya membosankan. Autoclipper modern harus melakukan penyuntingan otomatis layaknya editor manusia.

### **9.1 Active Speaker Detection & Reframing**

Video sumber biasanya berformat lanskap (16:9), sedangkan output target adalah vertikal (9:16). Memotong bagian tengah secara statis akan gagal jika pembicara bergerak atau jika ada dua orang dalam frame (podcast).

* **Solusi:** Gunakan pustaka **MediaPipe** atau **OpenCV** untuk mendeteksi wajah pembicara aktif. Logika sistem harus melacak koordinat wajah (![][image14]) dan menggeser jendela potong (*crop window*) secara dinamis mengikuti wajah tersebut. Jika ada dua wajah, sistem harus mendeteksi siapa yang sedang berbicara (berdasarkan gerakan bibir atau audio channel) dan fokus ke sana.20

### **9.2 Subtitle Dinamis ("Hormozi Style")**

Subtitle statis sudah usang. Untuk retensi maksimal, gunakan subtitle yang muncul kata-per-kata (*karaoke style*) dengan animasi *pop-in*.

* **Highlighting:** Gunakan LLM untuk menandai kata kunci dalam kalimat (misal: "Uang", "Bahaya", "Sukses"). Saat rendering, ubah warna kata-kata ini menjadi kuning cerah atau hijau neon. Ini adalah teknik psikologis untuk menjaga mata penonton tetap bergerak dan terpaku pada layar.20

### **9.3 Penambahan B-Roll Otomatis**

Jika klip berisi narasi panjang tanpa perubahan visual, retensi akan turun. Sistem canggih dapat mendeteksi kata benda dalam transkrip (misal: "Bitcoin", "Pantai") dan secara otomatis mengambil *stock footage* (B-Roll) dari API gratis (seperti Pexels atau Pixabay) untuk ditempelkan di atas video selama 2-3 detik. Ini menciptakan variasi visual yang sangat disukai algoritma.24

## ---

**10\. Studi Kasus dan Penanganan Edge Cases**

Dalam pengembangan nyata, ada kasus-kasus khusus yang sering mematahkan logika standar.

### **10.1 Musik Latar (Background Music)**

Video dengan musik latar yang keras dapat mengacaukan transkripsi Whisper dan deteksi energi audio.

* **Solusi:** Gunakan alat pemisahan sumber audio (*source separation*) seperti **Spleeter** atau **Demucs** sebelum transkripsi. Pisahkan vokal dari instrumen, lakukan transkripsi pada trek vokal saja, lalu gabungkan kembali (atau ganti) musiknya saat rendering akhir.

### **10.2 Pembicara Tumpang Tindih (Overlapping Speech)**

Dalam debat panas, orang sering berbicara bersamaan.

* **Solusi:** Gunakan **Pyannote-audio** untuk *Speaker Diarization*. Ini akan melabeli "Siapa bicara kapan." Jika sistem mendeteksi tumpang tindih yang parah, tandai segmen tersebut sebagai "Low Quality" dan turunkan prioritasnya dalam algoritma seleksi, karena subtitle akan sulit dibaca dan audio akan membingungkan penonton.

### **10.3 Bahasa Lokal dan Slang**

Whisper kadang kesulitan dengan bahasa gaul Indonesia atau campuran bahasa (code-mixing).

* **Solusi:** Gunakan parameter initial\_prompt pada Whisper untuk memberikan konteks. Masukkan daftar kata kunci atau gaya bahasa yang diharapkan (misal: "Transkrip berikut adalah percakapan santai dalam bahasa Indonesia gaul"). Ini mengarahkan model untuk lebih akurat dalam mengenali konteks non-baku.

## ---

**11\. Kesimpulan dan Peta Jalan Implementasi**

Masalah logika "nicleny" yang Anda hadapi—di mana durasi selalu statis dan bias ke awal—adalah gejala dari sistem yang "buta konteks." Solusinya bukanlah menambal kode yang ada, melainkan mereformasi arsitektur pemrosesan data Anda.

Langkah konkret untuk perbaikan:

1. **Ganti Logika Loop:** Ubah dari *sequential search* (berhenti saat ketemu satu) menjadi *global analysis* (cari semua, skor semua, baru pilih).  
2. **Implementasi Semantic Merging:** Gunakan embedding kalimat untuk menentukan batas klip secara dinamis, bukan parameter waktu kaku.  
3. **Tingkatkan Presisi Transkrip:** Integrasikan penyelarasan tingkat kata (DTW) untuk menghindari potongan audio yang canggung.  
4. **Validasi Viralitas:** Gunakan prompt LLM terstruktur (Hook-Context-Payoff) untuk menilai kualitas konten sebelum di-render.

Dengan menerapkan arsitektur ini, *autoclipper* Anda akan berevolusi dari sekadar pemotong video otomatis menjadi kurator konten cerdas yang mampu menghasilkan video yang relevan secara kontekstual dan dioptimalkan secara algoritmik untuk viralitas di tahun 2026\. Data menunjukkan bahwa pendekatan semantik ini adalah satu-satunya jalan untuk mencapai kualitas output yang konsisten tanpa intervensi manusia manual.

#### **Works cited**

1. Program is automatically trimming my videos \- LWKS Forum, accessed February 6, 2026, [https://forum.lwks.com/threads/program-is-automatically-trimming-my-videos.189938/](https://forum.lwks.com/threads/program-is-automatically-trimming-my-videos.189938/)  
2. Why is AI clipping still so bad at finding the actual good parts? : r/ArtificialInteligence \- Reddit, accessed February 6, 2026, [https://www.reddit.com/r/ArtificialInteligence/comments/1qnrd97/why\_is\_ai\_clipping\_still\_so\_bad\_at\_finding\_the/](https://www.reddit.com/r/ArtificialInteligence/comments/1qnrd97/why_is_ai_clipping_still_so_bad_at_finding_the/)  
3. What Content Creators Need to Know About TikTok's New Algorithm in 2026 \- Opus Clip, accessed February 6, 2026, [https://www.opus.pro/blog/tiktoks-new-algorithm-2026](https://www.opus.pro/blog/tiktoks-new-algorithm-2026)  
4. Long-Context Isn't All You Need: How Retrieval & Chunking Impact Finance RAG, accessed February 6, 2026, [https://www.snowflake.com/en/engineering-blog/impact-retrieval-chunking-finance-rag/](https://www.snowflake.com/en/engineering-blog/impact-retrieval-chunking-finance-rag/)  
5. Automate Video Chaptering with LLMs and TF-IDF | Towards Data Science, accessed February 6, 2026, [https://towardsdatascience.com/automate-video-chaptering-with-llms-and-tf-idf-f6569fd4d32b/](https://towardsdatascience.com/automate-video-chaptering-with-llms-and-tf-idf-f6569fd4d32b/)  
6. Building a State-of-the-Art Video Summarizer: Part 1 \- Semantic Chunking and Building a Chunker : r/LocalLLaMA \- Reddit, accessed February 6, 2026, [https://www.reddit.com/r/LocalLLaMA/comments/1975wza/building\_a\_stateoftheart\_video\_summarizer\_part\_1/](https://www.reddit.com/r/LocalLLaMA/comments/1975wza/building_a_stateoftheart_video_summarizer_part_1/)  
7. linto-ai/whisper-timestamped: Multilingual Automatic Speech Recognition with word-level timestamps and confidence \- GitHub, accessed February 6, 2026, [https://github.com/linto-ai/whisper-timestamped](https://github.com/linto-ai/whisper-timestamped)  
8. Building an Auto-Clipper AI: From YouTube Link to Viral Short-Form Clips \- Medium, accessed February 6, 2026, [https://medium.com/@adnan.tamimi2290/building-an-auto-clipper-ai-from-youtube-link-to-viral-short-form-clips-127eef095cb8](https://medium.com/@adnan.tamimi2290/building-an-auto-clipper-ai-from-youtube-link-to-viral-short-form-clips-127eef095cb8)  
9. lucaswalter/n8n-ai-automations: Collection of n8n workflows, n8n templates, AI automations, and AI agents created for The Recap AI YouTube channel and the AI Automation Mastery free Skool community. \- GitHub, accessed February 6, 2026, [https://github.com/lucaswalter/n8n-ai-automations](https://github.com/lucaswalter/n8n-ai-automations)  
10. Personalize Your UGC Content: Infuse Your Story for Success \- Lemon8-app, accessed February 6, 2026, [https://www.lemon8-app.com/@alladinumar/7456106842276659758?region=us](https://www.lemon8-app.com/@alladinumar/7456106842276659758?region=us)  
11. How Indie Game Devs Can Use Social Media To Get Their First 1000 Players \- Medium, accessed February 6, 2026, [https://medium.com/@devsdigital6/how-indie-game-devs-can-use-social-media-to-get-their-first-1-000-players-1de09c1cd1be](https://medium.com/@devsdigital6/how-indie-game-devs-can-use-social-media-to-get-their-first-1-000-players-1de09c1cd1be)  
12. AI-Powered Viral Clips – 100% Automated, No Editing\! \- YouTube, accessed February 6, 2026, [https://www.youtube.com/watch?v=Yb01G77xscQ](https://www.youtube.com/watch?v=Yb01G77xscQ)  
13. I built an AI Video Clipper (OpusClip alternative). Here is the Prompt strategy I used to make Gemini act as a Viral Editor. : r/PromptEngineering \- Reddit, accessed February 6, 2026, [https://www.reddit.com/r/PromptEngineering/comments/1q2z1fu/i\_built\_an\_ai\_video\_clipper\_opusclip\_alternative/](https://www.reddit.com/r/PromptEngineering/comments/1q2z1fu/i_built_an_ai_video_clipper_opusclip_alternative/)  
14. 12 Best Auto Highlight & Chapter Generators for Long Videos ..., accessed February 6, 2026, [https://www.opus.pro/blog/best-auto-highlight-generators-for-long-videos](https://www.opus.pro/blog/best-auto-highlight-generators-for-long-videos)  
15. AI for Comedians: Turn Every Show Into 20 Viral Moments \- Reap, accessed February 6, 2026, [https://www.reap.video/blog/ai-for-comedians](https://www.reap.video/blog/ai-for-comedians)  
16. Multi-Modal Sentiment Analysis Based on Interactive Attention Mechanism \- ResearchGate, accessed February 6, 2026, [https://www.researchgate.net/publication/362735133\_Multi-Modal\_Sentiment\_Analysis\_Based\_on\_Interactive\_Attention\_Mechanism](https://www.researchgate.net/publication/362735133_Multi-Modal_Sentiment_Analysis_Based_on_Interactive_Attention_Mechanism)  
17. 2026 TikTok Marketing Benchmarks: Learn the Moves That Make Brands Go Viral (Real Numbers & Expert Insights) \- WebFX, accessed February 6, 2026, [https://www.webfx.com/blog/social-media/tiktok-benchmarks/](https://www.webfx.com/blog/social-media/tiktok-benchmarks/)  
18. TikTok Algorithm 2026: How the FYP Really Works (Ultimate Guide) \- Beats To Rap On, accessed February 6, 2026, [https://beatstorapon.com/blog/tiktok-algorithm-the-ultimate-guide/](https://beatstorapon.com/blog/tiktok-algorithm-the-ultimate-guide/)  
19. jipraks/yt-short-clipper: Transform long-form YouTube videos (podcasts, interviews, vlogs) into engaging short-form content for TikTok, Instagram Reels, and YouTube Shorts — all with a single command. \- GitHub, accessed February 6, 2026, [https://github.com/jipraks/yt-short-clipper](https://github.com/jipraks/yt-short-clipper)  
20. VadlapatiKarthik/autoclipper: AI-powered Auto-Clipper ... \- GitHub, accessed February 6, 2026, [https://github.com/VadlapatiKarthik/autoclipper](https://github.com/VadlapatiKarthik/autoclipper)  
21. AI Video Cut Tutorial: Turn Raw Clips into Viral Shorts in Minutes \- CapCut, accessed February 6, 2026, [https://www.capcut.com/resource/ai-video-cut](https://www.capcut.com/resource/ai-video-cut)  
22. Turn Long Videos into Viral Shorts with an Auto Clip Maker AI \- Klap, accessed February 6, 2026, [https://klap.app/blog/auto-clip-maker-ai](https://klap.app/blog/auto-clip-maker-ai)  
23. How To Auto Generate VIRAL Short Form Clips With AI Automation (TikTok Creator Rewards Program) \- YouTube, accessed February 6, 2026, [https://www.youtube.com/watch?v=U\_lfcrbZ1NM](https://www.youtube.com/watch?v=U_lfcrbZ1NM)

[image1]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABIAAAAZCAYAAAA8CX6UAAAA+ElEQVR4Xu2ToQoCQRCGR1CwCJpEBItJEAw2g8mg1SQYTYJdMPkAWowiCNrEB/AJxGYRrL6Ar6D+w+14syee5+b74IPbneV27t89oph/KcA5XBr5meeEMlyoOjtQ9TcpmIdD+DSOVD0NG/AIz7ANs6puwYvXsA4P8GGXKQd3sBiY/4AXbGAG9sjrKqnqNbglb8NQWnBmnvkzr7Dql6kPx2r8FV7UVeOpUeBNeLNQJJ+KmuNuuCvuzikfgfOR03PKR8MndyLvZZHymZCdjyDX4E6O+QhyDW70I58EbMILLAVqjFyDPdl3yqJD/u8grqwVHlOKmE9MjCsvKzovBzaq1usAAAAASUVORK5CYII=>

[image2]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACUAAAAWCAYAAABHcFUAAAACS0lEQVR4Xu2WPWgVURCFjxhBMfgbRFFIIkGwExRjQDsbC22MKAh2ISAGBEFQGy1srIIINoqkCAGx0EJsRB42imnSBCsLxZ/KwsLCiOg5jHczb/bex+a9Nh+cYmfu7p07Mzu7wCqrVOyk7lBboqMBR6gpam10eMapJ9QnaoG6Qm1qW1HnMXU4GhuyhrpFXY0OIedZ6j41BIt8hHoGC/BAtbKdPuoa7P5u2UG98QY9TFH+pk57h2OS+kudD3YFNIfeAkrs9henqD/UA9gmOU7CgpoJ9mHqQ7B1S3Ww7dQ76hc1VrnrpKBaVL+zn6C+uuuESq+S+MbXfbuCLcs55DeLqGxa95La6OzXqXl3LZTtaeoF9YM6Q92A7fGQ+vJ/TRal6xFsMz28E3dh61Rij8qpQD0HqduwHvlILVEXsFwe+ZSxLAPUImwzlaHEVlg2YqOvp56j3meXYX26n/qOeq/qgMWg5NBJfsJOV0K9pp77DGvshMrdQj0olXcdll+g486X7im2SpOglPJ7sCzFWVQKKqGMfKP2OlvKXhGdSP2g+XQ0+BKjsKBfU5uDTwHOwqZ/JAUs+axo3mk/ZTI+r+ImLAuXgl1so16h8zRXv7SiEZYdZUnZSqQefAt76yecr4091HvYABwKdmVHPqW8hE6eG57qI/WT+iqR2kWBKsO+P7OoFPtgH+NDsPQ2QSXQySPKSm5Iah8N7BzF5u8GlX5DNHZBpy/KitHn5Fg0rhDNsTiYe0YNXHybGqBDPY3GXrkIm+R+jjVlEPbPNvgP6l1oXRlyU2MAAAAASUVORK5CYII=>

[image3]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACwAAAAWCAYAAAC7ZX7KAAACn0lEQVR4Xu2WS8hOURSGX6EIySUyQ8q1JDJBSZISAwpF/0RhpgwoCinJkBSJZGKA+hNKMjhl5DJVJgaEfyQjA8rlfa1v+dZZ53xXn/wDbz2DfdY5e6+zLntv4L/+SGPJYrKeTCibRp+mkitkPzlGPpbNf0fjyXGyIhu60G4yTOY0xmfIzKYZO8iBMK5oJTlPXpG35A7ZAktbneTsZXKEjEm2brSTvCcLG+OtZHnT/Hv+Wi0hz8g6WC2JIfKZ3IalL+sguUsmZkOfUoTzOrPS+FfYv5Gz2dDQZFKQT2RZeH6KPMRgnJWTN8mGbMhaDXNEkZ2RbFE3yA+U6+k5ORrG/WoSOQ3bKaTZwVaSInMP5sjeZMtyh6OD+tG1YRylrGhh1aCkYKix9DxK9pOwMpRdAYxNV9Jm8p28I/OSLUq1/ABVh0fI/DB2adH75AV5RBbBekANrH5QX7j2weaNKOK1ugB7QRONS7YoReo17N094bme5fQpa9fIAtjP6ZuXDZv3gsiR7qgp5AlswsPJlrURloncdAWqC6sOL8ECcJV8gaVb8jULVL/rKNXLG5jD2vtaSXvrRdh7t9CsSalAdWHZldJpsKYs0HxHP6OT7Dr62LNV2EpVJ4eV2g8oR8pVoOqwy51T2blUTlpPp1vPio20PdlcSqvSq3fqTjKlV2mukzvnc2su9Yo3uNZv9bMtpVNKkyrl2RmNd8EOFF1OYim4VFJ+B8hS/SrCvrd6xH2tE2Rbw9a1dLo8hm01a8Jz3RsOka/kHOqdldSE8dx31dWvys4jPhd24akcub1I25Mm3YT2J16USqpVdqaj+qMaa51/dudVtLQXtzt0RpX8aB/EfaKd2h1qPUtH81OyNBsGqJ6bs5NWwa6G+R47CGl3Gf4JZOV8HJ/hgsoAAAAASUVORK5CYII=>

[image4]: <data:image/png;base64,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>

[image5]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAA8AAAAYCAYAAAAlBadpAAAAy0lEQVR4XmNgGNZAHog10QWJAcVA/B+IF6JLEAMeMUA0HwBiHlQp/IAFiJuB+C0DGZptGSD+fQjFkqjSuAHIltVALALEV4H4CRDLoKjAA2KAuJEBYsgBIP4KxMbICnABkA1roTQ3EO8B4m9AbIqsCBtgZIAEEiiKQH4EYZDzQSHui6QOA7AC8TwGSEAhg3IGiGYQjROEA3E3A8R2ZFDEANHciiYOBiDFFgyQULVEkwOBIAYcqcyMARIYIEkYTkKSR5cD4Vwk+VEwzAEAFc4nscbWCiEAAAAASUVORK5CYII=>

[image6]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAZCAYAAAA4/K6pAAABA0lEQVR4Xu3RoU9CURTH8ePUQHJMNmFY3ChancVkIJCRSDFJd6MT+Q+YxWRxFoc2g2YCiQxsVGaC4KbwPTvPC9574S94v+2zt71z33vnvCOSxs8h2rjfoIWSOx3JPo5wg1+8oZC4xCcWuMNO8kwQLTxihnOvdowJpjj1ai45DNBD1qvVxTp4Eus2mgvM8SD/29QRvvCO/Nr9ILdiX+mghiY+0Mc1dt3JSNbnL8vqB1YxFGt969e3zV8R20wXGa/msml+jW5EOxuLdRXN3/x69aMjaQfaoXYaZA/PEt//gdjf15c3vJpLESMJ5z/Bi9jDupFgC1f4ETsQ841XnCXn06QJsgRLuDrA4eub2QAAAABJRU5ErkJggg==>

[image7]: <data:image/png;base64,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>

[image8]: <data:image/png;base64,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>

[image9]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAcAAAAaCAYAAAB7GkaWAAAAkElEQVR4XmNgGHjACMRCQMyKLgECYUD8H4iL0CVAwBuITwCxLroEeUANiPcD8WkgNkCWEAPiNUCsBMQrgHgpA8TVYBAOxSJAfBWIJ8EkQECDAeI3DyD+BaVRgDQQPwDiVjRxMIgA4m9AbAnEOkBcjyw5gwHiUmEgroQqggM/IH4CxNuBuJgBybUwIADFIw4AAOjcE3YiqCHbAAAAAElFTkSuQmCC>

[image10]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACgAAAAZCAYAAABD2GxlAAABF0lEQVR4XmNgGAWjYPABDnQBOgJ5dAF0IAPE14FYFV2CxkAAiIOAeCG6BLWAMRBPRhckEYDMGLoOFALiGUB8F4iL0eSIATYMEP2UAJwO5AHiFUBsBcS+QPwNVZooANKH1XASAE4HegBxNRAzAvEUIH6LKk0UoKkDNYFYGoofAPFyFFlUAPIEKKRD0HAnEB/CIg7C3mCdhAFOB8JABBD/A2I/dAkkMGAO5ATiHQyQMlAcTY4YQNMoBgFLIP4JxA0MkFAC8UkBNHdgORD/ZoAUFyoMkBAlBVDDgaZAvJQBEkAYQB+InwLxFigmFZDrQFARdwCI/2PBIDNRAKiRAEp/rOgSRAByHUg3ACqqQtEFR8EoGAWjgIEBAOi/NaB91kTGAAAAAElFTkSuQmCC>

[image11]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAHUAAAAZCAYAAAAPMmGdAAAFl0lEQVR4Xu2YechuUxTGH9PNPGcu3+UiQzLLXEL8YQgZM49lCDezdE1/EJmT+bvqklmZh3iThBTKFH/ITUmSFAoZnl/rLGe/+z3cS+S+n/PU0/ueffbZe5+19nrW2kfq0aNHjx5jgIXMaXVjj/HAaeZc8zPzc/Mdc1vzHPOEol+PMcFy5sPmikXb9uaX5rfm1kV7jzHAdEV0dmF/826FBPcYI+xl/qpux52scGyPMcOO5k/mPQrJXXz4dicOM19T5OAnzI2Gb2tZc6b5tkbvb2a+bL5orm/uYA7MYzW6sVY3L1GMw1y3m6sN9ejRiSXMxxXRmnzX3FWjRgYbmrPNlRS5+F5FUcU14DkKrYsVYx9qfmFuY65i3meuq3Dkd4rnSQEfm6sqwLxHmt+YZ5qLNW3nmzc0fXrMAxgfR5aO/cHcqexkrG1+pOgP9lT0fc5cWuG4r83r1G6ItRQ5m9y8r3m2ubL5nvmBwpFbqh0DHGD+rHBiubFONa8prnvMB4iILcy3FM4qo2JRRZT9UrQtoog+JBuHDBRO3aTos44icrmH89ZsfonSK5o+OC5lHyfj7K/M7RSbYg+F9CLbXNfYx7zNvNZcsrr3X+JE807zgqINO81PivtbwJBII3mrBhGI8+4o2pBdDE2EdWE3xTNPanjR2f6QYmOAk5o27tXI/p8oHMU5eT9zQt3pANB+q9pNsqBgKfN58/DmmlrjFfOs33v8w0ACcUCXU7N4wviJrJLnFG0lWCj3y10JMDTtVNIAByDFRC9RXGNvRf+/4iB2/0uKiF2QgCqheihTYhmFwv0r4IPChxo1LEa/TCGBpdSlo2un0X+GeYTCGTilBOO8oCiqQObTOqITGann1jcU6WGiumY85J4KuX4XnF1HN88g8fXcXJNKaoN3teezjE+BWM8B6LO7+aq5QtOGDZg/wX8++PB8prEu0L583dgFohAn4MCciMEPVuQ7ipUSLIhjzKNFGwXTReZN5nqKguhKtS+ZBRgFVoLN9L26nQZ4OZ5hzNJYSNddimqYdjYR1yjAG4pIzUKLoxJHqTM0vAm3UqjEIQppz3Uhk9gBtXlEMQ5Hp0nzUvNoRYGGcUlNrzftp5s3m7eoTS3YkjmvVlT0zLew4sh2ufmswpbMwTXrvN483nzT3FwtGAvFYqzzFBvklOL+EFjA/YoXeUBR0dIZ/Sd6d2m7DoG8+r7CII8pouMgtbuY48ynioVSIDAuzijBy1FZUwT9ETjLsg7GYS4MPTB3VjiUCKBoymPUbLVyjbogefQBFza/OORBheKwcZ5WOB/DcaxiXJzKuGsojJ8pg3kYn2jBYTiL7+IAZSkrd57Btow7UOTT6Yqiib4ZudiKlEYxiuNZH+qVSsd6qCdYG/6aZ4qh0waKB+GEeaDCabX81KA/eThfokZWxEhcKTWJUnL+DNzHmF1zPaPWifXL4hjOtyjGHLWbinemekedcHpuXAzNRiyBsX9URCGbkyhls7CmaRpOHSgOTuFeVu5ZGGU+5Z3pj/rMau7RxibhIwxrqPMvG2Gu2vcitRBE+GhKgkjBEICX5GVnKAxO1MIamf+IBAxJnkd2cQr/S9A20OhmSuSGIr08pZBzjlKkFtaWhicqmRMH4jTSxKaKeUGuHYch66gEG56xcC6qmHUCG61MMVMOMxWyhbSy+weKz4lEEyTvI4PHKFSIKM2cSRQRsWl48htyeZziUynGpG1S8aGE/jc27YDniCKwsWLuqxT5GuexLuoM2nA4/3EEEUd6Yx2Zy+k7q/nPBxveBXlnnFwzKWhSw1E7ZYGhUgL5LSvHlO6yDfBMVxVJ/64IoG/dXqenem6QVS4RWaaguvot77MGjjtdaWnKS+//AWxIpPootQVTFl89xhSoA8ecLNSQ4czDPXr0GFv8Bo2nDeItGnWOAAAAAElFTkSuQmCC>

[image12]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGwAAAAZCAYAAADUicu/AAAFBElEQVR4Xu2YWaitYxjH/zJknjPHIUMiMqfMUSQuHBfK6RhDLlyQubQzZM4cGbJRhoiUmdghc7gwXEihTopcuKBQ+P/28z5973rXWuccZW37HN+//u39Pd87rWd+P6lHjx49evRYsbGJeb1573LwBvNwc9XZmYE1zQ2r5x4Txknmn+aT5snmaeaSIrvCPLHwRvMX86GYNottzC/N782dKnmPCWF7haE2qGQY7S/zKXO1Sg6uMo9pZD3mEETXuY3sQYXBzm7kGO8+c89G3mMOsY65eiP7UJH69mnkq5gbqatfG5tfmxdocA2iFaN/bp6uMPSx5nfmM4o0upbCUT5VrHGd4iw12Id5RDpzGbtQcY4eFTAWRsM447Cu+bh5nPmruV+Ro0wamKPMi83fzFfMMxTNzcfmm+bTitSKUah9P5g3q8MW5muKc2RtXGC+a+5annsUkA7vb4UNjjYvN+80f1KnRGriIwqDXqNY6yKFIZHNKIx4cBkPtjS/1WAzg7GIvAWVbPMi36WS/e9B+kLJNB5LAwba2vzGfExdc0Ka3FudcepIzfFtM0PqJaoxcIIz4AwYc3fzLEVKJI3Ot5SY1yL0cEglRwdceSYKlFpHzLJA6398KzR2ULT61LJU8JGK8efnoAJS5x/mQeWZH8k46t3tCuc5rMjnK2jEPlP8brC++baGf+u/DpQ2o/COZYHGgTsYqaoFRmwj9TINGgbQoLxXmFcL9sbY+eNXBPB739Cg3tbT4AeGiQBvx6uXBweaU4oI4gsIzwnWaCP1eUXnuGklYw41bUrdOocqahrpsAUyvLfGuMijc8WZ2vc8b6ZhZbZyvt7kXAxB6huVjnnH761TOs5Xd878T7lgbfZoz5T4R1+NiJiXzBPaF2OAcYmWHc17FPMBnvWWhjvNNkUC1sguczdFs8M6GJvalWAOneer5nZFhgLY9w7FXvsXOdhXsRf3TD6pMYdrA19ruPyTquhUUTYd6bR5pXmqolulqbrFfL/IzzPvMu9WV3+ZR91C9rMiyjgnV5mrzZcVhmMPnp8zbzLPND8y91IHDIrBeX+J+U71bgDbKu44pK+WP5o7d0OHQN7mEDCVCJjD3KlKBqhLKLAGayzR8DoUcbrEBwpJmdeqiy6M+qy5SNG0fKEuheKlfL3BmfDmFxVnetS8VKFUDMb1YiuFYs+ZnRlRhOJI3zjAV+YB5R01mCsKBhi3P10yDRJjUToOe4TiCkMUYhjOR7bhSgQ4D50058MZWJ/0OhGQcurQBxwA72/lKKNNQ6BNRbWcFDjqHQohbaKktn7wo/F8nO4TRYoFOb4GivxdET04BtHFxX4NRaZBsZm+yAaZIYjAUfunQehwp2ZnhYw093p5prHjXPlhAiMTNNm8sSYd8UoFlJfKJCIgisGwWW/wYJTE3Y10mH9rsM6MRjdZdV0iol5QZIi1FZGa++e43B+DfGDuoW4/ankaAWMT3Tg1a7UZAieaWIT9VyB1kkJJZfwlQhYroitrFB0qkZaNzxOKz2h8dXlYoShqzLR5YRlPPUTOHOoM3g+orzOKpoj6OG5/QKRQazlHpniMOqWIzlsVEUjaxch5ZtaZ1mC0rVTAm6kRKIFGp25miJi22+I9kTcqmhhby1mbNWsQTZkewdL2b7tEIi2fR41PZDqsu+se8wg4EOnzFHXNB5mgrf895gmI6tvUNT2kxrbO9ujRY07wN9uO9zHV13zSAAAAAElFTkSuQmCC>

[image13]: <data:image/png;base64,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>

[image14]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAB4AAAAYCAYAAADtaU2/AAABpElEQVR4Xu2UPShFYRjH//IRpRRCETIoC4WykDtILGZllp3Bx2SWSdmUTEhCkjKgDMRioKSUgUw2BsnH/3+e99x7znFvt9yN86tf3ffrOe/zvs97gZiYmL9EDV2kd7SZ9tILekn7A/OykU9H6Q1dhcUVeXTEqd8eDXSPtrrOF7pD6+kGvaaV/uQsjNMp2NoHOuP6m+gTXXJt70NztMfvIJ90gCboB92lJYHxTFTTZVoGW684Y25siH7BMvYooF1IBVb7ntbCNlVOC91YNjS3HbZOG1CGylQs0Ffa4do/6IYdVy5Es2uhz7CPJ9GxrMDuspTOwj7uMwwrFh8Vj8bbAn1RJhHOThsIHbNIwO7xAFZk50gtUHuL1rm2GIQFUeBM6F7fkUrgEJaxMk+ioGd0jZ7AdnUKO4UjRCa7tu5OhZMJneI+7EkpjhI7hp1oCBWPKrLYtSucyfeWhtCxRVAcrVWMKvoGu8KcUeXrzyYdE7Cr8J+RktKfUqM/IRf05uejnaSIbtNH2gkrxGnaF5z0W/RWlW2w4IKo+G7pJr2i6+HhmP/CN6ZWSJmI3lkfAAAAAElFTkSuQmCC>
# **Optimasi Arsitektur Autoclipper Local BMAD Pipeline Gratis dengan Groq API dan FFmpeg: Analisis Teknis Komprehensif Tahun 2026**

## **1\. Pendahuluan: Paradigma Baru dalam Rekayasa Konten Digital**

Lanskap media digital pada tahun 2026 telah mengalami transformasi fundamental yang didorong oleh dominasi algoritma video format pendek (*short-form video*). Platform seperti TikTok, YouTube Shorts, dan Instagram Reels kini tidak lagi sekadar menjadi saluran distribusi sekunder, melainkan telah berevolusi menjadi medan pertempuran utama bagi atensi audiens global. Pergeseran ini menciptakan tekanan yang belum pernah terjadi sebelumnya bagi kreator konten, pemasar, dan lembaga penyiaran untuk memproduksi konten bervolume tinggi dengan frekuensi yang ekstrem. Fenomena ini melahirkan kebutuhan mendesak akan otomatisasi dalam proses pasca-produksi, khususnya dalam teknik *clipping* atau pemotongan konten berdurasi panjang (seperti podcast, wawancara, dan *live stream*) menjadi segmen-segmen mikro yang memiliki potensi viralitas tinggi.

Sementara solusi berbasis *Software as a Service* (SaaS) menjamur di pasar, mereka sering kali hadir dengan biaya operasional yang prohibitif dan batasan laju (*rate limits*) yang mencekik skalabilitas bagi pengembang independen maupun perusahaan rintisan. Sebagai respons terhadap inefisiensi ekonomi dan teknis ini, komunitas rekayasa perangkat lunak telah beralih menuju arsitektur *local-first* yang memanfaatkan perangkat keras tingkat konsumen (terutama GPU NVIDIA) dan API generatif yang menawarkan skema *gratis* atau berbiaya rendah.

Laporan ini menyajikan analisis teknis yang mendalam mengenai arsitektur "BMAD"—sebuah kerangka kerja modular yang terdiri dari *Base Ingestion* (Ingesi Dasar), *Model Inference* (Inferensi Model), *Agentic Intelligence* (Kecerdasan Agen), dan *Delivery Rendering* (Rendering Pengiriman). Fokus utama laporan ini adalah optimasi pipa kerja (*pipeline*) autoclipper lokal yang memanfaatkan **Groq API** untuk inferensi *Large Language Model* (LLM) dengan latensi ultra-rendah dan **FFmpeg** untuk pemrosesan media terakselerasi perangkat keras. Analisis ini secara khusus membahas strategi untuk mengatasi pertahanan anti-bot YouTube pada tahun 2026, implementasi penyelarasan fonem presisi tinggi untuk takarir gaya karaoke, serta algoritma penilaian viralitas terbobot, dengan penekanan khusus pada optimasi untuk konten berbahasa Indonesia.

## **2\. Kerangka Kerja Arsitektur BMAD: Tinjauan Sistemik**

Transisi dari pengeditan video manual yang bergantung pada intuisi manusia menuju sistem otonom berbasis data memerlukan pendekatan arsitektural yang ketat. BMAD bukan sekadar akronim, melainkan sebuah filosofi desain yang memisahkan tanggung jawab pemrosesan menjadi empat lapisan terdistribusi yang digabungkan secara longgar (*loosely coupled*). Pendekatan ini memungkinkan setiap komponen untuk dioptimalkan, diganti, atau diskalakan secara independen tanpa mengganggu integritas sistem secara keseluruhan.

### **2.1 Lapisan Ingesi Dasar (Base Ingestion Layer)**

Lapisan pertama, *Base Ingestion* (B), berfungsi sebagai gerbang masuk bagi data mentah. Dalam konteks autoclipper tahun 2026, tugas ini jauh melampaui sekadar mengunduh file video. Lapisan ini harus mampu menavigasi ekosistem *Content Delivery Network* (CDN) yang semakin memusuhi lalu lintas non-manusia. Keberhasilan lapisan ini diukur dari kemampuannya untuk mempertahankan *uptime* pengunduhan dan meminimalkan latensi jaringan, sambil menghindari deteksi bot yang dapat menyebabkan pemblokiran alamat IP atau *throttling* bandwidth. Penggunaan alat seperti yt-dlp yang dikonfigurasi secara canggih menjadi prasyarat mutlak, di mana manajemen *Proof of Origin* (PO) Token dan otentikasi berbasis kue (*cookie*) menjadi mekanisme pertahanan utama melawan protokol keamanan platform distribusi video.

### **2.2 Lapisan Inferensi Model (Model Inference Layer)**

Setelah media berhasil diakuisisi, data tersebut masuk ke lapisan *Model Inference* (M), yang bertindak sebagai sistem persepsi dari pipa kerja ini. Di sinilah data audio yang tidak terstruktur ditransformasikan menjadi representasi semantik dan temporal yang terstruktur. Lapisan ini sangat bergantung pada akselerasi GPU lokal untuk menjalankan model-model *deep learning* yang berat secara komputasi namun krusial untuk akurasi. Komponen utamanya meliputi *Automatic Speech Recognition* (ASR) untuk transkripsi, *Voice Activity Detection* (VAD) untuk segmentasi sinyal suara, dan *Forced Alignment* untuk sinkronisasi waktu tingkat kata. Dalam konteks bahasa Indonesia, pemilihan model menjadi sangat kritikal mengingat nuansa linguistik dan aksen yang beragam, di mana model generik sering kali gagal memberikan akurasi yang memadai.

### **2.3 Lapisan Kecerdasan Agen (Agentic Intelligence Layer)**

Di atas lapisan persepsi terdapat lapisan kognitif, yaitu *Agentic Intelligence* (A). Lapisan ini menggantikan peran editor manusia dalam menentukan "apa yang menarik." Menggunakan LLM canggih seperti Llama 3.3 70B yang diakses melalui Groq API, lapisan ini menganalisis transkrip teks tidak hanya untuk memahami konten, tetapi untuk mendeteksi pola-pola psikologis yang memicu keterlibatan audiens, seperti *knowledge gaps*, kontroversi, atau humor. Keunggulan Groq dalam kecepatan inferensi (token per detik) memungkinkan analisis konteks panjang dilakukan dalam waktu nyaris seketika, memungkinkan evaluasi ribuan baris transkrip tanpa menjadi hambatan leher botol (*bottleneck*) dalam pipa kerja. Output dari lapisan ini adalah metadata terstruktur dalam format JSON yang berisi instruksi pemotongan yang presisi.

### **2.4 Lapisan Rendering Pengiriman (Delivery Rendering Layer)**

Lapisan terakhir, *Delivery Rendering* (D), adalah eksekutor yang mewujudkan instruksi dari lapisan agen menjadi aset visual final. Ini melibatkan manipulasi piksel tingkat rendah yang intensif sumber daya. Mengubah video format lanskap (16:9) menjadi potret (9:16) memerlukan teknik komposisi visual yang cerdas, seperti *blurred background stack*, untuk menjaga estetika visual. Selain itu, lapisan ini bertanggung jawab untuk "membakar" (*burn-in*) takarir dinamis yang telah disinkronisasi dengan sempurna. Penggunaan FFmpeg dengan filter kompleks yang berjalan di atas pipeline akselerasi perangkat keras (seperti NVIDIA NVENC) adalah kunci untuk mencapai kecepatan rendering yang melebihi waktu nyata (*faster than real-time*), menjadikan produksi massal layak secara ekonomi.

## **3\. Optimasi Ingesi Dasar: Menembus Pertahanan Platform Video 2026**

Stabilitas pipa kerja autoclipper sangat bergantung pada keandalan akuisisi konten. Pada tahun 2026, YouTube dan platform sejenis telah meningkatkan mekanisme pertahanan mereka secara signifikan, menjadikan metode pengunduhan tradisional usang dan berisiko tinggi. Strategi ingesi modern harus bersifat adaptif, meniru perilaku manusia, dan secara teknis canggih dalam menangani protokol otentikasi.

### **3.1 Mekanisme Proof of Origin (PO) Token**

Salah satu hambatan teknis terbesar yang muncul pada periode 2025-2026 adalah implementasi penuh *Proof of Origin* (PO) Token oleh YouTube pada antarmuka *Google Video Server* (GVS) dan API Pemutar (*Player API*). PO Token adalah parameter atestasi buram yang dihasilkan oleh penyedia integritas sisi klien (seperti *Play Integrity API* pada Android atau tantangan JavaScript khusus pada Web) untuk memverifikasi bahwa permintaan berasal dari klien asli yang tidak dimodifikasi. Tanpa PO Token yang valid, permintaan untuk format video berkualitas tinggi atau dari klien tertentu (seperti mweb atau ios) akan ditolak dengan kesalahan HTTP 403 Forbidden atau mengalami pembatasan kecepatan (*throttling*) yang parah hingga hanya beberapa kilobyte per detik.1

#### **3.1.1 Strategi Otomasi PO Token**

Untuk pipa kerja yang sepenuhnya otomatis, ekstraksi manual PO Token melalui konsol pengembang peramban adalah metode yang tidak berkelanjutan. Solusi rekayasa yang direkomendasikan adalah integrasi **plugin Penyedia PO Token** ke dalam ekosistem yt-dlp. Plugin seperti bgutil-ytdlp-pot-provider berfungsi dengan menjalankan sesi peramban tanpa kepala (*headless browser*) yang ringan atau memanfaatkan skrip yang telah direkayasa balik (BgUtils) untuk menghasilkan token valid secara dinamis saat *runtime*. Plugin ini mengaitkan dirinya ke dalam aliran permintaan ekstraktor, menyuntikkan parameter po\_token yang diperlukan ke dalam panggilan API GVS, sehingga mensimulasikan legitimasi permintaan.2

Bagi lingkungan yang tidak memungkinkan penggunaan plugin (misalnya, kontainer Docker minimalis), token dapat disahkan secara manual melalui argumen baris perintah. Namun, perlu dicatat bahwa token ini terikat pada sesi dan memiliki masa berlaku terbatas (biasanya sekitar 12 jam), yang mengharuskan adanya skrip penyegar (*refresher script*) eksternal yang berjalan secara berkala.

Bash

\--extractor-args "youtube:player-client=web,default;po\_token=web+\<NILAI\_TOKEN\_TERGENERASI\>"

Konfigurasi ini menginstruksikan yt-dlp untuk meniru klien web standar, yang pada tahun 2026 menawarkan keseimbangan terbaik antara stabilitas akses dan ketersediaan format video definisi tinggi.2

### **3.2 Evolusi Otentikasi: Dari OAuth2 ke Injeksi Kue**

Secara historis, protokol OAuth2 adalah standar emas untuk otentikasi skrip guna mengakses konten yang dibatasi usia atau khusus anggota. Namun, perubahan kebijakan keamanan platform pada tahun 2026 telah mendegradasi keandalan OAuth2 untuk alat pengikis otomatis. Upaya login sering kali memicu tantangan "Masuk untuk mengonfirmasi bahwa Anda bukan bot" yang mematikan aliran proses pipa kerja.1

Sebagai gantinya, protokol industri telah bergeser ke penggunaan **injeksi kue peramban** (*browser cookie injection*). Teknik ini melibatkan ekspor file kue dalam format Netscape dari sesi peramban yang bersih dan terotentikasi, yang kemudian diteruskan ke yt-dlp. Pendekatan ini memungkinkan alat untuk mewarisi status kepercayaan dari sesi peramban tanpa memicu mekanisme deteksi login yang agresif.

Untuk memitigasi risiko penandaan akun (*flagging*), sangat disarankan untuk menggunakan akun sekunder ("akun pembakar") atau Akun Merek (*Brand Account*) khusus untuk aktivitas pengikisan. Lebih lanjut, pipa kerja yang canggih harus mengimplementasikan rotasi kue, di mana sistem secara otomatis beralih di antara kumpulan sesi terotentikasi untuk mendistribusikan beban permintaan.

Bash

yt-dlp \--cookies cookies.txt \--user-agent "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36..." \<URL\>

Perintah di atas tidak hanya menyuntikkan kue tetapi juga menetapkan string *User-Agent* yang konsisten dengan sesi kue tersebut, memastikan bahwa sidik jari digital (Visitor ID) selaras dengan permintaan jaringan.2

### **3.3 Optimasi Kuota dan Efisiensi Bandwidth**

Efisiensi operasional menuntut penggunaan sumber daya jaringan yang bijaksana. Mengunduh video sumber dalam resolusi 4K atau 8K untuk tujuan pembuatan video vertikal 1080p adalah pemborosan *bandwidth* dan waktu pemrosesan yang tidak perlu. Pipa kerja harus dikonfigurasi untuk meminta format video terbaik yang tidak melebihi resolusi target.

Bash

\-f "bestvideo\[height\<=1080\]+bestaudio/best\[height\<=1080\]"

Selain itu, integrasi pengunduh eksternal seperti aria2c dapat secara drastis mengurangi waktu ingesi. aria2c mendukung pengunduhan multi-koneksi (*multi-connection downloading*), yang memecah file menjadi beberapa bagian dan mengunduhnya secara paralel. Teknik ini efektif untuk melewati pembatasan kecepatan per-koneksi yang sering diterapkan oleh ISP atau server konten.6

Perlu dicatat bahwa penggunaan API Data YouTube v3 untuk pencarian konten (metode search.list) memakan biaya kuota yang sangat tinggi (100 unit per permintaan) dibandingkan dengan batas harian gratis sebesar 10.000 unit. Oleh karena itu, strategi pencarian yang optimal adalah menggunakan yt-dlp untuk mengikis metadata daftar putar atau saluran (yang memakan "nol" unit kuota API) dan hanya menggunakan API resmi untuk operasi yang mutlak memerlukannya, seperti pengunggahan kembali konten final.7

## **4\. Inferensi Model: Mesin Persepsi Audio Presisi Tinggi**

Setelah media berhasil diakuisisi, tahap selanjutnya adalah mentransformasi data audio mentah menjadi informasi terstruktur yang dapat diproses oleh mesin. Tahap ini sangat kritis karena kualitas output akhir—terutama akurasi takarir dan ketepatan pemotongan—bergantung sepenuhnya pada fidelitas data yang dihasilkan di sini.

### **4.1 Deteksi Aktivitas Suara (VAD): Standar Emas Silero v6**

Sebelum transkripsi dimulai, sangat penting untuk memisahkan segmen yang berisi ucapan manusia dari keheningan, musik, atau kebisingan latar belakang. **Silero VAD v6** telah memantapkan posisinya sebagai standar industri *de facto* untuk tugas ini pada tahun 2026, mengungguli solusi berbasis WebRTC dan model komersial tertutup dalam hal akurasi pada lingkungan bising.10

Parameter activation\_threshold pada Silero VAD adalah variabel kunci yang harus disesuaikan secara dinamis. Nilai standar 0.5 sering kali terlalu konservatif untuk konten media sosial yang dinamis dan sering kali memiliki kualitas audio yang bervariasi (seperti wawancara di jalan atau rekaman permainan).

* **Strategi Ambang Dinamis:** Untuk konten "bising", ambang batas yang lebih rendah (0.3 \- 0.4) meningkatkan *recall*, memastikan bahwa ucapan yang lembut atau berbisik tidak terpotong. Sebaliknya, untuk podcast studio dengan rasio sinyal-ke-bising (*signal-to-noise ratio*) yang tinggi, ambang batas 0.6 dapat digunakan untuk menghasilkan potongan yang sangat ketat.12  
* **Jendela Konteks:** Silero beroperasi pada potongan audio (*chunks*) 30ms hingga 100ms. Untuk mencegah "geletuk" (*chattering*)—perpindahan cepat antara status bicara dan diam—pipa kerja harus mengimplementasikan buffer penghalusan, biasanya dengan menggabungkan segmen ucapan yang dipisahkan oleh jeda kurang dari 300ms.12

### **4.2 Transkripsi ASR: Evolusi Menuju Faster-Whisper Turbo**

Pilihan model ASR menentukan akurasi transkrip teks. Pada tahun 2026, ekosistem Whisper telah berkembang menjadi varian yang sangat terspesialisasi. **Faster-Whisper**, implementasi ulang yang dibangun di atas mesin inferensi CTranslate2, menawarkan efisiensi memori yang superior melalui kuantisasi 8-bit, memungkinkan model besar berjalan pada GPU konsumen dengan VRAM terbatas (misalnya, RTX 3060 6GB).13

Terobosan signifikan terjadi dengan dirilisnya model **Whisper Large-v3-Turbo**. Model ini secara drastis mengurangi jumlah lapisan dekoder dari 32 menjadi 4, mencapai kecepatan inferensi hingga 6 kali lebih cepat dibandingkan model Large-v3 standar, sambil mempertahankan tingkat kesalahan kata (*Word Error Rate* \- WER) yang kompetitif (\<10% pada dataset multibahasa). Tolok ukur (*benchmark*) menunjukkan bahwa Turbo adalah pilihan optimal untuk lintasan pertama transkripsi dalam pipa kerja bervolume tinggi, memberikan keseimbangan terbaik antara kecepatan dan akurasi semantik yang dibutuhkan oleh LLM.15

### **4.3 Keunggulan Linguistik Indonesia: Qwen3-ASR vs. Whisper**

Untuk kasus penggunaan spesifik bahasa Indonesia, riset terbaru tahun 2026 menunjukkan pergeseran dominasi dari model Whisper. Model **Qwen3-ASR** dan **Qwen3-ForcedAligner**, yang dirilis pada Januari 2026, telah menunjukkan kinerja *State-of-the-Art* (SOTA) untuk bahasa-bahasa Asia Tenggara. Qwen3-ASR mendukung 52 bahasa dan dialek, termasuk dukungan mendalam untuk bahasa Indonesia, yang sering kali mengungguli Whisper dalam menangani aksen lokal yang kental dan fenomena alih kode (*code-switching*)—percampuran antara bahasa Indonesia dan Inggris yang lazim dalam percakapan informal.17

Meskipun demikian, untuk menjaga kompatibilitas "gratis" dan kemudahan integrasi dalam ekosistem Python yang luas, **Faster-Whisper (Large-v3-Turbo)** tetap menjadi rekomendasi utama untuk transkripsi awal. Namun, untuk tahap penyelarasan waktu (*alignment*), integrasi Qwen3-ForcedAligner sangat disarankan bagi kreator yang menargetkan pasar Indonesia untuk mendapatkan presisi stempel waktu yang lebih baik.

### **4.4 Penyelarasan Paksa (Forced Alignment) dengan WhisperX**

Transkripsi standar Whisper menghasilkan stempel waktu pada tingkat segmen (kalimat), yang tidak cukup presisi untuk efek takarir karaoke ({\\k}) yang menuntut akurasi tingkat kata. Di sinilah **WhisperX** berperan vital. WhisperX menggunakan model fonemik terpisah (berbasis arsitektur Wav2Vec2) untuk melakukan *Forced Alignment*. Proses ini mencocokkan transkrip teks dengan gelombang audio untuk menurunkan stempel waktu awal dan akhir yang presisi untuk setiap kata.19

Dalam konteks bahasa Indonesia, sangat penting untuk memastikan bahwa model penyelarasan yang digunakan mendukung fonem bahasa tersebut. Jika model default Wav2Vec2 WhisperX kurang akurat, pengguna dapat memuat model khusus dari Hugging Face, seperti indonesian-nlp/wav2vec2-large-xlsr-indonesian, melalui argumen \--align\_model. Ini memastikan bahwa batas kata dideteksi dengan akurasi milidetik, yang merupakan prasyarat mutlak untuk animasi teks yang mulus.19

### **4.5 Analisis Akustik: Mendeteksi Viralitas Non-Verbal**

Transkrip teks saja tidak dapat menangkap keseluruhan nuansa viralitas. Pipa kerja BMAD yang canggih harus mengintegrasikan analisis fitur akustik:

* **Deteksi Tawa:** Menggunakan model seperti laughter-detection (berbasis ResNet) atau **YAMNet** (yang mengklasifikasikan 521 jenis peristiwa audio termasuk tawa, tepuk tangan, dan teriakan) memberikan sinyal kuat untuk konten komedi atau hiburan. Kehadiran tawa dengan kepercayaan tinggi harus diperlakukan sebagai pengali (*multiplier*) dalam skor viralitas.21  
* **Analisis Kenyaringan (Loudness/Arousal):** Analisis energi audio (RMS) dan kenyaringan perseptual (LUFS) membantu mengidentifikasi momen dengan gairah tinggi, seperti perdebatan panas atau teriakan kegembiraan. Lonjakan tiba-tiba dalam kenyaringan sering kali berkorelasi dengan "hook" emosional yang kuat.23

## **5\. Kecerdasan Agen: Otak Operasi dengan Groq dan Llama 3.3**

Lapisan "Kecerdasan" adalah pembeda utama antara pemotong video acak dan sistem kurasi konten otomatis. **Groq API** menjadi pendukung utama arsitektur ini dengan menyediakan akses ke model **Llama 3.3 70B** pada kecepatan yang mencengangkan (lebih dari 300 token per detik), memungkinkan pemrosesan transkrip berdurasi jam dalam hitungan detik, sering kali sepenuhnya dalam batas penggunaan tingkat gratis (*free tier*).25

### **5.1 Manajemen Jendela Konteks dan Tokenisasi**

Meskipun Llama 3.3 70B mendukung jendela konteks yang besar (128k token), mengirimkan seluruh transkrip podcast berdurasi 3 jam dalam satu permintaan adalah tidak efisien dan berisiko melampaui batas *Rate Limit* (Permintaan Per Menit). Strategi optimasi melibatkan:

1. **Pemotongan Jendela Geser (Sliding Window):** Memecah transkrip panjang menjadi segmen tumpang tindih berdurasi 15-30 menit. Hal ini memastikan konteks lokal terjaga tanpa membebani model.  
2. **Pra-pemrosesan Token:** Menghapus kata-kata pengisi (*filler words*) dan metadata stempel waktu yang berlebihan dari *input prompt* untuk menghemat ruang token, kemudian memetakan kembali hasil seleksi ke stempel waktu asli pasca-inferensi.

### **5.2 Rekayasa Prompt Sistem (System Prompt Engineering)**

Prompt sistem berfungsi sebagai "perangkat lunak" yang berjalan di atas "perangkat keras" LLM. Untuk mendeteksi kait viral (*viral hooks*), prompt harus dirancang untuk memaksakan persona "Editor Konten Viral" pada model.

**Praktik Terbaik Prompt Llama 3.3:**

* **Definisi Peran:** "Anda adalah ahli strategi konten viral yang mengkhususkan diri pada algoritma retensi TikTok/Shorts."  
* **Penegakan Format JSON:** Secara eksplisit meminta output dalam format JSON menggunakan skema yang ketat. Llama 3.3 70B menunjukkan kemampuan luar biasa dalam mematuhi skema JSON tanpa menghasilkan teks percakapan tambahan ("*conversational filler*"), yang memudahkan *parsing* deterministik oleh skrip orkestrator Python.27  
* **Kerangka Kerja Viral:** Instruksikan model untuk mencari pola *hook* spesifik:  
  * *Hook Negatif:* "Berhenti melakukan X..."  
  * *Hook Rahasia:* "Tidak ada yang memberitahumu ini..."  
  * *Hook Cerita:* "Saya hampir mati ketika...".28

**Contoh Prompt Sistem Teroptimasi:**

\<|start\_header\_id|\>system\<|end\_header\_id|\>

Anda adalah editor video ahli untuk TikTok/Shorts. Tujuan Anda adalah mengidentifikasi segmen dengan retensi tinggi (durasi 30-60 detik) dari transkrip berikut.

Kriteria Viralitas:

1. Hook Kuat: Kalimat pertama harus memicu rasa ingin tahu, kontroversi, atau emosi yang kuat.  
2. Mandiri: Klip harus dapat dipahami tanpa konteks eksternal.  
3. Payoff: Klip harus menyelesaikan hook atau memberikan wawasan yang berharga.

Keluarkan HANYA objek JSON dengan daftar klip: { "clips": \[ { "start\_time": (float), "end\_time": (float), "viral\_score": (int, 0-100), "hook\_type": (string), "reasoning": (string) } \] } \<|eot\_id|\> Struktur ini memanfaatkan kemampuan *Instruction Following* Llama 3.3 untuk menghasilkan output yang siap pakai bagi mesin.30

### **5.3 Matematika Viralitas: Algoritma Penilaian Terbobot**

Skor viralitas tidak boleh hanya bergantung pada "halusinasi" LLM. Pipa kerja yang optimal mengimplementasikan rumus penilaian terbobot yang menggabungkan sinyal semantik dan akustik:

![][image1]  
Di mana:

* ![][image2]: Skor (0-100) yang diberikan oleh Llama 3.3 berdasarkan analisis teks.  
* ![][image3]: Skor ternormalisasi berdasarkan puncak amplitudo audio (RMS) dan kepercayaan deteksi tawa/teriakan. Lonjakan energi audio diberi bobot positif.  
* ![][image4]: *Words Per Minute* (Kata Per Menit). Data empiris menunjukkan korelasi positif antara kecepatan bicara yang tinggi (densitas informasi tinggi) dengan retensi penonton pada format Shorts.  
* ![][image5]: Bobot yang ditetapkan untuk setiap faktor (misalnya, ![][image6], ![][image7], ![][image8]).

Pendekatan multi-modal ini memastikan bahwa klip yang dipilih tidak hanya menarik secara intelektual tetapi juga merangsang secara audiotori.32

## **6\. Rendering Pengiriman: Sintesis Visual dengan FFmpeg**

Tahap akhir adalah mengubah metadata stempel waktu menjadi aset video yang dipoles. Ini melibatkan manipulasi media yang kompleks menggunakan **FFmpeg**, dengan fokus pada konversi rasio aspek vertikal dan pembakaran takarir yang estetis.

### **6.1 Akselerasi GPU untuk Filter Kompleks**

Konversi video horizontal (16:9) ke vertikal (9:16) tanpa kehilangan konteks visual biasanya dilakukan dengan teknik *stacked blurred background*: video asli diletakkan di tengah, sementara latar belakang diisi oleh versi video yang sama yang diperbesar dan dikaburkan. Melakukan ini pada CPU (menggunakan filter boxblur) sangat lambat.

Untuk mencapai kinerja tinggi, seluruh rantai filter harus dijaga dalam memori GPU untuk menghindari penyalinan data *Host-to-Device* (H2D) dan *Device-to-Host* (D2H) yang mahal.

* **Scale\_cuda:** Melakukan pengubahan ukuran pada GPU.  
* **Overlay\_cuda:** Melakukan komposisi layer pada GPU.  
* **Hybrid Blur:** Karena filter boxblur standar sering kali hanya tersedia di CPU, strategi optimasi melibatkan penggunaan hwdownload (turun ke CPU) \-\> boxblur \-\> hwupload (kembali ke GPU) hanya untuk aliran latar belakang yang telah diperkecil resolusinya, atau menggunakan filter gblur jika dukungan OpenCL tersedia.

**Contoh Perintah FFmpeg Terakselerasi:**

Bash

ffmpeg \-hwaccel cuda \-hwaccel\_output\_format cuda \-i input.mp4 \\  
\-filter\_complex \\  
"\[0:v\]scale\_cuda=1920:1080:passthrough=0\[bg\]; \\  
 \[0:v\]scale\_cuda=1080:-1:passthrough=0\[fg\]; \\  
 \[bg\]hwdownload,format=nv12,boxblur=luma\_radius=20:luma\_power=1,hwupload\_cuda\[blurred\_bg\]; \\  
 \[blurred\_bg\]\[fg\]overlay\_cuda=0:(H-h)/2" \\  
\-c:v h264\_nvenc \-preset p4 \-cq 23 output.mp4

Konfigurasi ini memastikan bahwa operasi berat pengubahan ukuran dan *encoding* tetap berada di sirkuit NVENC yang terdedikasi.34

### **6.2 Takarir Dinamis: Efek Karaoke dan Format ASS**

Estetika viral tahun 2026 menuntut takarir yang dinamis, di mana kata yang sedang diucapkan disorot (*highlighted*). Efek ini diimplementasikan menggunakan format **Advanced Substation Alpha** (.ass) dengan tag karaoke {\\k}.

#### **6.2.1 Perhitungan Durasi Tag {\\k}**

Tag {\\k} dalam ASS menentukan durasi sebuah suku kata atau kata dalam satuan sentidetik (1/100 detik). Pipa kerja harus mengonversi stempel waktu presisi dari WhisperX menjadi format ini.

* **Sumber Data:** Stempel waktu tingkat kata dari JSON WhisperX (word.start, word.end).  
* **Rumus:**  
  ![][image9]  
* **Konstruksi Baris ASS:**  
  Baris dialog yang dihasilkan akan terlihat seperti:  
  Dialogue: 0,0:00:01.50,0:00:04.00,Default,,0,0,0,,{\\k25}Halo {\\k30}dunia {\\k45}digital  
  Ini menginstruksikan pemutar video untuk mengisi warna kata "Halo" selama 0.25 detik, lalu "dunia" selama 0.30 detik, dan seterusnya.

Skrip Python orkestrator bertanggung jawab untuk melakukan iterasi pada JSON, menghitung delta waktu, dan memformat string ASS ini, serta menangani pemutusan baris (*line breaking*) agar teks tidak melebihi lebar video vertikal.27

## **7\. Orkestrasi Pipa Kerja dan Implementasi Kode**

Menjahit semua komponen ini menjadi satu kesatuan memerlukan skrip orkestrator (biasanya Python) yang tangguh.

### **7.1 Alur Logika Orkestrator**

1. **Inisialisasi:** Memuat kunci API Groq, memverifikasi ketersediaan GPU (torch.cuda.is\_available()), dan memeriksa instalasi dependensi biner (FFmpeg, aria2c).  
2. **Ingesi:** Menjalankan yt-dlp sebagai sub-proses untuk mengunduh video dan audio secara terpisah (jika perlu) ke direktori sementara.  
3. **Pemrosesan Audio:**  
   * Ekstraksi audio ke format WAV (16kHz mono) untuk kompatibilitas Whisper.  
   * Eksekusi faster-whisper (model Turbo) untuk mendapatkan teks mentah.  
   * Eksekusi whisperx pada segmen yang relevan untuk mendapatkan penyelarasan waktu tingkat kata.  
4. **Analisis Agen:**  
   * Mengirimkan potongan transkrip ke Groq (Llama 3.3) dengan Prompt Sistem yang telah dirancang.  
   * Mem-parsing respons JSON untuk mengekstrak start\_time dan end\_time dari klip potensial.  
   * Menerapkan rumus skor terbobot untuk memfilter kandidat terbaik.  
5. **Loop Rendering:**  
   * Untuk setiap klip terpilih:  
     * Menghasilkan file .ass spesifik berdasarkan potongan waktu tersebut.  
     * Membangun perintah FFmpeg yang kompleks (Pemotongan \+ Filter Vertikal \+ Burn Subtitle).  
     * Mengeksekusi rendering menggunakan NVENC.  
6. **Pembersihan:** Menghapus file sementara untuk menjaga kebersihan disk.

### **7.2 Manajemen Sumber Daya**

Salah satu tantangan utama dalam sistem lokal adalah manajemen VRAM. Baik Whisper maupun proses *encoding* FFmpeg membutuhkan memori GPU.

* **Strategi:** Pastikan model Whisper dihapus secara eksplisit dari memori GPU (del model, gc.collect(), torch.cuda.empty\_cache()) sebelum perintah FFmpeg dijalankan, terutama pada kartu grafis dengan VRAM 8GB atau kurang.  
* **Konkurensi:** Gunakan pustaka asyncio Python untuk mengunduh video berikutnya di latar belakang saat video saat ini sedang dirender, memaksimalkan *throughput* pipa kerja.

## **8\. Kesimpulan**

Pembangunan autoclipper lokal "gratis" dengan arsitektur BMAD pada tahun 2026 bukan hanya sebuah kemungkinan teoretis, melainkan sebuah solusi teknik yang optimal bagi kreator yang menuntut kinerja tinggi tanpa biaya berulang. Dengan menggabungkan secara strategis kecepatan inferensi LPU Groq, presisi model Whisper yang disempurnakan, dan kekuatan pemrosesan media mentah FFmpeg, pengembang dapat menciptakan pabrik konten viral yang menyaingi alat SaaS tingkat perusahaan.

Kunci keberhasilan terletak pada penyetelan yang cermat dari setiap lapisan: mulai dari konfigurasi anti-deteksi pada yt-dlp, pemilihan model bahasa Indonesia yang tepat (seperti Qwen3 untuk kasus khusus), hingga kalkulasi sentidetik pada rendering takarir. Arsitektur ini memberikan kedaulatan penuh atas proses produksi, membebaskan kreator dari ketergantungan pada platform tertutup dan biaya langganan yang terus meningkat.

#### **Works cited**

1. yt-dlp Error: 'Sign in required' When Downloading YouTube Video \[closed\] \- Stack Overflow, accessed February 7, 2026, [https://stackoverflow.com/questions/79049216/yt-dlp-error-sign-in-required-when-downloading-youtube-video](https://stackoverflow.com/questions/79049216/yt-dlp-error-sign-in-required-when-downloading-youtube-video)  
2. PO Token Guide · yt-dlp/yt-dlp Wiki · GitHub, accessed February 7, 2026, [https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide](https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide)  
3. yt-dlp release 2025.01.15 : r/youtubedl \- Reddit, accessed February 7, 2026, [https://www.reddit.com/r/youtubedl/comments/1i2bpef/ytdlp\_release\_20250115/](https://www.reddit.com/r/youtubedl/comments/1i2bpef/ytdlp_release_20250115/)  
4. Clarifications of PO Token process · Issue \#11053 · yt-dlp/yt-dlp \- GitHub, accessed February 7, 2026, [https://github.com/yt-dlp/yt-dlp/issues/11053](https://github.com/yt-dlp/yt-dlp/issues/11053)  
5. A plugin that enables OAuth2 authentication for YouTube extractors in yt-dlp. \- GitHub, accessed February 7, 2026, [https://github.com/devineparadox/yt-dlp-youtube-oauth2](https://github.com/devineparadox/yt-dlp-youtube-oauth2)  
6. Bypassing Throttling on YouTube Downloads with yt-dlp : r/youtubedl \- Reddit, accessed February 7, 2026, [https://www.reddit.com/r/youtubedl/comments/1ec2f18/bypassing\_throttling\_on\_youtube\_downloads\_with/](https://www.reddit.com/r/youtubedl/comments/1ec2f18/bypassing_throttling_on_youtube_downloads_with/)  
7. YouTube Data API Free Tier: Master Limits & Cost-Savings \- Globus, accessed February 7, 2026, [https://dac0fc.8540.data.globus.org/valid-pics/youtube-data-api-free-tier-master-limits-and-cost-savings-1764807140](https://dac0fc.8540.data.globus.org/valid-pics/youtube-data-api-free-tier-master-limits-and-cost-savings-1764807140)  
8. Your Complete Guide to YouTube Data API v3 – Quotas, Methods, and More \- Elfsight, accessed February 7, 2026, [https://elfsight.com/blog/youtube-data-api-v3-limits-operations-resources-methods-etc/](https://elfsight.com/blog/youtube-data-api-v3-limits-operations-resources-methods-etc/)  
9. How can I calculate my YouTube API usage? \- Stack Overflow, accessed February 7, 2026, [https://stackoverflow.com/questions/15568405/how-can-i-calculate-my-youtube-api-usage](https://stackoverflow.com/questions/15568405/how-can-i-calculate-my-youtube-api-usage)  
10. Quality Metrics · snakers4/silero-vad Wiki \- GitHub, accessed February 7, 2026, [https://github.com/snakers4/silero-vad/wiki/Quality-Metrics](https://github.com/snakers4/silero-vad/wiki/Quality-Metrics)  
11. Quality Metrics · snakers4/silero-vad Wiki \- GitHub, accessed February 7, 2026, [https://github.com/snakers4/silero-vad/wiki/Quality-Metrics/7a0eb82468f5e58f46c7224a53bc3ec29facbcdd](https://github.com/snakers4/silero-vad/wiki/Quality-Metrics/7a0eb82468f5e58f46c7224a53bc3ec29facbcdd)  
12. Silero VAD plugin \- LiveKit Documentation, accessed February 7, 2026, [https://docs.livekit.io/agents/logic/turns/vad/](https://docs.livekit.io/agents/logic/turns/vad/)  
13. Choosing between Whisper variants: faster-whisper, insanely-fast-whisper, WhisperX, accessed February 7, 2026, [https://modal.com/blog/choosing-whisper-variants](https://modal.com/blog/choosing-whisper-variants)  
14. Faster Whisper transcription with CTranslate2 \- GitHub, accessed February 7, 2026, [https://github.com/SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper)  
15. Best open source speech-to-text (STT) model in 2026 (with benchmarks) | Blog \- Northflank, accessed February 7, 2026, [https://northflank.com/blog/best-open-source-speech-to-text-stt-model-in-2026-benchmarks](https://northflank.com/blog/best-open-source-speech-to-text-stt-model-in-2026-benchmarks)  
16. Benchmark faster whisper turbo v3 · Issue \#1030 \- GitHub, accessed February 7, 2026, [https://github.com/SYSTRAN/faster-whisper/issues/1030](https://github.com/SYSTRAN/faster-whisper/issues/1030)  
17. Qwen3-ASR & Qwen3-ForcedAligner is Now Open Sourced: Robust, Streaming and Multilingual\!, accessed February 7, 2026, [https://qwen.ai/blog?id=qwen3asr](https://qwen.ai/blog?id=qwen3asr)  
18. Qwen3-ASR Technical Report \- arXiv, accessed February 7, 2026, [https://arxiv.org/html/2601.21337v2](https://arxiv.org/html/2601.21337v2)  
19. WhisperX: Automatic Speech Recognition with Word-level Timestamps (& Diarization) \- GitHub, accessed February 7, 2026, [https://github.com/m-bain/whisperX](https://github.com/m-bain/whisperX)  
20. I compared the different open source whisper packages for long-form transcription \- Reddit, accessed February 7, 2026, [https://www.reddit.com/r/LocalLLaMA/comments/1brqwun/i\_compared\_the\_different\_open\_source\_whisper/](https://www.reddit.com/r/LocalLLaMA/comments/1brqwun/i_compared_the_different_open_source_whisper/)  
21. Transfer learning with YAMNet for environmental sound classification | TensorFlow Core, accessed February 7, 2026, [https://www.tensorflow.org/tutorials/audio/transfer\_learning\_audio](https://www.tensorflow.org/tutorials/audio/transfer_learning_audio)  
22. jrgillick/laughter-detection \- GitHub, accessed February 7, 2026, [https://github.com/jrgillick/laughter-detection](https://github.com/jrgillick/laughter-detection)  
23. The Difference Between Peak, True Peak, LUFS, and RMS: How to Measure Loudness for Spotify, Apple Music, YouTube and Tidal \- Piano For Producers, accessed February 7, 2026, [https://pianoforproducers.com/loudness/](https://pianoforproducers.com/loudness/)  
24. LUFS vs Peak vs RMS \- what are they, what's the difference and when you should use them, accessed February 7, 2026, [https://mixdownmag.com.au/features/peak-vs-rms-vs-lufs-what-are-they-whats-the-difference-and-when-you-should-use-them/](https://mixdownmag.com.au/features/peak-vs-rms-vs-lufs-what-are-they-whats-the-difference-and-when-you-should-use-them/)  
25. Rate Limits \- GroqDocs \- Groq Console, accessed February 7, 2026, [https://console.groq.com/docs/rate-limits](https://console.groq.com/docs/rate-limits)  
26. What are the rate limits for the Groq API, for the Free and Dev tier plans?, accessed February 7, 2026, [https://community.groq.com/t/what-are-the-rate-limits-for-the-groq-api-for-the-free-and-dev-tier-plans/42](https://community.groq.com/t/what-are-the-rate-limits-for-the-groq-api-for-the-free-and-dev-tier-plans/42)  
27. Llama-3-70B is insanely good at following format instructions—if you don't like boilerplate talk, it avoids it and keeps the responses to the point : r/LocalLLaMA \- Reddit, accessed February 7, 2026, [https://www.reddit.com/r/LocalLLaMA/comments/1canrjq/llama370b\_is\_insanely\_good\_at\_following\_format/](https://www.reddit.com/r/LocalLLaMA/comments/1canrjq/llama370b_is_insanely_good_at_following_format/)  
28. Viral Hooks: UGC Hooks to Stop the Scroll \- Favoured., accessed February 7, 2026, [https://favoured.co.uk/viral-hooks-ugc-hooks-to-stop-the-scroll/](https://favoured.co.uk/viral-hooks-ugc-hooks-to-stop-the-scroll/)  
29. Top 14 TikTok Hooks for 84.3% More Engagement (2026) \- SendShort, accessed February 7, 2026, [https://sendshort.ai/guides/tiktok-hooks/](https://sendshort.ai/guides/tiktok-hooks/)  
30. langgptai/awesome-llama-prompts: LLM prompts, llama3 prompts, llama2 prompts \- GitHub, accessed February 7, 2026, [https://github.com/langgptai/awesome-llama-prompts](https://github.com/langgptai/awesome-llama-prompts)  
31. Prompt Engineering with Llama 3.3 | by Tahir | Medium, accessed February 7, 2026, [https://medium.com/@tahirbalarabe2/prompt-engineering-with-llama-3-3-032daa5999f7](https://medium.com/@tahirbalarabe2/prompt-engineering-with-llama-3-3-032daa5999f7)  
32. What is Virality Score and How is it Calculated? \- quso.ai Help Center, accessed February 7, 2026, [https://helpdesk.quso.ai/help/virality-scrore](https://helpdesk.quso.ai/help/virality-scrore)  
33. Building an Engagement Scoring Model for Analytics Data: A step-by-step guide \- Accrease, accessed February 7, 2026, [https://accrease.com/articles/building-an-engagement-scoring-model-for-analytics-data-a-step-by-step-guide/](https://accrease.com/articles/building-an-engagement-scoring-model-for-analytics-data-a-step-by-step-guide/)  
34. FFmpeg & CUDA \- scale video and overlay image \- Super User, accessed February 7, 2026, [https://superuser.com/questions/1768422/ffmpeg-cuda-scale-video-and-overlay-image](https://superuser.com/questions/1768422/ffmpeg-cuda-scale-video-and-overlay-image)  
35. ass (“Advanced SubStation Alpha” (v4.00+)) — ffmpeg examples \- Bitbucket, accessed February 7, 2026, [https://hhsprings.bitbucket.io/docs/programming/examples/ffmpeg/subtitle/ass.html](https://hhsprings.bitbucket.io/docs/programming/examples/ffmpeg/subtitle/ass.html)  
36. ASS Override Tags \- Aegisub, accessed February 7, 2026, [https://aegisub.org/docs/latest/ass\_tags/](https://aegisub.org/docs/latest/ass_tags/)  
37. Issue with word-level timestamp with WhisperX V2 · Issue \#163 · m ..., accessed February 7, 2026, [https://github.com/m-bain/whisperX/issues/163](https://github.com/m-bain/whisperX/issues/163)

[image1]: <data:image/png;base64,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>

[image2]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEQAAAAZCAYAAACIA4ibAAADHUlEQVR4Xu2XWahOURTHlwyRechQykdJRIkQGUoyFQkl5Mk85UGGyIMoJTKEKIUnUZIkonQN5YEyJKS8SAlJigcp/H+tve+3z7mfcq+Lm+/869f99nD2WXvttdbZ16xQoUJ/UM1Eq3xnNaiNeCleidfioRglNoqlybyqUEdxWXRJ+saId+KTGJH0//fqax4VW/ID0mxxwjxtqkbTxHdxKD8grTB3SlVprPhq7hTSpHV2uPpEMb1o7pDIYzHRqixVUuGUVZZ1yhcxLp1UjWophon75k45GPqJlHniprgmVoohYawpqbkYKTqIkjggjojuyZyfik3OF73yA9JU8U0cD+2Z4qi5wxC1Znj4/a+V1jxs+izWhvZ48cgq77GOuolLVnlyLLTLQ/uUZb82OLMpOKRdIIoI6W9eAhA2PrDKe6wjLlvPRL9cP5vdIZ6K3qGPSLlu2YtbKflN5PQQXa1ciPlLmxMkZGN0xTbGR8W5GJ5ukLlxzU6BVHMsOz+uE/vq5RBOnzrB5qOxsVYQdrwsirz8YD7/rliXjA0VV8QksV0cFu3FNvN1yGFC+I5YbF5/tppHJzdk3rnf/B400PzGjFiXZ/ji7TZP7/NifRjn/nTV/OK4wdx5a8zfuSnMSR2ySNSYr1tHLcQZc2ecFc/NN0LBJGomlKfWapA4Kd6YO4ZTJjRxxsIwhzS8beV0ItXYKCdWY24wwkAMZR4O2SyWhTHSlXUQ4y/E4NCeYb5OjADaaYQg3pl3SB+rfBOvFQ4ZYG4MlMQs8xNKQzmqrWXvJBRVnMD89+KJuaE3zJ1LtKBoXHQIG0CpQxAROlnsM4+KGOL5kG+IQ3AodnHwjabV5mkQhXN4KfWH/4zjRvP6FYcwRujvNI84+urrkNFWri95hxDxHGBN6GsUcXJ4mL9zxV4r152e4oL5nYWUIJ9xHnXio7lB1Ahym9NfII6Zf8VumRt72rwWLBF7zNN5ShhnHvN5judZh/VwAEV/l5WdHt95T0wX55LnqTlvzS+gv634tcEITotKnhcG5cO3PmLthjzf2bLpXKhQoUJ/VT8AHIObkj8+6pwAAAAASUVORK5CYII=>

[image3]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADoAAAAZCAYAAABggz2wAAACrUlEQVR4Xu2XS8hNURiGP7lEyT2XUg6FFOUSSqRkQCExQMoEkalbLplgYMBATCRCyiUjycDQxKXcIiKFyEAGRJFc3se3Vmftdc5/Bvrz28d+62nv9a19e9f61rf3NqtU6b9QN9ErD5ZZfcQr8Vq8FffFTLFNrE+OK7X6i6tiUBKbJd6JT2J6Ei+tRpvP4s68Q1omTpqnb+m1UPwUR/IOaaO52bbQbPHN3Czp2rvY3T6iCF02Nxp5KOZZm6RsKsxusqLZr2JOelA7qaeYKu6amz1c7P4tUvtiHuxiHRM78mAUablKjMg7pAXihzied0gTxPs82MU6KE7lwagh4oo1NxoL1Ia8Q1oj7pif/69ou7UwykfAEzEmizPTe8VjMTLrI23pWyLmZ32cN1j0FQOsWL27i6FhG8UyIcY2thm8eAzXGmZ+vfQYYhBjqKVRZot1yIPHk3jYFeKzWB5iqSaKLWKgNa5fitkHcV2cES/EKPPBOmf+Pr4U2rWw/1FME5PDeZxDhvE8i8yXCW8EjmFQbomloe+GmGSuDo32EOfNTV4QT8VRcc18lufWDy1orXlao0fWmL7cjC8pZoMPkX7mD7o69LOlTZXH8ANzE4jtPXOjMDbEuR+GuObpsI/2W32wWxodbz6DUDMfKUYwTa9UPByzcNa8ylGs8vTlZtw0imXBD8Li0GbL5yYmMYOxZkaZUa7/RmwObYRZBpsiyQ9INNeh0T9RTNuo29aYvp1llMGumS8HzK4UU8Rz8zcCk5Oa6xSjFJYT4ru4af4AiK8n1jhrizRlzWOK1N9q9WI03Py9uztsaSNmiYE6INaZZ8kX86U0Q+wzT3XW9zjzlGUguPYucUg8E3vES/N7N3tL/HVRPZuJgYyVld9FxIzS5reR2YsiTl1IK26lSpVKql8WK4N40i5eiwAAAABJRU5ErkJggg==>

[image4]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAZCAYAAAB3oa15AAACmUlEQVR4Xu2WS8iNQRzGH7lHIV8uuR2sSCgLFqIksWAhRDZKuZRLyZfLilDYiKxckiSElQULi5OEslBySymkLIRSSnJ7Hs+Md84455Qv9J46T/06Z+bMed//M/Of/wzQVlv/Vb1It7yzjBpG3pCX5DXZR6aQ46RfMq6UmkAeke6h3ZccI99gI6XWXDjQhVn/cHKLjMv6S6dt5DtZlfUPIQfh1Si1VsIGPpLxKNKoZTSSPIZNiM/kEFpg46ZSvu9FYUKcID3SQa2gAWQT+UpewMamwhUpsppUyOGkLS3Ixoj0f2IpipWtoHjGATI49Kc6Av++nwzMfvs5u3pg/zr9l1AYkEaTJ/AL4x4ZAa9SbPcka8jm8F2aRd6T+aHdSR6QMaGtcWfIJ7I89KV6RXahwb5U7uvPuQGdumfJHXhFYt9RUkUxXn0PSUdoS+tgY1HT4INRn9JQ8gye2ag95CQ5h9qUHURuwFWyrlT/76E2AGkUeQoHk0qz+A61wahy6TmSXrgdtUHkBvQumT79a4QNLIFXfFLSPxuesIYGdsIH2AoUdx3VfKXFdRSzH6WZfY7igUoPBRNP6hlkUfgelRuYDl9X0nEyoPJ9jWwIfYpnI5oY6EMuky3kJrwSu+HllYF6JVQPPQW/SEa3wqlwF5799fj91FbgH8h9OBil5sR0AGxAe20tirQdSxajiYHeZDIclDaI7kJaRqVFM2mjvSVzyA44fRSgKpDaedmVAaVZfk1JFQ0oaBWKmWQZnE5VNDDQVeklqgwXyDzYsA5BpVyePtKfGJB5bWStsvaf2lX8ZQOSrh5pxVDgV+C0TKVz4Cp8KN4O7VQVcp58gVNY5402+UV4YtTWrUCrUvcc6Kq0P9JUy9tttdXWP9YPS1WEPPN5b5MAAAAASUVORK5CYII=>

[image5]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABUAAAAZCAYAAADe1WXtAAABVUlEQVR4Xu2TsStFcRTHj6LIG5QiUayiJEn5DwysFquUTT0pWZXVipRByibZ3x9hk8FkkJER30/nd93jx3tdA9P91KfuPb/f77zfOec+s5q/oFduy6PgnuyXE/IwW8MlDoruLH4gB1jokoNyU77Jh/ROnB8clzfyXV7JadngYNrDj77IXfNLEPtkUj6bJ430yWvzpGfZGpyY7/mREfOEj1l8Td6ZJz23rzfpkbPh/RvD8t68lIIxeSnXzZO2rCwdViwrN4fNLfma3tnMwDg4n+KsF0np+2l6bkuRlBvBnDw2L5FnKqASKoItuZqe28LN6BlJaTwDmEprcYj0nnjHAUWYLkm5QdPKfhVDJPGM+WfE7Suxb570Qg6FeJGUFrCHXnccUGTHPCnDicR+35p/FZXZMD/IcCIxKd/tr1iWT3nQyiHyz6o0nMioXMyDiQXz9Zqa/+YDFZZE5TDWO1sAAAAASUVORK5CYII=>

[image6]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGMAAAAZCAYAAAAlgpAyAAAD7UlEQVR4Xu2YXYhVVRTH/2JBYmagWKHSVUMIFYsmxIiefFDLCBUKlHoQP/CLlCIIH4ZC7CWiMBCLogcRdaBEfLEe5kmlN8GPB41UUh9CorAwIm397jpr7r5n9h1n8DpzG88P/txz1j7nnnP2/+y11z5SRUVFRUXF4HnI9K5pb0njTTXTp5m2JZxoPGDamsQ/Mj1atI1mxpimmBYWv+wPhidMDyb7nPdYGiMwybTRdMt0yfRKEceoJ01HTbdNh01zTQ/Xz/RjaqY/Te8X24O9sf8rj5u+Nx0zvWXabzppmp0e1IJvTP+azsvPuWE6qEZ/9vG06brcDBwMxpmOyM3gz8rMkR9zP7BI/sIuL8VfNP1diuWg/96U9+/YUlsTHIAR10wzk/hquZOYsU/Nbz7Da0+yP9rZKe+HSNPBc/LscKesgBnLysEc5K6f5H/Kn8M0+TBaK7+JXjUPqVdNO5L90QzzY4+a+yeYb/pDmXRTIsyYbupS8/zRBH/Ua/rL9LzcZTqaDmefOO1xQeaZr+QTWCcy2fSaaeUQNK9+Zp7on5wZkVXS9J4DMy6aPpP3Hdv0bT/iYowA3OOCX8jdi2HIyGEEwTbT68V2J9KJZnxuWlFs06/fmq6anuo7ooCRwJwQZnwpn5yhPLkTpz0m7pr6l8DlvPpM0obYT1mTtDEaU7i3dUVb7r+Hg3aYUeY9eX93l+J1GEY0bje9o8aEFBfDEPIjHV++IZw+YDohT2E5iHNMq1z5kumyvOybmMRnyCu6K6ZZSXw4ocynxM+ZQcFD4TOhFE/hmUnp6bOHGeXCqE5UC5+oeS4IM7gRjmEu6Xey3MxetZ7IiHNMK3jIj03n5AuqYKn8mkN5+9qdpoBcH5kjJdI4k3wruuXnsi6J4wY0IxpvluLpfHJaXmXlaIcZW+Q3vLuIkQo3yWv7kTZjsXydsaoUj/VHwD2SSh9JYvGiv52JbU5ifayXN1LOpqRmsO5oRTvM2CB/6FNF7FnTy/K3cShm3AuiH+ifSDe80R/KRzPwGekHeV8xkgJG+ndqpF9S9o/y87IvNw/8qxoTd8AFGUrk7YFW2+0yg7eaEQiYTwXXCWYAxcxZeWnKaNpl+kWNtEpfkWr/ka+2A+J8cjoj/57HsxyXFz9ZpppeUCZ/GQvk7QORM4O5J4ZmzgxSwxvFdpgB3fKO58a5n04xAxgVXXIzKDpaFSQ5GBE8C6YO+EnkbsmZwUUpWyFnBvmWtASpGbxpzB88NHSSGR1NTf6N6nd5mvta3umUolF9sK44ZPpZvlagxP1NjVKR+eqCfKX/gbyUZGKLT/ykLb549mhk1hkVFRUVFRUVFf35D8I6581fV53aAAAAAElFTkSuQmCC>

[image7]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGoAAAAZCAYAAADZl7v4AAAEJ0lEQVR4Xu2ZW4hOURTHl1BE7rlEkXhwC7lFpNxKIrlEkReJhHJLuUVSeMOTe5QURkkixMiTS0qNPMgDKUnIA0m5rN+ss+bsb/vONzMyzcd3fvVvztmXc76z1t5r7b1HJCcnJycnp3xpo9qsOhpou6qdqp/qYFSHZtJRaRWV71N1SuoqFb5/gqqPqmVUV4oWqq6qXpLRzxusVv1QvUzuKceJfVVXVT9Vl1VDVe1re1obHPlZtVXMsZRVIgzsU6pHquWqw6qnqslhowxw6h1VlWqj6pNqkWTYcpDqvZijQtqqrog56nRUB8fF2lQybjsGa0h/1RvVrqg8hBmEzbHv7KTsbHK/xRuFeAceHLJU9VysIw8IvdxaNTK4r1SWiNlnQ1TuNr0XlYdgw52qC2IzC2jP8xZ7o5AeqhdiYcyh43nVCrGO1ZKGPZgjGdOzwtgrhTPCcZvGUao+8MEtVce4AnBAtepLco8DWFTgjDFJOfXuKPLYyeT6X6Kbaq5qQSM0rLZnNqSEYo5ym4aDPwtm1lTVOtUlVc/C6hR/KC+EUapjYg/gmpcxOhglsF4s4f1rlKujyPOspgmjd1WDC6tTmEGexOjEImFIUhcuNIi7lJdaRLBaJOZOjCsaiG8ZTqjGJWUsWceqOnijMuJvOCqEdPNdNT+ucPyFzJRNkuYfT4o4a7jYkpxZloU79lBc0QhwyE1JP95n9dq6FuUD31nMUZ1VD1Wvo/L6YFHC856IpZjf8KR4TtU9KHdHYSjakLtKLSKWqR6L7SMINX8KA8c/nhk1ULJncUNpitC3Uoovp91uOCuLSWJ2wq6kGeCbed5HyXg3L6IBC4iQMH/VSLqMLAZha4/YM3DstMLq2p17eHrBdbiSBPIgPzp0FAOD0RW3xRi8s6E0haM4BMCoGDskjiwMsumqAXUtLIVgV08r4H7IHOg+MtyzTugo9lWl4EdvknTah+GP57NPwwEYd5vYLtxHIs7ghIT9wwGxkOGOWiPmeG/Lb9wtlsOIALOS8uaAozQM/kAKQxW2+iDpXtNDWuiAeWLfRVuPUteTdpxSFAWjvIsLJV1ocEJRX+jh+MQXEbvk91HB7h1HOVy78cerniXXPjjCuB+2XSWWdIETAEKtL36aA5bT7H2uig00jPxWtVBSBxBdvqnOSGpHBhwD9pVqv1jfr2KLqXjC1NFb7ECxGIxc6kvBy6vEnMoh7Q2x88Mw/GHoLEfxtzq5LuUoRvDF5B48FzA6mxPyKOGOcDlD7PyvobC5pQ99GxPK/wgPe06x8Pc/O6rsYUHAKQVr//tip+jABq5GLN76eddo1W2xjd0OsZCFkclfhAhyFHVHxOK7O8Dz2SPVCLGwQBil3zXVFMn562Bk8hahgikfx2ISMnXMyKL/mwnoIqW3Cjk5OTk5OTlNyC/yufYiTgTZZQAAAABJRU5ErkJggg==>

[image8]: <data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAHgAAAAZCAYAAAD6zOotAAAEp0lEQVR4Xu2Ze8ieYxzHv7KJGHPIoY29FkrIKRb5Z0Ik/sDaHPKPHNIo53JI2sQ/K9YcQkmSHP6gpVhrPctK8Q9yiiRS0kKJtQj7fd7f9Xuf676e+37eg2e9W7u+9e157+t0X/f1vX6H63qlioqKioqKitnCvsZ7jM9lfNC4v3HM+GRRBy+ho+H2ovxx4/xUVzE9zDUebzzDeEBRNxnoe4zxUONeRd14ARW3Gv81fp+eKUf8RcZ3jP8Z3zaerP4ExuQb4E/j/el54AUVk+J843fGtcYbjB+nvzGyyUDfz42vyTX60nhao0XCicZf5ALn2M+4Xt75paLuJOML8jYVMwNC/mhcWJQ/msqPLcpz0AZd1hnnyI3rxVTGuA0cJRf3p6L8OuM38k6vqGmhzxpPz54rpoeDjR8ZvzUeUdTdJ1/zK4ryHGvkbTaqb+3R7y3jPqlsHLyAF+FuA+yq1403yjv11IwPxOrqkmeOxXKD6mkw7t4pX3ME6wKiXiw3zkBYNZ61AV7QM25LzwiHgJcbz0rl1MdEiNOHp7/3FJxrvGoavFTD4+iZcoPqaVDgy9QeFocBTT40/mO8sKibEJhBAS9/Xp6hxURyV3JH+t2TsKsLfJc8Ub5XLZ6VAmIsg5I0YeIkUSBPwHAHkVwF2o5a8GnjsqzdKME8TlHLh+xGGLXAuPuVGrImDMagy413q98wEjBEPlV+NGJyOWi7Qu7KcengIHn8bk3b/yeY69dqhoml8s22uyAMp6dBga+Va8Hxcyo4Wx5OO8UFEaBfVXPhQmB2G226kit2XVh5jk80+nhNvDk6e2aBVqffnYVRu+jD5GfYtjWLbBihJwMGtDl7PkG+FntnZeOIQdkJOfL4/JkGz2yBLoE5z92cPRPXieX5zQu/WB91bAZ+czAHxsUrANrSLj7iSuN7qV2ANvTJ2wXK8aaCUQvMN6+Tu1Yy6hycY7FurBwwV24QD5xo4VhkfNN4XFaGfquy5wkgAiK2LW5PXse5uAtdAr+vfixht71rvMD4iPEp4zzjQ/KYzSa7zfiB+huJsyBeg49h4mPys1+8iw/fYNwqP+iTDyDup8Zz5N9F+5hXOd5sglD3u5rrGtnwM/ILDDYJ82f98wsM5k+Y+tX4QyLGRBbdavkIxCKVYKeRgHGjNezWqkvgnlxg+iJuvBwXtUX9eM5u5l2xoRgPkNBdnepibPpwpRfPtO2pacG8k3oWiV0eXqRtvNkCc7je+LM8CyaP4WoYb3RI1maN8e/UNsB3IHpJ2p2XtZvAArkbasMSef0wdAnM8YqdF0nFF3IxNst3INYM4lBfCozF/WX8Q54fgKkITIzmOPeyfJfH+G3jzTYIFRfJXTsxFFF3OXQJ/Jv84B03NyFciS6BcVFc6/G8SW6RwwTGLfNfLTYPWT/AmmP8tvEqhiDOwcRN/D/ukHMw96FfqZngHCn/rxQWvVLeb57xAXnba4xPyDN2xiO+EovekLsv3DhxnLi+3fiw/P3Ea+LWY3IhEY0YfIs88+fShuebNDhexU4Alpa702FAQFwWMalMAHOwkbDMcG+0Jc6XGfRUx6uoqKioqKiomBF2AIBGErZ+8u1/AAAAAElFTkSuQmCC>

[image9]: <data:image/png;base64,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>
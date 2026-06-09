# BMAD Migration Guide - Panduan Lengkap

## 📦 File Batch yang Sudah Dibuat

### 1. `migrate_to_d.bat` - Migrasi Otomatis ke D:\BMAD
Pindah BMAD ke `D:\BMAD` (path default, simpel)

### 2. `migrate_to_d_custom.bat` - Migrasi dengan Path Custom
Pindah BMAD ke path bebas yang Anda tentukan (misal: `D:\Projects\BMAD`)

### 3. `verify_migration.bat` - Verifikasi Hasil Migrasi
Cek apakah semua file sudah lengkap setelah migrasi

---

## 🚀 Cara Pakai

### Opsi A: Migrasi ke D:\BMAD (Recommended)
```cmd
1. Double-click: migrate_to_d.bat
2. Tekan Enter untuk konfirmasi
3. Tunggu sampai selesai (sekitar 2-5 menit)
4. Double-click: verify_migration.bat
5. Masukkan path: D:\BMAD
```

### Opsi B: Migrasi ke Path Custom
```cmd
1. Double-click: migrate_to_d_custom.bat
2. Masukkan path tujuan (misal: D:\data\jonatan\BMAD)
3. Tekan Enter untuk konfirmasi
4. Tunggu sampai selesai
5. Double-click: verify_migration.bat
6. Masukkan path yang sama dengan step 2
```

---

## ✅ Setelah Migrasi Selesai

### 1. Test BMAD di D: Drive
```cmd
# Buka Command Prompt
cd /d D:\BMAD  # atau path custom Anda
activate_bmad.bat

# Test apakah BMAD jalan
python runner.py --help
```

### 2. Test Smart Mode (Optional)
```cmd
# Test dengan video pendek (5-10 menit)
python runner.py --youtube_url "https://youtu.be/SHORT_VIDEO" --job_id test_d_drive --mode smart

# Cek hasil di:
D:\BMAD\runtime\jobs\test_d_drive\output\
```

### 3. Kalau Semua OK, Hapus C: Drive Copy
```cmd
# HATI-HATI! Pastikan D: drive copy sudah jalan 100%!
rmdir /s /q "C:\Users\jonatan\Downloads\autoclip.up\BMAD"
```

---

## 🔧 Troubleshooting

### Problem: Virtual Environment Tidak Jalan
**Gejala:**
```
'python' is not recognized...
atau
venv\Scripts\activate.bat tidak ada
```

**Solusi:**
```cmd
cd /d D:\BMAD
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### Problem: Import Error / Module Not Found
**Gejala:**
```
ModuleNotFoundError: No module named 'faster_whisper'
```

**Solusi:**
```cmd
cd /d D:\BMAD
venv\Scripts\activate
pip install -r requirements.txt --force-reinstall
```

### Problem: API Keys Tidak Terdeteksi
**Gejala:**
```
Error: GROQ_API_KEY not found
```

**Solusi:**
Cek file `.env` di `D:\BMAD\.env`, pastikan isi:
```
GROQ_API_KEY=gsk_...
GEMINI_API_KEY=AIza...
TELEGRAM_BOT_TOKEN=...
```

### Problem: Cache Models Tidak Ketemu
**Solusi:**
Cache tetap di `C:\Users\jonatan\.cache\` - ini NORMAL!
- Whisper, HuggingFace, Torch models tetap di C: drive
- BMAD akan auto-detect cache location
- Tidak perlu pindah cache (malah bisa rusak)

---

## 📋 Checklist Post-Migration

Setelah migrasi, pastikan semua ini beres:

- [ ] File `.env` ada dan berisi API keys
- [ ] Folder `modules/` lengkap
- [ ] Folder `config/` lengkap (terutama `app_config.yaml`)
- [ ] Folder `prompts/` lengkap
- [ ] Virtual environment jalan (`venv\Scripts\python.exe`)
- [ ] `python runner.py --help` jalan tanpa error
- [ ] Test smart mode dengan video pendek berhasil
- [ ] Folder `runtime/jobs/` bisa dibuat (write permission OK)

---

## 🗑️ Cleanup Setelah Migrasi

### Aman Dihapus dari C: Drive:
```
C:\Users\jonatan\Downloads\autoclip.up\BMAD\  (setelah verify D: drive OK)
C:\Users\jonatan\Downloads\autoclip.up\BMAD\runtime\jobs\test_*  (old test jobs)
```

### JANGAN Dihapus dari C: Drive:
```
C:\Users\jonatan\.cache\torch\        (Silero VAD model - masih dipakai!)
C:\Users\jonatan\.cache\whisper\      (Whisper models - auto re-download kalo dihapus)
C:\Users\jonatan\.cache\huggingface\  (13GB models - mahal bandwidth re-download)
```

---

## 📞 Kalau Ada Masalah

1. **Cek log error** di Command Prompt output
2. **Jalankan verify_migration.bat** untuk cek file mana yang missing
3. **Test dengan video pendek dulu** sebelum hapus C: drive copy
4. **Backup .env** sebelum hapus C: drive (copy ke D: drive sudah otomatis)

---

## 🎯 Expected Results

Setelah migrasi sukses:
- BMAD jalan di D: drive
- C: drive freed up: ~500MB - 2GB (tergantung runtime/jobs size)
- Cache tetap di C: drive (normal, dipakai sistem Python)
- Smart mode tetap jalan dengan BatchedInferencePipeline
- Groq API tetap connect
- Output clips tersimpan di D:\BMAD\runtime\jobs\

---

**PENTING:**
Jangan hapus copy C: drive sampai verify 100% D: drive copy jalan dengan sempurna!
Test minimal 1-2 video dulu sebelum delete.

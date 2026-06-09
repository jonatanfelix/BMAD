# 🎯 CARA PAKAI BMAD (SIMPLE)

## 🚀 START

```bash
start.bat
```

Ini akan:
1. Start Backend (Dashboard) - Port 5000
2. Start Worker (Process jobs)
3. Start Telegram (Bot)
4. Buka browser ke http://localhost:5000

---

## 🛑 STOP

```bash
stop.bat
```

Kill semua Python processes.

---

## 📝 WORKFLOW

### Submit Job:
1. Buka: http://localhost:5000
2. Paste YouTube URL
3. Click Submit

### Approve:
1. Telegram kirim clip preview
2. Click "Upload to YouTube"
3. Done!

---

## 🔧 FIX YOUTUBE "CLIENT SECRET NOT FOUND"

**Problem:** Dashboard settings error "Client Secret not found"

**Fix (1x aja):**

1. **Stop BMAD:**
   ```bash
   stop.bat
   ```

2. **Restart (fix otomatis apply):**
   ```bash
   start.bat
   ```

3. **Connect YouTube:**
   - Buka: http://localhost:5000
   - Go to Settings (icon roda gigi)
   - Scroll ke "YouTube Integration"
   - Click "Connect Account"
   - Login Google → Allow
   - Done!

---

## ✅ VERIFICATION

After fix, check:
- [ ] Dashboard Settings: "Client Secret" shows [✓ Configured]
- [ ] Profile "javierphantom31@gmail.com" listed
- [ ] Upload button di Telegram works

---

That's it! Cuma 2 file:
- **start.bat** - Start semua
- **stop.bat** - Stop semua

No more confusion. 🎯

# BMAD Installation Guide (Windows 11)

## 1. Prerequisites
- **Python 3.10+**: Ensure it's in your PATH. (`python --version`)
- **FFmpeg 7.0+**: Essential for rendering.
    - Download: [FFmpeg Builds](https://www.gyan.dev/ffmpeg/builds/)
    - Extract and add `bin` folder to System PATH.
    - Verify: `ffmpeg -version`
- **NVIDIA GPU**: RTX 3060/4060 or better recommended.
    - Verify Drivers: `nvidia-smi`

## 2. Setup Project
```powershell
cd BMAD
python -m venv venv
.\venv\Scripts\activate
```

## 3. Install Dependencies (CRITICAL ORDER)

**Step A: Install PyTorch with CUDA 12.1**
*Do NOT skip this, or faster-whisper will fail or run on CPU.*
```powershell
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
```

**Step B: Install Remaining Packages**
```powershell
pip install -r requirements.txt
```

## 4. Download Models
1. Create `models` folder if not exists.
2. Download **YuNet Face Detector**:
   - URL: [face_detection_yunet_2023mar.onnx](https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx)
   - Save to: `BMAD\models\face_detection_yunet_2023mar.onnx`

## 5. Verify Installation
Run the foundation test:
```powershell
python -c "import torch; print(f'CUDA Available: {torch.cuda.is_available()}')"
```
Expect: `CUDA Available: True`

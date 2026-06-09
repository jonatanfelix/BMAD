import json
from modules.gemini_analyzer import GeminiAnalyzer
from pathlib import Path

# Mock Transcript
transcript = {
    "text": "Ini adalah podcast tentang bisnis. " * 30, # ~1000 chars
    "segments": [
        {"start": 0.0, "end": 5.0, "text": "Ini adalah podcast tentang bisnis."},
        {"start": 5.0, "end": 10.0, "text": "Banyak orang gagal karena mereka malas."},
        {"start": 10.0, "end": 15.0, "text": "Tapi sebenarnya kunci sukses itu konsistensi."},
        {"start": 15.0, "end": 20.0, "text": "Kalau kamu konsisten, kamu pasti berhasil."},
        {"start": 20.0, "end": 25.0, "text": "Contohnya Elon Musk, dia gila kerja."},
        {"start": 25.0, "end": 30.0, "text": "Dia tidur di pabrik."},
        {"start": 30.0, "end": 35.0, "text": "Itu dedikasi yang luar biasa."},
        {"start": 35.0, "end": 40.0, "text": "Jadi jangan banyak alasan."},
        {"start": 40.0, "end": 45.0, "text": "Mulai aja dulu, perbaiki sambil jalan."}
    ] * 2 # Repeat segments to look real
}

def main():
    p = Path("runtime/jobs/job_001/transcript_full.json")
    if p.exists():
        print(f"Reading real transcript: {p}")
        analyzer = GeminiAnalyzer()
        if analyzer.enabled:
            clips = analyzer.analyze_transcript(str(p))
            print("Clips Found:", clips)
        else:
            print("Gemini disabled")
    else:
        print("Real transcript not found")

if __name__ == "__main__":
    main()

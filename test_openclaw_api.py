import requests
import time
import json
import sys

# Konfigurasi
BASE_URL = "http://localhost:5000/api/v1"
JOB_ID = "GANTI_DENGAN_JOB_ID_ASLI" 

def test_get_pending_clips(job_id):
    """(Step 1) Ambil metadata klip yang tertahan menunggu approval"""
    print(f"\n[GET] Mencari klip yang pending untuk Job ID: {job_id}")
    url = f"{BASE_URL}/jobs/{job_id}/clips/pending"
    
    try:
        response = requests.get(url)
        data = response.json()
        
        if response.status_code == 200:
            print("✅ Ditemukan klip tertahan!")
            clips = data.get("clips", [])
            for c in clips:
                print(f"  - Klip {c['clip_idx']}: {c['path']}")
                print(f"    Transcript: '{c['transcript'][:100]}...'")
            return clips
        else:
            print(f"❌ Error {response.status_code}: {data}")
            return None
    except Exception as e:
        print(f"❌ Koneksi Error: {e}")
        return None

def test_submit_approval(job_id, approved_indices):
    """(Step 2) Kirimkan daftar klip yang di-approve ke backend BMAD"""
    print(f"\n[POST] Mengirim approval untuk klip: {approved_indices}")
    url = f"{BASE_URL}/jobs/{job_id}/approval"
    
    payload = {
        "approved_clips": approved_indices
    }
    
    try:
        response = requests.post(url, json=payload)
        data = response.json()
        
        if response.status_code == 200:
            print(f"✅ Berhasil! {data.get('message')}")
            return True
        else:
            print(f"❌ Error {response.status_code}: {data}")
            return False
    except Exception as e:
        print(f"❌ Koneksi Error: {e}")
        return False

if __name__ == "__main__":
    if len(sys.argv) > 1:
        JOB_ID = sys.argv[1]
        
    if JOB_ID == "GANTI_DENGAN_JOB_ID_ASLI":
        print("💡 Cara Penggunaan:")
        print("  python test_openclaw_api.py <job_id>")
        sys.exit(1)
        
    print(f"--- MENGUJI REST API OPENCLAW APPROVAL ---")
    
    # 1. Fetch
    clips = test_get_pending_clips(JOB_ID)
    
    if clips:
        # Simulasi OpenClaw menyetujui semua
        approved = [c["clip_idx"] for c in clips]
        
        print("\n⏳ Menunggu 3 detik... (Simulasi Evaluasi LLM OpenClaw)")
        time.sleep(3)
        
        # 2. Approve
        test_submit_approval(JOB_ID, approved)

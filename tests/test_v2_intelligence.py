import sys
import os
import json
import logging

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from modules.candidate_builder import CandidateBuilder
from modules.embedding_engine import EmbeddingEngine

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TestV2")

def test_pipeline():
    print("🧪 Testing BMAD v2 Intelligence Modules...")
    
    # 1. Mock Data: A transcript with a clear hook and filler
    chunks = [
        {"chunk_id": 0, "start": 0.0, "end": 5.0, "text": "Halo guys welcome back to my channel jangan lupa subscribe.", "topic_id": 1}, # Filler
        {"chunk_id": 1, "start": 5.0, "end": 10.0, "text": "Hari ini kita akan bahas topik yang sangat penting.", "topic_id": 1},
        {"chunk_id": 2, "start": 10.0, "end": 20.0, "text": "Banyak orang tanya gimana caranya sukses muda.", "topic_id": 1},
        {"chunk_id": 3, "start": 20.0, "end": 30.0, "text": "Rahasia utamanya adalah mindset yang benar.", "topic_id": 1}, # Anchor (Keyword: Rahasia)
        {"chunk_id": 4, "start": 30.0, "end": 40.0, "text": "Kalau mindset salah ya tindakan salah.", "topic_id": 1}, # Payoff
        {"chunk_id": 5, "start": 40.0, "end": 50.0, "text": "Itu dia kenapa banyak yang gagal.", "topic_id": 1}, # Payoff + Dangling (Itu dia)
        {"chunk_id": 6, "start": 50.0, "end": 60.0, "text": "Jadi mulai sekarang ubah cara pikir kalian.", "topic_id": 1}
    ]
    
    # 2. Test Candidate Builder (SAP Logic)
    print("\n--- Testing CandidateBuilder ---")
    builder = CandidateBuilder()
    
    # We expect chunk 3 ("Rahasia...") to be an Anchor.
    # We expect Setup to be chunks [1, 2] (Chunk 0 is filler "Halo guys" so should be skipped or included depending on logic)
    # Logic says: 2 chunks before. Anchor=3. Start=1. 
    # Chunk 0 is index 0. Start index would be 3-2 = 1.
    # Wait, check logic: `start_idx = max(0, anchor_idx - setup_count)`
    # Setup count defaults to 2. So Start=1. Chunk 0 is skipped naturally.
    # If setup count was 3, Start=0. Then Filler Check would trigger on Chunk 0 and move to 1.
    
    candidates = builder.build_candidates(chunks)
    
    print(f"Found {len(candidates)} candidates.")
    for c in candidates:
        print(f"\nCandidate:")
        print(f"  Text: {c['text']}")
        print(f"  Duration: {c['duration']}s")
        print(f"  Anchor Chunk: {c['anchor_chunk_id']}")
        
        # Validation
        if "Halo guys" in c['text']:
            print("❌ FAIL: Filler 'Halo guys' should likely be excluded or it wasn't reached.")
        else:
            print("✅ PASS: No filler detected.")
            
        if "Rahasia" in c['text']:
            print("✅ PASS: Anchor found.")
            
        if "Itu dia" in c['text']:
             print("✅ PASS: Payoff included.")

    # 3. Test Embedding Engine (Mocking existence check)
    print("\n--- Testing EmbeddingEngine ---")
    try:
        engine = EmbeddingEngine(device="cpu")
        # If sentence-transformers is missing, it will log warning and return chunks as is
        processed = engine.process_chunks(chunks)
        print(f"Processed {len(processed)} chunks through engine.")
        if 'embedding' in processed[0]:
            print("✅ PASS: Embeddings generated (sentence-transformers installed).")
        else:
            print("⚠️ NOTE: Embeddings not generated (library missing?), logic gracefully skipped.")
            
    except Exception as e:
        print(f"❌ FAIL: Engine crashed: {e}")

if __name__ == "__main__":
    test_pipeline()

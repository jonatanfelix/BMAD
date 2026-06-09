import logging
import numpy as np
import time
from typing import List, Dict

try:
    from sentence_transformers import SentenceTransformer, util
except ImportError:
    SentenceTransformer = None

logger = logging.getLogger(__name__)

class EmbeddingEngine:
    """
    Generates embeddings for semantic chunks and detects topic boundaries.
    Uses Adaptive Thresholding + Text Cues.
    """
    
    def __init__(self, model_name: str = "intfloat/multilingual-e5-base", device: str = "cpu"):
        self.model_name = model_name
        self.device = device
        self.model = None
        
        # Text cues that strongly signal a topic shift in Indonesian
        self.topic_cues = [
            "ngomong-ngomong", "ngomongin soal", "balik lagi", 
            "topik lain", "satu hal lagi", "anyway", 
            "selanjutnya", "berikutnya", "kesimpulan", "intinya"
        ]
        
    def _load_model(self):
        if self.model is None and SentenceTransformer:
            logger.info(f"🧠 Loading Embedding Model: {self.model_name}...")
            # Use 'cpu' by default to avoid fighting with ASR for GPU VRAM
            self.model = SentenceTransformer(self.model_name, device=self.device)
            
    def process_chunks(self, chunks: List[Dict], job_dir=None) -> List[Dict]:
        """
        Generates embeddings for all chunks and cluster topics using adaptive thresholding.
        Saves artifacts if job_dir is provided.
        """
        if not SentenceTransformer:
            logger.error("SentenceTransformer not installed. Falling back to naive chunking.")
            topic_id = 1
            for i, chunk in enumerate(chunks):
                if i > 0 and i % 10 == 0:
                    topic_id += 1
                chunk['topic_id'] = topic_id
            return chunks
            
        self._load_model()
        logger.info(f"🧠 Generating embeddings for {len(chunks)} chunks using {self.model_name}...")
        start_time = time.time()
        
        # Batch extract text from chunks (e5 requires 'query: ' prefix typically, but for symmetry we just use text)
        # However, multilingual-e5-base works better with "query: " prefix for asymmetric search. For clustering, raw text is okay.
        texts = [c.get("text", "") for c in chunks]
        
        # Compute embeddings
        # shape: (num_chunks, hidden_size)
        embeddings = self.model.encode(texts, show_progress_bar=False, convert_to_numpy=True)
        
        logger.info(f"⚡ Embedded {len(chunks)} chunks in {time.time() - start_time:.2f}s")
        
        if job_dir:
            import os
            try:
                np.save(os.path.join(job_dir, "embeddings.npy"), embeddings)
                logger.info(f"💾 Saved embeddings.npy ({embeddings.shape})")
            except Exception as e:
                logger.warning(f"Failed to save embeddings artifact: {e}")
        
        # Assign Topic IDs
        return self._assign_topics_adaptive(chunks, embeddings, job_dir=job_dir)
        
    def _assign_topics_adaptive(self, chunks: List[Dict], embeddings: np.ndarray, job_dir=None) -> List[Dict]:
        """
        Detects boundaries using Adaptive Threshold (Rolling Mean/Std) and Text Cues.
        """
        topic_id = 1
        
        # Initialize first chunk
        chunks[0]['topic_id'] = topic_id
        chunks[0]['embedding'] = embeddings[0].tolist() # Store for later outlier detection
        
        similarities = []
        
        for i in range(1, len(chunks)):
            prev_emb = embeddings[i-1]
            curr_emb = embeddings[i]
            
            # Cosine Similarity
            sim = util.cos_sim(curr_emb, prev_emb).item()
            similarities.append(sim)
            
            # --- Boundary Detection Logic ---
            is_boundary = False
            boundary_reason = ""
            
            # 1. Text Cue Check
            text_lower = chunks[i]['text'].lower()
            if any(cue in text_lower for cue in self.topic_cues):
                is_boundary = True
                boundary_reason = "text_cue"
            
            # 2. Adaptive Threshold
            # Calculate rolling stats for last 5 similarities
            window = similarities[-5:] # Last 5
            if len(window) >= 3:
                mean_sim = np.mean(window)
                std_sim = np.std(window)
                # Adaptive threshold: Only strict drops trigger boundary
                threshold = mean_sim - (1.5 * std_sim)
                
                # Logic: If current sim is significantly below local history
                if sim < threshold:
                    is_boundary = True
                    boundary_reason = f"adaptive_drop (sim={sim:.2f} < thresh={threshold:.2f})"
            elif sim < 0.65: # Fallback for very start
                is_boundary = True
                boundary_reason = "low_sim_start"
            
            # Apply detection
            if is_boundary:
                topic_id += 1
                chunks[i]['boundary_reason'] = boundary_reason
                # logger.debug(f"   ✂️ Topic Shift at chunk {chunks[i]['chunk_id']}: {boundary_reason}")
                
            chunks[i]['topic_id'] = topic_id
            chunks[i]['embedding'] = curr_emb.tolist()
            chunks[i]['sim_to_prev'] = sim
            
        # Export cluster artifacts
        if job_dir:
            import json, os
            
            # Build boundaries
            boundaries = []
            for i, c in enumerate(chunks):
                if i > 0 and c['topic_id'] != chunks[i-1]['topic_id']:
                    boundaries.append({
                        "chunk_idx": i,
                        "time": c['start'],
                        "reason": c.get('boundary_reason', 'unknown')
                    })
                    
            try:
                with open(os.path.join(job_dir, "topic_boundaries.json"), 'w') as f:
                    json.dump(boundaries, f, indent=2)
            except Exception as e:
                pass
                
            # Build clusters
            clusters = {}
            for c in chunks:
                tid = str(c['topic_id'])
                if tid not in clusters:
                    clusters[tid] = []
                clusters[tid].append(c['text'])
                
            try:
                with open(os.path.join(job_dir, "topic_clusters.json"), 'w', encoding='utf-8') as f:
                    json.dump(clusters, f, indent=2, ensure_ascii=False)
            except Exception as e:
                pass

        logger.info(f"📊 Detected {topic_id} topics across {len(chunks)} chunks")
        return chunks

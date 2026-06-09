import json
import logging
import re
from pathlib import Path
from typing import List, Dict

logger = logging.getLogger(__name__)

class SemanticChunker:
    """
    Chunks transcript segments into meaningful narrative units.
    Uses Multi-Signal splitting: Punctuation + Pause Gap + Duration Cap.
    """
    
    def __init__(self, 
                 min_duration: float = 2.0, 
                 max_duration: float = 15.0, 
                 pause_threshold: float = 0.45): # User suggested 350-600ms
        self.min_duration = min_duration
        self.max_duration = max_duration
        self.pause_threshold = pause_threshold
        
    def chunk_transcript(self, transcript_jsonl: str, output_path: str) -> List[Dict]:
        """
        Reads ASR segments and regroups them into Semantic Chunks.
        """
        raw_segments = []
        with open(transcript_jsonl, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    raw_segments.append(json.loads(line))
        
        if not raw_segments:
            return []
            
        logger.info(f"🧩 Semantic Chunking: Processing {len(raw_segments)} raw segments...")
        
        # Flatten simple segments into a stream of words
        word_stream = []
        for seg in raw_segments:
            words = seg.get('words', [])
            # Fallback if no words (older whisper models)
            if not words: 
                # Create fake word block from text
                start = seg['start']
                dur = seg['end'] - seg['start']
                text = seg['text']
                word_stream.append({
                    "word": text,
                    "start": start,
                    "end": seg['end'],
                    "prob": seg.get('avg_logprob', 0)
                })
            else:
                word_stream.extend(words)
                
        # --- Core Logic: Build Chunks ---
        chunks = []
        current_chunk = []
        chunk_start = 0.0
        
        if word_stream:
            chunk_start = word_stream[0]['start']
            
        for i, word_obj in enumerate(word_stream):
            word_text = word_obj['word']
            current_chunk.append(word_obj)
            
            # --- Check Split Signals ---
            should_split = False
            
            # 1. Strong Punctuation
            if re.search(r'[.?!]', word_text):
                should_split = True
            
            # 2. Pause Gap (Lookahead)
            if i < len(word_stream) - 1:
                next_start = word_stream[i+1]['start']
                curr_end = word_obj['end']
                gap = next_start - curr_end
                
                if gap > self.pause_threshold:
                    should_split = True
            
            # 3. Duration Cap
            current_dur = word_obj['end'] - chunk_start
            if current_dur > self.max_duration:
                should_split = True
            
            # 4. Anti-Split for very short chunks (unless forced by max_duration)
            if should_split and current_dur < self.min_duration:
                # Except if pause is HUGE, then we force split
                if i < len(word_stream) - 1 and (word_stream[i+1]['start'] - word_obj['end'] > 1.0):
                    pass # Allow split
                else:
                    should_split = False
            
            if should_split:
                self._finalize_chunk(chunks, current_chunk)
                current_chunk = []
                if i < len(word_stream) - 1:
                    chunk_start = word_stream[i+1]['start']
                    
        # Final flush
        if current_chunk:
            self._finalize_chunk(chunks, current_chunk)
            
        # --- Post-Processing: Merge Dangling/Filler ---
        # TODO: Implement filler detection ("iya", "bener") - Phase 1.5
        # For now, simplistic merge of super short chunks
        final_chunks = self._merge_short_chunks(chunks)
        
        # Save
        with open(output_path, 'w', encoding='utf-8') as f:
            for c in final_chunks:
                f.write(json.dumps(c) + "\n")
                
        logger.info(f"✅ Generated {len(final_chunks)} semantic chunks")
        return final_chunks

    def _finalize_chunk(self, chunks_list, word_list):
        if not word_list: return

        tokens = [str(w.get('word', '')) for w in word_list]
        # Whisper-style tokens usually include leading spaces. If not, join with spaces.
        if any(tok.startswith(' ') for tok in tokens[1:]):
            text = "".join(tokens)
        else:
            text = " ".join(t.strip() for t in tokens if t is not None)
        text = re.sub(r"\s+", " ", text).strip()
        start = word_list[0]['start']
        end = word_list[-1]['end']
        
        chunks_list.append({
            "chunk_id": len(chunks_list),
            "start": start,
            "end": end,
            "text": text,
            "word_count": len(word_list)
        })

    def _merge_short_chunks(self, chunks):
        """Merge extremely short chunks into previous ones to maintain flow."""
        if not chunks: return []
        
        merged = [chunks[0]]
        
        for i in range(1, len(chunks)):
            curr = chunks[i]
            prev = merged[-1]
            
            gap = curr['start'] - prev['end']
            
            # Merge condition: 
            # 1. Previous is short (< 3s) OR Current is short (< 2s)
            # 2. Gap is small (< 1s) representing continuous flow
            if (prev['end'] - prev['start'] < 3.0 or curr['end'] - curr['start'] < 2.0) and gap < 1.0:
                # Merge
                prev['end'] = curr['end']
                prev['text'] += " " + curr['text']
                prev['word_count'] += curr['word_count']
                # Don't append curr
            else:
                merged.append(curr)
                
        return merged

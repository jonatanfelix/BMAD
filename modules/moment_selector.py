import logging
import subprocess
import json
import math
import re
from pathlib import Path
from typing import List, Dict, Tuple

logger = logging.getLogger(__name__)

class LocalPreFilter:
    def __init__(self, config: dict):
        """
        Initialize with config.
        Expected config keys:
          segment_length_sec: int (default 30)
          loudness_weight: float (default 0.4)
          density_weight: float (default 0.6)
          max_candidates: int (default 15)
        """
        self.config = config
        self.segment_length = config.get('segment_length_sec', 30)
        self.loudness_weight = config.get('loudness_weight', 0.4)
        self.density_weight = config.get('density_weight', 0.6)
        self.max_candidates = config.get('max_candidates', 15)

    def analyze_loudness(self, audio_path: str) -> List[float]:
        """
        Analyze audio loudness per segment using FFmpeg volumedetect.
        Returns a list of normalized scores (0.0 - 1.0) for each segment.
        """
        audio_path = str(audio_path)
        if not Path(audio_path).exists():
            logger.error(f"Audio file not found: {audio_path}")
            return []

        # Get duration first
        try:
            cmd_dur = [
                "ffprobe", "-v", "error", "-show_entries", "format=duration", 
                "-of", "default=noprint_wrappers=1:nokey=1", audio_path
            ]
            duration_str = subprocess.check_output(cmd_dur).decode().strip()
            total_duration = float(duration_str)
        except Exception as e:
            logger.error(f"Failed to get audio duration: {e}")
            return []

        num_segments = math.ceil(total_duration / self.segment_length)
        scores = []

        # We need to analyze segments. 
        # Efficient approach: Use ebur128 or volumedetect filter on chunks?
        # Running ffmpeg N times is slow.
        # Better: Run ONE pass with ebur128/astats and parse output?
        # Simpler for MVP: Run volumedetect on segments? 
        # Actually, for "Per 30s segment", simpler might be to use 'astats=metadata=1:reset=30' but parsing is complex.
        
        # Let's try the segmented approach (loop) for now. If slow, optimize.
        # Wait, requirements say "Processing <30 seconds".
        # 60 min video -> 120 segments. 120 ffmpeg calls is TOO SLOW.
        
        # Optimized: RMS Amplitude extraction via python wave/numpy?
        # Use simple amplitude check.
        # OR: FFmpeg `astats` filter with `reset` option.
        # `ffmpeg -i input -af "astats=length=30:metadata=1" -f null -`
        # This outputs stats every ~30s (window).
        # Let's try that.
        
        try:
            # metadata=1 updates metadata, doesn't print all to stderr easily.
            # `asetnsamples` to slice?
            # Let's use `limit` filter logic or just read raw audio samples with numpy (fastest).
            # But "No external ML/NLP libraries" (numpy allowed? It is in requirements.txt).
            # Yes, numpy is in requirements.txt (Phase 1).
            # Let's use numpy for speed.
            
            import numpy as np
            
            # Read audio data using ffmpeg to stdout (pcm_s16le)
            # OPTIMIZED: 8kHz sample rate (was 16kHz) = 50% less data, 2x faster
            cmd = [
                "ffmpeg", "-i", audio_path, 
                "-f", "s16le", "-ac", "1", "-ar", "8000", # 8kHz sufficient for RMS analysis
                "-vn", "-"
            ]
            
            # Run ffmpeg and pipe output
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            
            # OPTIMIZATION: Stream audio in chunks instead of loading all to RAM
            # OLD: raw_audio, _ = process.communicate() → loads 115 MB for 1-hour video
            # NEW: Process chunks as they arrive → peak RAM < 1 MB
            
            sample_rate = 8000  # Updated from 16000 to match FFmpeg command
            samples_per_segment = self.segment_length * sample_rate
            bytes_per_segment = samples_per_segment * 2  # 2 bytes per int16 sample
            
            rms_list = []
            buffer = b""  # Accumulate partial chunks
            
            while True:
                # Read one segment worth of data (30 seconds = 480KB at 8kHz)
                chunk = process.stdout.read(bytes_per_segment)
                if not chunk:
                    break
                
                buffer += chunk
                
                # Process complete segments from buffer
                while len(buffer) >= bytes_per_segment:
                    segment_bytes = buffer[:bytes_per_segment]
                    buffer = buffer[bytes_per_segment:]
                    
                    # Convert to numpy and calculate RMS
                    segment = np.frombuffer(segment_bytes, dtype=np.int16)
                    rms = np.sqrt(np.mean(segment.astype(np.float64)**2))
                    rms_list.append(rms)
            
            # Process remaining buffer (last incomplete segment)
            if buffer:
                segment = np.frombuffer(buffer, dtype=np.int16)
                if len(segment) > 0:
                    rms = np.sqrt(np.mean(segment.astype(np.float64)**2))
                    rms_list.append(rms)
            
            # Wait for process to finish
            process.wait()
            
            # Normalize RMS to 0-1
            max_rms = max(rms_list) if rms_list else 1.0
            if max_rms == 0: max_rms = 1.0
            
            scores = [r / max_rms for r in rms_list]
            
            logger.info(f"   ✅ Analyzed {len(scores)} segments (streaming, low RAM)")
            return scores

        except Exception as e:
            logger.error(f"Loudness analysis failed: {e}")
            # Fallback: return default scores
            return [0.5] * num_segments

    def analyze_density(self, transcript_words: List[dict], duration_sec: float) -> List[dict]:
        """
        Calculate words per minute (WPM) per segment.
        Returns detailed stats per segment.
        """
        num_segments = math.ceil(duration_sec / self.segment_length)
        segments = []
        
        # Sort words just in case
        sorted_words = sorted(transcript_words, key=lambda x: x['start'])
        
        # Group words by segment
        # Optimize: single pass
        seg_words = [[] for _ in range(num_segments)]
        for w in sorted_words:
            seg_idx = int(w['start'] // self.segment_length)
            if seg_idx < num_segments:
                seg_words[seg_idx].append(w)
        
        max_wpm = 180.0 # Standard high-talking speed cap for normalization
        
        for idx, words in enumerate(seg_words):
            count = len(words)
            wpm = (count / self.segment_length) * 60
            
            # Normalize (cap at 1.0)
            score = min(wpm / max_wpm, 1.0)
            
            segments.append({
                "start": idx * self.segment_length,
                "end": (idx + 1) * self.segment_length,
                "word_count": count,
                "wpm": round(wpm, 1),
                "score": round(score, 3)
            })
            
        return segments

    def combine_scores(self, loudness_scores: List[float], density_stats: List[dict]) -> List[dict]:
        """
        Combine loudness and density scores.
        Returns full candidate list sorted by score.
        """
        candidates = []
        count = min(len(loudness_scores), len(density_stats))
        
        for i in range(count):
            l_score = loudness_scores[i]
            d_stat = density_stats[i]
            d_score = d_stat['score']
            
            # Weighted Average
            combined = (l_score * self.loudness_weight) + (d_score * self.density_weight)
            
            candidate = {
                "id": i, # Unique ID required by LLMProvider
                "rank": 0, # Placeholder
                "start": d_stat['start'],
                "timestamp": d_stat['start'], # Required by LLMProvider
                "end": d_stat['end'],
                "duration": self.segment_length,
                "combined_score": round(combined, 3),
                "loudness_score": round(l_score, 3),
                "density_score": d_score,
                "wpm": d_stat['wpm'],
                "word_count": d_stat['word_count'],
                "transcript_preview": "" # Will fill later
            }
            candidates.append(candidate)
            
        # Sort desc
        candidates.sort(key=lambda x: x['combined_score'], reverse=True)
        
        # Add rank
        for i, c in enumerate(candidates):
            c['rank'] = i + 1
            
        return candidates

    def prefilter(self, audio_path: str, transcript_words: List[dict]) -> List[dict]:
        """
        Main entry point. Returns top N candidates.
        transcript_words: list of {'word': str, 'start': float, 'end': float}
        """
        logger.info(f"🔍 Pre-filtering: {audio_path}")
        logger.info(f"   Words to analyze: {len(transcript_words)}")
        
        # 1. Loudness
        logger.info("   Analyzing audio loudness (8kHz streaming)...")
        loudness_scores = self.analyze_loudness(audio_path)
        if not loudness_scores:
            logger.warning("Loudness analysis returned empty. Using defaults.")
            duration = 0
            # Estimate duration from transcript
            if transcript_words:
                duration = transcript_words[-1]['end']
            num_segs = math.ceil(duration / self.segment_length)
            loudness_scores = [0.5] * num_segs
            
        duration_sec = len(loudness_scores) * self.segment_length
        # Better duration estimate
        if transcript_words:
             duration_sec = max(duration_sec, transcript_words[-1]['end'])

        # 2. Density
        logger.info("   Calculating word density per segment...")
        density_stats = self.analyze_density(transcript_words, duration_sec)
        logger.info(f"   ✅ Density calculated for {len(density_stats)} segments")
        
        # 3. Combine
        all_candidates = self.combine_scores(loudness_scores, density_stats)
        
        # 4. Fill Preview Text using binary search or simple filter?
        # Optimize: We have sorted words.
        # But for 15 candidates, simple linear search is fine.
        logger.info(f"   Generating preview text for top {self.max_candidates} candidates...")
        top_candidates = all_candidates[:self.max_candidates]
        
        for cand in top_candidates:
            # Find words in range
            start, end = cand['start'], cand['end']
            words_in_range = [w['word'] for w in transcript_words if start <= w['start'] < end]
            preview = " ".join(words_in_range[:20]) + "..." if words_in_range else ""
            cand['transcript_preview'] = preview
            cand['transcript'] = preview # Required by LLMProvider
            
        return top_candidates

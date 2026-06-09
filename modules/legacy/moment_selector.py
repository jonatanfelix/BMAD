import logging
import subprocess
import json
import math
import re
from pathlib import Path
from typing import List, Dict, Tuple

logger = logging.getLogger(__name__)

class LocalPreFilter:
    def __init__(self, config: dict, logger=None):
        """
        Initialize with config.
        Expected config keys:
          segment_length_sec: int (default 30)
          loudness_weight: float (default 0.3)
          density_weight: float (default 0.3)
          pause_coherence_weight: float (default 0.25)
          pace_variance_weight: float (default 0.15)
          max_candidates: int (default 15)
        """
        self.logger = logger or logging.getLogger(__name__)
        self.config = config
        self.segment_length = max(1, config.get('segment_length_sec', 10))
        self.loudness_weight = config.get('loudness_weight', 0.3)
        self.density_weight = config.get('density_weight', 0.3)
        self.pause_coherence_weight = config.get('pause_coherence_weight', 0.25)
        self.pace_variance_weight = config.get('pace_variance_weight', 0.15)
        self.max_candidates = config.get('max_candidates', 15)

    def analyze_loudness(self, audio_path: str) -> List[float]:
        """
        Analyze audio loudness per segment using FFmpeg volumedetect.
        Returns a list of normalized scores (0.0 - 1.0) for each segment.
        """
        audio_path = str(audio_path)
        if not Path(audio_path).exists():
            self.logger.error(f"Audio file not found: {audio_path}")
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
            self.logger.error(f"Failed to get audio duration: {e}")
            return []

        num_segments = math.ceil(total_duration / self.segment_length)
        scores = []

        try:
            # metadata=1 updates metadata, doesn't print all to stderr easily.
            # Let's use numpy for speed (Phase 1 optimization).
            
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
                
                # Fix Bug #80: Memory Exhaustion (Sanity Limit)
                if len(buffer) > 20 * 1024 * 1024: # 20MB limit
                     self.logger.error("❌ Audio buffer overflow in loudness analysis")
                     process.kill()
                     return []
                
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
            
            self.logger.info(f"   ✅ Analyzed {len(scores)} segments (streaming, low RAM)")
            return scores

        except Exception as e:
            self.logger.error(f"Loudness analysis failed: {e}")
            # Fallback: return default scores
            return [0.5] * num_segments

    def analyze_density(self, transcript_words: List[dict], duration_sec: float) -> List[float]:
        """
        Calculate word density (words per second) for each segment.
        Returns normalized scores (0.0 - 1.0) for each segment.
        """
        num_segments = math.ceil(duration_sec / self.segment_length)
        word_counts = [0] * num_segments
        
        # Count words in each segment
        for word in transcript_words:
            word_start = word.get('start', 0)
            segment_idx = int(word_start / self.segment_length)
            if 0 <= segment_idx < num_segments:
                word_counts[segment_idx] += 1
        
        # Convert to words per second
        densities = [count / self.segment_length for count in word_counts]
        
        # Normalize to 0-1
        max_density = max(densities) if densities else 1.0
        if max_density == 0:
            max_density = 1.0
        
        scores = [d / max_density for d in densities]
        return scores

    def analyze_pause_coherence(self, audio_path: str, transcript_words: List[dict], duration_sec: float) -> List[float]:
        """
        Analyze pause patterns to detect intentional emphasis vs awkward silence.
        Uses FFmpeg silencedetect to find silence regions, then scores based on context.
        """
        num_segments = math.ceil(duration_sec / self.segment_length)
        pause_scores = [0.5] * num_segments  # Default neutral
        
        try:
            # Use FFmpeg silencedetect to find silence regions
            # -30dB threshold, minimum 0.3s duration
            cmd = [
                'ffmpeg', '-i', str(audio_path),
                '-af', 'silencedetect=n=-30dB:d=0.3',
                '-f', 'null', '-'
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            # FFmpeg silencedetect outputs to stderr, not stdout
            output = result.stderr if result.stderr else result.stdout
            
            # Parse silence timestamps from FFmpeg output
            silence_start_pattern = r'silence_start: ([\d.]+)'
            silence_end_pattern = r'silence_end: ([\d.]+)'
            
            starts = [float(m) for m in re.findall(silence_start_pattern, output)]
            ends = [float(m) for m in re.findall(silence_end_pattern, output)]
            
            # Pair up starts and ends
            silences = list(zip(starts, ends[:len(starts)]))
            
            # Score each segment based on pause patterns in that segment
            for i in range(num_segments):
                segment_start = i * self.segment_length
                segment_end = (i + 1) * self.segment_length
                
                # Find silences in this segment
                segment_silences = [
                    (s, e) for s, e in silences
                    if s >= segment_start and s < segment_end
                ]
                
                if not segment_silences:
                    pause_scores[i] = 0.7  # No silence = good (active speech)
                    continue
                
                # Analyze pause quality
                pause_quality = 0.5  # Start neutral
                
                for silence_start, silence_end in segment_silences:
                    duration = silence_end - silence_start
                    
                    # Check if pause is at word boundary (good) or mid-word (bad)
                    # Find words around this silence
                    words_before = [w for w in transcript_words if w['end'] <= silence_start]
                    words_after = [w for w in transcript_words if w['start'] >= silence_end]
                    
                    at_word_boundary = len(words_before) > 0 and len(words_after) > 0
                    
                    if duration < 0.5:
                        pause_quality += 0.0
                    elif 0.5 <= duration < 2.0:
                        if at_word_boundary:
                            pause_quality += 0.3
                        else:
                            pause_quality -= 0.1
                    elif 2.0 <= duration < 5.0:
                        pause_quality -= 0.3
                    else:
                        pause_quality -= 0.5
                
                # Normalize to 0-1 range
                pause_scores[i] = max(0.0, min(1.0, pause_quality))
            
            self.logger.info(f"   ✅ Analyzed pause coherence for {num_segments} segments")
            
        except Exception as e:
            self.logger.warning(f"Pause coherence analysis failed: {e}. Using neutral scores.")
            pause_scores = [0.5] * num_segments
        
        return pause_scores

    def analyze_speech_pace_variance(self, transcript_words: List[dict], duration_sec: float) -> List[float]:
        """
        Measure speech pace variation to detect dynamic pacing vs monotone delivery.
        """
        num_segments = math.ceil(duration_sec / self.segment_length)
        pace_scores = [0.5] * num_segments  # Default neutral
        
        if not transcript_words or len(transcript_words) < 5:
            return pace_scores
        
        try:
            # Calculate pace for each segment
            for i in range(num_segments):
                segment_start = i * self.segment_length
                segment_end = (i + 1) * self.segment_length
                
                # Get words in this segment
                segment_words = [
                    w for w in transcript_words
                    if w['start'] >= segment_start and w['start'] < segment_end
                ]
                
                if len(segment_words) < 5:
                    pace_scores[i] = 0.5
                    continue
                
                # Calculate pacing in sliding windows (5 words at a time)
                window_size = 5
                pace_values = []
                
                for j in range(len(segment_words) - window_size + 1):
                    window = segment_words[j:j + window_size]
                    time_span = window[-1]['end'] - window[0]['start']
                    
                    if time_span > 0:
                        pace = window_size / time_span  # words per second
                        pace_values.append(pace)
                
                if not pace_values:
                    pace_scores[i] = 0.5
                    continue
                
                # Calculate coefficient of variation (std / mean)
                import numpy as np
                mean_pace = np.mean(pace_values)
                std_pace = np.std(pace_values)
                
                if mean_pace > 0:
                    cv = std_pace / mean_pace  # coefficient of variation
                    variance_score = min(cv / 0.5, 1.0)
                    pace_scores[i] = variance_score
                else:
                    pace_scores[i] = 0.5
            
            self.logger.info(f"   ✅ Analyzed speech pace variance for {num_segments} segments")
            
        except Exception as e:
            self.logger.warning(f"Speech pace variance analysis failed: {e}. Using neutral scores.")
            pace_scores = [0.5] * num_segments
        
        return pace_scores

    def combine_scores(
        self, 
        loudness_scores: List[float], 
        density_scores: List[float],
        pause_scores: List[float],
        pace_scores: List[float]
    ) -> List[dict]:
        """
        Combine all 4 scoring dimensions with weighted average.
        """
        # Ensure same length
        min_len = min(len(loudness_scores), len(density_scores), len(pause_scores), len(pace_scores))
        
        candidates = []
        for i in range(min_len):
            combined_score = (
                self.loudness_weight * loudness_scores[i] +
                self.density_weight * density_scores[i] +
                self.pause_coherence_weight * pause_scores[i] +
                self.pace_variance_weight * pace_scores[i]
            )
            
            candidates.append({
                'start': i * self.segment_length,
                'end': (i + 1) * self.segment_length,
                'score': combined_score,
                'loudness': loudness_scores[i],
                'density': density_scores[i],
                'pause': pause_scores[i],
                'pace': pace_scores[i]
            })
        
        # Sort by score descending
        candidates.sort(key=lambda x: x['score'], reverse=True)
        return candidates

    def prefilter(self, audio_path: str, transcript_words: List[dict]) -> List[dict]:
        """
        Main entry point. Returns top N candidates (variable, non-overlapping).
        """
        self.logger.info(f"🔍 Pre-filtering: {audio_path}")
        self.logger.info(f"   Words to analyze: {len(transcript_words)}")
        self.logger.debug(f"DEBUG prefilter: Starting loudness analysis...")
        
        # 1. Loudness
        self.logger.info("   Analyzing audio loudness (8kHz streaming)...")
        loudness_scores = self.analyze_loudness(audio_path)
        
        if not loudness_scores:
            self.logger.warning("Loudness analysis returned empty. Using defaults.")
            duration = 0
            if transcript_words:
                duration = transcript_words[-1]['end']
            num_segs = math.ceil(duration / self.segment_length)
            loudness_scores = [0.5] * num_segs
            
        duration_sec = len(loudness_scores) * self.segment_length
        if transcript_words:
             duration_sec = max(duration_sec, transcript_words[-1]['end'])

        # 2. Density
        self.logger.info("   Calculating word density per segment...")
        density_stats = self.analyze_density(transcript_words, duration_sec)
        self.logger.info(f"   ✅ Density calculated for {len(density_stats)} segments")
        
        # 3. Pause Coherence
        self.logger.info("   Analyzing pause coherence (FFmpeg silencedetect)...")
        pause_scores = self.analyze_pause_coherence(audio_path, transcript_words, duration_sec)
        
        # 4. Speech Pace Variance  
        self.logger.info("   Analyzing speech pace variance...")
        pace_scores = self.analyze_speech_pace_variance(transcript_words, duration_sec)
        
        # 5. Combine into base segments
        base_segments = self.combine_scores(loudness_scores, density_stats, pause_scores, pace_scores)

        # Sort by start time for windowing
        base_segments.sort(key=lambda x: x['start'])
        
        self.logger.debug(f"DEBUG prefilter: Base segments count: {len(base_segments)}")
        
        # 6. Create Sliding Windows with Variable Sizes (AI Freewill)
        # Reduced step/segment size to 10s for finer granularity (Fix "Stuck at 30s")
        WINDOW_SIZES = [15, 20, 30, 40, 50, 60] 
        STEP_SIZE = 10 
        
        window_candidates = []
        video_duration = base_segments[-1]['end'] if base_segments else 0
        
        for start_time in range(0, int(video_duration), STEP_SIZE):
            for win_size in WINDOW_SIZES:
                end_time = start_time + win_size
                
                if end_time > video_duration + 30: 
                    continue
            
                # Find segments within this window
                segments_in_window = [
                    s.copy() for s in base_segments 
                    if s['start'] >= start_time and s['end'] <= end_time
                ]
                
                if not segments_in_window:
                    continue
                
                # Construct text for segments
                full_window_text = []
                for i, seg in enumerate(segments_in_window):
                    s_start, s_end = seg['start'], seg['end']
                    seg_words = [w.get('word', w.get('text', '')) for w in transcript_words if s_start <= w.get('start', 0) < s_end]
                    seg_text = " ".join(seg_words)
                    seg['text'] = seg_text
                    seg['local_id'] = i
                    full_window_text.append(seg_text)
                
                window_transcript = " ".join(full_window_text)
                if not window_transcript.strip():
                    continue

                # Score = Average of segment scores
                avg_score = sum(s['score'] for s in segments_in_window) / len(segments_in_window)
                
                window_candidates.append({
                    'id': len(window_candidates),
                    'start': segments_in_window[0]['start'],
                    'end': segments_in_window[-1]['end'],
                    'score': avg_score,
                    'transcript': window_transcript,
                    'transcript_preview': window_transcript[:100] + "...",
                    'timestamp': segments_in_window[0]['start'],
                    'segments': segments_in_window
                })
            
        # 7. Sort and Return with NMS (Non-Maximum Suppression)
        window_candidates.sort(key=lambda x: x['score'], reverse=True)
        
        final_candidates = []
        for cand in window_candidates:
            if len(final_candidates) >= self.max_candidates:
                break
            
            # Check overlap with already selected
            is_overlap = False
            for selected in final_candidates:
                start_max = max(cand['start'], selected['start'])
                end_min = min(cand['end'], selected['end'])
                overlap_dur = max(0, end_min - start_max)
                
                # If they overlap by more than 30% of the candidate's duration, skip
                if overlap_dur > 0 and (overlap_dur / (cand['end'] - cand['start'])) > 0.3:
                    is_overlap = True
                    break
            
            if not is_overlap:
                final_candidates.append(cand)
        
        self.logger.info(f"   Generated {len(final_candidates)} diverse sliding windows (Variable 30s-180s).")
        if final_candidates:
            self.logger.debug(f"DEBUG: Top Window: {final_candidates[0]['start']}-{final_candidates[0]['end']}s (Score: {final_candidates[0]['score']:.2f})")
            
        return final_candidates

class MomentSelector:
    """High-level moment selector that combines pre-filtering and LLM ranking."""
    
    def __init__(self, provider="gemini_cli"):
        self.provider = provider
        self.logger = logging.getLogger(__name__)
        self.prefilter = LocalPreFilter({})

    def select_moments(self, transcript_data):
        """Select best moments from transcript using LLM ranking."""
        self.logger.info(f"MomentSelector: Selecting moments (provider: {self.provider})...")
        
        try:
            from modules.legacy.llm_provider import GroqProvider, GeminiProvider, LocalProvider
            
            if self.provider == "gemini_cli":
                from modules.gemini_cli_provider import GeminiCliProvider
                llm = GeminiCliProvider()
            elif self.provider == "groq":
                llm = GroqProvider()
            elif self.provider == "gemini":
                llm = GeminiProvider()
            else:
                llm = LocalProvider()
            
            # This legacy method re-implements sliding window. 
            # Ideally should use prefilter logic or just be removed if unused.
            # For back-compat, we implement minimal logic or call prefilter if possible?
            # But prefilter needs audio path + word list, here we might only have json?
            # runner.py uses prefilter *directly*, so this method is mostly unused.
            # We keep it as placeholder.
            
            candidates = []
            # ... (omitted legacy logic) ...
            
            return []
            
        except Exception as e:
            self.logger.error(f"MomentSelector Failed: {e}")
            return []

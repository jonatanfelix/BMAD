"""
Smart Transcriber - Sampling-based selective transcription engine
Implements triple sampling (3x7s per candidate) + selective full transcription
"""
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import List, Dict, Optional
import json

logger = logging.getLogger(__name__)


class SmartTranscriber:
    """Smart transcription with triple sampling and selective full transcription"""
    
    def __init__(self, model_size: str = "base", sample_duration: int = 7):
        """
        Initialize smart transcriber
        
        Args:
            model_size: Whisper model size (tiny, base, small, medium, large)
            sample_duration: Duration of each sample in seconds (default 7s)
        """
        self.model_size = model_size
        self.sample_duration = sample_duration
        
        # Initialize Whisper model ONCE using BatchedInferencePipeline
        # This prevents the memory leak caused by repeated model loading/unloading
        logger.info(f"Loading Whisper model '{model_size}' with BatchedInferencePipeline...")
        try:
            from faster_whisper import WhisperModel, BatchedInferencePipeline
            
            self.model = WhisperModel(
                model_size,
                device="cuda",
                compute_type="int8"
            )
            self.batched_pipeline = BatchedInferencePipeline(model=self.model)
            logger.info("Model loaded successfully (will be reused for all transcriptions)")
            
        except Exception as e:
            logger.error(f"Failed to initialize Whisper model: {e}")
            raise
    
    def __del__(self):
        """Cleanup model on deletion"""
        try:
            if hasattr(self, 'model'):
                del self.model
                logger.debug("Whisper model cleaned up")
        except Exception as e:
            logger.warning(f"Error during model cleanup: {e}")
        
    def extract_sample_audio(
        self,
        audio_path: Path,
        start: float,
        duration: float,
        output_path: Path
    ) -> Path:
        """
        Extract audio segment using FFmpeg
        
        Args:
            audio_path: Source audio file
            start: Start time in seconds
            duration: Duration in seconds
            output_path: Output file path
            
        Returns:
            Path to extracted audio
        """
        audio_path = Path(audio_path)
        output_path = Path(output_path)
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        cmd = [
            "ffmpeg", "-y", "-i", str(audio_path),
            "-ss", str(start),
            "-t", str(duration),
            "-ar", "16000",  # 16kHz for Whisper
            "-ac", "1",       # Mono
            "-c:a", "pcm_s16le",
            str(output_path)
        ]
        
        # Hide console window on Windows
        startupinfo = None
        if subprocess.sys.platform == 'win32':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        
        try:
            subprocess.run(
                cmd,
                capture_output=True,
                check=True,
                startupinfo=startupinfo
            )
            logger.debug(f"Extracted sample: {start:.1f}s + {duration}s -> {output_path.name}")
            return output_path
            
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg extraction failed: {e.stderr.decode()}")
            raise
    
    def transcribe_sample(self, audio_path: Path) -> Dict:
        """
        Transcribe a single audio sample using BatchedInferencePipeline
        
        Args:
            audio_path: Path to audio sample
            
        Returns:
            Dictionary with transcript text and segments
        """
        try:
            # Use batched pipeline (reuses model, no memory leak)
            segments, info = self.batched_pipeline.transcribe(
                str(audio_path),
                language="id",  # Indonesian
                word_timestamps=True,
                vad_filter=True,
                batch_size=1  # Single sample at a time
            )
            
            # Convert generator to list (safe with BatchedInferencePipeline)
            segments_list = list(segments)
            
            # Convert segments to dict format
            segments_dicts = []
            for seg in segments_list:
                seg_dict = {
                    "id": seg.id,
                    "start": seg.start,
                    "end": seg.end,
                    "text": seg.text,
                    "words": []
                }
                
                # Add word-level timestamps if available
                if hasattr(seg, 'words') and seg.words:
                    seg_dict["words"] = [
                        {
                            "word": w.word,
                            "start": w.start,
                            "end": w.end
                        }
                        for w in seg.words
                    ]
                
                segments_dicts.append(seg_dict)
            
            # Extract text
            text = " ".join(seg["text"] for seg in segments_dicts)
            
            return {
                "text": text.strip(),
                "segments": segments_dicts,
                "language": info.language,
                "duration": info.duration
            }
            
        except Exception as e:
            logger.warning(f"Sample transcription failed: {e}")
            return {"text": "", "segments": [], "language": "unknown", "duration": 0}
    
    def transcribe_samples(
        self,
        candidate_windows: List[Dict],
        audio_path: Path,
        progress_callback: Optional[callable] = None
    ) -> List[Dict]:
        """
        Transcribe samples for all candidate windows (triple sampling: start, middle, end)
        
        Args:
            candidate_windows: List of candidate dicts with "start" and "end" keys
            audio_path: Source audio file
            progress_callback: Optional callback(current, total, message)
            
        Returns:
            Enriched candidates with samples, word_density, and speech_pace
        """
        logger.info(f"Starting triple sampling for {len(candidate_windows)} candidates...")
        
        enriched = []
        temp_dir = Path(tempfile.mkdtemp(prefix="bmad_samples_"))
        
        try:
            for idx, candidate in enumerate(candidate_windows):
                start_time = candidate['start']
                end_time = candidate['end']
                duration = end_time - start_time
                
                if progress_callback:
                    progress_callback(idx + 1, len(candidate_windows), 
                                    f"Sampling candidate {idx+1}/{len(candidate_windows)}")
                
                # Calculate sample positions: start, middle, end
                samples = []
                sample_positions = [
                    ("start", start_time),
                    ("middle", start_time + (duration / 2) - (self.sample_duration / 2)),
                    ("end", max(start_time, end_time - self.sample_duration))
                ]
                
                for position_name, position_time in sample_positions:
                    # Ensure sample doesn't exceed candidate bounds
                    sample_start = max(start_time, min(position_time, end_time - self.sample_duration))
                    sample_duration = min(self.sample_duration, end_time - sample_start)
                    
                    if sample_duration < 1.0:  # Skip if too short
                        logger.debug(f"Skipping {position_name} sample (too short: {sample_duration:.1f}s)")
                        continue
                    
                    # Extract sample
                    sample_path = temp_dir / f"sample_{idx}_{position_name}.wav"
                    try:
                        self.extract_sample_audio(audio_path, sample_start, sample_duration, sample_path)
                        
                        # Transcribe sample
                        transcript = self.transcribe_sample(sample_path)
                        
                        samples.append({
                            "position": position_name,
                            "start": sample_start,
                            "duration": sample_duration,
                            "text": transcript["text"],
                            "language": transcript["language"]
                        })
                        
                    except Exception as e:
                        logger.warning(f"Failed to process {position_name} sample for candidate {idx}: {e}")
                
                # Calculate metrics from samples
                combined_text = " ".join(s["text"] for s in samples)
                total_sample_duration = sum(s["duration"] for s in samples)
                
                word_density = self.calculate_word_density(combined_text, total_sample_duration)
                speech_pace = self.calculate_speech_pace_from_text(combined_text, total_sample_duration)
                
                # Enrich candidate
                enriched_candidate = candidate.copy()
                enriched_candidate['samples'] = samples
                enriched_candidate['sample_text'] = combined_text
                enriched_candidate['word_density'] = word_density
                enriched_candidate['speech_pace'] = speech_pace
                
                enriched.append(enriched_candidate)
                
                logger.debug(f"Candidate {idx}: density={word_density:.2f}, pace={speech_pace:.2f}")
            
            logger.info(f"Triple sampling complete: {len(enriched)} candidates enriched")
            return enriched
            
        finally:
            # Cleanup temp files
            import shutil
            try:
                shutil.rmtree(temp_dir)
                logger.debug(f"Cleaned up temp directory: {temp_dir}")
            except Exception as e:
                logger.warning(f"Failed to cleanup temp directory: {e}")
    
    def transcribe_full_range(
        self,
        audio_path: Path,
        start: float,
        end: float,
        output_json: Optional[Path] = None
    ) -> Dict:
        """
        Transcribe complete segment (for final winners) using BatchedInferencePipeline
        
        Args:
            audio_path: Source audio file
            start: Start time in seconds
            end: End time in seconds
            output_json: Optional path to save transcript JSON
            
        Returns:
            Full transcription result
        """
        duration = end - start
        
        # Extract segment to temp file
        temp_dir = Path(tempfile.mkdtemp(prefix="bmad_full_"))
        temp_audio = temp_dir / f"segment_{start}_{end}.wav"
        
        try:
            self.extract_sample_audio(audio_path, start, duration, temp_audio)
            
            # Check file size
            file_size = temp_audio.stat().st_size
            logger.info(f"Full transcription: {start:.1f}s to {end:.1f}s ({duration:.1f}s) - {file_size} bytes")
            
            if file_size < 1000:
                logger.warning(f"Audio segment is suspiciously small: {file_size} bytes")

            # Use batched pipeline for full transcription
            # DISABLE VAD FILTER: We already qualified these candidates in Stage 3!
            # Use batch_size=1 to avoid issues with single short files
            segments, info = self.batched_pipeline.transcribe(
                str(temp_audio),
                language="id",
                word_timestamps=True,
                vad_filter=True,  # CRITICAL FIX: Required by BatchedInferencePipeline even if redundant
                batch_size=1
            )
            
            # Convert segments to list
            segments_list = list(segments)
            
            # Convert to dict format and adjust timestamps
            segments_dicts = []
            for seg in segments_list:
                seg_dict = {
                    "id": seg.id,
                    "start": seg.start + start,  # Adjust to original audio timeline
                    "end": seg.end + start,
                    "text": seg.text,
                    "words": []
                }
                
                # Add word-level timestamps if available
                if hasattr(seg, 'words') and seg.words:
                    seg_dict["words"] = [
                        {
                            "word": w.word,
                            "start": w.start + start,  # Adjust to original timeline
                            "end": w.end + start
                        }
                        for w in seg.words
                    ]
                
                segments_dicts.append(seg_dict)
            
            # DEBUG: Log first and last segment timestamps
            if segments_dicts:
                logger.info(f"DEBUG TRANSCRIBER: First segment BEFORE adjustment - start={segments_list[0].start:.1f}s, end={segments_list[0].end:.1f}s")
                logger.info(f"DEBUG TRANSCRIBER: First segment AFTER adjustment - start={segments_dicts[0]['start']:.1f}s, end={segments_dicts[0]['end']:.1f}s")
                logger.info(f"DEBUG TRANSCRIBER: Last segment BEFORE adjustment - start={segments_list[-1].start:.1f}s, end={segments_list[-1].end:.1f}s")
                logger.info(f"DEBUG TRANSCRIBER: Last segment AFTER adjustment - start={segments_dicts[-1]['start']:.1f}s, end={segments_dicts[-1]['end']:.1f}s")
                logger.info(f"DEBUG TRANSCRIBER: Adjustment offset (start parameter) = {start:.1f}s")
            
            result = {
                "segments": segments_dicts,
                "language": info.language,
                "duration": info.duration
            }
            
            # Save to JSON if requested
            if output_json:
                output_json = Path(output_json)
                output_json.parent.mkdir(parents=True, exist_ok=True)
                with open(output_json, 'w', encoding='utf-8') as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                logger.debug(f"Saved transcript to {output_json}")
            
            return result
            
        finally:
            import shutil
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                logger.warning(f"Failed to cleanup temp directory: {e}")
    
    def calculate_word_density(self, text: str, duration: float) -> float:
        """
        Calculate word density (words per second)
        
        Args:
            text: Transcribed text
            duration: Duration in seconds
            
        Returns:
            Words per second (higher = more information dense)
        """
        if duration <= 0:
            return 0.0
        
        words = text.split()
        word_count = len(words)
        
        density = word_count / duration
        return density
    
    def calculate_speech_pace_from_text(self, text: str, duration: float) -> float:
        """
        Estimate speech pace from text and duration
        
        Args:
            text: Transcribed text
            duration: Duration in seconds
            
        Returns:
            Estimated pace score (lower = faster/more energetic)
        """
        if duration <= 0 or not text:
            return 1.0  # Neutral pace
        
        # Simple heuristic: characters per second
        # Fast speech: ~15-20 chars/sec, Normal: ~10-15, Slow: <10
        chars_per_sec = len(text) / duration
        
        # Normalize to 0-1 range (inverse: lower = faster)
        # Fast speech gets lower score (more energetic)
        if chars_per_sec >= 15:
            return 0.3  # Very fast
        elif chars_per_sec >= 12:
            return 0.5  # Fast
        elif chars_per_sec >= 9:
            return 0.7  # Normal
        else:
            return 0.9  # Slow
    
    def select_top_candidates(
        self,
        enriched_candidates: List[Dict],
        top_n: int = 5,
        weights: Optional[Dict[str, float]] = None
    ) -> List[Dict]:
        """
        Select top N candidates based on combined metrics
        
        Args:
            enriched_candidates: Candidates with metrics
            top_n: Number of top candidates to select
            weights: Optional metric weights (loudness, pause, density, pace)
            
        Returns:
            Top N candidates sorted by score
        """
        if weights is None:
            weights = {
                "loudness": 0.25,
                "pause": 0.25,
                "word_density": 0.25,
                "speech_pace": 0.25  # Inverted: lower = better (faster)
            }
        
        logger.info(f"Selecting top {top_n} candidates from {len(enriched_candidates)}...")
        
        # Calculate combined score for each candidate
        for candidate in enriched_candidates:
            score = 0.0
            
            # Higher is better for loudness, pause, density
            score += weights.get("loudness", 0) * candidate.get("loudness", 0.5)
            score += weights.get("pause", 0) * candidate.get("pause_coherence", 0.5)
            score += weights.get("word_density", 0) * min(candidate.get("word_density", 0) / 5.0, 1.0)
            
            # Lower is better for pace (inverted)
            score += weights.get("speech_pace", 0) * (1.0 - candidate.get("speech_pace", 0.5))
            
            candidate['combined_score'] = score
        
        # Sort by combined score (descending)
        sorted_candidates = sorted(enriched_candidates, key=lambda x: x['combined_score'], reverse=True)
        
        # Select top N
        top_candidates = sorted_candidates[:top_n]
        
        logger.info(f"Top {len(top_candidates)} candidates selected")
        for idx, candidate in enumerate(top_candidates):
            logger.info(
                f"  #{idx+1}: {candidate['start']:.1f}-{candidate['end']:.1f}s "
                f"(score={candidate['combined_score']:.3f})"
            )
        
        return top_candidates

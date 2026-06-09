"""
VAD (Voice Activity Detection) Processor
Uses Silero VAD to detect speech segments and remove silence
"""
import logging
from pathlib import Path
from typing import List, Tuple, Dict
import torch
import torchaudio

logger = logging.getLogger(__name__)


class VADProcessor:
    """Voice Activity Detection using Silero VAD"""
    
    def __init__(self, threshold: float = 0.5, min_segment_duration: float = 2.0, merge_gap: float = 1.0):
        """
        Initialize VAD processor
        
        Args:
            threshold: Speech detection confidence threshold (0-1)
            min_segment_duration: Minimum speech segment duration in seconds
            merge_gap: Merge segments with gaps smaller than this (seconds)
        """
        self.threshold = threshold
        self.min_segment_duration = min_segment_duration
        self.merge_gap = merge_gap
        self.model = None
        self.utils = None
        
    def _load_model(self):
        """Lazy load Silero VAD model"""
        if self.model is None:
            logger.info(f"Loading Silero VAD model (threshold={self.threshold})...")
            try:
                # Load Silero VAD v4
                self.model, self.utils = torch.hub.load(
                    repo_or_dir='snakers4/silero-vad',
                    model='silero_vad',
                    force_reload=False,
                    onnx=False
                )
                logger.info("VAD model loaded successfully")
            except Exception as e:
                logger.error(f"Failed to load VAD model: {e}")
                raise
    
    def get_speech_segments(self, audio_path: Path, sample_rate: int = 16000) -> List[Dict]:
        """
        Detect speech segments in audio file
        
        Args:
            audio_path: Path to audio file
            sample_rate: Target sample rate (Silero VAD requires 16000)
            
        Returns:
            List of speech segments: [{"start": 0.5, "end": 5.2, "confidence": 0.95}, ...]
        """
        self._load_model()
        
        audio_path = Path(audio_path).resolve()
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        
        try:
            # Load audio
            logger.info(f"Processing audio with VAD: {audio_path.name}")
            wav, sr = torchaudio.load(str(audio_path))
            
            # Resample if needed (Silero VAD expects 16kHz)
            if sr != sample_rate:
                logger.debug(f"Resampling from {sr}Hz to {sample_rate}Hz")
                resampler = torchaudio.transforms.Resample(sr, sample_rate)
                wav = resampler(wav)
            
            # Convert to mono if stereo
            if wav.shape[0] > 1:
                wav = wav.mean(dim=0, keepdim=True)
            
            # Get speech timestamps using Silero VAD utils
            speech_timestamps = self.utils[0](
                wav.squeeze(),
                self.model,
                threshold=self.threshold,
                sampling_rate=sample_rate,
                min_speech_duration_ms=int(self.min_segment_duration * 1000),
                min_silence_duration_ms=int(self.merge_gap * 1000),
                return_seconds=True
            )
            
            # Convert to our format
            segments = []
            for ts in speech_timestamps:
                segments.append({
                    "start": float(ts['start']),
                    "end": float(ts['end']),
                    "confidence": 1.0  # Silero VAD doesn't return confidence per segment
                })
            
            # Merge close segments
            segments = self._merge_close_segments(segments)
            
            # Filter by minimum duration
            segments = self._filter_by_duration(segments)
            
            total_speech = sum(s['end'] - s['start'] for s in segments)
            total_duration = wav.shape[1] / sample_rate
            speech_ratio = total_speech / total_duration if total_duration > 0 else 0
            
            logger.info(f"Detected {len(segments)} speech segments")
            logger.info(f"Total speech: {total_speech:.1f}s / {total_duration:.1f}s ({speech_ratio*100:.1f}%)")
            
            return segments
            
        except Exception as e:
            logger.error(f"VAD processing failed: {e}")
            raise
    
    def _filter_by_duration(self, segments: List[Dict]) -> List[Dict]:
        """Remove segments shorter than min_segment_duration"""
        filtered = []
        for seg in segments:
            duration = seg['end'] - seg['start']
            if duration >= self.min_segment_duration:
                filtered.append(seg)
            else:
                logger.debug(f"Filtered out short segment: {duration:.2f}s < {self.min_segment_duration}s")
        return filtered
    
    def _merge_close_segments(self, segments: List[Dict]) -> List[Dict]:
        """Merge segments with gaps smaller than merge_gap"""
        if not segments:
            return segments
        
        merged = [segments[0].copy()]
        
        for seg in segments[1:]:
            last = merged[-1]
            gap = seg['start'] - last['end']
            
            if gap <= self.merge_gap:
                # Merge segments
                merged[-1]['end'] = seg['end']
                merged[-1]['confidence'] = (last['confidence'] + seg['confidence']) / 2
                logger.debug(f"Merged segments (gap={gap:.2f}s)")
            else:
                merged.append(seg.copy())
        
        return merged
    
    def get_total_speech_duration(self, segments: List[Dict]) -> float:
        """Calculate total speech duration from segments"""
        return sum(seg['end'] - seg['start'] for seg in segments)
    
    def get_speech_ratio(self, segments: List[Dict], total_duration: float) -> float:
        """Calculate ratio of speech to total duration"""
        speech_duration = self.get_total_speech_duration(segments)
        return speech_duration / total_duration if total_duration > 0 else 0.0
    
    def fallback_full_audio(self, audio_path: Path) -> List[Dict]:
        """
        Fallback: return full audio as single segment
        Used when VAD fails or is disabled
        """
        import subprocess
        
        # Get duration using ffprobe
        try:
            cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                   "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            duration = float(result.stdout.strip())
            
            logger.warning(f"Using fallback: full audio as single segment ({duration:.1f}s)")
            return [{"start": 0.0, "end": duration, "confidence": 1.0}]
            
        except Exception as e:
            logger.error(f"Fallback failed to get duration: {e}")
            raise

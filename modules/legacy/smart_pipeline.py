"""
Smart Pipeline Orchestrator - Main coordinator for PATH A + B
Integrates VAD + Smart Sampling + Genre-aware detection for 90% accuracy
"""
import logging
import time
from pathlib import Path
from typing import List, Dict, Optional, Tuple
import json

logger = logging.getLogger(__name__)


class SmartPipeline:
    """
    Smart Sampling Pipeline Orchestrator
    
    6-Stage Pipeline:
    1. VAD Segmentation - Remove silence
    2. Audio PreFilter - Generate candidates
    3. Smart Sample Transcription - Triple sampling
    4. Dynamic Top-N Selection - Best candidates
    5. Full Transcription - Complete winners
    6. Viral Clip Detection - Genre-aware ranking
    """
    
    def __init__(self, config: Dict, audio_path: Path, niche: str = "auto", job_id: str = None):
        """
        Initialize smart pipeline
        
        Args:
            config: Configuration dict from app_config.yaml
            audio_path: Path to audio file
            niche: Content niche for Indonesian-optimized detection (default: "auto")
            job_id: Unique job identifier for cache isolation (prevents cross-video cache collision)
        """
        self.config = config
        self.audio_path = Path(audio_path)
        self.smart_config = config.get('settings', {}).get('smart_mode', {})
        self.niche = niche
        self.job_id = job_id  # Store for cache context
        
        # Validate config
        if not self.smart_config.get('enabled', False):
            raise ValueError("Smart mode is not enabled in config")
        
        # Initialize components (lazy loading)
        self._vad_processor = None
        self._smart_transcriber = None
        self._moment_selector = None
        self._viral_detector = None
        
        # Stats tracking
        self.stats = {
            'start_time': time.time(),
            'stage_times': {},
            'candidates_generated': 0,
            'candidates_sampled': 0,
            'candidates_transcribed': 0,
            'total_audio_transcribed': 0.0,
            'vad_speech_ratio': 0.0
        }
    
    @property
    def vad_processor(self):
        """Lazy load VAD processor"""
        if self._vad_processor is None:
            from modules.legacy.vad_processor import VADProcessor
            vad_cfg = self.smart_config.get('vad', {})
            self._vad_processor = VADProcessor(
                threshold=vad_cfg.get('threshold', 0.5),
                min_segment_duration=vad_cfg.get('min_segment_duration', 2.0),
                merge_gap=vad_cfg.get('merge_gap', 1.0)
            )
        return self._vad_processor
    
    @property
    def smart_transcriber(self):
        """Lazy load smart transcriber"""
        if self._smart_transcriber is None:
            from modules.legacy.smart_transcriber import SmartTranscriber
            model_size = self.config.get('settings', {}).get('whisper_model', 'base')
            sample_duration = self.smart_config.get('sampling', {}).get('sample_duration', 7)
            self._smart_transcriber = SmartTranscriber(
                model_size=model_size,
                sample_duration=sample_duration
            )
        return self._smart_transcriber
    
    @property
    def moment_selector(self):
        """Lazy load moment selector"""
        if self._moment_selector is None:
            from modules.legacy.moment_selector import LocalPreFilter
            # Use existing LocalPreFilter with smart mode enhancements
            self._moment_selector = LocalPreFilter(
                config=self.config.get('settings', {}).get('moment_selection', {}),
                logger=logger
            )
        return self._moment_selector
    
    @property
    def viral_detector(self):
        """Lazy load viral clip detector"""
        if self._viral_detector is None:
            from modules.legacy.viral_clip_detector_lightweight import ViralClipDetectorLightweight
            from modules.legacy.llm_provider import get_provider
            
            llm_provider = get_provider(
                self.config.get('settings', {})
            )
            
            # Build compatible config for viral detector
            # It expects prompts and llm at root level
            detector_config = {
                'prompts': self.config.get('settings', {}).get('prompts', {}),
                'llm': self.config.get('settings', {}).get('llm', {}),
                'clip_detection': self.config.get('settings', {}).get('clip_detection', {})
            }
            
            self._viral_detector = ViralClipDetectorLightweight(
                config=detector_config,
                llm_client=llm_provider
            )
        return self._viral_detector
    
    def run(self, progress_callback: Optional[callable] = None) -> Dict:
        """
        Run complete smart pipeline
        
        Args:
            progress_callback: Optional callback(stage, progress, message)
            
        Returns:
            Final result with top viral clips
        """
        logger.info("=" * 80)
        logger.info("SMART PIPELINE - 6 STAGES FOR 90% ACCURACY")
        logger.info("=" * 80)
        
        try:
            # Stage 1: VAD Segmentation
            vad_segments = self._stage1_vad_segmentation(progress_callback)
            
            # Stage 2: Audio PreFilter
            candidates = self._stage2_audio_prefilter(vad_segments, progress_callback)
            
            # Stage 3: Smart Sample Transcription
            enriched_candidates = self._stage3_smart_sampling(candidates, progress_callback)
            
            # Stage 4: Dynamic Top-N Selection
            top_candidates = self._stage4_select_top_n(enriched_candidates, progress_callback)
            
            # Stage 5: Full Transcription
            transcribed_candidates = self._stage5_full_transcription(top_candidates, progress_callback)
            
            # Stage 6: Viral Clip Detection (Genre-aware)
            final_clips = self._stage6_viral_detection(transcribed_candidates, progress_callback)
            
            # Calculate total time
            total_time = time.time() - self.stats['start_time']
            self.stats['total_time'] = total_time
            
            logger.info("=" * 80)
            logger.info(f"PIPELINE COMPLETE in {total_time/60:.1f} minutes")
            logger.info(f"  Total audio transcribed: {self.stats['total_audio_transcribed']/60:.1f} min")
            logger.info(f"  Candidates: {self.stats['candidates_generated']} → {self.stats['candidates_sampled']} → {self.stats['candidates_transcribed']}")
            logger.info(f"  Final clips: {len(final_clips)}")
            logger.info("=" * 80)
            
            return {
                'clips': final_clips,
                'stats': self.stats,
                'success': True
            }
            
        except Exception as e:
            logger.error(f"Smart pipeline failed: {e}", exc_info=True)
            
            # Fallback to legacy if enabled
            if self.smart_config.get('fallback', {}).get('enabled', True):
                logger.warning("Falling back to legacy mode...")
                return self._fallback_legacy()
            else:
                raise
    
    def _stage1_vad_segmentation(self, progress_callback) -> List[Dict]:
        """Stage 1: Voice Activity Detection"""
        stage_start = time.time()
        logger.info("\n[STAGE 1/6] VAD Segmentation - Removing silence")
        
        if progress_callback:
            progress_callback(1, 6, "VAD: Detecting speech segments...")
        
        try:
            vad_segments = self.vad_processor.get_speech_segments(self.audio_path)
            
            total_speech = self.vad_processor.get_total_speech_duration(vad_segments)
            
            # Get total duration for ratio calculation
            import subprocess
            cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                   "-of", "default=noprint_wrappers=1:nokey=1", str(self.audio_path)]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            total_duration = float(result.stdout.strip())
            
            speech_ratio = self.vad_processor.get_speech_ratio(vad_segments, total_duration)
            self.stats['vad_speech_ratio'] = speech_ratio
            
            logger.info(f"  Speech segments: {len(vad_segments)}")
            logger.info(f"  Speech time: {total_speech/60:.1f} min ({speech_ratio*100:.1f}%)")
            
            self.stats['stage_times']['vad'] = time.time() - stage_start
            return vad_segments
            
        except Exception as e:
            logger.warning(f"VAD failed: {e}. Using fallback (full audio)")
            fallback_segments = self.vad_processor.fallback_full_audio(self.audio_path)
            self.stats['stage_times']['vad'] = time.time() - stage_start
            return fallback_segments
    
    def _stage2_audio_prefilter(self, vad_segments: List[Dict], progress_callback) -> List[Dict]:
        """Stage 2: Generate candidate windows using audio analysis"""
        stage_start = time.time()
        logger.info("\n[STAGE 2/6] Audio PreFilter - Generating candidates")
        
        if progress_callback:
            progress_callback(2, 6, "PreFilter: Analyzing audio patterns...")
        
        # Get total duration
        import subprocess
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", str(self.audio_path)]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        total_duration = float(result.stdout.strip())
        
        # Generate variable-length candidate windows from VAD segments
        candidates = []
        num_candidates = self.smart_config.get('sampling', {}).get('num_candidates', 20)
        
        # Strategy: Create overlapping windows of varying sizes
        durations = [15, 20, 30, 45, 60, 90]  # Variable window sizes
        
        # FIX: Force equal distribution across ENTIRE video timeline
        # Divide video into equal sections to ensure coverage
        num_sections = max(10, int(total_duration / 300))  # At least 10 sections, or 1 per 5 min
        section_duration = total_duration / num_sections
        
        logger.info(f"  Video duration: {total_duration/60:.1f} min")
        logger.info(f"  Dividing into {num_sections} sections for equal coverage")
        
        for section_idx in range(num_sections):
            section_start = section_idx * section_duration
            section_end = min((section_idx + 1) * section_duration, total_duration)
            
            # For each section, try different durations
            for duration in durations:
                if section_end - section_start >= duration:
                    # Create window at start, middle, and end of section
                    positions = [
                        section_start,
                        section_start + (section_end - section_start - duration) / 2,
                        max(section_start, section_end - duration)
                    ]
                    
                    for pos in positions:
                        # Ensure window doesn't exceed total duration
                        if pos + duration <= total_duration:
                            candidates.append({
                                'start': pos,
                                'end': pos + duration,
                                'duration': duration,
                                'section_id': section_idx
                            })
        
        # Analyze loudness and pause for all candidates
        logger.info(f"  Analyzing {len(candidates)} candidate windows (evenly distributed)...")
        
        # Analyze loudness
        loudness_scores = self.moment_selector.analyze_loudness(str(self.audio_path))
        
        # Map scores to candidates
        for candidate in candidates:
            mid_point = (candidate['start'] + candidate['end']) / 2
            segment_idx = int(mid_point / self.moment_selector.segment_length)
            
            if segment_idx < len(loudness_scores):
                candidate['loudness'] = loudness_scores[segment_idx]
            else:
                candidate['loudness'] = 0.5
            
            candidate['pause_coherence'] = 0.5  # Will be refined in sampling
        
        # Sort by loudness and take top N
        # BUT ensure we get candidates from different sections (diversity)
        candidates_sorted = sorted(candidates, key=lambda x: x['loudness'], reverse=True)
        
        # Diverse selection: pick top from each section
        selected = []
        sections_used = set()
        
        # First pass: get best from each section
        for candidate in candidates_sorted:
            if len(selected) >= num_candidates:
                break
            if candidate['section_id'] not in sections_used:
                selected.append(candidate)
                sections_used.add(candidate['section_id'])
        
        # Second pass: fill remaining slots with highest scoring
        for candidate in candidates_sorted:
            if len(selected) >= num_candidates:
                break
            if candidate not in selected:
                selected.append(candidate)
        
        candidates = selected
        
        self.stats['candidates_generated'] = len(candidates)
        logger.info(f"  Selected top {len(candidates)} candidates from {len(sections_used)} sections")
        
        self.stats['stage_times']['prefilter'] = time.time() - stage_start
        return candidates
    
    def _stage3_smart_sampling(self, candidates: List[Dict], progress_callback) -> List[Dict]:
        """Stage 3: Triple sampling (3x7s per candidate)"""
        stage_start = time.time()
        logger.info("\n[STAGE 3/6] Smart Sample Transcription - Triple sampling")
        
        if progress_callback:
            progress_callback(3, 6, "Sampling: Transcribing samples...")
        
        def sample_progress(current, total, message):
            if progress_callback:
                progress_callback(3, 6, f"Sampling: {current}/{total} candidates")
        
        enriched = self.smart_transcriber.transcribe_samples(
            candidates,
            self.audio_path,
            progress_callback=sample_progress
        )
        
        # Calculate total audio transcribed
        sample_duration = self.smart_config.get('sampling', {}).get('sample_duration', 7)
        positions = self.smart_config.get('sampling', {}).get('positions', 3)
        total_sampled = len(enriched) * sample_duration * positions
        
        self.stats['candidates_sampled'] = len(enriched)
        self.stats['total_audio_transcribed'] += total_sampled
        
        logger.info(f"  Transcribed {total_sampled:.0f}s of audio in samples")
        
        self.stats['stage_times']['sampling'] = time.time() - stage_start
        return enriched
    
    def _stage4_select_top_n(self, enriched_candidates: List[Dict], progress_callback) -> List[Dict]:
        """Stage 4: Select top N based on combined metrics"""
        stage_start = time.time()
        logger.info("\n[STAGE 4/6] Dynamic Top-N Selection")
        
        if progress_callback:
            progress_callback(4, 6, "Selection: Ranking candidates...")
        
        top_n = self.smart_config.get('sampling', {}).get('top_n', 5)
        weights = self.smart_config.get('metrics_weights', {})
        
        top_candidates = self.smart_transcriber.select_top_candidates(
            enriched_candidates,
            top_n=top_n,
            weights=weights
        )
        
        logger.info(f"  Selected top {len(top_candidates)} candidates for full transcription")
        
        self.stats['stage_times']['selection'] = time.time() - stage_start
        return top_candidates
    
    def _stage5_full_transcription(self, top_candidates: List[Dict], progress_callback) -> List[Dict]:
        """Stage 5: Full transcription of top N winners"""
        stage_start = time.time()
        logger.info("\n[STAGE 5/6] Full Transcription - Complete audio for winners")
        
        transcribed = []
        total_duration = 0
        
        for idx, candidate in enumerate(top_candidates):
            if progress_callback:
                progress_callback(5, 6, f"Transcribing: {idx+1}/{len(top_candidates)} winners")
            
            logger.info(f"  Transcribing winner #{idx+1}: {candidate['start']:.1f}-{candidate['end']:.1f}s")
            
            # Full transcription
            transcript = self.smart_transcriber.transcribe_full_range(
                self.audio_path,
                candidate['start'],
                candidate['end']
            )
            
            # Merge transcript into candidate
            candidate['transcript'] = transcript
            candidate['transcript_text'] = " ".join(seg['text'] for seg in transcript.get('segments', []))
            
            transcribed.append(candidate)
            total_duration += candidate['duration']
        
        self.stats['candidates_transcribed'] = len(transcribed)
        self.stats['total_audio_transcribed'] += total_duration
        
        logger.info(f"  Fully transcribed {total_duration:.0f}s of audio")
        
        self.stats['stage_times']['full_transcription'] = time.time() - stage_start
        return transcribed
    
    def _stage6_viral_detection(self, transcribed_candidates: List[Dict], progress_callback) -> List[Dict]:
        """Stage 6: Genre-aware viral clip detection (PATH B)"""
        stage_start = time.time()
        logger.info("\n[STAGE 6/6] Viral Clip Detection - Genre-aware ranking")
        
        if progress_callback:
            progress_callback(6, 6, "Viral Detection: LLM analysis...")
        
        # Convert transcribed candidates to segment format expected by viral detector
        # The segments already have ABSOLUTE timestamps (adjusted by transcribe_full_range)
        transcript_segments = []
        
        # DEBUG: Log what we received
        logger.info(f"DEBUG STAGE6: Received {len(transcribed_candidates)} transcribed candidates")
        for i, candidate in enumerate(transcribed_candidates):
            logger.info(f"DEBUG STAGE6: Candidate {i+1} has {len(candidate.get('segments', []))} segments")
            if i == 0 and candidate.get('segments'):
                first_seg = candidate['segments'][0]
                logger.info(f"DEBUG STAGE6: First segment example: start={first_seg.get('start'):.1f}s, text={first_seg.get('text', '')[:50]}")
        
        for candidate in transcribed_candidates:
            # Extract segments with absolute timestamps
            # Segments are in candidate['transcript']['segments']
            transcript_dict = candidate.get('transcript', {})
            segments = transcript_dict.get('segments', [])
            
            for segment in segments:
                transcript_segments.append({
                    'start': segment['start'],  # Already absolute from transcribe_full_range
                    'end': segment['end'],
                    'text': segment['text']
                })
        
        # DEBUG: Log timestamp ranges being passed to viral detector
        if transcript_segments:
            timestamps = [(s['start'], s['end']) for s in transcript_segments]
            min_time = min(t[0] for t in timestamps)
            max_time = max(t[1] for t in timestamps)
            logger.info(f"  📊 Passing {len(transcript_segments)} segments spanning {min_time/60:.1f} to {max_time/60:.1f} minutes")
        
        # Run viral detection with full transcript segments
        try:
            # Use niche from CLI if specified, otherwise use config genre
            genre = self.niche if self.niche != "auto" else self.config.get('settings', {}).get('clip_detection', {}).get('genre', 'default')
            
            if self.niche == "auto":
                logger.info(f"  🧠 Mode: Auto-Detecting Genre from Transcript (Default: {genre})")
                logger.info(f"  📋 Available Genres: Comedy, Interview, Educational, Motivational, Drama/Debate, Storytelling")
            else:
                logger.info(f"  🎯 Mode: Forced Niche/Genre: {genre}")
            viral_clips = self.viral_detector.find_viral_clips(
                transcript_segments, 
                genre=genre, 
                niche=self.niche,
                context_id=self.job_id  # Pass job_id for cache isolation
            )
            
            # Convert ClipCandidate objects to dicts
            final_clips = []
            for clip in viral_clips:
                final_clips.append({
                    'start': clip.start_time,
                    'end': clip.end_time,
                    'duration': clip.duration,
                    'transcript_text': clip.transcript_text,
                    'scores': clip.scores,
                    'reasoning': clip.reasoning,
                    'final_score': clip.final_score or clip.scores.get('total', 0)
                })
            
            logger.info(f"  Detected {len(final_clips)} viral clips")
        except Exception as e:
            logger.warning(f"Viral detection failed: {e}. Using scored candidates.")
            # Fallback: use top scored candidates
            final_clips = []
            for candidate in transcribed_candidates:
                final_clips.append({
                    'start': candidate['start'],
                    'end': candidate['end'],
                    'duration': candidate['duration'],
                    'transcript_text': candidate.get('transcript_text', ''),
                    'scores': {'total': candidate.get('combined_score', 0)},
                    'reasoning': {},
                    'final_score': candidate.get('combined_score', 0)
                })
            final_clips = sorted(final_clips, key=lambda x: x['final_score'], reverse=True)
        
        self.stats['stage_times']['viral_detection'] = time.time() - stage_start
        return final_clips
    
    def _fallback_legacy(self) -> Dict:
        """Fallback to legacy full transcription mode"""
        logger.warning("Executing legacy fallback...")
        
        from modules.legacy.transcriber import transcribe_chunked
        from pathlib import Path
        
        # Full transcription
        output_json = Path(self.audio_path).parent / "transcript_full.json"
        transcribe_chunked(self.audio_path, output_json)
        
        # Load transcript
        transcript = json.loads(output_json.read_text())
        
        # Use moment selector
        # (Legacy flow continues here...)
        
        return {
            'clips': [],
            'stats': self.stats,
            'success': False,
            'fallback': True
        }

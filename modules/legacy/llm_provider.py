"""
LLM Provider abstraction for moment selection.

Supports: Gemini CLI (primary), Groq (legacy), Gemini API (legacy), Local (no API)
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
import os
import logging
import time
import json
import re
from pathlib import Path
from pathlib import Path
from dataclasses import dataclass
# Import the new lightweight detector
from modules.legacy.viral_clip_detector_lightweight import ViralClipDetectorLightweight, ClipCandidate as LightweightClipCandidate

logger = logging.getLogger(__name__)

@dataclass
class ClipCandidate:
    clip_id: int
    start_time: float
    end_time: float
    duration: float
    transcript_text: str
    scores: Dict[str, float]
    reasoning: Dict[str, any]
    hook_validation: Optional[Dict] = None
    share_analysis: Optional[Dict] = None

class ViralClipDetector:
    def __init__(self, config, llm_client):
        self.config = config
        self.llm = llm_client
        # Fix: handle both absolute and relative paths for prompts
        base_dir = config.get('prompts', {}).get('base_dir', 'prompts')
        if os.path.isabs(base_dir):
            self.prompts_dir = Path(base_dir)
        else:
            # Relative to BMAD root (parent of modules/)
            bmad_root = Path(__file__).resolve().parent.parent.parent
            self.prompts_dir = bmad_root / base_dir
            
        # Load prompts
        prompt_config = config.get('prompts', {})
        self.master_prompt = self._load_prompt(prompt_config.get('master_analyzer', 'master_clip_analyzer.txt'))
        self.lw_prompt = self._load_prompt(prompt_config.get('lightweight_analyzer', 'master_clip_analyzer_lightweight.txt'))
        self.hook_prompt = self._load_prompt(prompt_config.get('hook_validator', 'hook_validator.txt'))
        self.share_prompt = self._load_prompt(prompt_config.get('shareability_checker', 'shareability_checker.txt'))
    
    def _load_prompt(self, filename: str) -> str:
        """Load prompt from file."""
        path = self.prompts_dir / filename
        if not path.exists():
            logger.error(f"Prompt file not found: {path}")
            # Fallback to empty string or default to prevent crash, but strictly should exist
            return ""
        return path.read_text(encoding='utf-8')
    
    def _parse_json_response(self, response: str) -> dict:
        """Extract JSON from LLM response (handles markdown wrapping)."""
        if hasattr(response, 'choices'): # Handle Groq Object
            response = response.choices[0].message.content
        elif hasattr(response, 'text'): # Handle Gemini Object
            response = response.text
            
        json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_str = response
        
        # Cleanup common JSON errors if needed
        json_str = json_str.strip()
        return json.loads(json_str)
    
    def find_viral_clips(self, transcript_segments: List[Dict], genre: str = 'default', video_path: str = None) -> List[ClipCandidate]:
        """
        Multi-stage viral clip detection pipeline.
        """
        mode = self.config.get('clip_detection', {}).get('mode', 'lightweight')
        logger.info(f"=== VIRAL CLIP DETECTION PIPELINE ({mode.upper()}) STARTED ===")
        
        if mode == 'lightweight':
            # Delegate to specialized lightweight detector
            lw_detector = ViralClipDetectorLightweight(self.config, self.llm)
            return lw_detector.find_viral_clips(transcript_segments, genre, niche=genre, video_path=video_path)
        
        if video_path:
            logger.warning("⚠️ Video-First analysis only supported in 'lightweight' mode. Ignoring video_path.")
        
        # Stage 1: Candidate Detection
        candidates = self._stage1_detect_candidates(transcript_segments, genre)
        logger.info(f"Stage 1 (Recall): Found {len(candidates)} candidates scoring >=20/40")
        
        if not candidates:
            logger.warning("No candidates found. Video may lack viral-worthy segments.")
            return []
        
        # Stage 2: Hook Validation
        validated = self._stage2_validate_hooks(candidates)
        logger.info(f"Stage 2 (Precision): {len(validated)}/{len(candidates)} passed hook validation (>=6/10)")
        
        if not validated:
            logger.warning("All clips rejected due to weak hooks.")
            # Fallback: if rigid validation kills everything, return top candidates from Stage 1 but warned
            if candidates:
                logger.info("Fallback: Returning top Stage 1 candidates despite weak hooks.")
                return candidates[:3]
            return []
        
        # Stage 3: Shareability Analysis
        ranked = self._stage3_score_shareability(validated)
        logger.info(f"Stage 3 (Business): Analyzed shareability")
        
        # Stage 4: Duration Weighting
        final = self._stage4_apply_duration_weighting(ranked)
        logger.info(f"Stage 4 (Optimization): Applied duration multipliers")
        
        # Return top N clips
        max_clips = self.config.get('clip_detection', {}).get('output', {}).get('max_clips_per_video', 5)
        top_clips = final[:max_clips]
        
        return top_clips
    
    # Internal methods for Standard Pipeline
    def _stage1_detect_candidates(self, segments: List[Dict], genre: str) -> List[ClipCandidate]:
        """Stage 1: Cast wide net for potential viral clips."""
        transcript_text = self._format_transcript(segments)
        genre_prompt = self._load_genre_prompt(genre)
        
        full_prompt = self.master_prompt.replace('{transcript_with_timestamps}', transcript_text)
        if genre_prompt:
            full_prompt = f"{full_prompt}\n\nGENRE-SPECIFIC GUIDANCE:\n{genre_prompt}"
        
        try:
            # Polymorphic call - works if self.llm is GroqProvider or GeminiProvider wrapper
            # But here self.llm is likely the raw client or the provider instance? 
            # Design decision: Pass the Provider Instance which has a unified 'generate' or use raw client?
            # Existing code uses self.client in GroqProvider.
            # Let's assume self.llm is the GroqProvider instance and we add a helper method there, 
            # OR we implement the call directly here if we have the client.
            # Ideally, ViralClipDetector uses the LLMProvider abstraction.
            
            response = self.llm.generate_content(full_prompt) # We will add this helper to providers
            data = self._parse_json_response(response)
            
            candidates = []
            min_score = self.config.get('clip_detection', {}).get('thresholds', {}).get('minimum_total_score', 20)
            
            for c in data.get('candidates', []):
                if c['scores']['total'] >= min_score:
                    candidates.append(ClipCandidate(
                        clip_id=c['clip_id'],
                        start_time=c['start_time'],
                        end_time=c['end_time'],
                        duration=c['duration'],
                        transcript_text=c['transcript_text'],
                        scores=c['scores'],
                        reasoning=c['reasoning']
                    ))
            return candidates
        except Exception as e:
            logger.error(f"Stage 1 error: {e}")
            return []
            
    def _stage2_validate_hooks(self, candidates: List[ClipCandidate]) -> List[ClipCandidate]:
        validated = []
        min_hook_score = self.config.get('clip_detection', {}).get('thresholds', {}).get('minimum_hook_score', 6)
        
        for clip in candidates:
            # approx first 15 words
            hook_text = ' '.join(clip.transcript_text.split()[:15])
            hook_prompt = self.hook_prompt.replace('{hook_text}', hook_text)
            
            try:
                response = self.llm.generate_content(hook_prompt)
                hook_data = self._parse_json_response(response)
                clip.hook_validation = hook_data
                
                if hook_data.get('verdict') == 'ACCEPT' and hook_data.get('hook_score', 0) >= min_hook_score:
                    validated.append(clip)
                else:
                    logger.debug(f"Clip {clip.clip_id} rejected: Hook score {hook_data.get('hook_score')}")
            except Exception as e:
                logger.error(f"Hook validation error clip {clip.clip_id}: {e}")
                # Be permissive on error
                validated.append(clip)
        
        return validated

    def _stage3_score_shareability(self, clips: List[ClipCandidate]) -> List[ClipCandidate]:
        for clip in clips:
            share_prompt = self.share_prompt.replace('{clip_text}', clip.transcript_text)
            try:
                response = self.llm.generate_content(share_prompt)
                share_data = self._parse_json_response(response)
                clip.share_analysis = share_data
                
                trigger_count = share_data.get('trigger_count', 0)
                bonus = trigger_count * 2
                clip.scores['shareability_bonus'] = bonus
                clip.scores['stage3_total'] = clip.scores['total'] + bonus
            except Exception as e:
                logger.error(f"Shareability error clip {clip.clip_id}: {e}")
                clip.scores['stage3_total'] = clip.scores['total']
        
        return sorted(clips, key=lambda x: x.scores.get('stage3_total', 0), reverse=True)

    def _stage4_apply_duration_weighting(self, clips: List[ClipCandidate]) -> List[ClipCandidate]:
        dur_config = self.config.get('clip_detection', {}).get('duration', {})
        multipliers = self.config.get('clip_detection', {}).get('duration_multipliers', {})
        
        optimal_range = dur_config.get('optimal', [15, 30])
        acceptable_range = dur_config.get('acceptable', [31, 45])
        penalized_range = dur_config.get('penalized', [46, 60])
        
        for clip in clips:
            d = clip.duration
            if optimal_range[0] <= d <= optimal_range[1]:
                m = multipliers.get('optimal', 1.0)
                zone = 'optimal'
            elif acceptable_range[0] <= d <= acceptable_range[1]:
                m = multipliers.get('acceptable', 0.85)
                zone = 'acceptable'
            elif penalized_range[0] <= d <= penalized_range[1]:
                m = multipliers.get('penalized', 0.7)
                zone = 'penalized'
            else:
                m = multipliers.get('rejected', 0.5)
                zone = 'rejected'
            
            clip.scores['final_score'] = clip.scores.get('stage3_total', 0) * m
            clip.scores['duration_zone'] = zone
            clip.scores['duration_multiplier'] = m
            
        return sorted(clips, key=lambda x: x.scores['final_score'], reverse=True)

    def _format_transcript(self, segments: List[Dict]) -> str:
        lines = []
        for seg in segments:
            # Handle standard whisper segment format
            start = seg.get('start', 0)
            end = seg.get('end', 0)
            text = seg.get('text', '').strip()
            lines.append(f"[{start:.2f}s - {end:.2f}s] {text}")
        return '\\n'.join(lines)

    def _load_genre_prompt(self, genre: str) -> Optional[str]:
        genre_map = self.config.get('prompts', {}).get('genre_map', {})
        # Map input genre to filename, default to 'general'
        # If genre not found in map, try default key
        filename = genre_map.get(genre, genre_map.get('default'))
        if filename:
            try:
                return self._load_prompt(filename)
            except: return None
        return None

class GroqAPIError(Exception):
    """Groq API specific error."""
    pass


class LLMProvider(ABC):
    """Abstract base class for LLM providers."""

    @abstractmethod
    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """
        Rank candidates by moment quality.

        Args:
            candidates: List of {id, timestamp, transcript}
            config: {moment_selection: {provider: "groq", ...}}

        Returns:
            List of {id, score (0-100), reason} sorted by score DESC
        """
        pass

    @abstractmethod
    def validate_connection(self) -> bool:
        """
        Validate that connection to LLM API works.

        Returns:
            True if connection successful, False otherwise
        """
        pass

    @abstractmethod
    def generate_content(self, prompt: str) -> Any:
        """
        Generate content from LLM (Unified Interface).
        
        Args:
            prompt: Full prompt string
            
        Returns:
            Response object or string (provider specific, parsed by Detector)
        """
        pass

    @abstractmethod
    def estimate_cost(self) -> float:
        """
        Estimate cost for this ranking operation.

        Returns:
            Cost in USD (e.g., 0.0 for free, 0.01 for paid)
        """
        pass


    def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        """Analyze full transcript to find semantic segments."""
        pass

    def analyze_video(self, video_path: str, prompt: str) -> str:
        """
        Analyze video directly (optional).
        Returns raw text response (likely JSON).
        """
        raise NotImplementedError("This provider does not support video analysis.")

def get_provider(settings: Dict) -> LLMProvider:
    """
    Factory function to get appropriate LLM provider based on config.
    
    Args:
        settings: Configuration dict containing moment_selection.provider
        
    Returns:
        Appropriate LLMProvider instance (GeminiCliProvider, GroqProvider, GeminiProvider, or LocalProvider)
    """
    provider_name = settings.get("moment_selection", {}).get("provider", "gemini_cli").lower()
    
    if provider_name == "groq":
        try:
            return GroqProvider(settings)
        except Exception as e:
            logger.warning(f"Groq provider failed to initialize: {e}. Falling back to local.")
            return LocalProvider()
    elif provider_name == "gemini":
        try:
            return GeminiProvider(settings)
        except Exception as e:
            logger.warning(f"Gemini provider failed to initialize: {e}. Falling back to local.")
            return LocalProvider()
    elif provider_name == "gemini_cli":
        try:
            from modules.gemini_cli_provider import GeminiCliProvider
            return GeminiCliProvider(settings)
        except Exception as e:
            logger.warning(f"Gemini CLI provider failed to initialize: {e}. Falling back to local.")
            return LocalProvider()
    elif provider_name == "9router":
        try:
            return NineRouterProvider(settings)
        except Exception as e:
            logger.warning(f"9Router provider failed to initialize: {e}. Falling back to local.")
            return LocalProvider()
    else:
        return LocalProvider()


class GroqProvider(LLMProvider):
    """Groq LLM provider using llama-3.3-70b-versatile."""

    def __init__(self, config: Dict = None):
        """Initialize Groq provider."""
        self.api_key = os.getenv('GROQ_API_KEY')
        if not self.api_key:
            raise GroqAPIError("GROQ_API_KEY not set in .env")

        try:
            from groq import Groq
            self.client = Groq(api_key=self.api_key)
        except ImportError:
            raise GroqAPIError("groq package not installed. Run: pip install groq")

        # Get model from config or default
        # Default to a currently supported Groq model.
        self.model = "llama-3.3-70b-versatile"
        if config:
            self.model = config.get('moment_selection', {}).get('groq', {}).get('model', self.model)
        
        self.cost_per_call = 0.0  # Groq free tier
        self.cost_per_call = 0.0  # Groq free tier

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank 15 candidates using Groq API."""
        if not candidates:
            return []

        if len(candidates) > 15:
            candidates = candidates[:15]

        try:
            # Fix Bug #38: API Rate Limiting (Custom Retry Logic)
            for attempt in range(3):
                try:
                    start_time = time.time()
                    prompt = self._build_ranking_prompt(candidates, config)

                    response = self.client.chat.completions.create(
                        model=self.model,
                        messages=[
                            {
                                "role": "system",
                                "content": "You are a video editing expert. Rate moment quality."
                            },
                            {
                                "role": "user",
                                "content": prompt
                            }
                        ],
                        temperature=0.1,
                        max_tokens=1000,
                        timeout=30 # Fix Bug #57: API Timeout (30s)
                    )
                    break # Success
                except Exception as e:
                    if attempt == 2: raise # Re-raise on last attempt
                    logger.warning(f"Groq API Error (Attempt {attempt+1}/3): {e}. Retrying...")
                    time.sleep(2 * (attempt + 1)) # Exponential backoff: 2s, 4s

            duration = time.time() - start_time
            ranked = self._parse_response(response.choices[0].message.content, candidates)

            # Robustness: Groq may return a partial JSON list. Ensure all candidates
            # get a score so downstream code (and tests) don't silently drop items.
            if len(ranked) < len(candidates):
                try:
                    seen = {int(r.get("id")) for r in ranked if isinstance(r, dict) and r.get("id") is not None}
                except Exception:
                    seen = set()
                for c in candidates:
                    try:
                        cid = int(c.get("id"))
                    except Exception:
                        continue
                    if cid in seen:
                        continue
                    ranked.append({**c, "score": 50, "reason": "Groq returned partial output; filled by fallback"})

            logger.info(
                f"GroqProvider: ranked {len(candidates)} candidates in {duration:.2f}s, "
                f"cost=${self.cost_per_call:.4f}"
            )

            return ranked

        except Exception as e:
            logger.error(f"Groq ranking failed: {str(e)}")
            # Fallback to candidates with default score
            return [
                {**c, 'score': 50, 'reason': f"Groq Error: {str(e)[:50]}"}
                for c in candidates
            ]

    def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        """
        Analyze fully free-will semantic segments.
        Includes Smart Chunking to respect Groq Free Tier limits (~6k-15k TPM).
        """
        all_segments = []
        
        # Estimate tokens (1 token ~= 4 chars)
        # Limit per request: ~20,000 chars (~5k tokens) to leave room for output + system prompt
        CHUNK_SIZE = 20000 
        OVERLAP = 1000
        
        text_len = len(transcript_text)
        
        if text_len <= CHUNK_SIZE:
            chunks = [transcript_text]
        else:
            chunks = []
            start = 0
            while start < text_len:
                end = min(start + CHUNK_SIZE, text_len)
                # Find nearest newline to avoid cutting words
                if end < text_len:
                    next_newline = transcript_text.find('\n', end)
                    if next_newline != -1 and next_newline - end < 500:
                        end = next_newline + 1
                
                chunk = transcript_text[start:end]
                chunks.append(chunk)
                
                if end == text_len:
                    break
                
                # Overlap for next chunk
                start = end - OVERLAP
                # Backtrack start to nearest newline
                prev_newline = transcript_text.rfind('\n', 0, start)
                if prev_newline != -1:
                    start = prev_newline + 1

        logger.info(f"GroqProvider: Processing {len(chunks)} transcript chunks (Total len: {text_len} chars)")

        for i, chunk_text in enumerate(chunks):
            try:
                # Fix Bug #38: API Rate Limiting (Custom Retry Logic)
                for attempt in range(3):
                    try:
                        start_time = time.time()
                        prompt = self._build_semantic_prompt(chunk_text, config)

                        response = self.client.chat.completions.create(
                            model=self.model,
                            messages=[
                                {
                                    "role": "system",
                                    "content": "You are a professional video editor. Find viral clips."
                                },
                                {
                                    "role": "user",
                                    "content": prompt
                                }
                            ],
                            temperature=0.2,
                            max_tokens=2000
                        )
                        break 
                    except Exception as e:
                        if attempt == 2: raise 
                        wait_time = 5 * (attempt + 1)
                        logger.warning(f"Groq API Error (Chunk {i+1}/{len(chunks)}): {e}. Waiting {wait_time}s...")
                        time.sleep(wait_time)

                duration = time.time() - start_time
                chunk_segments = self._parse_semantic_response(response.choices[0].message.content)
                logger.info(f"   Chunk {i+1}: Found {len(chunk_segments)} clips in {duration:.2f}s")
                all_segments.extend(chunk_segments)
                
                # Be nice to the free tier rate limit
                if len(chunks) > 1:
                    time.sleep(2) 

            except Exception as e:
                logger.error(f"Groq semantic chunk analysis failed: {str(e)}")
                continue

        # Deduplicate overlapping results from chunks
        # Simple NMS (Non-Maximum Suppression)
        unique_segments = []
        for seg in all_segments:
            # Check overlap with existing
            is_dup = False
            for existing in unique_segments:
                start_diff = abs(seg.get('start', 0) - existing.get('start', 0))
                end_diff = abs(seg.get('end', 0) - existing.get('end', 0))
                if start_diff < 5 and end_diff < 5: # Almost same clip
                    is_dup = True
                    break
            if not is_dup:
                unique_segments.append(seg)
        
        return unique_segments

    def generate_content(self, prompt: str) -> Any:
        """Unified generation method for ViralClipDetector."""
        try:
             # Fix Bug #38: API Rate Limiting (Custom Retry Logic)
            for attempt in range(3):
                try:
                    response = self.client.chat.completions.create(
                        model=self.model,
                        messages=[
                            {"role": "system", "content": "You are a viral content expert analysis AI."},
                            {"role": "user", "content": prompt}
                        ],
                        temperature=0.1,
                        max_tokens=2000
                    )
                    return response
                except Exception as e:
                    error_msg = str(e).lower()
                    if '429' in error_msg or 'rate limit' in error_msg:
                        wait_time = 60 * (attempt + 1)
                        logger.warning(f"⏳ Groq Rate Limit (429) hit. Waiting {wait_time}s before retry...")
                        time.sleep(wait_time)
                    elif attempt == 2:
                        raise 
                    else:
                        time.sleep(2 * (attempt + 1))
        except Exception as e:
            logger.error(f"Groq generate_content failed: {e}")
            raise e

    def find_viral_clips_pipeline(self, transcript_segments: List[Dict], config: Dict, genre: str = 'general') -> List[ClipCandidate]:
        """Entry point for the multi-stage viral clip pipeline."""
        detector = ViralClipDetector(config, self)
        return detector.find_viral_clips(transcript_segments, genre)

    def validate_connection(self) -> bool:
        """Validate Groq connection by making a test call."""
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": "Say 'ok'"}],
                max_tokens=10
            )
            return response.choices[0].message.content.strip().lower() == "ok"
        except Exception as e:
            logger.error(f"Groq connection failed: {str(e)}")
            return False

    def estimate_cost(self) -> float:
        """Groq free tier, return 0."""
        return self.cost_per_call

    def _build_ranking_prompt(self, candidates: List[Dict], config: Dict = None) -> str:
        """
        Build prompt for Groq to rank candidates and select best sub-clip.
        Each candidate represents a 180s window containing multiple smaller segments.
        Phase 2A: Uses specialized prompts based on content_type.
        """
        candidates_text = ""
        for c in candidates:
            # Build segment list text
            # Format: [local_id] (start-end) Text...
            segments_str = "\\n".join(
                f"    [{s.get('local_id', 0)}] ({s.get('start',0):.1f}s - {s.get('end',0):.1f}s): {s.get('text', '').strip()}"
                for s in c.get('segments', [])
            )
            
            candidates_text += f"\n--- CANDIDATE WINDOW {c['id']} ---\n{segments_str}\n"

        # Phase 2A: Get specialized prompt based on content_type
        content_type = "general"  # Default
        specialized_instruction = "Identify the single most VIRAL contiguous clip."
        
        if config:
            content_type = config.get("moment_selection", {}).get("content_type", "general")
            prompts = config.get("moment_selection", {}).get("prompts", {})
            specialized_instruction = prompts.get(content_type, prompts.get("general", specialized_instruction))
        
        prompt = f"""Analyze the following video transcript windows (each approx 3 minutes).
{specialized_instruction}

CONSTRAINTS:
1. Clip duration must be between 30 and 180 seconds.
2. Clip must have a coherent topic (start and end on natural boundaries).
3. Do not cut off mid-sentence.

CANDIDATE DATA:
{candidates_text}

Return JSON array with ONE best clip per candidate window (or skip if bad):
[
  {{ 
    "window_id": <candidate_id>, 
    "score": <1-100 viral score>, 
    "start_segment_id": <id of first segment to include>,
    "end_segment_id": <id of last segment to include>,
    "reason": "<why this specific range?>"
  }},
  ...
]

Sort by score descending. Return valid JSON only.
"""
        return prompt

    def _build_semantic_prompt(self, transcript_text: str, config: Dict) -> str:
        """Build prompt for semantic segmentation (True Freewill)."""
        content_type = config.get("moment_selection", {}).get("content_type", "general")
        
        topic_instruction = "Find the most interesting, coherent topics."
        if content_type == "podcast":
            topic_instruction = "Find complete stories, funny anecdotes, or strong debates."
        elif content_type == "tutorial":
            topic_instruction = "Find complete steps or clear explanations of a single concept."
        
        prompt = f"""Analyze this transcript (with timestamps) and identify the BEST standalone clips.
Your goal is to find 'Viral Hooks' or 'Golden Moments'.

INSTRUCTIONS:
1. IGNORE fixed time windows (e.g. 30s, 60s). Use the timestamps provided in the text.
2. {topic_instruction}
3. Exact Start/End: Clip must start exactly when the topic starts and end when it finishes.
   - Example 1: 00:21.5 -> 00:58.2 (Topic A)
   - Example 2: 01:05.0 -> 02:30.1 (Topic B)
4. Duration: 15s minimum, 180s maximum.
5. NO OVERLAP: Do not output overlapping clips.

TRANSCRIPT:
{transcript_text}

Return JSON array:
[
  {{
    "start": <float seconds>,
    "end": <float seconds>,
    "score": <1-100>,
    "reason": "<topic summary>",
    "transcript": "<quote>"
  }}
]
"""
        return prompt

    def _parse_response(self, response_text: str, candidates: List[Dict]) -> List[Dict]:
        """Parse Groq response and resolve dynamic timestamps."""
        import json
        import re

        try:
            json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
            if not json_match:
                raise ValueError("No JSON found in response")

            ranked_data = json.loads(json_match.group())

            # Create map of Window ID -> Candidate
            cand_map = {c['id']: c for c in candidates}
            
            final_results = []
            
            for item in ranked_data:
                win_id = item.get('window_id')
                if win_id not in cand_map:
                    continue
                    
                candidate = cand_map[win_id].copy()
                segments = candidate.get('segments', [])
                
                # Resolve start/end times from segment IDs
                start_id = item.get('start_segment_id')
                end_id = item.get('end_segment_id')
                
                # Validation
                if start_id is not None and end_id is not None:
                    # Find segments matching these local_ids
                    start_seg = next((s for s in segments if s.get('local_id') == start_id), None)
                    end_seg = next((s for s in segments if s.get('local_id') == end_id), None)
                    
                    if start_seg and end_seg:
                        candidate['start'] = start_seg['start']
                        candidate['end'] = end_seg['end']
                        # Re-stitch transcript for the chosen range
                        # Filter segments in range [start_id, end_id]
                        chosen_segs = [s for s in segments if start_id <= s.get('local_id', -1) <= end_id]
                        candidate['transcript'] = " ".join([s.get('text', '').strip() for s in chosen_segs])
                
                candidate['score'] = item.get('score', 0)
                candidate['reason'] = item.get('reason', 'No reason provided')
                
                final_results.append(candidate)

            final_results.sort(key=lambda x: x['score'], reverse=True)
            return final_results

        except Exception as e:
            logger.error(f"Failed to parse Groq response: {str(e)}")
            return []

    def _parse_semantic_response(self, response_text: str) -> List[Dict]:
        import json
        import re
        try:
            json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
            if not json_match: return []
            return json.loads(json_match.group())
        except: return []


class NineRouterProvider(LLMProvider):
    """9Router LLM provider using OpenAI-compatible API at local proxy."""

    def __init__(self, config: Dict = None):
        api_key = os.environ.get("NINEROUTER_API_KEY")
        if not api_key:
            raise RuntimeError(
                "NINEROUTER_API_KEY not set. "
                "Set it in env or .env file. Do not hardcode."
            )
        self.api_key = api_key
        self.endpoint = "http://127.0.0.1:20128/v1/chat/completions"
        self.model = "thinking"
        if config:
            self.model = config.get("moment_selection", {}).get("9router", {}).get("model", self.model)
        self.cost_per_call = 0.0
        logger.info(f"NineRouterProvider initialized: model={self.model}, endpoint={self.endpoint}")

    def _post(self, messages: list, max_tokens: int = 2000, temperature: float = 0.1, timeout: int = 90) -> dict:
        try:
            import requests
            payload = {
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            r = requests.post(self.endpoint, json=payload, headers=headers, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            logger.error(f"9Router request failed: {e}")
            raise

    def generate_content(self, prompt: str) -> Any:
        logger.info(f"9Router call: model={self.model}, prompt_len={len(prompt)}")
        try:
            data = self._post(
                messages=[
                    {"role": "system", "content": "You are a viral content expert analysis AI."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=2000,
                temperature=0.1,
            )
            return data
        except Exception as e:
            logger.error(f"NineRouterProvider generate_content failed: {e}")
            raise

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        if not candidates:
            return []
        if len(candidates) > 15:
            candidates = candidates[:15]

        try:
            start_time = time.time()
            prompt = self._build_ranking_prompt(candidates, config)
            logger.info(f"9Router call: model={self.model}, prompt_len={len(prompt)}")

            response = self._post(
                messages=[
                    {"role": "system", "content": "You are a video editing expert. Rate moment quality."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1000,
                temperature=0.1,
                timeout=90,
            )
            duration = time.time() - start_time
            raw_content = response.get("choices", [{}])[0].get("message", {}).get("content", "")
            ranked = self._parse_response(raw_content, candidates)

            if len(ranked) < len(candidates):
                try:
                    seen = {int(r.get("id")) for r in ranked if isinstance(r, dict) and r.get("id") is not None}
                except Exception:
                    seen = set()
                for c in candidates:
                    try:
                        cid = int(c.get("id"))
                    except Exception:
                        continue
                    if cid in seen:
                        continue
                    ranked.append({**c, "score": 50, "reason": "9Router returned partial output; filled by fallback"})

            logger.info(
                f"NineRouterProvider: ranked {len(candidates)} candidates in {duration:.2f}s, "
                f"cost=${self.cost_per_call:.4f}"
            )
            return ranked

        except Exception as e:
            logger.error(f"9Router ranking failed: {str(e)}")
            return [
                {**c, "score": 50, "reason": f"9Router Error: {str(e)[:50]}"}
                for c in candidates
            ]

    def _build_ranking_prompt(self, candidates: List[Dict], config: Dict = None) -> str:
        candidates_text = ""
        for c in candidates:
            segments_str = "\\n".join(
                f"    [{s.get('local_id', 0)}] ({s.get('start',0):.1f}s - {s.get('end',0):.1f}s): {s.get('text', '').strip()}"
                for s in c.get("segments", [])
            )
            candidates_text += f"\n--- CANDIDATE WINDOW {c['id']} ---\n{segments_str}\n"

        content_type = "general"
        specialized_instruction = "Identify the single most VIRAL contiguous clip."
        if config:
            content_type = config.get("moment_selection", {}).get("content_type", "general")
            prompts = config.get("moment_selection", {}).get("prompts", {})
            specialized_instruction = prompts.get(content_type, prompts.get("general", specialized_instruction))

        prompt = f"""Analyze the following video transcript windows (each approx 3 minutes).
{specialized_instruction}

CONSTRAINTS:
1. Clip duration must be between 30 and 180 seconds.
2. Clip must have a coherent topic (start and end on natural boundaries).
3. Do not cut off mid-sentence.

CANDIDATE DATA:
{candidates_text}

Return JSON array with ONE best clip per candidate window (or skip if bad):
[
  {{ 
    "window_id": <candidate_id>, 
    "score": <1-100 viral score>, 
    "start_segment_id": <id of first segment to include>,
    "end_segment_id": <id of last segment to include>,
    "reason": "<why this specific range?>"
  }},
  ...
]

Sort by score descending. Return valid JSON only.
"""
        return prompt

    def _parse_response(self, response_text: str, candidates: List[Dict]) -> List[Dict]:
        import re
        try:
            json_match = re.search(r"\[.*\]", response_text, re.DOTALL)
            if not json_match:
                raise ValueError("No JSON found in response")
            ranked_data = json.loads(json_match.group())
            cand_map = {c["id"]: c for c in candidates}
            final_results = []
            for item in ranked_data:
                win_id = item.get("window_id")
                if win_id not in cand_map:
                    continue
                candidate = cand_map[win_id].copy()
                segments = candidate.get("segments", [])
                start_id = item.get("start_segment_id")
                end_id = item.get("end_segment_id")
                if start_id is not None and end_id is not None:
                    start_seg = next((s for s in segments if s.get("local_id") == start_id), None)
                    end_seg = next((s for s in segments if s.get("local_id") == end_id), None)
                    if start_seg and end_seg:
                        candidate["start"] = start_seg["start"]
                        candidate["end"] = end_seg["end"]
                        chosen_segs = [s for s in segments if start_id <= s.get("local_id", -1) <= end_id]
                        candidate["transcript"] = " ".join([s.get("text", "").strip() for s in chosen_segs])
                candidate["score"] = item.get("score", 0)
                candidate["reason"] = item.get("reason", "No reason provided")
                final_results.append(candidate)
            final_results.sort(key=lambda x: x["score"], reverse=True)
            return final_results
        except Exception as e:
            logger.error(f"Failed to parse 9Router response: {str(e)}")
            return []

    def validate_connection(self) -> bool:
        try:
            import requests
            r = requests.get(
                "http://127.0.0.1:20128/v1/models",
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=10,
            )
            return r.status_code == 200
        except Exception as e:
            logger.error(f"9Router connection validation failed: {e}")
            return False

    def estimate_cost(self) -> float:
        return self.cost_per_call


class GeminiProvider(LLMProvider):
    """Gemini LLM provider using gemini-flash-latest."""

    def __init__(self, config: Dict = None):
        """Initialize Gemini provider."""
        import os
        self.api_key = os.getenv('GEMINI_API_KEY')
        if not self.api_key:
            raise Exception("GEMINI_API_KEY not set in .env")
        
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.api_key)
            
            # Dynamic model selection
            model_name = 'gemini-1.5-flash'
            if config:
                ms_config = config.get('moment_selection')
                if not ms_config:
                    ms_config = config.get('settings', {}).get('moment_selection', {})
                
                model_name = ms_config.get('gemini', {}).get('model', model_name)
            
            logger.info(f"GeminiProvider using model: {model_name}")
            self.model = genai.GenerativeModel(model_name)
        except ImportError:
            raise Exception("google-generativeai package not installed. Run: pip install google-generativeai")
        
        self.cost_per_call = 0.0  # Flash is essentially free

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank candidates using Gemini API."""
        import time
        if not candidates:
            return []
        
        if len(candidates) > 15:
            candidates = candidates[:15]
        
        try:
            candidates_text = "\n".join(
                f"ID: {c['id']}, Timestamp: {c.get('timestamp', c.get('start', 0))}s, "
                f"Transcript: {c.get('transcript', c.get('text', ''))[:100]}..."
                for c in candidates
            )
            
            prompt = f"""Rate the following video moments for viral potential (1-100 score).

{candidates_text}

Return JSON object with format:
{{"ranked": [{{"id": <id>, "score": <1-100>, "reason": "<brief reason>"}}, ...]}}
"""
            response = self.model.generate_content(prompt)
            return self._parse_json_response(response, candidates)
            
        except Exception as e:
            print(f"Gemini Ranking Error: {e}")
            return candidates

    def analyze_video(self, video_path: str, prompt: str) -> str:
        """
        Uploads video to Gemini and analyzes it.
        Returns the raw response text (JSON expected).
        """
        import google.generativeai as genai
        import time
        import logging
        logger = logging.getLogger(__name__)
        
        logger.info(f"📤 Uploading video to Gemini: {video_path}")
        try:
            video_file = genai.upload_file(path=video_path)
            logger.info(f"   File uploaded: {video_file.name}")
            
            # Wait for processing
            logger.info("   Waiting for video processing...")
            max_retries = 90 # 3 minutes max wait for ready state
            for _ in range(max_retries):
                video_file = genai.get_file(video_file.name)
                if video_file.state.name == "ACTIVE":
                    break
                if video_file.state.name == "FAILED":
                    raise ValueError(f"Video processing failed: {video_file.state.name}")
                time.sleep(2)
            else:
                raise TimeoutError("Video processing timed out")

            logger.info(f"✅ Video processed. Analyzing with Gemini...")
            
            # Create prompt with video
            # handling request_options for longer timeout (20 mins)
            response = self.model.generate_content([video_file, prompt], request_options={"timeout": 1200})
            
            return response.text
            
        except Exception as e:
            logger.error(f"Gemini Video Analysis Failed: {e}")
            raise e

    def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        """Semantic segmentation using Gemini."""
        import time
        try:
            prompt = self._build_semantic_prompt(transcript_text, config)
            response = self.model.generate_content(prompt)
            data = self._parse_semantic_response(response.text)
            return data
        except Exception as e:
            logging.getLogger(__name__).error(f"Gemini semantic analysis failed: {str(e)}")
            return []

    def generate_content(self, prompt: str) -> Any:
        """Unified generation for Gemini."""
        return self.model.generate_content(prompt)

    def validate_connection(self) -> bool:
        try:
            res = self.model.generate_content("Say 'OK'")
            return "ok" in res.text.lower()
        except: return False

    def estimate_cost(self) -> float:
        return 0.0

    def _parse_json_response(self, response: Any, candidates: List[Dict]) -> List[Dict]:
        import json
        import re
        text = response.text if hasattr(response, 'text') else str(response)
        try:
            # 1. Try cleaning markdown code blocks
            clean_text = re.sub(r'```json\s*|\s*```', '', text).strip()
            
            # 2. Try parsing cleaned text directly
            try:
                data = json.loads(clean_text)
            except json.JSONDecodeError:
                # 3. If that fails, try finding the first JSON list or object
                # Look for [...] or {...}
                match = re.search(r'(\[.*\]|\{.*\})', text, re.DOTALL)
                if match:
                    try:
                        data = json.loads(match.group(1))
                    except:
                        # 4. As a last resort, try to find the largest valid JSON substring
                        idx_start = text.find('[')
                        if idx_start == -1: idx_start = text.find('{')
                        if idx_start != -1:
                            # Try parsing strictly from this point
                            # This is hard without a proper parser, but we can try some heuristics or just give up.
                            # For now, let's assume the regex above (re.DOTALL) covers most cases.
                            pass
                        
                        data = [] # Fallback
                else:
                     data = []

            # Ensure data is list of filtered candidates or the raw list
            ranked = data.get('ranked', data) if isinstance(data, dict) else data
            
            # Map back to candidates
            id_map = {c['id']: c for c in candidates}
            final = []
            if isinstance(ranked, list):
                for item in ranked:
                    # Handle both integer and string IDs if needed
                    item_id = item.get('id')
                    if item_id in id_map:
                        c = id_map[item_id].copy()
                        c['score'] = item.get('score', 0)
                        c['reason'] = item.get('reason', '')
                        final.append(c)
            
            if not final: 
                # If parsing succeeded but no clips found/ranked, return empty list (strict mode) passed? 
                # OR return candidates (lenient)?
                # The user wants clips. If we return candidates, we ignore the LLM.
                # If we return [], we say "no viral clips".
                # Let's log warning and return [] to respect the LLM's rejection.
                if len(text) > 50: # If we actually got a response
                     logging.getLogger(__name__).warning("LLM parsed but returned no valid ranked items.")
                return [] 

            final.sort(key=lambda x: x['score'], reverse=True)
            return final
        except Exception as e:
            logging.getLogger(__name__).warning(f"JSON Parse Error: {e}")
            return candidates # Fallback to original candidates on CRASH, not on logic rejection

    def _build_semantic_prompt(self, transcript_text: str, config: Dict) -> str:
        return f"""Analyze transcript. Find viral clips.
TRANSCRIPT:
{transcript_text[:100000]}
Return JSON list of {{start, end, score, reason, transcript}}.
"""

    def _parse_semantic_response(self, text: str) -> List[Dict]:
        import json
        import re
        try:
            text = re.sub(r'```json\s*|\s*```', '', text)
            return json.loads(text)
        except: return []



class LocalProvider(LLMProvider):
    """Local rule-based provider (no API required). Uses heuristics for scoring."""

    def __init__(self):
        """Initialize Local provider."""
        self.viral_keywords = [
            'amazing', 'incredible', 'shocking', 'unbelievable', 'crazy', 'insane',
            'mind-blowing', 'epic', 'legendary', 'hilarious', 'funny', 'lmao', 'lol',
            'wow', 'omg', 'wtf', 'best', 'worst', 'secret', 'truth', 'revealed',
            'gila', 'parah', 'keren', 'mantap', 'ngakak', 'anjir', 'wkwk', 'asli'
        ]
        logger.info("LocalProvider initialized (rule-based, no API)")

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank candidates using local heuristics (no API call)."""
        if not candidates:
            return []
        
        scored_candidates = []
        
        for c in candidates:
            transcript = c.get('transcript', c.get('text', '')).lower()
            
            # Base score
            score = 50
            reasons = []
            
            # 1. Keyword bonus (0-20 points)
            keyword_hits = sum(1 for kw in self.viral_keywords if kw in transcript)
            keyword_score = min(keyword_hits * 5, 20)
            score += keyword_score
            if keyword_hits > 0:
                reasons.append(f"{keyword_hits} viral keywords")
            
            # 2. Word density bonus (0-15 points) - more words = more content
            word_count = len(transcript.split())
            if word_count > 50:
                score += 15
                reasons.append("high word density")
            elif word_count > 30:
                score += 10
                reasons.append("good word density")
            elif word_count > 15:
                score += 5
            
            # 3. Question/exclamation bonus (0-10 points) - indicates engagement
            if '?' in transcript:
                score += 5
                reasons.append("contains question")
            if '!' in transcript:
                score += 5
                reasons.append("contains exclamation")
            
            # 4. Duration penalty - prefer 30-60s clips
            duration = c.get('end', 60) - c.get('start', 0)
            if 30 <= duration <= 60:
                score += 10
                reasons.append("optimal duration")
            elif duration > 90:
                score -= 10
                reasons.append("too long")
            elif duration < 20:
                score -= 5
                reasons.append("too short")
            
            # Clamp score
            score = max(0, min(100, score))
            
            scored_candidate = c.copy()
            scored_candidate.update({
                'score': score,
                'reason': ', '.join(reasons) if reasons else 'Rule-based scoring'
            })
            scored_candidates.append(scored_candidate)
        
        # Sort by score descending
        scored_candidates.sort(key=lambda x: x['score'], reverse=True)
        
        logger.info(f"LocalProvider: scored {len(scored_candidates)} candidates using heuristics")
        return scored_candidates
    
    def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        return []

    def generate_content(self, prompt: str) -> Any:
        """Mock response for Lightweight mode if no API key is present."""
        logger.warning("LocalProvider does not support LLM generation. Returning empty JSON.")
        return '{"clips": []}'

    def validate_connection(self) -> bool:
        """Local provider always available."""
        return True

    def estimate_cost(self) -> float:
        """Local model, zero cost."""
        return 0.0




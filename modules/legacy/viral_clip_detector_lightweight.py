import json
import re
import time
import hashlib
from pathlib import Path
from typing import List, Dict, Optional, Any
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging

from modules.policy_resolver import resolve_duration_contract

logger = logging.getLogger(__name__)

@dataclass
class ClipCandidate:
    clip_id: int
    start_time: float
    end_time: float
    duration: float
    transcript_text: str
    scores: Dict[str, float]
    scores: Dict[str, float]
    reasoning: Dict[str, any]
    final_score: Optional[float] = None
    rank: Optional[int] = None

class LLMCache:
    """Simple cache for LLM responses with automatic cleanup and size limits."""
    
    def __init__(self, cache_file: str = 'cache/llm_responses.json', ttl_hours: int = 24, max_entries: int = 1000):
        self.cache_file = Path(cache_file)
        self.ttl = timedelta(hours=ttl_hours)
        self.max_entries = max_entries
    def __init__(self, cache_file: str = 'cache/llm_responses.json', ttl_hours: int = 24, max_entries: int = 1000):
        self.cache_file = Path(cache_file)
        # Ensure cache directory exists
        if not self.cache_file.parent.exists():
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            
        self.ttl = timedelta(hours=ttl_hours)
        self.max_entries = max_entries
        self.cache = self._load_cache()
    
    def _load_cache(self) -> Dict:
        if not self.cache_file.exists():
            return {}
        
        try:
            with open(self.cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return {}
    
    def _save_cache(self):
        """Save cache with automatic cleanup and size limit enforcement."""
        # Step 1: Cleanup expired entries
        now = datetime.now()
        expired_keys = [
            key for key, entry in self.cache.items()
            if now - datetime.fromisoformat(entry.get('timestamp', '1970-01-01T00:00:00')) >= self.ttl
        ]
        
        if expired_keys:
            logger.debug(f"🧹 Cleaning up {len(expired_keys)} expired cache entries")
            for key in expired_keys:
                del self.cache[key]
        
        # Step 2: Enforce max entries (LRU eviction)
        if len(self.cache) > self.max_entries:
            # Sort by timestamp (oldest first)
            sorted_entries = sorted(
                self.cache.items(),
                key=lambda x: x[1].get('timestamp', '1970-01-01T00:00:00')
            )
            
            # Keep only the newest max_entries
            entries_to_remove = len(self.cache) - self.max_entries
            logger.info(f"🧹 Cache size limit reached: removing {entries_to_remove} oldest entries (limit: {self.max_entries})")
            
            for key, _ in sorted_entries[:entries_to_remove]:
                del self.cache[key]
        
        # Step 3: Save to file
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, indent=2)
    
    def get(self, prompt: str, context_id: str = None) -> Optional[str]:
        """Get cached response. context_id ensures cache uniqueness per video/job."""
        cache_input = f"{context_id}::{prompt}" if context_id else prompt
        key = hashlib.md5(cache_input.encode()).hexdigest()
        
        if key in self.cache:
            entry = self.cache[key]
            # Handle potential missing timestamp in old cache
            ts_str = entry.get('timestamp')
            if not ts_str: return None
            
            cached_time = datetime.fromisoformat(ts_str)
            
            if datetime.now() - cached_time < self.ttl:
                logger.info(f"✅ Cache hit (saved 1 API call) [context: {context_id or 'global'}]")
                return entry['response']
            else:
                # Expired
                del self.cache[key]
                self._save_cache()
        
        return None
    
    def set(self, prompt: str, response: str, context_id: str = None):
        """Set cached response. context_id ensures cache uniqueness per video/job."""
        cache_input = f"{context_id}::{prompt}" if context_id else prompt
        key = hashlib.md5(cache_input.encode()).hexdigest()
        self.cache[key] = {
            'response': response,
            'timestamp': datetime.now().isoformat(),
            'context_id': context_id  # Store for debugging
        }
        self._save_cache()
    
    def get_stats(self) -> dict:
        """Get cache statistics for monitoring and debugging."""
        if not self.cache:
            return {
                'total_entries': 0,
                'expired_entries': 0,
                'unique_contexts': 0,
                'oldest_entry': None,
                'newest_entry': None,
                'estimated_size_kb': 0
            }
        
        now = datetime.now()
        expired_count = 0
        timestamps = []
        contexts = set()
        
        for entry in self.cache.values():
            ts_str = entry.get('timestamp', '1970-01-01T00:00:00')
            ts = datetime.fromisoformat(ts_str)
            timestamps.append(ts)
            
            if now - ts >= self.ttl:
                expired_count += 1
            
            context = entry.get('context_id')
            if context:
                contexts.add(context)
        
        # Estimate file size
        cache_json = json.dumps(self.cache)
        size_kb = len(cache_json.encode('utf-8')) / 1024
        
        return {
            'total_entries': len(self.cache),
            'expired_entries': expired_count,
            'unique_contexts': len(contexts),
            'oldest_entry': min(timestamps).isoformat() if timestamps else None,
            'newest_entry': max(timestamps).isoformat() if timestamps else None,
            'estimated_size_kb': round(size_kb, 2)
        }

class RateLimitedLLM:
    """Wrapper for LLM with rate limiting and queuing."""
    
    def __init__(self, llm_client, max_calls: int = 25, window_hours: int = 2):
        self.llm = llm_client
        self.max_calls = max_calls
        self.window = timedelta(hours=window_hours)
        self.call_history = []
    
    def generate_content(self, prompt: str) -> str:
        # Check rate limit
        now = datetime.now()
        recent_calls = [t for t in self.call_history if now - t < self.window]
        
        if len(recent_calls) >= self.max_calls:
            # Calculate wait time
            oldest_call = min(recent_calls)
            wait_until = oldest_call + self.window
            wait_seconds = (wait_until - now).total_seconds()
            
            logger.info(f"\n⏳ Rate limit reached ({self.max_calls} calls in {self.window.seconds/3600}h)")
            logger.info(f"   Waiting {wait_seconds/60:.1f} minutes until {wait_until.strftime('%H:%M:%S')}...")
            
            time.sleep(wait_seconds + 5)  # +5s buffer
        
        # Make call
        # Adapting to the provider interface which uses generate_content
        # If wrapped response is an object, we need to handle it.
        # But GroqProvider.generate_content returns object usually. 
        # This wrapper expects string return from generate_content ideally, 
        # or we need to extract connection content here?
        # Let's assume the underlying provider acts as expected.
        # Wait, the provider returns a response object (ChatCompletion).
        # We should probably return that object or text?
        # The user's code for Detector expects text from cache or object from provider.
        # Let's see how the detector uses it.
        # Detector calls self.llm.generate(prompt) in cache logic above?
        # No, detector calls self.llm.generate(prompt) in _stage1_all_in_one
        
        response = self.llm.generate_content(prompt)
        
        # If response is object, extracting text for cache might be tricky here 
        # unless we parse it. But specific providers have different objects.
        # The cleanest way is to assume generate_content returns the raw response object
        # and checking happens outside. 
        # BUT, for the cache to work, we need string content.
        # So we probably need to extract the string HERE if we want to cache properly.
        # However, the detector does `_parse_json_response(response)`.
        
        self.call_history.append(datetime.now())
        
        # Cleanup old history
        self.call_history = [t for t in self.call_history if now - t < self.window]
        
        return response

    def analyze_video(self, video_path: str, prompt: str) -> str:
        """Rate-limited video analysis."""
        # Check rate limit (share same counter)
        now = datetime.now()
        recent_calls = [t for t in self.call_history if now - t < self.window]
        
        if len(recent_calls) >= self.max_calls:
            oldest_call = min(recent_calls)
            wait_until = oldest_call + self.window
            wait_seconds = (wait_until - now).total_seconds()
            
            logger.info(f"\n⏳ Rate limit reached. Waiting {wait_seconds/60:.1f} minutes...")
            time.sleep(wait_seconds + 5)
        
        # Check if underlying LLM supports video
        if not hasattr(self.llm, 'analyze_video'):
            raise NotImplementedError("Underlying LLM provider does not support analyze_video")
            
        response = self.llm.analyze_video(video_path, prompt)
        
        self.call_history.append(datetime.now())
        return response

class ViralClipDetectorLightweight:
    """Lightweight 2-stage viral clip detector optimized for free API tiers."""
    
    def __init__(self, config, llm_client):
        self.config = config
        # Robust prompt config access
        prompt_config = config.get('prompts')
        if not prompt_config:
            # Fallback for app_config.yaml structure where prompts are under settings
            prompt_config = config.get('settings', {}).get('prompts', {})
            
        base_dir = prompt_config.get('base_dir', 'prompts')
        if Path(base_dir).is_absolute():
            self.prompts_dir = Path(base_dir)
        else:
            bmad_root = Path(__file__).resolve().parent.parent.parent
            self.prompts_dir = bmad_root / base_dir
        self.genre_durations = config.get('clip_detection', {}).get('duration_by_genre', {})
        
        # Load prompts
        lightweight_config = prompt_config.get('lightweight', {})
        self.all_in_one_prompt = self._load_prompt(lightweight_config.get('all_in_one', 'lightweight_clip_analyzer.txt'))
        self.rerank_prompt = self._load_prompt(lightweight_config.get('batch_rerank', 'lightweight_reranker.txt'))
        
        # Setup caching
        cache_config = config.get('llm', {}).get('cache', {})
        self.cache = LLMCache(
            cache_file=cache_config.get('file', 'cache/llm_responses.json'),
            ttl_hours=cache_config.get('ttl_hours', 24)
        ) if cache_config.get('enabled') else None
        
        # Setup rate limiting
        rate_config = config.get('llm', {}).get('rate_limit', {})
        if rate_config.get('enabled', True):
            self.llm = RateLimitedLLM(
                llm_client,
                max_calls=rate_config.get('max_calls', 25),
                window_hours=rate_config.get('window_hours', 2)
            )
        else:
            self.llm = llm_client
    
    def _load_prompt(self, filename: str) -> str:
        # 1) Absolute filename
        p = Path(filename)
        if p.is_absolute() and p.exists():
            return p.read_text(encoding='utf-8')

        # 2) Relative to prompts_dir
        path = self.prompts_dir / filename
        if not path.exists():
            path = self.prompts_dir / Path(filename).name

        if not path.exists():
            logger.error(f"Prompt file not found: {path} (using empty)")
            return ""

        return path.read_text(encoding='utf-8')
    
    def _extract_text(self, response: Any) -> str:
        """Helper to extract text from various LLM response types."""
        if hasattr(response, 'choices'): # OpenAI/Groq
            return response.choices[0].message.content
        elif hasattr(response, 'text'): # Gemini
            return response.text
        elif isinstance(response, str):
            return response
        return str(response)

    def _parse_json_response(self, response: Any) -> dict:
        """Extract JSON from LLM response."""
        text = self._extract_text(response)
            
        # Remove markdown code blocks
        json_match = re.search(r'```json\s*(.*?)\s*```', text, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_str = text.strip()
        
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            # Try to find array bracket
            list_match = re.search(r'\[.*\]', json_str, re.DOTALL)
            if list_match:
                return json.loads(list_match.group())
            # Try to find object bracket
            obj_match = re.search(r'\{.*\}', json_str, re.DOTALL)
            if obj_match:
                return json.loads(obj_match.group())
            raise

    def find_viral_clips(self, transcript_segments: List[Dict], genre: str = 'default', niche: str = "auto", context_id: str = None, video_path: str = None) -> List[ClipCandidate]:
        """
        Lightweight 2-stage pipeline:
        Stage 1: All-in-one analysis (1 call)
        Stage 2: Batch re-rank top 3 (1 call)
        Total: 2 calls per video
        
        Args:
            transcript_segments: List of transcript segments with start/end/text
            genre: Content genre (for backward compatibility)
            niche: Indonesian niche override (podcast, comedy, etc.)
            context_id: Unique identifier for video/job (prevents cache collision)
            video_path: Optional path to video file for direct LLM analysis (Video-First)
        """
        # Store context_id for use in caching
        self._current_context_id = context_id
        # Load niche config if specified
        niche_config = {}
        if niche != "auto":
            from modules.utils import load_niche_config
            niche_config = load_niche_config(niche)
            logger.info(f"📍 Using niche: {niche}")
        
        logger.info("\n" + "="*80)
        logger.info("VIRAL CLIP DETECTION (Lightweight Mode)")
        logger.info("="*80)
        logger.info(f"Mode: 2-stage pipeline (2 LLM calls max)")
        logger.info(f"Target: Top 3 clips\n")
        
        # Stage 1: All-in-one candidate selection
        candidates = self._stage1_all_in_one(transcript_segments, genre, niche_config, video_path=video_path)
        
        if not candidates:
            logger.warning("⚠️  No viral-worthy clips found in this video.")
            return []
        
        logger.info(f"Stage 1: Found {len(candidates)} pre-validated clips\n")
        
        # Stage 2: Re-rank top 3
        # Only re-rank if configured or needed
        # User requested batch re-rank for top 3
        if len(candidates) > 1:
            try:
                ranked = self._stage2_batch_rerank(candidates[:3])
            except Exception as e:
                logger.warning(f"Batch rerank failed ({e}), using Stage 1 ranking.")
                ranked = candidates
        else:
            ranked = candidates
        
        # Apply duration weighting (Local)
        final = self._apply_duration_multipliers(ranked, niche_config)
        
        # Return top N
        max_clips = self.config.get('clip_detection', {}).get('output', {}).get('max_clips_per_video', 3)
        top_clips = final[:max_clips]
        
        logger.info(f"\n✅ Selected {len(top_clips)} clips for publishing\n")
        self._print_summary(top_clips)
        
        return top_clips
    
    def _stage1_all_in_one(self, segments: List[Dict], genre: str, niche_config: dict = {}, video_path: str = None) -> List[ClipCandidate]:
        """Stage 1: Single comprehensive analysis with niche-specific rules."""
        
        logger.info("Stage 1: All-in-One Analysis")
        logger.info("📝 Transcript-First Analysis enabled; skipping full video analysis")

        # TEXT-ONLY PATH
        # Format transcript
        transcript_text = self._format_transcript(segments)
        
        # DEBUG: Log transcript sample to verify timestamps
        lines = transcript_text.split('\n')
        logger.info(f"DEBUG VIRAL DETECTOR: Transcript has {len(lines)} lines")
        if len(lines) >= 3:
            logger.info(f"DEBUG VIRAL DETECTOR: First 3 lines:\n{chr(10).join(lines[:3])}")
            logger.info(f"DEBUG VIRAL DETECTOR: Last 3 lines:\n{chr(10).join(lines[-3:])}")
        
        # Load genre additions if available
        # If genre is 'default', the master prompt will auto-detect genre
        # If genre is specific, load the matching genre prompt directly
        genre_prompt = self._load_genre_prompt(genre)
        
        if genre_prompt:
            logger.info(f"  📋 Genre prompt loaded for '{genre}' ({len(genre_prompt)} chars)")
        else:
            logger.info(f"  📋 No specific genre prompt for '{genre}'.")
            logger.info(f"  🧠 Using MASTER PROMPT for Auto-Detection (will classify into: Comedy, Education, etc.)")
        
        # Build prompt
        full_prompt = self.all_in_one_prompt.replace(
            '{transcript_with_timestamps}',
            transcript_text
        )
        
        if genre_prompt:
            full_prompt += f"\n\nGENRE-SPECIFIC GUIDANCE:\n{genre_prompt}"
        
        # Add niche-specific instructions if config provided
        if niche_config:
            duration_optimal = niche_config.get('duration', {}).get('optimal', [30, 60])
            viral_triggers_dict = niche_config.get('viral_triggers', {})
            
            # Flatten viral triggers (handle dict structure)
            viral_triggers = []
            if isinstance(viral_triggers_dict, dict):
                for category in viral_triggers_dict.values():
                    if isinstance(category, list):
                        viral_triggers.extend(category)
            elif isinstance(viral_triggers_dict, list):
                viral_triggers = viral_triggers_dict
            
            niche_instructions = f"\n\nNICHE-SPECIFIC RULES:\n"
            niche_instructions += f"- OPTIMAL DURATION: {duration_optimal[0]}-{duration_optimal[1]} seconds\n"
            if viral_triggers:
                niche_instructions += f"- VIRAL TRIGGERS: {', '.join(viral_triggers[:10])}\n"
            
            full_prompt += niche_instructions
        
        # Check cache
        cached_response = None
        if self.cache:
            context_id = getattr(self, '_current_context_id', None)
            cached_response = self.cache.get(full_prompt, context_id=context_id)
        
        # Generate or use cache
        if cached_response:
            response = cached_response
        else:
            logger.info("🔄 Calling LLM (Stage 1)...")
            # Note: Using generate_content matching standard provider interface
            response = self.llm.generate_content(full_prompt)
            
            if self.cache:
                # Need to cache the text string, not the response object
                text_content = self._extract_text(response)
                context_id = getattr(self, '_current_context_id', None)
                self.cache.set(full_prompt, text_content, context_id=context_id)
        
        # Parse response
        return self._parse_stage1_response(response, segments, genre, niche_config)

    def _parse_stage1_response(self, response: Any, segments: List[Dict], genre: str, niche_config: dict) -> List[ClipCandidate]:
        try:
            # DEBUG: Log raw LLM response for troubleshooting
            raw_response_text = self._extract_text(response)
            logger.debug(f"DEBUG VIRAL DETECTOR: LLM Raw Response (first 500 chars):\n{raw_response_text[:500]}")
            
            data = self._parse_json_response(response)
            clips_data = data.get('clips', [])
            
            # DEBUG: Log parsed clips count
            logger.info(f"DEBUG VIRAL DETECTOR: LLM returned {len(clips_data)} clips in response")
            
            # Convert to ClipCandidate objects
            candidates = []
            if 'clips' in data:
                # Get duration constraints — GENRE-SPECIFIC (research-backed)
                # Priority: genre-specific duration_by_genre > global framing config
                clip_detection_cfg = self.config.get('settings', {}).get('clip_detection', {})
                duration_by_genre = clip_detection_cfg.get('duration_by_genre', {})
                detected_genre = data.get('detected_genre', genre if genre != 'default' else 'default')
                
                # Look up genre-specific duration limits
                genre_duration_cfg = duration_by_genre.get(detected_genre, duration_by_genre.get('default', {}))
                if genre_duration_cfg and 'acceptable' in genre_duration_cfg:
                    acceptable = genre_duration_cfg['acceptable']
                    min_duration = acceptable[0] if isinstance(acceptable, list) and len(acceptable) >= 2 else 15
                    max_duration = acceptable[1] if isinstance(acceptable, list) and len(acceptable) >= 2 else 90
                    logger.info(f"  📏 Genre '{detected_genre}' duration: {min_duration}s - {max_duration}s (genre-specific)")
                else:
                    # Fallback to global framing config
                    framing_cfg = self.config.get('settings', {}).get('framing', {})
                    min_duration = framing_cfg.get('min_clip_duration', 15)
                    max_duration = framing_cfg.get('max_clip_duration', 120)
                    logger.info(f"  📏 Using global duration: {min_duration}s - {max_duration}s (no genre match)")

                # P0 duration contract clamp (single source of truth for core duration)
                try:
                    contract = resolve_duration_contract(self.config)
                    min_core = float(contract.get("min_core_sec") or min_duration)
                    max_core = float(contract.get("max_core_sec") or max_duration)
                    min_duration = max(float(min_duration), min_core)
                    max_duration = min(float(max_duration), max_core)
                    if max_duration < min_duration:
                        max_duration = min_duration
                except Exception:
                    pass
                
                logger.info(f"  Detected genre: '{detected_genre}' | Enforcing duration: {min_duration}s - {max_duration}s")
                
                for c in data['clips']:
                    start = c.get('start') or c.get('start_time', 0.0)
                    end = c.get('end') or c.get('end_time', 0.0)
                    duration = end - start
                    
                    # CONTEXT-AWARE DURATION ADJUSTMENT
                    # Instead of forcing exact minimum, extend to natural breakpoint
                    if duration < min_duration:
                        logger.warning(f"  ⚠️  Clip {c.get('clip_id')} too short ({duration:.1f}s) - looking for natural endpoint")
                        
                        # Get max available time from segments
                        max_input_time = max(seg['end'] for seg in segments) if segments else end
                        
                        # Find next natural breakpoint (sentence/phrase ending)
                        # Look for segments that end after current clip
                        natural_end = None
                        for seg in segments:
                            seg_end = seg['end']
                            # Find segment that ends after our current end
                            # and gives us at least min_duration
                            if seg_end > end and (seg_end - start) >= min_duration:
                                # Check if segment text ends with sentence boundary
                                text = seg.get('text', '').strip()
                                if text and (text.endswith('.') or text.endswith('!') or text.endswith('?') or text.endswith(',')):
                                    natural_end = seg_end
                                    break
                        
                        # If found natural breakpoint, use it
                        if natural_end:
                            end = natural_end
                            duration = end - start
                            logger.info(f"  ✅ Extended to natural breakpoint: {duration:.1f}s (complete sentence/thought)")
                        else:
                            # Fallback: extend to minimum duration
                            logger.info(f"  ⚠️  No natural breakpoint found, extending to minimum {min_duration}s")
                            
                            # Try to extend end time first (preferred)
                            if end + (min_duration - duration) <= max_input_time:
                                end = start + min_duration
                            # If can't extend end, move start back
                            elif start - (min_duration - duration) >= 0:
                                start = end - min_duration
                            # If neither works, extend what we can
                            else:
                                end = min(max_input_time, start + min_duration)
                                if end - start < min_duration:
                                    start = max(0, end - min_duration)
                            
                            duration = end - start
                            logger.info(f"  ✅ Adjusted to {duration:.1f}s (minimum enforcement)")
                    
                    # ENFORCE MAXIMUM DURATION
                    if duration > max_duration:
                        logger.warning(f"  ⚠️  Clip {c.get('clip_id')} too long ({duration:.1f}s), trimming to {max_duration}s")
                        end = start + max_duration
                        duration = max_duration
                        logger.info(f"  ✅ Trimmed to {duration:.1f}s")
                    
                    # Only add clips that meet minimum duration
                    if duration >= min_duration:
                        candidates.append(ClipCandidate(
                            clip_id=c.get('clip_id', 0),
                            start_time=start,
                            end_time=end,
                            duration=duration,
                            transcript_text=c.get('transcript_text', ''),
                            scores={'total': c.get('score', 0)},
                            reasoning=c.get('reasoning', {})
                        ))
                    else:
                        logger.warning(f"  ❌ Skipping clip {c.get('clip_id')} - duration {duration:.1f}s < minimum {min_duration}s after adjustment")
            
            # Sort by total score
            candidates.sort(key=lambda x: x.scores.get('total', 0), reverse=True)
            
            logger.info(f"✓ Extracted {len(candidates)} valid clips after duration adjustment")
            
            # Show rejection reasons
            if 'rejection_reasons' in data:
                logger.info(f"Rejection insights: {data['rejection_reasons'][:3]}")
            
            return candidates
        
        except Exception as e:
            logger.error(f"❌ Stage 1 parsing error: {e}")
            logger.debug(f"Response dump: {self._extract_text(response)[:200]}...")
            return []
    
    def _stage2_batch_rerank(self, candidates: List[ClipCandidate]) -> List[ClipCandidate]:
        """Stage 2: Batch re-rank top candidates."""
        
        logger.info("Stage 2: Batch Re-Ranking")
        
        if len(candidates) == 1:
            return candidates
        
        # Build rerank prompt
        prompt = self.rerank_prompt
        
        # Only handle up to 3 for the prompt template
        top_candidates = candidates[:3]
        
        for i, clip in enumerate(top_candidates):
            letter = chr(65 + i)  # A, B, C
            prompt = prompt.replace(f'{{clip_{letter.lower()}_duration}}', str(clip.duration))
            # Escape curl braces in text to avoid f-string issues if logic used formatting, 
            # here we use simple replace which doesn't care about braces in values
            prompt = prompt.replace(f'{{clip_{letter.lower()}_text}}', clip.transcript_text[:200])
            prompt = prompt.replace(f'{{clip_{letter.lower()}_hook}}', str(clip.scores.get('hook_strength', 0)))
            prompt = prompt.replace(f'{{clip_{letter.lower()}_share}}', str(clip.scores.get('shareability', 0)))
            prompt = prompt.replace(f'{{clip_{letter.lower()}_total}}', str(clip.scores.get('total', 0)))
        
        # Cleanup unused placeholders if less than 3
        if len(top_candidates) < 3:
            # This prompt template expects 3. If we have 2, might look weird.
            # But the logic above only runs if len > 1.
            # Ideally the prompt should handle variable number, but user provided fixed 3 template.
            # We'll just leave them or clear them. 
            pass

        # Check cache
        cached_response = None
        if self.cache:
            cached_response = self.cache.get(prompt)
        
        # Generate
        if cached_response:
            response = cached_response
        else:
            logger.info("🔄 Calling LLM (Stage 2 - Re-rank)...")
            response = self.llm.generate_content(prompt)
            
            if self.cache:
                self.cache.set(prompt, self._extract_text(response))
        
        # Parse ranking
        try:
            data = self._parse_json_response(response)
            ranking = data.get('ranking', [])  # e.g., ["B", "A", "C"]
            final_scores = data.get('final_scores', {})
            
            # Reorder candidates
            letter_to_idx = {'A': 0, 'B': 1, 'C': 2}
            ranked = []
            
            # Create a map for quick access
            cand_map = {}
            for i, c in enumerate(top_candidates):
                cand_map[chr(65+i)] = c
            
            for rank_idx, letter in enumerate(ranking, 1):
                if letter in cand_map:
                    clip = cand_map[letter]
                    clip.rank = rank_idx
                    clip.final_score = final_scores.get(letter)
                    ranked.append(clip)
            
            # Add any missing
            for letter, clip in cand_map.items():
                if clip not in ranked:
                    ranked.append(clip)
            
            winner_letter = ranking[0] if ranking else "?"
            logger.info(f"✓ Re-ranked: {' > '.join(ranking)}")
            logger.info(f"  Winner: Clip {cand_map.get(winner_letter, top_candidates[0]).clip_id}")
            
            return ranked
        
        except Exception as e:
            logger.warning(f"⚠️  Re-rank error: {e}. Falling back to original.")
            return candidates
    
    def _apply_duration_multipliers(self, clips: List[ClipCandidate], niche_config: dict = {}) -> List[ClipCandidate]:
        """Context-aware duration weighting with niche-specific rules."""
        
        multipliers = self.config['clip_detection']['duration_multipliers']
        
        for clip in clips:
            # Get genre from clip analysis (stored in reasoning field)
            genre = clip.reasoning.get('genre', 'default').lower()
            
            # Use niche-specific rules if available, otherwise use genre rules
            if niche_config:
                rules = niche_config.get('duration', {})
                logger.info(f"  Using niche duration rules for clip {clip.clip_id}")
            elif genre in self.genre_durations:
                rules = self.genre_durations[genre]
            else:
                rules = self.genre_durations.get('default', {})
                # Fallback to defaults if 'default' key missing
                if not rules:
                    rules = {'optimal': [20, 45], 'acceptable': [46, 60]}
            
            optimal = rules.get('optimal', [20, 45])
            acceptable = rules.get('acceptable', [46, 60])
            d = clip.duration
            
            # Determine multiplier
            if optimal[0] <= d <= optimal[1]:
                multiplier = multipliers.get('optimal', 1.0)
                zone = f"optimal ({genre})"
            elif acceptable[0] <= d <= acceptable[1]:
                multiplier = multipliers.get('acceptable', 0.9)
                zone = f"acceptable ({genre})"
            else:
                multiplier = multipliers.get('penalized', 0.7)
                zone = f"out-of-range ({genre})"
            
            # Apply
            base = clip.final_score if clip.final_score else clip.scores.get('total', 0)
            clip.final_score = base * multiplier
            clip.scores['duration_zone'] = zone
            clip.scores['duration_multiplier'] = multiplier
            
            # Ensure genre is in scores for downstream visibility
            clip.scores['genre'] = genre
            
            logger.info(f"  Clip {clip.clip_id}: {d:.1f}s -> {zone} ({multiplier}x)")
            logger.info(f"    Reason: {clip.reasoning.get('duration_justification', 'N/A')}")
        
        # Re-sort by final score
        clips.sort(key=lambda x: x.final_score if x.final_score else 0, reverse=True)
        return clips
    
    def _format_transcript(self, segments: List[Dict]) -> str:
        lines = []
        for seg in segments:
            # Handle possible string/float mismatch in source data
            start = float(seg.get('start', 0))
            end = float(seg.get('end', 0))
            text = str(seg.get('text', '')).strip()
            lines.append(f"[{start:.2f}s - {end:.2f}s] {text}")
        return '\n'.join(lines)
    
    def _load_genre_prompt(self, genre: str) -> Optional[str]:
        try:
            genre_map = self.config['prompts']['genre_map']
            genre_file = genre_map.get(genre, genre_map.get('default'))
            return self._load_prompt(genre_file)
        except:
            return None
    
    def _print_summary(self, clips: List[ClipCandidate]):
        for i, clip in enumerate(clips, 1):
            logger.info(f"#{i} - Clip {clip.clip_id} | {clip.duration:.1f}s | Score: {clip.final_score:.1f}")
            logger.info(f"    Why: {clip.reasoning.get('why_viral', 'N/A')}")

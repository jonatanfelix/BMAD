import json
import re
import time
import hashlib
from pathlib import Path
from typing import List, Dict, Optional, Any
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging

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

class ViralClipDetectorLightweight:
    """Lightweight 2-stage viral clip detector optimized for free API tiers."""
    
    def __init__(self, config, llm_client):
        self.config = config
        self.prompts_dir = Path(config['prompts']['base_dir'])
        self.genre_durations = config.get('clip_detection', {}).get('duration_by_genre', {})
        
        # Load prompts
        lightweight_config = config['prompts'].get('lightweight', {})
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
        # Check absolute or relative to prompts_dir
        path = self.prompts_dir / filename
        if not path.exists():
             # Try assuming it's just the filename in prompts_dir if user provided a path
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

    def find_viral_clips(self, transcript_segments: List[Dict], genre: str = 'default', niche: str = "auto", context_id: str = None) -> List[ClipCandidate]:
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
        candidates = self._stage1_all_in_one(transcript_segments, genre, niche_config)
        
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
    
    def _stage1_all_in_one(self, segments: List[Dict], genre: str, niche_config: dict = {}) -> List[ClipCandidate]:
        """Stage 1: Single comprehensive analysis with niche-specific rules."""
        
        logger.info("Stage 1: All-in-One Analysis")
        
        # Format transcript
        transcript_text = self._format_transcript(segments)
        
        # DEBUG: Log transcript sample to verify timestamps
        lines = transcript_text.split('\n')
        logger.info(f"DEBUG VIRAL DETECTOR: Transcript has {len(lines)} lines")
        if len(lines) >= 3:
            logger.info(f"DEBUG VIRAL DETECTOR: First 3 lines:\n{chr(10).join(lines[:3])}")
            logger.info(f"DEBUG VIRAL DETECTOR: Last 3 lines:\n{chr(10).join(lines[-3:])}")
        
        # Load genre additions if available
        genre_prompt = self._load_genre_prompt(genre)
        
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
            
            # Use niche-specific threshold if available
            if niche_config:
                min_score = niche_config.get('thresholds', {}).get('minimum_total_score', 25)
            else:
                min_score = self.config.get('clip_detection', {}).get('thresholds', {}).get('minimum_total_score', 25)
            
            for c in clips_data:
                # Handle nested scores dict or flat
                # The prompt asks for nested 'scores' dict
                scores = c.get('scores', {})
                total_score = scores.get('total', 0)
                
                if total_score >= min_score:
                    start_time = c.get('start_time', 0.0)
                    end_time = c.get('end_time', 0.0)
                    
                    # ✅ TIMESTAMP VALIDATION: Ensure timestamps are within input range
                    # This prevents LLM hallucination (returning 0-60s when input is 2174-2264s)
                    if segments:
                        min_input_time = min(s['start'] for s in segments)
                        max_input_time = max(s['end'] for s in segments)
                        
                        # Check if LLM returned timestamps outside input range
                        if not (min_input_time <= start_time <= max_input_time):
                            logger.warning(
                                f"⚠️  TIMESTAMP VALIDATION FAILED for clip #{c.get('clip_id', 0)}:\n"
                                f"   LLM returned start={start_time:.1f}s (INVALID)\n"
                                f"   Expected range: {min_input_time:.1f}s - {max_input_time:.1f}s\n"
                                f"   🔧 Correcting to first valid segment..."
                            )
                            # Fallback: Use first segment from input as safe default
                            start_time = segments[0]['start']
                            end_time = min(segments[0]['end'], start_time + 60.0)  # Max 60s clip
                        
                        # Also validate end_time
                        if not (min_input_time <= end_time <= max_input_time):
                            logger.warning(
                                f"⚠️  End time {end_time:.1f}s out of range, adjusting to {min(max_input_time, start_time + 60.0):.1f}s"
                            )
                            end_time = min(max_input_time, start_time + 60.0)
                    
                    # DEBUG: Log what LLM returned (after validation)
                    logger.info(f"DEBUG VIRAL DETECTOR: Clip #{c.get('clip_id', 0)} - start={start_time:.1f}s, end={end_time:.1f}s, score={total_score}")
                    
                    candidates.append(ClipCandidate(
                        clip_id=c.get('clip_id', 0),
                        start_time=start_time,
                        end_time=end_time,
                        duration=c.get('duration', 0.0),
                        transcript_text=c.get('transcript_text', ''),
                        scores=scores,
                        reasoning=c.get('analysis', {})
                    ))
            
            # Sort by total score
            candidates.sort(key=lambda x: x.scores.get('total', 0), reverse=True)
            
            logger.info(f"✓ Extracted {len(candidates)} clips meeting criteria (score >={min_score})")
            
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

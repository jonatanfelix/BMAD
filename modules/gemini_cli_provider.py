import subprocess
import logging
import tempfile
import os
import time
import json
import re
from typing import Dict, Any, List, Optional
from pathlib import Path
from .legacy.llm_provider import LLMProvider

logger = logging.getLogger(__name__)

class GeminiCliProvider(LLMProvider):
    """
    Provider that uses the Google Gemini CLI tool (@google/gemini-cli) 
    via subprocess to generate content.
    Assumes 'gemini' is available in PATH and authenticated.
    """

    def __init__(self, config: Dict = None):
        self.config = config or {}
        # Check if gemini is installed
        try:
            # shell=True needed on Windows for some npm global installs if not in Path correctly, 
            # but usually better to avoid if possible. 
            # On Windows npm installs .cmd files.
            cmd = ["gemini", "--version"]
            if os.name == 'nt':
                cmd[0] = "gemini.cmd"
                
            try:
                subprocess.run(cmd, capture_output=True, check=True)
                self._cmd = cmd[0]
            except FileNotFoundError:
                # Fallback to just "gemini" and hope shell resolves it
                subprocess.run(["gemini", "--version"], capture_output=True, check=True, shell=True)
                self._cmd = "gemini"
                
            logger.info(f"✅ Gemini CLI found (using {self._cmd}).")
        except Exception as e:
            logger.error(f"❌ Gemini CLI not found! Please install with 'npm install -g @google/gemini-cli'. Error: {e}")
            self._cmd = "gemini" # Default fallback
            
        # Read model from config, default to gemini-2.5-flash
        self.model_name = "gemini-2.5-flash"
        
        # 1. Direct 'gemini_cli' key
        if config and "gemini_cli" in config:
             self.model_name = config["gemini_cli"].get("model", "gemini-2.5-flash")
        
        # 2. Root 'moment_selection'
        elif config and "moment_selection" in config:
             ms = config["moment_selection"]
             if "gemini_cli" in ms:
                 self.model_name = ms["gemini_cli"].get("model", "gemini-2.5-flash")

        # 3. 'settings' -> 'moment_selection' (App Config Structure)
        elif config and "settings" in config and "moment_selection" in config["settings"]:
             ms = config["settings"]["moment_selection"]
             if "gemini_cli" in ms:
                 self.model_name = ms["gemini_cli"].get("model", "gemini-2.5-flash")
        
        if self.model_name.lower() in ["default", "auto"]:
            self.model_name = None

        logger.info(f"GeminiCliProvider using model: {self.model_name if self.model_name else 'DEFAULT (CLI Auto)'}")

        # Rate Limiting: 120 req/min, 1500 req/day
        self._last_request_time = 0.0
        self._min_interval = 0.6  # seconds (~100 req/min, safe margin)
        self._request_count = 0
        self._daily_limit = 1500
        self._day_start = time.time()

    def validate_connection(self) -> bool:
        """Check if we can run a simple prompt."""
        try:
            res = self.generate_content("Say 'OK'")
            return "ok" in str(res).lower()
        except Exception as e:
            logger.error(f"Gemini CLI validation failed: {e}")
            return False

    def _wait_for_rate_limit(self):
        """Enforce rate limits: 120 req/min, 1500 req/day."""
        now = time.time()
        
        # Daily reset check (86400s = 24h)
        if now - self._day_start >= 86400:
            self._request_count = 0
            self._day_start = now
        
        # Daily limit guard
        if self._request_count >= self._daily_limit:
            logger.error(f"🚫 Daily Gemini API limit reached ({self._daily_limit}). Raising error.")
            raise Exception(f"Daily API limit reached ({self._daily_limit} requests)")
        
        # Per-minute spacing
        elapsed = now - self._last_request_time
        if elapsed < self._min_interval:
            wait_time = self._min_interval - elapsed
            logger.debug(f"⏳ Rate limit: waiting {wait_time:.2f}s...")
            time.sleep(wait_time)
        
        self._last_request_time = time.time()
        self._request_count += 1

    def generate_content(self, prompt: str) -> str:
        """
        Run prompt via Gemini CLI.
        Uses a temporary file plugged into stdin.
        """
        self._wait_for_rate_limit()
        tmp_path = None
        try:
            # Write prompt to temp file
            with tempfile.NamedTemporaryFile(mode='w', delete=False, encoding='utf-8', suffix='.txt') as tmp:
                tmp.write(prompt)
                tmp_path = tmp.name
            
            start_time = time.time()
            max_retries = 3
            
            # Construct command 
            # Standard usage for non-interactive stdin: gemini --prompt - [--model <model>]
            
            run_cmd = [self._cmd, "--prompt", "-"]
            if self.model_name:
                run_cmd.extend(["--model", self.model_name])
                
            if os.name == 'nt' and self._cmd.endswith(".cmd"):
                 # Windows .cmd might need specific handling but usually appending args works
                 pass
            
            for attempt in range(max_retries):
                try:
                    with open(tmp_path, 'r', encoding='utf-8') as f:
                        process = subprocess.Popen(
                            run_cmd, 
                            stdin=f,
                            stdout=subprocess.PIPE, 
                            stderr=subprocess.PIPE,
                            text=True,
                            encoding='utf-8',
                            shell=(os.name == 'nt' and "gemini" in self._cmd and not self._cmd.endswith(".cmd")) 
                        )
                        
                        try:
                            stdout, stderr = process.communicate(timeout=120)
                        except subprocess.TimeoutExpired:

                            process.kill()
                            raise TimeoutError("Gemini CLI timed out after 120s")

                        if process.returncode != 0:
                            # Parse stderr for known issues
                            if "429" in stderr or "Quota" in stderr:
                                raise Exception(f"Rate Limit: {stderr}")
                            raise Exception(f"Exit Code {process.returncode}: {stderr}")
                        
                        return stdout.strip()

                except Exception as e:
                    logger.warning(f"Gemini CLI Attempt {attempt+1} failed: {e}")
                    if attempt < max_retries - 1:
                        time.sleep(2 * (attempt + 1))
                    else:
                        raise e
                        
        except Exception as e:
            logger.error(f"Gemini CLI execution failed: {e}")
            # Return empty string or raise? 
            # Existing providers usually log and return empty or raise. 
            # Let's raise to trigger fallback logic in caller if present.
            raise e
        finally:
            # Cleanup
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except: pass

    def estimate_cost(self) -> float:
        return 0.0

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank candidates using Gemini CLI."""
        if not candidates:
            return []
        
        try:
            start_time = time.time()
            prompt = self._build_ranking_prompt(candidates, config)
            
            response_text = self.generate_content(prompt)
            
            duration = time.time() - start_time
            ranked = self._parse_response(response_text, candidates)
            
            logger.info(f"GeminiCliProvider: ranked {len(candidates)} candidates in {duration:.2f}s")
            return ranked
            
        except Exception as e:
            logger.error(f"Gemini ranking failed: {e}")
            return candidates # Return original list as fallback

    def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        """Analyze semantic segments using Gemini CLI."""
        try:
            start_time = time.time()
            prompt = self._build_semantic_prompt(transcript_text, config)
            
            response_text = self.generate_content(prompt)
            
            duration = time.time() - start_time
            segments = self._parse_semantic_response(response_text)
            
            logger.info(f"GeminiCliProvider: Found {len(segments)} segments in {duration:.2f}s")
            return segments
        except Exception as e:
            logger.error(f"Gemini semantic analysis failed: {e}")
            return []

    def _build_ranking_prompt(self, candidates: List[Dict], config: Dict = None) -> str:
        """Build prompt for ranking candidates."""
        candidates_text = ""
        for c in candidates:
            # Build segment list text
            segments_str = "\\n".join(
                f"    [{s.get('local_id', 0)}] ({s.get('start',0):.1f}s - {s.get('end',0):.1f}s): {s.get('text', '').strip()}"
                for s in c.get('segments', [])
            )
            # Escape curly braces for f-string
            candidates_text += f"\n--- CANDIDATE WINDOW {c['id']} ---\n{segments_str}\n"

        content_type = config.get("moment_selection", {}).get("content_type", "general") if config else "general"
        
        prompt = f"""Analyze the following video transcript windows (each approx 3 minutes).
Identify the single most VIRAL contiguous clip.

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
  }}
]
Sort by score descending. Return valid JSON only.
"""
        return prompt

    def _build_semantic_prompt(self, transcript_text: str, config: Dict) -> str:
        """Build prompt for semantic segmentation."""
        prompt = f"""Analyze this transcript (with timestamps) and identify the BEST standalone clips.
Your goal is to find 'Viral Hooks' or 'Golden Moments'.

INSTRUCTIONS:
1. IGNORE fixed time windows (e.g. 30s, 60s). Use the timestamps provided in the text.
2. Find complete stories, interactions, or clear explanations.
3. Exact Start/End: Clip must start exactly when the topic starts and end when it finishes.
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
        """Parse Gemini response."""
        try:
            # Clean markdown
            match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
            if match:
                json_str = match.group(1)
            else:
                json_str = response_text
            
            # Remove any non-json leading/trailing text if regex failed (fallback)
            if not match:
                start_idx = json_str.find('[')
                end_idx = json_str.rfind(']')
                if start_idx != -1 and end_idx != -1:
                    json_str = json_str[start_idx:end_idx+1]
                
            ranked_data = json.loads(json_str)
            
            # Map back to candidates
            cand_map = {c['id']: c for c in candidates}
            final_results = []
            
            for item in ranked_data:
                win_id = item.get('window_id')
                if win_id not in cand_map: continue
                
                candidate = cand_map[win_id].copy()
                segments = candidate.get('segments', [])
                
                # Resolve IDs
                start_id = item.get('start_segment_id')
                end_id = item.get('end_segment_id')
                
                if start_id is not None and end_id is not None:
                     start_seg = next((s for s in segments if s.get('local_id') == start_id), None)
                     end_seg = next((s for s in segments if s.get('local_id') == end_id), None)
                     if start_seg and end_seg:
                         candidate['start'] = start_seg['start']
                         candidate['end'] = end_seg['end']
                         # Stitch transcript
                         chosen_segs = [s for s in segments if start_id <= s.get('local_id', -1) <= end_id]
                         candidate['transcript'] = " ".join([s.get('text', '').strip() for s in chosen_segs])
                
                candidate['score'] = item.get('score', 0)
                candidate['reason'] = item.get('reason', '')
                final_results.append(candidate)
            
            # Sort
            final_results.sort(key=lambda x: x['score'], reverse=True)
            return final_results
        except Exception as e:
            logger.error(f"Failed to parse Gemini response: {e}")
            logger.debug(f"Raw response: {response_text[:500]}...")
            return candidates # Fallback

    def _parse_semantic_response(self, response_text: str) -> List[Dict]:
        try:
            match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
            json_str = match.group(1) if match else response_text
            
            if not match:
                start_idx = json_str.find('[')
                end_idx = json_str.rfind(']')
                if start_idx != -1 and end_idx != -1:
                    json_str = json_str[start_idx:end_idx+1]

            return json.loads(json_str)
        except: return []

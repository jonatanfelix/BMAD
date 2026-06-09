import logging
import json
import time
import os
import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold
from typing import List, Dict, Tuple, Optional

logger = logging.getLogger(__name__)

class GeminiRanker:
    def __init__(self, config: dict, api_key: str):
        """
        Initialize Gemini Ranker.
        config: moment_selection.gemini settings
        api_key: Valid Gemini/Google AI Studio Key
        """
        self.config = config
        self.api_key = api_key
        self.model_name = config.get('model', 'gemini-1.5-flash')
        self.enabled = config.get('enabled', True)
        self.retry_count = config.get('retry_count', 2)
        
        if self.enabled and self.api_key:
            genai.configure(api_key=self.api_key)
            self.model = genai.GenerativeModel(self.model_name)
        else:
            self.model = None
            logger.warning("GeminiRanker disabled or missing API Key.")

    def build_prompt(self, candidates: List[dict], video_metadata: dict) -> str:
        """Construct the prompt for Gemini."""
        details = "\n".join([
            f"- ID {i}: {c['start']}-{c['end']}s | Score: {c['combined_score']} | Preview: \"{c.get('transcript_preview', '')}\""
            for i, c in enumerate(candidates)
        ])
        
        prompt = f"""
        Act as a Viral Content Editor. Your goal is to select the TOP 5 most viral-worthy clips from the candidates below.
        
        VIDEO CONTEXT:
        - Title: {video_metadata.get('title', 'Unknown')}
        - Topic: {video_metadata.get('topic', 'General')}
        - Language: {video_metadata.get('language', 'id')}
        - Duration: {video_metadata.get('duration_minutes', 0)} mins
        
        CANDIDATES (Pre-filtered by loudness/density):
        {details}
        
        CRITERIA:
        1. Stand-alone: Makes sense without context.
        2. Hook: Starts with an interesting statement/reaction.
        3. Value: Funny, Educational, or Emotional (High Arousal).
        
        OUTPUT FORMAT (JSON Only):
        {{
            "selected_moments": [
                {{
                    "original_id": 0,
                    "viral_score": 0.95,
                    "reason": "Strong hook about [Topic], high energy."
                }}
            ]
        }}
        Return exactly 5 moments (or fewer if candidates are weak). Sort by viral_score desc.
        """
        return prompt

    def rank_candidates(self, candidates: List[dict], video_metadata: dict) -> Optional[str]:
        """Call Gemini API with retry logic."""
        if not self.model:
            return None
            
        prompt = self.build_prompt(candidates, video_metadata)
        
        for attempt in range(self.retry_count + 1):
            try:
                response = self.model.generate_content(
                    prompt,
                    generation_config={
                        "temperature": self.config.get('temperature', 0.7),
                        "max_output_tokens": self.config.get('max_output_tokens', 1000),
                        "response_mime_type": "application/json"
                    },
                    safety_settings={
                        HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                        HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
                    }
                )
                return response.text
            except Exception as e:
                logger.warning(f"⚠️ Gemini API attempt {attempt+1} failed: {e}")
                import traceback
                logger.warning(traceback.format_exc())
                time.sleep(2 * (attempt + 1)) # Exponential backoff
                
        return None

    def parse_response(self, response_text: str, candidates: List[dict]) -> List[dict]:
        """Parse JSON response and map back to candidate data."""
        try:
            cleaned = response_text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1].rsplit("\n", 1)[0]
            if cleaned.startswith("json"): # Handle ```json case
                cleaned = cleaned[4:]
            
            logger.debug(f"DEBUG GEMINI RAW: {cleaned[:200]}...")
            
            data = json.loads(cleaned)
            selected = data.get("selected_moments", [])
            
            final_moments = []
            for item in selected:
                idx = item.get("original_id")
                if idx is not None and 0 <= idx < len(candidates):
                    cand = candidates[idx].copy()
                    cand['viral_score'] = item.get('viral_score', 0.0)
                    cand['reason'] = item.get('reason', 'Selected by AI')
                    cand['auto_score'] = cand.get('combined_score')
                    final_moments.append(cand)
                    
            return final_moments
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Gemini response: {e}")
            return []

    def fallback_local_ranking(self, candidates: List[dict]) -> List[dict]:
        """Fallback: Return top 5 local candidates."""
        logger.info("⚠️ Using Local Fallback Ranking")
        top_5 = candidates[:5]
        results = []
        for c in top_5:
            c_copy = c.copy()
            c_copy['viral_score'] = c.get('combined_score', 0.5)
            c_copy['reason'] = "Fallback: High loudness/density score"
            results.append(c_copy)
        return results

    def rank(self, candidates: List[dict], video_metadata: dict) -> Tuple[List[dict], str]:
        """
        Main entry point.
        Returns (selected_moments, method_used).
        method_used: 'gemini' or 'fallback'
        """
        response_text = self.rank_candidates(candidates, video_metadata)
        
        if response_text:
            moments = self.parse_response(response_text, candidates)
            if moments:
                return moments, "gemini"
        
        return self.fallback_local_ranking(candidates), "fallback"

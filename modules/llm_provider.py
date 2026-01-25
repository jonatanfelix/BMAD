"""
LLM Provider abstraction for moment selection.

Supports: Groq (primary), Gemini (backup), Local (no API)
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
import os
import logging
import time

logger = logging.getLogger(__name__)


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
    def estimate_cost(self) -> float:
        """
        Estimate cost for this ranking operation.

        Returns:
            Cost in USD (e.g., 0.0 for free, 0.01 for paid)
        """
        pass


class GroqProvider(LLMProvider):
    """Groq LLM provider using llama-3.3-70b-versatile."""

    def __init__(self):
        """Initialize Groq provider."""
        self.api_key = os.getenv('GROQ_API_KEY')
        if not self.api_key:
            raise GroqAPIError("GROQ_API_KEY not set in .env")

        try:
            from groq import Groq
            self.client = Groq(api_key=self.api_key)
        except ImportError:
            raise GroqAPIError("groq package not installed. Run: pip install groq")

        self.model = "llama-3.3-70b-versatile"
        self.cost_per_call = 0.0  # Groq free tier

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank 15 candidates using Groq API."""
        if not candidates:
            return []

        if len(candidates) > 15:
            candidates = candidates[:15]

        try:
            start_time = time.time()
            prompt = self._build_ranking_prompt(candidates)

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
                max_tokens=1000
            )

            duration = time.time() - start_time
            ranked = self._parse_response(response.choices[0].message.content, candidates)

            logger.info(
                f"GroqProvider: ranked {len(candidates)} candidates in {duration:.2f}s, "
                f"cost=${self.cost_per_call:.4f}"
            )

            return ranked

        except Exception as e:
            logger.error(f"Groq ranking failed: {str(e)}")
            raise GroqAPIError(f"Groq API error: {str(e)}")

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

    def _build_ranking_prompt(self, candidates: List[Dict]) -> str:
        """Build prompt for Groq to rank candidates."""
        candidates_text = "\n".join(
            f"ID: {c['id']}, Timestamp: {c['timestamp']}s, "
            f"Transcript: {c['transcript'][:100]}..."
            for c in candidates
        )

        prompt = f"""Rate the following video moments for viral potential (1-100 score).

{candidates_text}

Return JSON array with format:
[{{ "id": <id>, "score": <1-100>, "reason": "<brief reason>"}}, ...]

Sort by score descending.
"""
        return prompt

    def _parse_response(self, response_text: str, candidates: List[Dict]) -> List[Dict]:
        """Parse Groq response JSON."""
        import json
        import re

        try:
            json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
            if not json_match:
                raise ValueError("No JSON found in response")

            ranked = json.loads(json_match.group())

            # Create map of ID to full candidate data
            id_map = {c['id']: c for c in candidates}
            
            # Merge ranked results with original data
            final_results = []
            seen_ids = set()
            
            for item in ranked:
                cand_id = item.get('id')
                if cand_id in id_map:
                    # Start with original data copy
                    full_item = id_map[cand_id].copy()
                    # Update with ranking info
                    full_item.update({
                        'score': item.get('score', 0),
                        'reason': item.get('reason', 'No reason provided')
                    })
                    final_results.append(full_item)
                    seen_ids.add(cand_id)
            
            # Add missing candidates (auto-score 50)
            for cand_id, cand_data in id_map.items():
                if cand_id not in seen_ids:
                    full_item = cand_data.copy()
                    full_item.update({
                        'score': 50,
                        'reason': 'Auto-scored (Missing from LLM response)'
                    })
                    final_results.append(full_item)

            final_results.sort(key=lambda x: x['score'], reverse=True)
            return final_results[:len(candidates)]

        except Exception as e:
            logger.error(f"Failed to parse Groq response: {str(e)}")
            return [
                {'id': c['id'], 'score': 50, 'reason': 'Parse error'}
                for c in candidates
            ]


class GeminiProvider(LLMProvider):
    """Gemini LLM provider (copy from v3.0)."""

    def __init__(self):
        """Initialize Gemini provider."""
        self.api_key = os.getenv('GEMINI_API_KEY')
        if not self.api_key:
            raise Exception("GEMINI_API_KEY not set in .env")

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank candidates using Gemini API."""
        pass

    def validate_connection(self) -> bool:
        """Validate Gemini connection."""
        pass

    def estimate_cost(self) -> float:
        """Estimate cost for Gemini."""
        pass


class LocalProvider(LLMProvider):
    """Local LLM provider (no API, uses local model)."""

    def __init__(self):
        """Initialize Local provider."""
        pass

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        """Rank candidates using local model."""
        pass

    def validate_connection(self) -> bool:
        """Validate local model availability."""
        pass

    def estimate_cost(self) -> float:
        """Local model, return 0."""
        pass

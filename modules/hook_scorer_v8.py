"""
8-Dimension Hook Window Scanner (BMAD v8)
Replaces single-sentence-first hook scoring with transcript-window scanning.
Based on research report: hook-research-podcast-20260617

Core change: scan ALL sentences in first 30s of transcript → score each on 8 dimensions
→ select highest-scoring sentence as hook_text.

Dimensions (with psychological basis):
  1. CURIOSITY_GAP (×3.0) — Information Gap Theory (Loewenstein 1994)
  2. EMOTIONAL_INTENSITY (×2.5) — High-arousal = 2x sharing (Berger & Milkman 2012)
  3. PATTERN_INTERRUPT (×2.5) — Orienting response, 40-60% attention spike
  4. SPECIFICITY (×2.0) — Concrete > abstract
  5. SHAREABILITY (×2.0) — Social currency + identity signaling
  6. CLARITY (×2.0) — Cognitive fluency
  7. CONTROVERSY_LEVEL (×1.5) — Cognitive dissonance
  8. NARRATIVE_OPENING (×1.5) — Zeigarnik Effect

Formula: raw = Σ(dim × weight) / 17.0 → 1-5 scale → ×20 = 1-100
"""

from __future__ import annotations

import json
import logging
import re
import os
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────
# Anti-Pattern Sentence Filters (greetings, meta, filler, context-setup)
# ──────────────────────────────────────────────────────────────────────

ANTI_PATTERN_SENTENCES = re.compile(
    r"^(halo|hai|hi|hey|guys|teman|temen|selamat\s+(pagi|siang|sore|malam)|"
    r"welcome\s+back|selamat\s+datang|jangan\s+lupa\s+(like|subscribe|follow)|"
    r"jadi\s+hari\s+ini|oke\s+jadi|nah\s+jadi|sebelumnya|"
    r"ok\s+guys|okay\s+so|alright|baiklah|"
    r"kembali\s+lagi|balik\s+lagi)", re.IGNORECASE
)

META_COMMENTARY = re.compile(
    r"(kita\s+(lanjut|ngomong|bahas)|di\s+episode\s+(sebelumnya|kali\s+ini)|"
    r"seperti\s+biasa|don't\s+forget\s+to|make\s+sure\s+to|"
    r"tonton\s+sampai\s+habis|like\s+and\s+subscribe|"
    r"comment\s+down\s+below|check\s+out\s+the\s+description)", re.IGNORECASE
)

FILLER_HEAVY = re.compile(
    r"^(jadi|terus|gitu|kayak|kaya|nih|deh|dong|sih|ya|oh|nah|eh|ehm|hmm)\s",
    re.IGNORECASE
)

TOO_SHORT = 15  # min characters for a hook candidate
TOO_LONG = 200   # max characters

# ──────────────────────────────────────────────────────────────────────
# Indonesian Emotional & Engagement Markers
# ──────────────────────────────────────────────────────────────────────

INDONESIAN_EMOTIONAL = {
    "high_intensity": {"gila", "edan", "buset", "anjir", "parah", "ngenes", "gokil", "astaga",
                       "sinting", "goblok", "tolol", "bodoh banget", "gilak"},
    "vulnerability": {"gue akui", "jujur aja", "terus terang", "gue malu", "ngaku deh",
                      "gue salah", "aku akui", "sejujurnya"},
    "conflict": {"nggak peduli", "bodo amat", "terserah", "berani-beraninya",
                 "suka-suka gue", "masalah buat lo", "ngapain lo", "urusin aja"},
    "surprise": {"nggak nyangka", "tiba-tiba", "tau-tau", "masa sih",
                 "serius?", "beneran?", "what", "wait what"},
}

# ──────────────────────────────────────────────────────────────────────
# Dimension Weights (from research)
# ──────────────────────────────────────────────────────────────────────

DIMENSION_WEIGHTS = {
    "curiosity_gap": 3.0,
    "emotional_intensity": 2.5,
    "pattern_interrupt": 2.5,
    "specificity": 2.0,
    "shareability": 2.0,
    "clarity": 2.0,
    "controversy_level": 1.5,
    "narrative_opening": 1.5,
}
TOTAL_WEIGHT = sum(DIMENSION_WEIGHTS.values())  # 17.0


# ──────────────────────────────────────────────────────────────────────
# Niche Threshold Loader (config-driven with hardcoded fallback)
# ──────────────────────────────────────────────────────────────────────

DEFAULT_NICHE_THRESHOLDS: Dict[str, float] = {
    "strong": 75.0,
    "moderate": 50.0,
    "weak": 30.0,
    "resample_threshold": 5.0,
    "ambiguity_threshold": 5.0,
    "fallback": 30.0,
}

_NICHE_THRESHOLDS_CACHE: Dict[str, Dict[str, float]] = {}

_NICHE_CONFIG_PATH = Path(__file__).parent.parent / "config" / "niches_indonesia.yaml"


def _load_niche_thresholds(niche: str) -> Dict[str, float]:
    """Load hook score thresholds for given niche from config.

    Path: config/niches_indonesia.yaml → niche_smart_v2.hook_score_thresholds
    Returns: dict with keys: strong, moderate, weak, resample_threshold,
             ambiguity_threshold, fallback
    Falls back to DEFAULT_NICHE_THRESHOLDS if missing or malformed.
    Cached per-niche in module-level dict to avoid repeated file reads.
    Null values in YAML inherit from the next-level default.
    """
    if niche in _NICHE_THRESHOLDS_CACHE:
        return _NICHE_THRESHOLDS_CACHE[niche]

    # Start with hardcoded defaults
    thresholds = dict(DEFAULT_NICHE_THRESHOLDS)

    if not _NICHE_CONFIG_PATH.exists():
        logger.warning(
            f"[V8_SCORER] Niche config not found: {_NICHE_CONFIG_PATH}. "
            f"Using hardcoded defaults for niche={niche}."
        )
        _NICHE_THRESHOLDS_CACHE[niche] = thresholds
        return thresholds

    try:
        import yaml
        with open(_NICHE_CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
    except Exception as e:
        logger.error(
            f"[V8_SCORER] Failed to parse {_NICHE_CONFIG_PATH}: {e}. "
            f"Using hardcoded defaults for niche={niche}."
        )
        _NICHE_THRESHOLDS_CACHE[niche] = thresholds
        return thresholds

    if not isinstance(raw, dict):
        logger.error(
            f"[V8_SCORER] {_NICHE_CONFIG_PATH} root is not a dict. "
            f"Using hardcoded defaults for niche={niche}."
        )
        _NICHE_THRESHOLDS_CACHE[niche] = thresholds
        return thresholds

    nsv2 = raw.get("niche_smart_v2")
    if not isinstance(nsv2, dict):
        logger.info(
            f"[V8_SCORER] No niche_smart_v2 block in config. "
            f"Using hardcoded defaults for niche={niche}."
        )
        _NICHE_THRESHOLDS_CACHE[niche] = thresholds
        return thresholds

    block = nsv2.get("hook_score_thresholds")
    if not isinstance(block, dict):
        logger.info(
            f"[V8_SCORER] No hook_score_thresholds in niche_smart_v2. "
            f"Using hardcoded defaults for niche={niche}."
        )
        _NICHE_THRESHOLDS_CACHE[niche] = thresholds
        return thresholds

    def _apply_overrides(overrides: dict, source: str) -> None:
        if not isinstance(overrides, dict):
            return
        for key in thresholds:
            val = overrides.get(key)
            if val is None:
                continue
            try:
                thresholds[key] = float(val)
            except (TypeError, ValueError):
                logger.warning(
                    f"[V8_SCORER] Invalid {source} value for {key}={val!r}; "
                    f"keep {thresholds[key]}"
                )

    # Layer 1: apply _default overrides (null falls through to hardcoded)
    _apply_overrides(block.get("_default", {}), source=f"_default for {niche}")
    # Layer 2: apply per-niche overrides (null falls through to _default → hardcoded)
    _apply_overrides(block.get(niche, {}), source=f"{niche}")

    _NICHE_THRESHOLDS_CACHE[niche] = thresholds
    return thresholds


def _clean_text(text: str) -> str:
    """Normalize whitespace, strip."""
    return re.sub(r"\s+", " ", str(text or "").strip())


def _split_sentences(text: str) -> List[str]:
    """Split text into sentences using punctuation + line breaks."""
    raw = re.split(r"[.!?…\n]+", str(text or ""))
    return [s.strip() for s in raw if len(s.strip()) >= TOO_SHORT]


def _is_anti_pattern(sentence: str) -> bool:
    """Return True if sentence should be filtered before LLM scoring."""
    s = sentence.strip()
    if len(s) < TOO_SHORT or len(s) > TOO_LONG:
        return True
    if ANTI_PATTERN_SENTENCES.search(s):
        return True
    if META_COMMENTARY.search(s):
        return True
    if FILLER_HEAVY.match(s):
        return True
    return False


def _pre_filter_sentences(sentences: List[str]) -> List[str]:
    """Remove anti-pattern sentences. Returns filtered list."""
    return [s for s in sentences if not _is_anti_pattern(s)]


def _detect_language(text: str) -> str:
    """Simple language detection for Indonesian vs English."""
    id_markers = {"gue", "gua", "lo", "lu", "nggak", "gak", "banget", "aja",
                  "nih", "dong", "deh", "sih", "kan", "iya", "udah", "sudah",
                  "kayak", "gitu", "tau", "mau", "bisa", "aja", "kok"}
    words = set(text.lower().split())
    id_count = len(words & id_markers)
    return "id" if id_count >= 2 else "en"


def _compute_heuristic_pre_score(sentence: str) -> float:
    """
    Fast regex-based pre-scoring to rank candidates before LLM.
    Returns 0.0-1.0. Used to select top 5 sentences for LLM scoring.
    """
    score = 0.0
    s = sentence.lower()

    # Curiosity indicators
    if "?" in s:
        score += 0.15
    if any(w in s for w in ["kenapa", "gimana", "bagaimana", "rahasia", "ternyata",
                              "nggak nyangka", "tiba-tiba", "masa sih"]):
        score += 0.15

    # Emotional intensity
    intensity_hits = sum(1 for w in INDONESIAN_EMOTIONAL["high_intensity"] if w in s)
    score += min(0.20, intensity_hits * 0.07)

    # Specificity (numbers, percentages, proper names)
    if re.search(r"\d+", s):
        score += 0.10
    if re.search(r"\b[A-Z][a-z]{2,}\b", s):  # proper noun
        score += 0.05

    # Pattern interrupt (contrarian markers)
    if any(w in s for w in ["sebenarnya", "padahal", "ternyata", "actually",
                              "unpopular opinion", "most people"]):
        score += 0.12

    # Controversy indicators
    if any(w in s for w in INDONESIAN_EMOTIONAL["conflict"]):
        score += 0.12

    # Narrative opening (past tense + time anchors)
    if re.search(r"(dulu|kemarin|minggu lalu|bulan lalu|tahun lalu|beberapa (waktu|hari|bulan|tahun) (lalu|yang lalu))", s):
        score += 0.10

    # Penalty: vague language
    vague_hits = sum(1 for w in ["dia", "itu", "ini", "begitu", "gitu", "situ", "disitu"] if w in s.split())
    score -= vague_hits * 0.03

    return max(0.0, min(1.0, score))


# ──────────────────────────────────────────────────────────────────────
# 9Router LLM Caller (reuse existing pattern)
# ──────────────────────────────────────────────────────────────────────

def _call_9router(system: str, user: str, model: str = "flash",
                  temperature: float = 0.1, max_tokens: int = 600,
                  timeout: int = 30) -> str:
    """Call 9Router for LLM scoring."""
    api_key = os.environ.get("NINEROUTER_API_KEY")
    if not api_key:
        raise RuntimeError(
            "NINEROUTER_API_KEY not set. "
            "Set it in env or .env file. Do not hardcode."
        )

    try:
        r = requests.post(
            "http://127.0.0.1:20128/v1/chat/completions",
            json={
                "model": model or "flash",
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "max_tokens": max_tokens,
                "temperature": temperature,
                "response_format": {"type": "json_object"},
            },
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=float(timeout),
        )
        r.raise_for_status()
        msg = r.json().get("choices", [{}])[0].get("message", {})
        raw = msg.get("content", "")
        if not raw:
            raw = msg.get("reasoning_content", "")
        if not raw:
            raise RuntimeError("9router_empty_output")
        return raw.strip()
    except requests.RequestException as e:
        raise RuntimeError(f"9router_failed: {e}")


def _sanitize_json(raw: str) -> str:
    """Clean LLM output to valid JSON. State-aware, handles multiple failure modes.

    Three layers:
    1. Strip markdown fences + extract JSON object
    2. State-aware newline escaping (tracks in-string vs out-of-string)
    3. Truncation recovery — close unclosed braces/strings if output is cut off
    """
    clean = raw.strip()

    # Layer 1: remove markdown fences
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", clean, re.DOTALL)
    if match:
        clean = match.group(1).strip()
    else:
        match = re.search(r"\{.*\}", clean, re.DOTALL)
        if match:
            clean = match.group(0).strip()

    # Layer 2: state-aware newline escaping
    # Scan char-by-char, tracking whether inside a JSON string
    result: list[str] = []
    in_string = False
    prev_char = ""
    for ch in clean:
        if ch == '"' and prev_char != '\\':
            in_string = not in_string
        if ch == '\n' and in_string:
            result.append('\\n')  # escape newline inside strings
        else:
            result.append(ch)
        prev_char = ch
    clean = ''.join(result)

    # Remove trailing commas before } or ]
    clean = re.sub(r",\s*([}\]])", r"\1", clean)

    # Fix single-quoted JSON keys → double-quote
    clean = re.sub(r"'(\w+)':", r'"\1":', clean)

    # Layer 3: truncation recovery
    # If JSON is cut off mid-stream, attempt to close it
    if not clean.endswith('}'):
        # Close any unclosed string value
        if clean.rstrip().endswith('"'):
            clean = clean.rstrip()
        else:
            # Try to find last valid key:value, cut there, add closing braces
            # Find last complete "key": value pair
            last_comma = clean.rfind(',')
            last_brace = clean.rfind('{')
            if last_comma > last_brace:
                clean = clean[:last_comma].rstrip()
        clean = clean.rstrip() + '}'

    return clean


def _score_single_sentence(sentence: str, context: str, language: str,
                           model: str = "flash", timeout: int = 30) -> Optional[Dict[str, Any]]:
    """
    Score a single sentence on all 8 dimensions via 9Router.
    Returns dict with all 8 dimension scores + best_as_hook + explanation.
    """
    system_prompt = f"""You are a viral hook evaluator for short-form video content (YouTube Shorts, TikTok).
Your job: evaluate a SINGLE sentence from a podcast transcript on 8 dimensions.

Scoring rules:
- Rate each dimension 1-5 (integer only)
- 1 = very weak, 5 = exceptional
- Language context: {language}
- Consider Indonesian conversational norms if language is Indonesian
- "gue/lo/nggak" slang is normal, NOT a penalty
- A sentence starting mid-thought is NOT automatically weak — it can be a great pattern interrupt

DIMENSIONS:
1. CURIOSITY_GAP (1-5): Does this create an information gap demanding resolution?
   5 = "I MUST know what happens next", 1 = no curiosity trigger

2. EMOTIONAL_INTENSITY (1-5): Emotional arousal level (high-arousal = anger, awe, excitement, fear, humor)
   5 = strong emotional charge (laughing, angry, amazed), 1 = flat/neutral

3. PATTERN_INTERRUPT (1-5): How much does this violate viewer expectations?
   5 = completely unexpected statement, 1 = predictable/boring

4. SPECIFICITY (1-5): Concrete details, numbers, names, specific claims?
   5 = specific numbers/names/events, 1 = vague/generic

5. SHAREABILITY (1-5): Would someone feel compelled to send this to a friend?
   5 = "I HAVE to show this to someone", 1 = no share impulse

6. CONTROVERSY_LEVEL (1-5): How polarizing/debatable?
   5 = highly controversial, will generate arguments, 1 = universally accepted

7. NARRATIVE_OPENING (1-5): Does this open a story the viewer needs to hear the end of?
   5 = compelling story opener, 1 = not a story

8. CLARITY (1-5): How clear and immediately understandable?
   5 = crystal clear + punchy, 1 = confusing/jargony

Return ONLY valid JSON. No markdown, no code blocks, no text outside JSON."""

    user_prompt = f"""SENTENCE: "{sentence}"
CONTEXT: "{context}"
LANG: {language}

Return JSON (numeric fields FIRST, text fields last):
{{
  "curiosity_gap": <1-5>,
  "emotional_intensity": <1-5>,
  "pattern_interrupt": <1-5>,
  "specificity": <1-5>,
  "shareability": <1-5>,
  "controversy_level": <1-5>,
  "narrative_opening": <1-5>,
  "clarity": <1-5>,
  "best_as_hook": "<YES/NO>",
  "explanation": "<short>"
}}"""

    for attempt in range(2):  # Retry once on parse failure
        try:
            raw = _call_9router(
                system=system_prompt,
                user=user_prompt,
                model=model,
                temperature=0.0,  # Pin to 0 for deterministic scoring
                max_tokens=1200,   # model needs room for reasoning + JSON output
                timeout=timeout,
            )
            clean = _sanitize_json(raw)
            result = json.loads(clean)

            # Validate all required keys
            required = list(DIMENSION_WEIGHTS.keys()) + ["best_as_hook", "explanation"]
            for key in required:
                if key not in result:
                    raise ValueError(f"Missing key: {key}")

            # Clamp all dimension scores to 1-5
            for dim in DIMENSION_WEIGHTS:
                result[dim] = max(1, min(5, int(result.get(dim, 1))))

            return result

        except (json.JSONDecodeError, ValueError) as e:
            if attempt == 0:
                logger.debug(f"[V8_SCORER] Parse failed (attempt 1): {str(e)[:60]} — retrying")
                continue
            logger.warning(f"[V8_SCORER] Parse failed (attempt 2): {str(e)[:60]}")
            return None
        except RuntimeError as e:
            if attempt == 0:
                logger.debug(f"[V8_SCORER] 9Router failed (attempt 1): {str(e)[:60]} — retrying")
                continue
            logger.warning(f"[V8_SCORER] 9Router failed (attempt 2): {str(e)[:60]}")
            return None

    return None  # Should never reach here


def _compute_composite_score(dimensions: Dict[str, Any]) -> float:
    """
    Compute weighted composite score from 8 dimensions.
    Returns 0-100 scale.
    """
    raw = 0.0
    for dim, weight in DIMENSION_WEIGHTS.items():
        raw += dimensions.get(dim, 1) * weight
    normalized = raw / TOTAL_WEIGHT  # 1-5 scale
    return round(normalized * 20.0, 1)  # 1-100 scale


def score_hook_window_scan(
    candidate: dict,
    clip_idx: int,
    niche: str,
    niche_smart_v2: dict | None,
    llm_config: dict,
) -> dict:
    """
    NEW: Scan transcript window (first 30s) for best hook sentence using
    8-dimension scoring framework.

    Pipeline:
    1. Extract all sentences from first 30s of transcript
    2. Filter anti-patterns (greetings, filler, meta)
    3. Heuristic pre-score to select top 5 candidates
    4. LLM score top 5 on 8 dimensions
    5. Select highest composite score → hook_text
    6. Return full scoring result

    Args:
        candidate: dict with 'text', 'words', 'start' fields
        clip_idx: index in clip list
        niche: content niche string
        niche_smart_v2: niche-specific config dict
        llm_config: LLM provider config (model, timeout, etc.)

    Returns:
        dict with hook_score, verdict, signals, hook_text, reason, confidence,
        and detailed dimension breakdown
    """
    # Default unavailable result
    UNAVAILABLE_RESULT = {
        "hook_score": None,
        "verdict": "LLM_SCORE_UNAVAILABLE",
        "signals": [],
        "reason": "unavailable",
        "confidence": "none",
        "hook_text": None,
    }

    try:
        # ── Step 1: Extract transcript text ──
        transcript_text = str(candidate.get("text", "") or "")
        if not transcript_text.strip():
            logger.warning(f"[V8_SCORER] Clip {clip_idx}: no transcript text")
            return {**UNAVAILABLE_RESULT, "reason": "no_transcript_text"}

        # ── Step 2: Split into sentences ──
        all_sentences = _split_sentences(transcript_text)
        if not all_sentences:
            logger.warning(f"[V8_SCORER] Clip {clip_idx}: no valid sentences")
            return {**UNAVAILABLE_RESULT, "reason": "no_sentences"}

        # ── Step 3: Filter anti-patterns ──
        candidates_list = _pre_filter_sentences(all_sentences)
        if not candidates_list:
            logger.warning(f"[V8_SCORER] Clip {clip_idx}: all sentences filtered as anti-patterns")
            # Fallback: use all sentences unfiltered
            candidates_list = all_sentences[:10]

        logger.debug(f"[V8_SCORER] Clip {clip_idx}: {len(all_sentences)} sentences → "
                     f"{len(candidates_list)} after anti-pattern filter")

        # ── Step 4a: Heuristic pre-score → rank all → select top K=5 (was 3) ──
        scored = [(s, _compute_heuristic_pre_score(s)) for s in candidates_list]
        scored.sort(key=lambda x: x[1], reverse=True)
        TOP_K = 5
        # Edge case: K=5 but fewer candidates available → reduce K to len(candidates)
        top_candidates = scored[:TOP_K] if len(scored) >= TOP_K else scored

        # ── Step 5: Detect language ──
        language = _detect_language(transcript_text)

        # ── Step 6: LLM score each top candidate ──
        model = llm_config.get("model", "flash") if isinstance(llm_config, dict) else "flash"
        timeout = int(llm_config.get("timeout_sec", 30) or 30) if isinstance(llm_config, dict) else 30

        # Load niche-specific thresholds (config-driven with hardcoded fallback)
        niche_thresholds = _load_niche_thresholds(niche)
        resample_threshold = (
            llm_config.get("resample_threshold", niche_thresholds["resample_threshold"])
            if isinstance(llm_config, dict)
            else niche_thresholds["resample_threshold"]
        )
        ambiguity_threshold = (
            llm_config.get("ambiguity_threshold", niche_thresholds["ambiguity_threshold"])
            if isinstance(llm_config, dict)
            else niche_thresholds["ambiguity_threshold"]
        )
        resample_count = llm_config.get("resample_count", 2) if isinstance(llm_config, dict) else 2

        scoring_phase = "single"
        top2_gap = 0.0
        too_close_candidates = []
        scored_results = []  # (sentence, composite, dimensions, llm_result, candidate_info)
        skipped_candidates = []  # Track what was discarded for transparency

        # Track LLM call count for 8 LLM call/clip hard cap (Issue #2)
        llm_call_count = 0

        for i, (sentence, heuristic) in enumerate(top_candidates):
            # Build context: sentence index in original list
            try:
                s_idx = candidates_list.index(sentence)
                context_before = " ".join(candidates_list[max(0, s_idx - 2):s_idx])
                context_after = " ".join(candidates_list[s_idx + 1:s_idx + 3])
                context = f"{context_before} ... {context_after}"
            except (ValueError, IndexError):
                context = ""

            llm_result = _score_single_sentence(
                sentence=sentence,
                context=context,
                language=language,
                model=model,
                timeout=timeout,
            )
            llm_call_count += 1

            candidate_info = {
                "sentence": sentence[:80],
                "heuristic": round(heuristic, 2),
                "llm_parsed": llm_result is not None,
            }

            if llm_result is None:
                candidate_info["skip_reason"] = "llm_parse_failed"
                skipped_candidates.append(candidate_info)
                continue

            composite = _compute_composite_score(llm_result)
            candidate_info["score_v8"] = composite
            candidate_info["dimensions"] = llm_result

            logger.debug(f"[V8_SCORER] Clip {clip_idx} candidate {i}: "
                         f"\"{sentence[:50]}...\" → {composite}/100 "
                         f"(best_as_hook={llm_result.get('best_as_hook', '?')})")

            scored_results.append({
                "sentence": sentence, "score": composite,
                "dimensions": llm_result, "llm_result": llm_result,
                "candidate_info": candidate_info,
            })

        # ── Step 6b: Variance-based adaptive resampling (Issue #2) ──
        # Replaces fixed top-2 gap-based resample with stddev-bucketed decision.
        # Bucket boundaries: stddev < 8 (TIGHT) → rescore top-3 with +1 sample each
        #                   8 ≤ stddev < 15 (MODERATE) → rescore top-1 with +2 samples
        #                   stddev ≥ 15 (CLEAR) → no resample
        # Hard cap: max 8 LLM calls per clip (5 first pass + 3 tight resample = 8).
        MAX_LLM_CALLS_PER_CLIP = 8

        if scored_results:
            scored_results.sort(key=lambda x: x["score"], reverse=True)
            scores_only = [r["score"] for r in scored_results]
            # stddev with 1 sample → undefined, treat as tight cluster (0.0)
            score_stddev = statistics.pstdev(scores_only) if len(scores_only) >= 2 else 0.0

            top1 = scored_results[0]
            top2 = scored_results[1] if len(scored_results) > 1 else None
            top3 = scored_results[2] if len(scored_results) > 2 else None
            top2_gap = top1["score"] - top2["score"] if top2 else 0.0
            scoring_phase = "single"

            logger.debug(
                f"[V8_SCORER] Clip {clip_idx}: stddev={score_stddev:.2f} "
                f"over {len(scored_results)} candidates"
            )

            def _build_ctx_for_sentence(sent: str) -> str:
                try:
                    s_idx = candidates_list.index(sent)
                    ctx_b = " ".join(candidates_list[max(0, s_idx - 2):s_idx])
                    ctx_a = " ".join(candidates_list[s_idx + 1:s_idx + 3])
                    return f"{ctx_b} ... {ctx_a}"
                except (ValueError, IndexError):
                    return ""

            # ── Step 4d: stddev-bucketed decision ──
            if score_stddev < 8.0 and top3 is not None:
                # TIGHT cluster: rescore top-3 with 1 extra sample each → mean
                resample_extra = 1
                needed_calls = 3 * resample_extra
                if llm_call_count + needed_calls > MAX_LLM_CALLS_PER_CLIP:
                    logger.warning(
                        f"[V8_SCORER] Clip {clip_idx}: LLM cap would exceed "
                        f"({llm_call_count}+{needed_calls}>{MAX_LLM_CALLS_PER_CLIP}); "
                        f"skip tight resample"
                    )
                else:
                    for cand in [top1, top2, top3]:
                        cand["scores"] = [cand["score"]]
                        ctx = _build_ctx_for_sentence(cand["sentence"])
                        new_result = _score_single_sentence(
                            sentence=cand["sentence"],
                            context=ctx, language=language,
                            model=model, timeout=timeout,
                        )
                        llm_call_count += 1
                        if new_result:
                            cand["scores"].append(_compute_composite_score(new_result))
                    top1["score"] = statistics.mean(top1["scores"])
                    top2["score"] = statistics.mean(top2["scores"])
                    top3["score"] = statistics.mean(top3["scores"])
                    scoring_phase = "resampled_tight"
            elif score_stddev < 15.0:
                # MODERATE: rescore top-1 (winner confirm) with 2 extra samples → mean
                resample_extra = 2
                needed_calls = resample_extra
                if llm_call_count + needed_calls > MAX_LLM_CALLS_PER_CLIP:
                    logger.warning(
                        f"[V8_SCORER] Clip {clip_idx}: LLM cap would exceed "
                        f"({llm_call_count}+{needed_calls}>{MAX_LLM_CALLS_PER_CLIP}); "
                        f"skip moderate resample"
                    )
                else:
                    top1["scores"] = [top1["score"]]
                    ctx = _build_ctx_for_sentence(top1["sentence"])
                    for _ in range(resample_extra):
                        new_result = _score_single_sentence(
                            sentence=top1["sentence"],
                            context=ctx, language=language,
                            model=model, timeout=timeout,
                        )
                        llm_call_count += 1
                        if new_result:
                            top1["scores"].append(_compute_composite_score(new_result))
                    top1["score"] = statistics.mean(top1["scores"])
                    scoring_phase = "resampled_moderate"
            else:
                # stddev >= 15: CLEAR winner, no resample
                scoring_phase = "clear_winner"

            # ── Post-resample: re-sort and re-evaluate top-2 gap ──
            scored_results.sort(key=lambda x: x["score"], reverse=True)
            top1 = scored_results[0]
            top2 = scored_results[1] if len(scored_results) > 1 else None
            top2_gap = top1["score"] - top2["score"] if top2 else 0.0

            if top2 and top2_gap >= ambiguity_threshold:
                # Decided — keep resampled_* phase tag, or stay "clear_winner" / "single"
                pass
            elif top2:
                scoring_phase = "too_close"
                too_close_candidates = [
                    {"sentence": top1["sentence"][:80], "score_v8": top1["score"]},
                    {"sentence": top2["sentence"][:80], "score_v8": top2["score"]},
                ]

            # Populate skipped_candidates for all non-winners
            for item in scored_results:
                info = item["candidate_info"]
                if item["sentence"] != top1["sentence"]:
                    info["was_selected"] = False
                    skipped_candidates.append(info)

            best_sentence = top1["sentence"]
            best_score = top1["score"]
            best_dimensions = top1["dimensions"]
            best_llm_response = top1["llm_result"]
        else:
            best_sentence = None
            best_score = -1.0
            best_dimensions = None
            best_llm_response = None

        # ── Step 7: Determine verdict ──
        if best_score < 0:
            logger.warning(f"[V8_SCORER] Clip {clip_idx}: all LLM scores failed, falling back to first sentence")
            # Fallback: use first non-filtered sentence
            best_sentence = candidates_list[0] if candidates_list else all_sentences[0]
            best_score = niche_thresholds["fallback"]
            best_dimensions = None
            best_llm_response = None

        # Verdict mapping (0-100 scale, thresholds from niche config with hardcoded fallback)
        if best_score >= niche_thresholds["strong"]:
            verdict = "strong"
            confidence = "high"
        elif best_score >= niche_thresholds["moderate"]:
            verdict = "moderate"
            confidence = "medium"
        elif best_score >= niche_thresholds["weak"]:
            verdict = "weak"
            confidence = "low"
        else:
            verdict = "reject"
            confidence = "low"

        # Extract signals from LLM response
        signals = []
        if best_llm_response and best_llm_response.get("best_as_hook") == "YES":
            signals.append("llm_recommended")
        if best_score >= 75:
            signals.append("strong_hook")
        if best_dimensions:
            if best_dimensions.get("curiosity_gap", 1) >= 4:
                signals.append("curiosity_gap")
            if best_dimensions.get("emotional_intensity", 1) >= 4:
                signals.append("emotional_intensity")
            if best_dimensions.get("pattern_interrupt", 1) >= 4:
                signals.append("pattern_interrupt")
            if best_dimensions.get("controversy_level", 1) >= 4:
                signals.append("controversial")
            if best_dimensions.get("narrative_opening", 1) >= 4:
                signals.append("story_opener")

        # Scale to 1-10 for backward compatibility with existing pipeline
        legacy_hook_score = round(best_score / 10.0, 1)

        logger.info(f"[V8_SCORER] Clip {clip_idx}: best=\"...{best_sentence[-40:] if best_sentence else 'NONE'}\" "
                    f"score={best_score}/100 verdict={verdict} lang={language}")

        return {
            "hook_score": legacy_hook_score,
            "hook_score_v8": best_score,
            "verdict": verdict,
            "signals": signals,
            "reason": best_llm_response.get("explanation", "") if best_llm_response else "heuristic_fallback",
            "confidence": confidence,
            "hook_text": best_sentence,
            "language": language,
            "dimensions": best_dimensions,
            "skipped_candidates": skipped_candidates,
        }

    except Exception as e:
        logger.warning(f"[V8_SCORER] Clip {clip_idx}: {type(e).__name__}: {str(e)[:80]}")
        return {**UNAVAILABLE_RESULT, "reason": str(e)[:50]}


# ──────────────────────────────────────────────────────────────────────
# Backward-compatible wrapper
# ──────────────────────────────────────────────────────────────────────

def score_hook_with_llm_v8(
    candidate: dict,
    clip_idx: int,
    niche: str,
    niche_smart_v2: dict | None,
    llm_config: dict,
) -> dict:
    """
    Drop-in replacement for existing score_hook_with_llm().
    Same signature, uses v8 window scanning internally.
    Returns same shape for backward compatibility.
    """
    return score_hook_window_scan(
        candidate=candidate,
        clip_idx=clip_idx,
        niche=niche,
        niche_smart_v2=niche_smart_v2,
        llm_config=llm_config,
    )

"""
Narrative Completeness Detector for BMAD v2.
Ensures clips end on complete thought boundaries, not mid-sentence.
"""
import re
import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Discourse markers that signal narrative start
NARRATIVE_START_MARKERS = [
    r"\bjadi\b.*\b(begini|gini|sebenarnya|intinya)\b",
    r"\boke\b.*\b(jadi|sekarang|kita mulai|mulai)\b",
    r"\b(nah|oke|ya)\b.*\b(sekarang|berarti|gini)\b",
    r"\bpertanyaannya\b",
    r"\bsebenarnya\b.*\b(begini|gini|kayak gini)\b",
    r"\bmisalnya\b.*\b(gini|begini|kayak gini)\b",
    r"\bcontohnya\b",
    r"\bgu[a-z]* (punya|ada|mau|pengen) (cerita|bahas|nanya|tanya)\b",
]

# Discourse markers that suggest narrative closure
NARRATIVE_END_MARKERS = [
    r"\bjadi\b.*\b(intinya|kesimpulannya|gitu|seperti itu)\b",
    r"\bintinya\b",
    r"\bkesimpulannya\b",
    r"\bgitu\b.*\b(aja|doang|sih|deh)\s*$",
    r"\bpokoknya\b.*\b(gitu|begitu)\b",
    r"\bya\b.*\b(seperti itu|begitu|gitu)\s*$",
    r"\boke\b\s*$",
    r"\boke\b.*\b(oke|sip|mantap)\s*$",
    r"\bgitu\b\s*$",
    r"\bsih\b\s*$",
    r"\bya\b\s*$",
]


def is_complete_sentence(text: str) -> bool:
    """Check if text ends with sentence-final punctuation or natural closure."""
    if not text:
        return False
    t = text.strip()
    # Ends with proper punctuation
    if t.endswith((".", "?", "!")):
        return True
    # Check for narrative end markers
    t_lower = t.lower()
    for pattern in NARRATIVE_END_MARKERS:
        if re.search(pattern, t_lower):
            return True
    return False


def find_narrative_start(chunks: List[Dict], anchor_idx: int) -> int:
    """
    Scan backwards from anchor to find most natural narrative start point.
    Returns the chunk index where a coherent narrative likely begins.
    """
    if not chunks or anchor_idx < 0:
        return 0

    # Look for narrative start markers in preceding chunks
    for i in range(anchor_idx, max(0, anchor_idx - 8), -1):
        text = chunks[i].get("text", "").lower()
        for pattern in NARRATIVE_START_MARKERS:
            if re.search(pattern, text):
                return i

    # Fallback: find sentence that starts with capital-like content
    # (not connectors like "dan", "jadi", "karena")
    connectors = {"dan", "atau", "tapi", "karena", "jadi", "kalau", "kalo",
                  "yang", "juga", "trus", "terus", "nah", "itu", "dia"}
    for i in range(anchor_idx, max(0, anchor_idx - 6), -1):
        text = chunks[i].get("text", "").strip()
        first_word = text.split()[0].lower().rstrip(",.!?") if text.split() else ""
        if first_word and first_word not in connectors:
            return i

    return max(0, anchor_idx - 3)


def find_narrative_end(chunks: List[Dict], start_idx: int, anchor_idx: int) -> int:
    """
    Scan forward from anchor to find most natural narrative end point.
    Returns the chunk index where the complete thought ends.
    Prioritizes: sentence-final punctuation > narrative end markers > long pause.
    """
    if not chunks or anchor_idx >= len(chunks):
        return len(chunks) - 1

    best_end = min(len(chunks) - 1, anchor_idx + 4)  # minimum 4 chunks after
    max_search = min(len(chunks) - 1, anchor_idx + 15)  # max 15 chunks

    # Pass 1: look for sentence-final punctuation (strongest signal)
    for i in range(anchor_idx + 1, max_search + 1):
        text = chunks[i].get("text", "").strip()
        if not text:
            continue
        if text.endswith((".", "?", "!")):
            best_end = i
            # Continue scanning - there might be another sentence after
            continue

    # Pass 2: look for narrative end markers + sentence boundary
    for i in range(best_end, max_search + 1):
        text = chunks[i].get("text", "").strip()
        if not text:
            continue
        text_lower = text.lower()
        for pattern in NARRATIVE_END_MARKERS:
            if re.search(pattern, text_lower):
                best_end = i
                break

    # Pass 3: don't end on connector words
    connectors = {"dan", "atau", "tapi", "karena", "jadi", "kalau", "kalo",
                  "yang", "juga", "trus", "terus", "sehingga", "padahal"}
    for _ in range(3):  # try up to 3 times to avoid connector ending
        last_text = chunks[best_end].get("text", "").strip()
        last_word = last_text.split()[-1].lower().rstrip(",.!?") if last_text.split() else ""
        if last_word in connectors and best_end < max_search:
            best_end += 1
        else:
            break

    return min(best_end, max_search)


def validate_clip_boundaries(
    transcript_text: str,
    start_time: float,
    end_time: float,
    chunks: List[Dict],
) -> Dict:
    """
    Post-validation: ensure clip boundaries are at sentence-level.
    Returns dict with: is_valid, reason, adjusted_start, adjusted_end
    """
    result = {
        "is_valid": True,
        "reason": "",
        "adjusted_start": start_time,
        "adjusted_end": end_time,
        "completeness_score": 1.0,
    }

    if not chunks:
        return result

    # Find chunk indices closest to start/end
    start_chunk_idx = None
    end_chunk_idx = None
    min_start_dist = float("inf")
    min_end_dist = float("inf")

    for i, c in enumerate(chunks):
        dist_start = abs(c["start"] - start_time)
        dist_end = abs(c["end"] - end_time)
        if dist_start < min_start_dist:
            min_start_dist = dist_start
            start_chunk_idx = i
        if dist_end < min_end_dist:
            min_end_dist = dist_end
            end_chunk_idx = i

    # Check end completeness
    if end_chunk_idx is not None:
        end_text = chunks[end_chunk_idx].get("text", "").strip()
        if not is_complete_sentence(end_text):
            result["completeness_score"] -= 0.3
            result["reason"] = "End chunk is not a complete sentence"

    # Check if start is mid-word (shouldn't happen with chunk boundaries but safety)
    if start_chunk_idx is not None:
        start_text = chunks[start_chunk_idx].get("text", "").strip()
        connectors = {"dan", "atau", "tapi", "karena", "jadi", "kalau", "kalo",
                      "yang", "juga", "trus", "terus"}
        first_word = start_text.split()[0].lower().rstrip(",.!?") if start_text.split() else ""
        if first_word in connectors and start_chunk_idx > 0:
            result["completeness_score"] -= 0.1
            if not result["reason"]:
                result["reason"] = "Starts with connector word"

    result["is_valid"] = result["completeness_score"] >= 0.5
    if not result["is_valid"] and not result["reason"]:
        result["reason"] = "Completeness score too low"

    return result

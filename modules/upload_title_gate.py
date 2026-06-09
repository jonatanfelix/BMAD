import re
from typing import Any

from modules.hook_validator import evaluate_packaging_seed


_WEAK_CONTEXT_PREFIXES = (
    r"^\s*misalnya\b",
    r"^\s*maka\b",
    r"^\s*lalu\b",
    r"^\s*jadi\b",
    r"^\s*tapi\b",
    r"^\s*karena\b",
    r"^\s*nah\b",
    r"^\s*bahasa\b",
)

_WEAK_TAIL_PATTERNS = (
    r"dan\s+sebagainya\b",
    r"dan\s+seterusnya\b",
)

_STRONG_SIGNAL_PATTERNS = (
    r"\?",
    r"\bkenapa\b",
    r"\bcara\b",
    r"\brahasia\b",
    r"\btrik\b",
    r"\befek\b",
    r"\bbitcoin\b",
    r"\bcuan\b",
    r"\bmanfaat\b",
    r"\bvs\b",
    r"\bawas\b",
    r"\bwaspada\b",
    r"\baman\b",
    r"\brugi\b",
    r"\bsalah\b",
    r"\bhindari\b",
    r"\d+",
)

_TECHNICAL_FINANCE_PATTERNS = (
    r"\bbris\b",
    r"\bbnga\b",
    r"\bbdmn\b",
    r"\bbri\b",
    r"\bihsg\b",
)


def evaluate_title_for_upload(
    title: str,
    config: dict | None = None,
    source_title: str = "",
    transcript_text: str = "",
) -> tuple[bool, list[str], dict[str, Any]]:
    text = " ".join(str(title or "").replace("\n", " ").split()).strip()
    lower = text.lower()
    reasons: list[str] = []
    weakness_score = 0

    if not text:
        reasons.append("TITLE_EMPTY")
        weakness_score += 3

    if any(re.search(p, lower, flags=re.IGNORECASE) for p in _WEAK_CONTEXT_PREFIXES):
        reasons.append("TITLE_CONTEXT_PREFIX")
        weakness_score += 2

    if any(re.search(p, lower, flags=re.IGNORECASE) for p in _WEAK_TAIL_PATTERNS):
        reasons.append("TITLE_VAGUE_TAIL")
        weakness_score += 1

    has_strong_signal = any(re.search(p, text, flags=re.IGNORECASE) for p in _STRONG_SIGNAL_PATTERNS)
    if not has_strong_signal and text[:1].islower():
        reasons.append("TITLE_LOW_SIGNAL_FRAGMENT")
        weakness_score += 1

    packaging = evaluate_packaging_seed(
        text,
        source_title=source_title,
        candidate_title=text,
        transcript_text=transcript_text,
    )
    if packaging.get("low_quality"):
        reasons.append("TITLE_LOW_QUALITY_SEED")
        weakness_score += 1
    if packaging.get("contextless"):
        reasons.append("TITLE_CONTEXTLESS")
        weakness_score += 1

    technical_hits = sum(1 for p in _TECHNICAL_FINANCE_PATTERNS if re.search(p, lower, flags=re.IGNORECASE))
    if technical_hits >= 2:
        reasons.append("TITLE_TOO_TECHNICAL")
        weakness_score += 2

    ok = weakness_score < 2
    metrics = {
        "normalized_title": text,
        "weakness_score": weakness_score,
        "has_strong_signal": has_strong_signal,
        "length": len(text),
        "openclaw_seed_ok": bool(packaging.get("ok")),
        "openclaw_low_quality": bool(packaging.get("low_quality")),
        "openclaw_contextless": bool(packaging.get("contextless")),
    }
    return ok, reasons, metrics

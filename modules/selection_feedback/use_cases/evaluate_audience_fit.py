from __future__ import annotations

import re
from dataclasses import dataclass

from modules.selection_feedback.domain.value_objects.audience_fit_score import AudienceFitScore


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


@dataclass(frozen=True)
class EvaluateAudienceFitInput:
    source_title: str
    candidate_title: str
    transcript_excerpt: str
    niche: str = "auto"
    hook_text: str = ""


class EvaluateAudienceFitUseCase:
    _INSIDE_JOKE_PATTERNS = (
        r"\bketawa\b",
        r"\bcuma mereka yang ngerti\b",
        r"\byang hadir\b",
        r"\bdi ruangan\b",
        r"\bmaksudnya\b",
        r"\binternal\b",
        r"\borang dalam\b",
        r"\binside joke\b",
    )
    _CALLBACK_PATTERNS = (
        r"\byang tadi\b",
        r"\btadi\b",
        r"\bitu\b",
        r"\bbegitu\b",
        r"\bgitu\b",
        r"\bdia\b",
        r"\bmereka\b",
    )
    _CLEAR_PAYOFF_PATTERNS = (
        r"\bpenipuan\b",
        r"\bai\b",
        r"\btelepon\b",
        r"\botp\b",
        r"\brekening\b",
        r"\bnguras\b",
        r"\bbisa habis\b",
        r"\bkorban\b",
        r"\bhitungan menit\b",
        r"\bawas\b",
        r"\bbahaya\b",
        r"\brugi\b",
        r"\bjangan\b",
        r"\bkenapa\b",
    )
    _TECHNICAL_PATTERNS = (
        r"\bihsg\b",
        r"\broa\b",
        r"\bwaterfall\b",
        r"\bagreement\b",
        r"\bmodul\b",
        r"\bpowerpoint\b",
        r"\boperasional\b",
    )
    _HUMOR_PATTERNS = (
        r"\bketawa\b",
        r"\bngakak\b",
        r"\blucu\b",
        r"\bpunchline\b",
        r"\bjokes\b",
    )

    def execute(self, inp: EvaluateAudienceFitInput) -> AudienceFitScore:
        transcript = _clean_text(inp.transcript_excerpt)
        candidate = _clean_text(inp.candidate_title)
        source = _clean_text(inp.source_title)
        hook = _clean_text(inp.hook_text)
        full_text = _clean_text(" ".join([candidate, transcript, hook]))
        lower = full_text.lower()
        reasons: list[str] = []

        callback_hits = sum(1 for p in self._CALLBACK_PATTERNS if re.search(p, lower))
        inside_hits = sum(1 for p in self._INSIDE_JOKE_PATTERNS if re.search(p, lower))
        payoff_hits = sum(1 for p in self._CLEAR_PAYOFF_PATTERNS if re.search(p, lower))
        technical_hits = sum(1 for p in self._TECHNICAL_PATTERNS if re.search(p, lower))
        humor_hits = sum(1 for p in self._HUMOR_PATTERNS if re.search(p, lower))

        low_context_risk = 0.15
        if callback_hits:
            low_context_risk += min(0.45, callback_hits * 0.14)
            reasons.append("conversation_callback")
        if re.search(r"\bcuma mereka yang ngerti\b|\byang tadi\b", lower):
            low_context_risk += 0.25
        if re.search(r"\bdia\b|\bmereka\b", lower) and payoff_hits == 0:
            low_context_risk += 0.12
        if payoff_hits >= 2:
            low_context_risk -= 0.18
        low_context_risk = _clamp01(low_context_risk)

        inside_joke_risk = 0.1
        if inside_hits:
            inside_joke_risk += min(0.55, inside_hits * 0.2)
            reasons.append("inside_joke_context")
        if callback_hits >= 2 and inside_hits:
            inside_joke_risk += 0.15
        if source and any(term in source.lower() for term in ["podcast", "meeting", "internal"]) and inside_hits:
            inside_joke_risk += 0.05
        if payoff_hits >= 2:
            inside_joke_risk -= 0.1
        inside_joke_risk = _clamp01(inside_joke_risk)

        broad_audience_score = 0.35
        if payoff_hits >= 2:
            broad_audience_score += 0.35
            reasons.append("clear_public_payoff")
        if re.search(r"\brekening\b|\botp\b|\buang\b|\btelepon\b|\bkorban\b", lower):
            broad_audience_score += 0.15
            reasons.append("everyday_stakes")
        if re.search(r"\bkenapa\b|\bjangan\b|\bawas\b|\bbahaya\b|\brugi\b", lower):
            broad_audience_score += 0.1
        if technical_hits >= 2:
            broad_audience_score -= 0.15
            reasons.append("technical_context")
        broad_audience_score -= min(0.2, low_context_risk * 0.2)
        broad_audience_score -= min(0.2, inside_joke_risk * 0.2)
        broad_audience_score = _clamp01(broad_audience_score)

        humor_score = 0.0
        niche = str(inp.niche or "auto").strip().lower()
        if niche in {"comedy", "storytelling", "interview", "podcast", "auto"} and humor_hits:
            humor_score = _clamp01(0.2 + (humor_hits * 0.18))
            reasons.append("social_humor_signal")

        reasons = list(dict.fromkeys(reasons))
        return AudienceFitScore(
            broad_audience_score=round(broad_audience_score, 3),
            low_context_risk=round(low_context_risk, 3),
            inside_joke_risk=round(inside_joke_risk, 3),
            humor_score=round(humor_score, 3),
            reasons=reasons,
        )

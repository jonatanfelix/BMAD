from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AudienceFitScore:
    broad_audience_score: float
    low_context_risk: float
    inside_joke_risk: float
    humor_score: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def blocked(self, low_context_threshold: float, inside_joke_threshold: float) -> bool:
        return (
            float(self.low_context_risk) >= float(low_context_threshold)
            or float(self.inside_joke_risk) >= float(inside_joke_threshold)
        )

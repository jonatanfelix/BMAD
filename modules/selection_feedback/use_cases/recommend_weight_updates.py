from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RecommendWeightUpdatesInput:
    scope: str
    sample_size: int
    signal_deltas: dict[str, float] = field(default_factory=dict)
    min_sample_size: int = 10
    max_abs_delta: float = 0.03


class RecommendWeightUpdatesUseCase:
    def __init__(self, feedback_repo):
        self._feedback_repo = feedback_repo

    def execute(self, inp: RecommendWeightUpdatesInput) -> list[dict]:
        if int(inp.sample_size) < int(inp.min_sample_size):
            return []

        recommendations: list[dict] = []
        for dimension, raw_delta in sorted((inp.signal_deltas or {}).items()):
            delta_value = float(raw_delta or 0.0)
            if abs(delta_value) < 0.1:
                continue

            direction = "increase" if delta_value > 0 else "decrease"
            bounded_delta = min(float(inp.max_abs_delta), max(0.01, abs(delta_value) * 0.1))
            reason = f"signal_delta={delta_value:.3f}; sample_size={int(inp.sample_size)}"

            recommendation = self._feedback_repo.record_selection_weight_recommendation(
                scope=str(inp.scope),
                dimension=str(dimension),
                direction=direction,
                delta=round(bounded_delta, 3),
                reason=reason,
                sample_size=int(inp.sample_size),
            )
            recommendations.append(recommendation)

        return recommendations

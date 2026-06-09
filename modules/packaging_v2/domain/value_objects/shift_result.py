from __future__ import annotations
from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class ShiftResult:
    """
    Immutable output of the Start-Point Optimizer stage.
    All validation is enforced at construction via __post_init__.
    """

    chosen: bool                   # True = LLM recommends shifting start
    adjusted_start_time: float     # New start timestamp (seconds)
    delta_sec: float               # adjusted_start_time - original_start (>= 0)
    first_0_7s_text: str           # Text of first ~0.7s after new start
    first_3s_proposition: str      # Core claim/hook in first 3s
    confidence: float              # 0.0–1.0
    reasons: List[str]             # Why shift was chosen
    red_flags: List[str]           # Reasons NOT to shift (may be empty)
    schema_version: str = "start_optimizer.v1"

    def __post_init__(self):
        if not (0.0 <= self.delta_sec <= 10.0):
            raise ValueError(
                f"ShiftResult.delta_sec {self.delta_sec} out of range [0.0, 10.0]"
            )
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(
                f"ShiftResult.confidence {self.confidence} out of range [0.0, 1.0]"
            )
        if not self.chosen and self.delta_sec != 0.0:
            raise ValueError(
                f"chosen=False but delta_sec={self.delta_sec} (must be 0.0)"
            )
        if self.adjusted_start_time < 0:
            raise ValueError(
                f"adjusted_start_time must be >= 0, got {self.adjusted_start_time}"
            )

    @classmethod
    def no_shift(cls, original_start: float) -> "ShiftResult":
        """Convenience: return a 'do not shift' result."""
        return cls(
            chosen=False,
            adjusted_start_time=original_start,
            delta_sec=0.0,
            first_0_7s_text="",
            first_3s_proposition="",
            confidence=1.0,
            reasons=["No shift recommended"],
            red_flags=[],
        )

    @classmethod
    def from_dict(cls, d: dict) -> "ShiftResult":
        """Construct from validated LLM response dict."""
        return cls(
            chosen=bool(d["chosen"]),
            adjusted_start_time=float(d["adjusted_start_time"]),
            delta_sec=float(d["delta_sec"]),
            first_0_7s_text=str(d.get("first_0_7s_text", "")),
            first_3s_proposition=str(d.get("first_3s_proposition", "")),
            confidence=float(d.get("confidence", 0.5)),
            reasons=list(d.get("reasons", [])),
            red_flags=list(d.get("red_flags_if_any", d.get("red_flags", []))),
            schema_version=str(d.get("schema_version", "start_optimizer.v1")),
        )

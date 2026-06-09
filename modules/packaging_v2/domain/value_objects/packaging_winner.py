from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional

SCORE_DIMENSIONS = (
    "hook_strength",
    "specificity",
    "curiosity_gap",
    "scroll_stop_power",
    "keyword_alignment",
    "caption_cta",
    "spoken_line_match",
)


@dataclass(frozen=True)
class PackagingWinner:
    """
    The selected best variant after grading.
    Contains the full ranked list + fix suggestions for top 3.
    """

    variant_id: int
    overlay_headline: str
    first_spoken_line: str
    caption: str
    total_score: float
    scores: Dict[str, float]            # 7-dimension breakdown
    audit_reason: str
    ranked_ids: tuple                   # all variant_ids in rank order (rank 1 first)
    fix_suggestion_top3: tuple          # tuple of dicts
    schema_version: str = "packaging_grader.v1"

    def __post_init__(self):
        if not (1.0 <= self.total_score <= 10.0):
            raise ValueError(
                f"total_score {self.total_score} out of range [1.0, 10.0]"
            )
        for dim in SCORE_DIMENSIONS:
            score = self.scores.get(dim)
            if score is None:
                raise ValueError(f"Missing score dimension: '{dim}'")
            if not (1.0 <= float(score) <= 10.0):
                raise ValueError(
                    f"Score for '{dim}' ({score}) out of range [1.0, 10.0]"
                )
        # Verify total_score is approximately the mean of the 7 dimensions
        computed = sum(float(self.scores[d]) for d in SCORE_DIMENSIONS) / len(SCORE_DIMENSIONS)
        if abs(computed - self.total_score) > 0.15:
            raise ValueError(
                f"total_score {self.total_score} doesn't match computed mean {computed:.3f}"
            )

    @classmethod
    def from_grader_dict(cls, grader_output: dict) -> "PackagingWinner":
        """
        Construct from validated grader LLM output dict.
        grader_output must have: ranked[], winner{}, fix_suggestion_top3[]
        """
        ranked = grader_output["ranked"]
        winner_raw = grader_output["winner"]

        # Find winner's full score entry
        winner_rank_entry = next(
            (r for r in ranked if r["variant_id"] == winner_raw["variant_id"]),
            ranked[0]
        )

        scores = {d: float(winner_rank_entry["scores"][d]) for d in SCORE_DIMENSIONS}
        ranked_ids = tuple(r["variant_id"] for r in ranked)
        fix_top3 = tuple(
            {
                "variant_id": f["variant_id"],
                "weakest_dimension": f["weakest_dimension"],
                "current_score": float(f.get("current_score", 0.0)),
                "fix": str(f.get("fix", "")),
            }
            for f in grader_output.get("fix_suggestion_top3", [])
        )

        return cls(
            variant_id=int(winner_raw["variant_id"]),
            overlay_headline=str(winner_raw["overlay_headline"]),
            first_spoken_line=str(winner_raw["first_spoken_line"]),
            caption=str(winner_raw["caption"]),
            total_score=float(winner_rank_entry["total_score"]),
            scores=scores,
            audit_reason=str(winner_rank_entry.get("audit_reason", "")),
            ranked_ids=ranked_ids,
            fix_suggestion_top3=fix_top3,
        )

    def as_dict(self) -> dict:
        return {
            "variant_id": self.variant_id,
            "overlay_headline": self.overlay_headline,
            "first_spoken_line": self.first_spoken_line,
            "caption": self.caption,
            "total_score": self.total_score,
            "scores": dict(self.scores),
            "audit_reason": self.audit_reason,
            "ranked_ids": list(self.ranked_ids),
            "fix_suggestion_top3": [dict(f) for f in self.fix_suggestion_top3],
            "schema_version": self.schema_version,
        }

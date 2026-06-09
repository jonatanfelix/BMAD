from __future__ import annotations
from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Candidate:
    """
    Immutable representation of a ranked clip candidate.
    Constructed from moment dicts in ranked_moments list — never mutated in-place.
    """

    start: float
    end: float
    text: str
    duration: float
    chunk_ids: Tuple[str, ...]  # frozen: tuples are hashable

    def __post_init__(self):
        if self.start < 0:
            raise ValueError(f"Candidate.start must be >= 0, got {self.start}")
        if self.end <= self.start:
            raise ValueError(
                f"Candidate.end ({self.end}) must be > start ({self.start})"
            )
        if self.duration <= 0:
            raise ValueError(f"Candidate.duration must be > 0, got {self.duration}")

    @classmethod
    def from_moment(cls, moment: dict) -> "Candidate":
        """Build from a ranked_moments dict entry."""
        start = float(moment.get("final_start") or moment.get("start", 0.0))
        end   = float(moment.get("final_end")   or moment.get("end",   start + 60.0))
        text  = str(moment.get("text") or moment.get("transcript_text", ""))
        duration = end - start
        chunk_ids = tuple(str(c) for c in (moment.get("chunk_ids") or []))
        return cls(start=start, end=end, text=text, duration=duration, chunk_ids=chunk_ids)

    @property
    def first_10s_text(self) -> str:
        """Rough approximation of first ~10s text (words-per-second heuristic)."""
        words = self.text.split()
        words_per_sec = len(words) / max(self.duration, 1.0)
        first_10s_words = int(words_per_sec * 10)
        return " ".join(words[:max(first_10s_words, 30)])

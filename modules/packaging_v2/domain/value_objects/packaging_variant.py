from __future__ import annotations
from dataclasses import dataclass
from typing import List

VALID_HOOK_TYPES = frozenset([
    "question", "stat", "contrast", "claim",
    "revelation", "urgency", "social_proof", "curiosity_gap",
])


@dataclass(frozen=True)
class PackagingVariant:
    """
    One packaging variant produced by the Packaging Generator.
    All string length constraints are validated at construction.
    """

    variant_id: int
    hook_type: str
    overlay_headline: str       # max 60 chars
    first_spoken_line: str      # max 120 chars
    caption: str                # max 150 chars
    keyword_anchors: tuple      # subset of KeywordResult.keyword_anchors
    why_it_works: str
    schema_version: str = "packaging_generator.v1"

    def __post_init__(self):
        if self.hook_type not in VALID_HOOK_TYPES:
            raise ValueError(
                f"hook_type '{self.hook_type}' not in {VALID_HOOK_TYPES}"
            )
        if len(self.overlay_headline) > 60:
            raise ValueError(
                f"overlay_headline exceeds 60 chars ({len(self.overlay_headline)})"
            )
        if len(self.first_spoken_line) > 120:
            raise ValueError(
                f"first_spoken_line exceeds 120 chars ({len(self.first_spoken_line)})"
            )
        if len(self.caption) > 150:
            raise ValueError(
                f"caption exceeds 150 chars ({len(self.caption)})"
            )

    @classmethod
    def from_dict(cls, d: dict) -> "PackagingVariant":
        return cls(
            variant_id=int(d["variant_id"]),
            hook_type=str(d["hook_type"]),
            overlay_headline=str(d["overlay_headline"]),
            first_spoken_line=str(d["first_spoken_line"]),
            caption=str(d["caption"]),
            keyword_anchors=tuple(str(a) for a in d.get("keyword_anchors", [])),
            why_it_works=str(d.get("why_it_works", "")),
            schema_version=str(d.get("schema_version", "packaging_generator.v1")),
        )

    def as_dict(self) -> dict:
        return {
            "variant_id": self.variant_id,
            "hook_type": self.hook_type,
            "overlay_headline": self.overlay_headline,
            "first_spoken_line": self.first_spoken_line,
            "caption": self.caption,
            "keyword_anchors": list(self.keyword_anchors),
            "why_it_works": self.why_it_works,
        }

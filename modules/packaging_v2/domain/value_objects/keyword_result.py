from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List
import re


_SNAKE_RE = re.compile(r'^[a-z][a-z0-9_]*$')


@dataclass(frozen=True)
class KeywordResult:
    """
    Immutable output of the Keyword Anchor Extractor stage.
    """

    keyword_anchors: tuple          # tuple of str, 3–6 items
    keyword_support: Dict[str, str] # {anchor: explanation}
    angle_tags: tuple               # tuple of snake_case str, 2–4 items
    schema_version: str = "keyword_anchor.v1"

    def __post_init__(self):
        anchors = list(self.keyword_anchors)
        if not (3 <= len(anchors) <= 6):
            raise ValueError(
                f"keyword_anchors must have 3–6 items, got {len(anchors)}"
            )
        for a in anchors:
            if len(a) > 40:
                raise ValueError(f"keyword_anchor '{a}' exceeds 40 chars")
        for a in anchors:
            if a not in self.keyword_support:
                raise ValueError(
                    f"keyword_anchor '{a}' missing from keyword_support"
                )
        tags = list(self.angle_tags)
        if not (2 <= len(tags) <= 4):
            raise ValueError(
                f"angle_tags must have 2–4 items, got {len(tags)}"
            )
        for t in tags:
            if not _SNAKE_RE.match(t):
                raise ValueError(
                    f"angle_tag '{t}' must be snake_case (^[a-z][a-z0-9_]*$)"
                )

    @classmethod
    def from_dict(cls, d: dict) -> "KeywordResult":
        anchors = tuple(str(a) for a in d["keyword_anchors"])
        support = {str(k): str(v) for k, v in d["keyword_support"].items()}
        tags    = tuple(str(t) for t in d["angle_tags"])
        return cls(
            keyword_anchors=anchors,
            keyword_support=support,
            angle_tags=tags,
            schema_version=str(d.get("schema_version", "keyword_anchor.v1")),
        )

    @property
    def anchors_list(self) -> List[str]:
        return list(self.keyword_anchors)

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any


@dataclass(frozen=True)
class PackagingV2Settings:
    """
    Typed, immutable view of settings.smart_v2.packaging_v2 config block.
    Single source of truth — no scattered .get() chains outside this class.
    """

    enabled: bool = False
    shadow_mode: bool = True
    strict_json_required: bool = True
    fail_open: bool = True
    canary_percent: int = 0

    # Start-Point Optimizer
    start_optimizer_enabled: bool = False
    start_optimizer_apply: bool = False
    max_shift_sec: float = 4.0

    # Keyword Extractor
    keyword_extractor_enabled: bool = False

    # Packaging Generator
    generator_enabled: bool = False
    variant_count: int = 8

    # Packaging Grader
    grader_enabled: bool = False
    grader_apply_winner: bool = False

    # Downstream
    apply_to_subtitle_hint: bool = False
    apply_to_upload_metadata: bool = False

    # LLM config
    llm_provider: str = "gemini_cli"          # "gemini_cli" | "openclaw_glm"
    llm_model: str = "gemini-2.5-flash"
    llm_timeout_sec: int = 60
    llm_max_retries: int = 2

    def __post_init__(self):
        if not (0.0 < self.max_shift_sec <= 10.0):
            raise ValueError(f"max_shift_sec must be in (0, 10], got {self.max_shift_sec}")
        if not (1 <= self.variant_count <= 20):
            raise ValueError(f"variant_count must be 1-20, got {self.variant_count}")
        if not (0 <= self.canary_percent <= 100):
            raise ValueError(f"canary_percent must be 0-100, got {self.canary_percent}")

    @classmethod
    def from_config(cls, config: Dict[str, Any]) -> "PackagingV2Settings":
        """
        Extract settings from the full app_config dict.
        All defaults are defined here — never scattered in caller code.
        """
        pv2: Dict[str, Any] = (
            config.get("settings", {})
                  .get("smart_v2", {})
                  .get("packaging_v2", {})
        )
        opt = pv2.get("start_optimizer", {})
        kw  = pv2.get("keyword_extractor", {})
        gen = pv2.get("generator", {})
        grd = pv2.get("grader", {})
        llm = pv2.get("llm", {})

        return cls(
            enabled                  = bool(pv2.get("enabled", False)),
            shadow_mode              = bool(pv2.get("shadow_mode", True)),
            strict_json_required     = bool(pv2.get("strict_json_required", True)),
            fail_open                = bool(pv2.get("fail_open", True)),
            canary_percent           = int(pv2.get("canary_percent", 0)),
            start_optimizer_enabled  = bool(opt.get("enabled", False)),
            start_optimizer_apply    = bool(opt.get("apply", False)),
            max_shift_sec            = float(opt.get("max_shift_sec", 4.0)),
            keyword_extractor_enabled= bool(kw.get("enabled", False)),
            generator_enabled        = bool(gen.get("enabled", False)),
            variant_count            = int(gen.get("variant_count", 8)),
            grader_enabled           = bool(grd.get("enabled", False)),
            grader_apply_winner      = bool(grd.get("apply_winner", False)),
            apply_to_subtitle_hint   = bool(pv2.get("apply_to_subtitle_hint", False)),
            apply_to_upload_metadata = bool(pv2.get("apply_to_upload_metadata", False)),
            llm_provider             = str(llm.get("provider", "gemini_cli")),
            llm_model                = str(llm.get("model", "gemini-2.5-flash")),
            llm_timeout_sec          = int(llm.get("timeout_sec", 60)),
            llm_max_retries          = int(llm.get("max_retries", 2)),
        )

    @property
    def any_stage_enabled(self) -> bool:
        return (
            self.enabled and (
                self.start_optimizer_enabled
                or self.keyword_extractor_enabled
                or self.generator_enabled
                or self.grader_enabled
            )
        )

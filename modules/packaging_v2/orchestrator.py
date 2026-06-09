"""
PackagingV2Orchestrator — entry point for runner.py.

Wires all use cases and adapters together. Instantiated ONCE per job in runner.py.
Exposes two public methods matching the two insertion points:

  1. optimize_start_points(ranked_moments, allowed_cuts, job_id)
     → Called BEFORE generate_multi_clips()
     → Optionally mutates start times in ranked_moments

  2. process_clip(clip_data, transcript_path, clip_idx, job_id, niche)
     → Called per-clip, AFTER transcript ready, BEFORE SubtitleGenerator
     → Returns PackagingWinner | None
"""

from __future__ import annotations
import json
import logging
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from .domain.value_objects.settings import PackagingV2Settings
from .domain.value_objects.candidate import Candidate
from .domain.value_objects.packaging_winner import PackagingWinner
from .adapters.json_validator import JsonSchemaValidator
from .adapters.file_artifact_adapter import FileArtifactAdapter
from .adapters.state_manager_adapter import StateManagerAdapter
from .use_cases.start_point_optimizer import (
    StartPointOptimizerUseCase, StartPointInput,
)
from .use_cases.keyword_extractor import (
    KeywordAnchorExtractorUseCase, KeywordInput,
)
from .use_cases.packaging_generator import (
    PackagingGeneratorUseCase, PackagingGeneratorInput,
)
from .use_cases.packaging_grader import (
    PackagingGraderUseCase, PackagingGraderInput,
)

logger = logging.getLogger(__name__)


class PackagingV2Orchestrator:
    """
    Dependency-injection wiring hub for packaging_v2.

    Args:
        config:    full app_config dict (as loaded by runner.py)
        job_dir:   Path to D:/BMAD/runtime/jobs/<job_id>/
        state_mgr: existing StateManager instance from runner.py
    """

    def __init__(self, config: Dict[str, Any], job_dir: Path, state_mgr: Any):
        self.settings = PackagingV2Settings.from_config(config)
        self._job_dir = Path(job_dir)

        # Adapters
        self._validator = JsonSchemaValidator()
        self._artifacts = FileArtifactAdapter(self._job_dir)
        self._state     = StateManagerAdapter(state_mgr)
        self._llm       = self._build_llm(config)

        # Use Cases
        self._start_opt  = StartPointOptimizerUseCase(
            self._llm, self._validator, self._artifacts, self._state, self.settings
        )
        self._keyword    = KeywordAnchorExtractorUseCase(
            self._llm, self._validator, self._artifacts, self._state, self.settings
        )
        self._generator  = PackagingGeneratorUseCase(
            self._llm, self._validator, self._artifacts, self._state, self.settings
        )
        self._grader     = PackagingGraderUseCase(
            self._llm, self._validator, self._artifacts, self._state, self.settings
        )

        if self.settings.any_stage_enabled:
            mode = "shadow" if self.settings.shadow_mode else "active"
            logger.info(
                f"[packaging_v2] Orchestrator ready — mode={mode}, "
                f"provider={self.settings.llm_provider}"
            )

    # -----------------------------------------------------------------------
    # Insertion Point 1: before generate_multi_clips()
    # -----------------------------------------------------------------------

    def optimize_start_points(
        self,
        ranked_moments: List[Dict[str, Any]],
        allowed_cuts: List[float],
        job_id: str,
    ) -> List[Dict[str, Any]]:
        """
        Run the Start-Point Optimizer on all ranked_moments.

        In shadow mode: saves artifacts only, returns original list unchanged.
        In active + apply mode: returns list with adjusted final_start values.

        Args:
            ranked_moments: list of moment dicts from smart_pipeline_v2 / reranker
            allowed_cuts:   list of valid cut timestamps (from gemini_reranker state)
            job_id:         job identifier

        Returns:
            ranked_moments (possibly with adjusted start times)
        """
        if not self.settings.start_optimizer_enabled:
            return ranked_moments

        logger.info(
            f"[packaging_v2] Start-Point Optimizer: {len(ranked_moments)} moments, "
            f"allowed_cuts={len(allowed_cuts)}"
        )

        for idx, moment in enumerate(ranked_moments):
            try:
                candidate = Candidate.from_moment(moment)
                inp = StartPointInput(
                    candidate=candidate,
                    allowed_cuts=sorted(allowed_cuts),
                    moment_idx=idx,
                    job_id=job_id,
                )
                out = self._start_opt.execute(inp)

                # Apply shift only if active mode + apply flag + result is valid
                if out.applied and out.result and out.result.chosen:
                    original_start = moment.get("final_start") or moment.get("start")
                    new_start = out.result.adjusted_start_time
                    # Safety guard: new start must be before end
                    end = float(moment.get("final_end") or moment.get("end", 0))
                    if new_start < end and (new_start - (original_start or 0)) <= self.settings.max_shift_sec:
                        moment = dict(moment)  # copy to avoid mutating original
                        moment["final_start"] = new_start
                        if "start" in moment:
                            moment["start"] = new_start
                        ranked_moments[idx] = moment
                        logger.info(
                            f"[packaging_v2] Moment {idx}: start shifted "
                            f"{original_start:.2f}s → {new_start:.2f}s"
                        )

            except Exception as exc:
                # fail_open: log and continue
                logger.warning(
                    f"[packaging_v2] Start-opt moment {idx} exception: {exc}"
                )

        # Save summary artifact
        try:
            summary_path = self._job_dir / "start_point_optimizer_summary.json"
            summary_path.write_text(
                json.dumps({
                    "total_moments": len(ranked_moments),
                    "allowed_cuts_count": len(allowed_cuts),
                    "mode": "shadow" if self.settings.shadow_mode else "active",
                    "apply": self.settings.start_optimizer_apply,
                }, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

        return ranked_moments

    # -----------------------------------------------------------------------
    # Insertion Point 2: per-clip, before SubtitleGenerator
    # -----------------------------------------------------------------------

    def process_clip(
        self,
        clip_data: Dict[str, Any],
        transcript_path: Path,
        clip_idx: int,
        job_id: str,
        niche: str = "auto",
    ) -> Optional[PackagingWinner]:
        """
        Run keyword extraction → packaging generation → grading for one clip.

        In shadow mode: computes and saves artifacts but does NOT modify
        clip_data — caller must check winner and apply manually based on flags.

        In active mode: returns winner for caller to apply.

        Args:
            clip_data:        {'clip_idx': N, 'clipped_path': str, 'moment': {...}}
            transcript_path:  Path to transcript_{clip_idx}.json
            clip_idx:         clip index (1-based)
            job_id:           job identifier
            niche:            content niche string

        Returns:
            PackagingWinner if grader succeeded, None otherwise.
        """
        if not self.settings.enabled:
            return None

        transcript_text = self._load_transcript(transcript_path)
        if not transcript_text:
            logger.warning(f"[packaging_v2] clip {clip_idx}: empty transcript, skipping")
            return None

        moment = clip_data.get("moment") or {}
        duration = float(moment.get("duration") or
                         (moment.get("final_end", 0) - moment.get("final_start", 0)) or 60.0)
        proposition = str(moment.get("hook_text") or "")

        winner: Optional[PackagingWinner] = None

        try:
            # Stage 2: Keyword Extraction
            keyword_result = None
            if self.settings.keyword_extractor_enabled:
                kw_out = self._keyword.execute(KeywordInput(
                    transcript=transcript_text,
                    niche=niche,
                    duration_sec=duration,
                    clip_idx=clip_idx,
                    job_id=job_id,
                ))
                if kw_out.validation_ok:
                    keyword_result = kw_out.result

            # Stage 3: Packaging Generation
            variants = []
            if self.settings.generator_enabled:
                gen_out = self._generator.execute(PackagingGeneratorInput(
                    transcript=transcript_text,
                    keyword_result=keyword_result,
                    proposition=proposition,
                    niche=niche,
                    clip_idx=clip_idx,
                    job_id=job_id,
                ))
                if gen_out.validation_ok:
                    variants = gen_out.variants

            # Stage 4: Grading
            if self.settings.grader_enabled and variants:
                grd_out = self._grader.execute(PackagingGraderInput(
                    variants=variants,
                    transcript=transcript_text,
                    niche=niche,
                    clip_idx=clip_idx,
                    job_id=job_id,
                ))
                if grd_out.validation_ok:
                    winner = grd_out.winner

            # Save per-clip summary
            self._save_clip_summary(clip_idx, job_id, keyword_result, variants, winner)

        except Exception as exc:
            if self.settings.fail_open:
                logger.warning(
                    f"[packaging_v2] clip {clip_idx} process_clip exception "
                    f"(fail_open): {exc}"
                )
            else:
                raise

        return winner

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _build_llm(self, config: Dict[str, Any]):
        """Select LLM adapter based on settings.llm_provider."""
        provider = self.settings.llm_provider
        if provider == "openclaw_glm":
            from .adapters.llm.openclaw_glm_adapter import OpenClawGLMAdapter
            return OpenClawGLMAdapter(
                model=self.settings.llm_model,
                max_retries=self.settings.llm_max_retries,
            )
        else:
            # Default: gemini_cli
            from .adapters.llm.gemini_cli_adapter import GeminiCliLLMAdapter
            return GeminiCliLLMAdapter(
                config=config,
                model_override=self.settings.llm_model,
            )

    @staticmethod
    def _load_transcript(transcript_path: Path) -> str:
        """Load transcript text from JSON file. Returns empty string on failure."""
        try:
            if not transcript_path.exists():
                return ""
            raw = json.loads(transcript_path.read_text(encoding="utf-8"))
            # Handle both formats: list of segments or dict with 'segments' key
            if isinstance(raw, list):
                segments = raw
            elif isinstance(raw, dict):
                segments = raw.get("segments", raw.get("words", []))
            else:
                return ""
            texts = []
            for seg in segments:
                if isinstance(seg, dict):
                    texts.append(str(seg.get("text", seg.get("word", ""))))
                elif isinstance(seg, str):
                    texts.append(seg)
            return " ".join(t.strip() for t in texts if t.strip())
        except Exception as exc:
            logger.warning(f"[packaging_v2] Failed to load transcript {transcript_path}: {exc}")
            return ""

    def _save_clip_summary(self, clip_idx, job_id, keyword_result, variants, winner):
        """Save a clip-level summary artifact."""
        try:
            summary = {
                "clip_idx": clip_idx,
                "mode": "shadow" if self.settings.shadow_mode else "active",
                "keyword_anchors": list(keyword_result.keyword_anchors) if keyword_result else None,
                "variants_generated": len(variants),
                "winner_variant_id": winner.variant_id if winner else None,
                "winner_score": winner.total_score if winner else None,
                "winner_headline": winner.overlay_headline if winner else None,
            }
            self._artifacts.save(job_id, f"packaging_summary_{clip_idx}", summary)
        except Exception:
            pass

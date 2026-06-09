"""
FileArtifactAdapter — writes packaging_v2 artifacts to job_dir as JSON files.

Follows the existing pattern in the codebase:
- gemini_reranker.py writes gemini_raw.txt directly to job_dir
- candidate_scorer.py writes rejected.json directly to job_dir
This adapter does the same but with a clean interface.
"""

from __future__ import annotations
import json
import logging
from pathlib import Path
from typing import Dict, Any

from ..domain.ports.artifact_port import ArtifactPort, ArtifactSaveError

logger = logging.getLogger(__name__)


class FileArtifactAdapter(ArtifactPort):
    """
    Writes artifacts as <name>.json files in job_dir.

    Args:
        job_dir: Path to the job working directory (D:/BMAD/runtime/jobs/<job_id>/)
    """

    def __init__(self, job_dir: Path):
        self._job_dir = Path(job_dir)

    def save(self, job_id: str, name: str, data: dict) -> None:
        """
        Write data as <job_dir>/<name>.json.

        The job_id argument is accepted for interface compliance but
        path resolution uses self._job_dir (already job-scoped).

        Raises:
            ArtifactSaveError: if write fails.
        """
        try:
            out_path = self._job_dir / f"{name}.json"
            out_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            logger.debug(f"[packaging_v2] Artifact saved: {out_path}")
        except Exception as exc:
            raise ArtifactSaveError(
                f"Failed to write artifact '{name}' to {self._job_dir}: {exc}"
            ) from exc

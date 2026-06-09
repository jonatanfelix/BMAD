"""
StateManagerAdapter — wraps the existing StateManager for packaging_v2.

The existing StateManager (modules/utils.py) is the canonical state store
for all job stages. This adapter implements the StatePort interface so that
use cases don't import StateManager directly.
"""

from __future__ import annotations
import logging
from typing import Any

from ..domain.ports.state_port import StatePort

logger = logging.getLogger(__name__)


class StateManagerAdapter(StatePort):
    """
    Thin wrapper around StateManager.update_stage().

    Args:
        state_mgr: an existing StateManager instance from runner.py
    """

    def __init__(self, state_mgr: Any):
        # Accept Any to avoid importing StateManager here (circular risk)
        self._state_mgr = state_mgr

    def mark_done(self, stage: str, result: dict) -> None:
        """
        Update state.json: stage → DONE with result payload.
        """
        try:
            self._state_mgr.update_stage(stage, "DONE", result)
            logger.debug(f"[packaging_v2] State marked DONE: {stage}")
        except Exception as exc:
            # Non-fatal: log and continue. Pipeline should not fail due to
            # state write issues (fail_open behavior).
            logger.warning(
                f"[packaging_v2] State update failed for {stage}: {exc}"
            )

    def mark_failed(self, stage: str, error: str) -> None:
        """
        Update state.json: stage → FAILED with error string.
        """
        try:
            self._state_mgr.update_stage(stage, "FAILED", {"error": error})
            logger.debug(f"[packaging_v2] State marked FAILED: {stage}")
        except Exception as exc:
            logger.warning(
                f"[packaging_v2] State update (FAILED) failed for {stage}: {exc}"
            )

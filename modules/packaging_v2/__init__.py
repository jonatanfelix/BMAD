"""
packaging_v2 — Hexagonal Architecture module for BMAD autoclipper.

Public API:
    PackagingV2Orchestrator — main entry point, instantiated once per job
"""

from .orchestrator import PackagingV2Orchestrator

__all__ = ["PackagingV2Orchestrator"]

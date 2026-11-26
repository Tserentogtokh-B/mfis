"""Registry of MFIS analysis modules (CLAUDE.md §2).

Human-readable titles live in the frontend message catalogues (``messages/mn.json``);
the API only exposes stable ids, the phase and MVP status.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Module(StrEnum):
    """Stable module identifiers used across DB, API and UI."""

    M01 = "m01"  # Forest Mapping
    M02 = "m02"  # Forest Change Detection
    M03 = "m03"  # Forest Risk Analysis
    M04 = "m04"  # Forest Health Monitoring
    M05 = "m05"  # Reforestation Planning
    M06 = "m06"  # Growth & Carbon Simulation
    M07 = "m07"  # Forest Management Plan (report)


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    """Static facts about a module."""

    id: Module
    slug: str
    mvp: bool
    phase: int


MODULES: tuple[ModuleInfo, ...] = (
    ModuleInfo(Module.M01, "forest", mvp=True, phase=2),
    ModuleInfo(Module.M02, "change", mvp=True, phase=2),
    ModuleInfo(Module.M03, "risk", mvp=True, phase=2),
    ModuleInfo(Module.M04, "health", mvp=False, phase=5),
    ModuleInfo(Module.M05, "reforestation", mvp=False, phase=5),
    ModuleInfo(Module.M06, "carbon", mvp=False, phase=5),
    ModuleInfo(Module.M07, "report", mvp=True, phase=3),
)

MODULE_CHOICES = [(m.id.value, m.id.value) for m in MODULES]

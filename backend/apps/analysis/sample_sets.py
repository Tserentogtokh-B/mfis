"""Reference sample sets of the labelling page (plan 2026-12-01 #1; CLAUDE.md §7.8, §8).

Every set is a blind interpretation design written by ``pipelines/validation``; this module
says where it lives under ``data/reference/`` and which answers it accepts:

* ``m01`` — pilot forest map sample (forest / non-forest / not interpretable);
* ``m01-national`` — national forest sample for WorldCover and the v3 map (same answers);
* ``m03-fires`` — audit of the forest fire alert rule (DETER-style): burnt forest, fire or
  heat outside forest, industrial / mining / settlement heat source, not interpretable.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

from apps.common.exceptions import DomainError

FOREST_ANSWERS = ("1", "0", "x")
FIRE_ANSWERS = ("b", "n", "i", "x")


@dataclass(frozen=True, slots=True)
class SampleSet:
    """One labelling design."""

    id: str
    module: str
    folder: str
    answers: tuple[str, ...]
    tree_cover: bool

    def root(self) -> Path:
        """Folder of the design files (key, sheets, footprints, chips)."""
        return Path(settings.MFIS_DATA_DIR) / "reference" / self.folder


def sample_sets() -> dict[str, SampleSet]:
    """All sets, keyed by id, in display order."""
    cfg = settings.MFIS_CONFIG
    pilot_year = int(cfg["m01_mapping"]["feature_year"])
    national_year = int(cfg.get("national_reference", {}).get("year", pilot_year))
    sets = [
        SampleSet("m01", "m01", f"m01/reference_{pilot_year}", FOREST_ANSWERS, tree_cover=True),
        SampleSet(
            "m01-national", "m01", f"m01/national_{national_year}", FOREST_ANSWERS, tree_cover=True
        ),
        SampleSet("m03-fires", "m03", "m03/fire_check", FIRE_ANSWERS, tree_cover=False),
    ]
    return {s.id: s for s in sets}


def get_set(set_id: str) -> SampleSet:
    """The set with this id, or a 404-style domain error."""
    found = sample_sets().get(set_id)
    if found is None:
        raise DomainError("unknown_sample_set", f"Unknown sample set {set_id}.", sample_set=set_id)
    return found

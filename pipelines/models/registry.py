"""Model registry manifest ``data/models/registry.json`` (loaded by ``manage.py load_models``).

Each entry carries the full metrics report and a ``brief`` — the headline validation numbers
the dashboard shows on the module card (§9.1): confidence, acceptance target, and a list of
``{key, value, ci95, n}`` items. Briefs are rebuilt from the saved metrics files, so labelling
the reference sample later only needs ``python -m pipelines.models.registry``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pipelines.common.config import REPO_ROOT, data_dir, load_config, reference_dir

log = logging.getLogger("registry")


def registry_path() -> Path:
    """Location of the manifest."""
    return data_dir() / "models" / "registry.json"


def _item(
    key: str, value: float, ci95: list[float] | None = None, n: int | None = None
) -> dict[str, Any]:
    return {
        "key": key,
        "value": round(float(value), 4),
        "ci95": [round(float(v), 4) for v in ci95] if ci95 else None,
        "n": n,
    }


def brief_m01(report: dict[str, Any]) -> dict[str, Any]:
    """Module 01: silver-label CV now; area-adjusted accuracy once the sample is labelled."""
    cfg = load_config()["m01_mapping"]
    silver = report["metrics_vs_silver_labels"]
    year = int(report["feature_year"])
    root = reference_dir() / "m01" / f"reference_{year}"
    accuracy: dict[str, Any] = {}
    if (root / "accuracy.json").exists():
        accuracy = json.loads((root / "accuracy.json").read_text(encoding="utf-8"))
    design: dict[str, Any] = {}
    if (root / "design.json").exists():
        design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    validation = [
        _item("oa_vs_silver_labels", silver["oa"], n=silver["n"]),
        _item("f1_forest_vs_silver_labels", silver["f1_forest"], n=silver["n"]),
    ]
    if accuracy.get("complete"):
        n_ref = accuracy["n_used"]
        validation[0:0] = [
            _item("oa_reference", accuracy["oa"], accuracy["oa_ci95"], n_ref),
            _item("ua_forest_reference", accuracy["users"][1], accuracy["users_ci95"][1], n_ref),
            _item(
                "pa_forest_reference",
                accuracy["producers"][1],
                accuracy["producers_ci95"][1],
                n_ref,
            ),
        ]
    done = sum(
        v for k, v in accuracy.get("status_counts", {}).items() if k in {"agreed", "resolved"}
    )
    area = None
    if accuracy.get("complete"):
        area = {
            "value": accuracy["forest_area_ha"],
            "ci95": accuracy["forest_area_ci95_ha"],
            "total_mapped_ha": accuracy["total_mapped_ha"],
            "oa": accuracy["oa"],
            "n_used": accuracy["n_used"],
            "n_interpreters": accuracy.get("interpreters", {}).get("n_interpreters", 2),
            "as_of": accuracy.get("compiled_at"),
            # For the synthetic estimate of sub-areas (rows = map class, cols = reference).
            "confusion": accuracy["confusion_rows_map_cols_reference"],
            "cell_ha": accuracy.get("cell_ha", design.get("pixel_ha")),
            "hansen_accuracy": accuracy.get("hansen_accuracy"),
            "worldcover_accuracy": accuracy.get("worldcover_accuracy"),
        }
    return {
        "confidence": accuracy.get("confidence", "low"),
        "meets_target": (accuracy["oa"] >= float(cfg["target_oa"]))
        if accuracy.get("complete")
        else None,
        "target": {"key": "oa_reference", "value": float(cfg["target_oa"])},
        "validation": validation,
        "reference_sample": {
            "planned": int(sum(design.get("allocation", []))),
            "labelled": int(done),
        },
        "forest_area": area,
        "map_published": True,
    }


def brief_m03(report: dict[str, Any]) -> dict[str, Any]:
    """Module 03: temporal holdout (primary) and leave-one-fire-year-out AUC."""
    ho = report["temporal_holdout"]
    n_test = report["samples"]["test"]["positives"] + report["samples"]["test"]["negatives"]
    n_train = report["samples"]["train"]["positives"] + report["samples"]["train"]["negatives"]
    return {
        "confidence": report["confidence"],
        "meets_target": report["meets_target"],
        "target": {"key": "holdout_roc_auc", "value": report["target_auc"]},
        "validation": [
            _item("holdout_roc_auc", ho["roc_auc"], ho["ci95"]["roc_auc"], n_test),
            *(
                [
                    _item(
                        "holdout_roc_auc_pilot",
                        ho["pilot"]["roc_auc"],
                        ho["pilot"]["ci95"]["roc_auc"],
                        ho["pilot"]["positives"] + ho["pilot"]["negatives"],
                    )
                ]
                if ho.get("pilot")
                else []
            ),
            _item("loyo_roc_auc", report["leave_year_out_train"]["roc_auc"], n=n_train),
        ],
        "map_published": float(ho["ci95"]["roc_auc"][0]) > 0.5,
        # User decision 2026-11-28: keep the pilot map visible but warn when the pilot holdout
        # ranks fires significantly worse than chance (95 % CI entirely below 0.5).
        "pilot_warning": (
            {
                "roc_auc": round(float(ho["pilot"]["roc_auc"]), 3),
                "ci95": [round(float(v), 3) for v in ho["pilot"]["ci95"]["roc_auc"]],
                "positives": int(ho["pilot"]["positives"]),
                "years": [int(y) for y in report["samples"]["test"]["years"]],
            }
            if ho.get("pilot") and float(ho["pilot"]["ci95"]["roc_auc"][1]) < 0.5
            else None
        ),
    }


def brief_m06(report: dict[str, Any]) -> dict[str, Any]:
    """Module 06: block-CV regression skill and 90 % band coverage (§8: report, no target)."""
    cv = report["block_cv"]
    return {
        "confidence": "medium" if cv["block_means"]["r2"] >= 0.5 else "low",
        "meets_target": None,
        "validation": [
            _item("r2_block_means", cv["block_means"]["r2"], n=cv["block_means"]["blocks"]),
            _item("r2", cv["r2"], n=cv["n"]),
            _item("rmse_mg_ha", cv["rmse"], n=cv["n"]),
            _item("interval_coverage", cv["interval_coverage"], n=cv["n"]),
        ],
        "map_published": True,
    }


BRIEFS = {"m01": brief_m01, "m03": brief_m03, "m06": brief_m06}


def upsert(module: str, name: str, version: str, report: dict[str, Any]) -> Path:
    """Replace every entry of ``module``/``name`` with this version (card from docs/)."""
    path = registry_path()
    entries: list[dict[str, Any]] = []
    if path.exists():
        entries = json.loads(path.read_text(encoding="utf-8"))["models"]
    entries = [e for e in entries if not (e["module"] == module and e["name"] == name)]
    metrics = dict(report)
    if module in BRIEFS:
        metrics["brief"] = BRIEFS[module](report)
    entries.append(
        {
            "module": module,
            "name": name,
            "version": version,
            "trained_at": report["trained_at"],
            "metrics_json": metrics,
            "artifact_path": f"data/models/{name}_{version}.joblib",
            "card_md": (REPO_ROOT / "docs" / "model_cards" / f"{module}.md").read_text(
                encoding="utf-8"
            ),
        }
    )
    entries.sort(key=lambda e: (e["module"], e["name"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"models": entries}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def refresh() -> None:
    """Rebuild cards and briefs of every trained module from its saved metrics."""
    from pipelines.models import m01_train, m03_train, m06_agb

    for module, mod in (("m01", m01_train), ("m03", m03_train), ("m06", m06_agb)):
        metrics_path = reference_dir() / module / "metrics.json"
        if not metrics_path.exists():
            continue
        report = json.loads(metrics_path.read_text(encoding="utf-8"))
        mod.write_model_card(report)
        upsert(module, report["model"], report["version"], report)
        log.info("refreshed %s %s %s", module, report["model"], report["version"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    refresh()

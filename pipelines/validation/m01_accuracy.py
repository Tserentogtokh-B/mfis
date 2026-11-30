"""Module 01 map accuracy and forest area from the interpreted reference sample (§7.8, §8).

Inputs in ``data/reference/m01/reference_<year>/`` (``reference_sample.py``):

* ``key.csv`` (map class per sample) and ``design.json`` (strata weights, pixel area);
* ``interpreter_a.csv`` / ``interpreter_b.csv`` — independent labels: ``1`` forest, ``0``
  non-forest, ``x`` not interpretable (e.g. no clear imagery);
* optional ``consensus.csv`` (``sample_id,label,reason``) resolving A/B disagreements.

Only when every usable sample has an agreed or resolved label are OA / UA / PA and the
area-adjusted forest area with 95 % CI computed (Olofsson et al. 2014). Otherwise the report
says how many samples are pending; no numbers are produced from partial labels.

Single-interpreter mode (``m01_mapping.reference.interpreters: 1``): interpreter A's answers
are the reference (no agreement statistic exists), the report states the deviation from §8
and the confidence badge is capped at ``single_interpreter_max_confidence``.

Areas: the grid is UTM, whose areal scale k^2 (about 0.9992 near the central meridian) makes a
30 m grid cell slightly larger on the ellipsoid than 900 m^2; the true cell area 900 / k^2 is
averaged over the mapped pixels (``pyproj`` ``get_factors``). Samples were not drawn within
``exclude_training_radius_px`` of training points (about 1 % of the area); the estimates
assume those pixels share their stratum's error rates.

When the map is re-made after the sample was drawn (model v2, 2026-11-30), the strata stay
those of the sampled map (``key.csv``), the area estimate is unchanged (it depends only on the
strata and the reference labels), and OA / UA / PA of the *current* map are estimated with the
stratified estimators of Stehman (2014), as for the other products below.

The same sample also assesses the Hansen-based forest map (treecover2000 >= the module 03
threshold, no loss through the map year) with the stratified estimators of Stehman (2014),
since the strata are the module 01 classes, not Hansen's. Written to ``hansen_accuracy`` and
used as context for the national (Hansen-only) forest numbers.

Usage::

    python -m pipelines.validation.m01_accuracy
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from shapely.geometry import Point
from sklearn.metrics import cohen_kappa_score

from pipelines.common.config import load_config, reference_dir
from pipelines.validation.area_estimation import estimate, stratified_mean, stratified_ratio

log = logging.getLogger("m01_accuracy")

VALID_LABELS = {"0", "1"}
UNUSABLE = "x"


def _labels(path: Path) -> pd.Series:
    df = pd.read_csv(path, dtype={"label": "string"})
    return df.set_index("sample_id")["label"].str.strip().str.lower()


def compile_labels(
    key: pd.DataFrame, a: pd.Series, b: pd.Series, consensus: pd.Series | None
) -> pd.DataFrame:
    """Final reference label per sample and its status.

    Status: ``agreed`` | ``resolved`` | ``disagree`` | ``pending`` | ``unusable``.
    """
    out = key.set_index("sample_id")[["map_class"]].copy()
    out["a"] = a.reindex(out.index)
    out["b"] = b.reindex(out.index)
    out["label"] = pd.NA
    out["status"] = "pending"
    both = out["a"].isin(VALID_LABELS) & out["b"].isin(VALID_LABELS)
    agreed = both & (out["a"] == out["b"])
    out.loc[agreed, "label"] = out.loc[agreed, "a"]
    out.loc[agreed, "status"] = "agreed"
    out.loc[both & ~agreed, "status"] = "disagree"
    unusable = (out["a"] == UNUSABLE) & (out["b"] == UNUSABLE)
    out.loc[unusable, "status"] = "unusable"
    if consensus is not None:
        resolved = consensus.reindex(out.index)
        fix = resolved.isin(VALID_LABELS | {UNUSABLE}) & out["status"].isin(["disagree", "pending"])
        out.loc[fix, "label"] = resolved[fix].where(resolved[fix] != UNUSABLE, pd.NA)
        out.loc[fix, "status"] = np.where(resolved[fix] == UNUSABLE, "unusable", "resolved")
    return out.reset_index()


def confidence_level(oa: float | None, target: float, margin: float) -> str:
    """UI confidence badge from the area-adjusted OA (§8, §9.1); no reference -> ``low``."""
    if oa is None:
        return "low"
    if oa >= target:
        return "high"
    if oa >= target - margin:
        return "medium"
    return "low"


LEVELS = ("low", "medium", "high")


def cap_confidence(level: str, cap: str) -> str:
    """The lower of ``level`` and ``cap`` on the low < medium < high scale."""
    return LEVELS[min(LEVELS.index(level), LEVELS.index(cap))]


def ci95(value: float, se: float) -> list[float]:
    """Normal-approximation 95 % interval, rounded."""
    return [round(value - 1.96 * se, 4), round(value + 1.96 * se, 4)]


def areal_cell_ha(year: int) -> float:
    """Mean ellipsoidal area (ha) of a mapped grid cell of the module 01 map (module doc)."""
    import rasterio
    from pyproj import CRS, Proj, Transformer

    from pipelines.layers.cog import cog_dir

    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        step = 50
        band = src.read(1)[::step, ::step]
        rows, cols = np.nonzero(band != src.nodata)
        xs, ys = rasterio.transform.xy(src.transform, rows * step, cols * step)
        crs = CRS.from_user_input(src.crs.to_wkt())
        cell_m2 = abs(src.transform.a * src.transform.e)
    lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(xs, ys)
    factors = Proj(crs).get_factors(np.asarray(lon), np.asarray(lat))
    return float(np.mean(cell_m2 / np.asarray(factors.areal_scale)) / 10_000)


def product_report(
    key: pd.DataFrame,
    labels: pd.DataFrame,
    design: dict[str, Any],
    product_forest: np.ndarray,
    definition: str,
) -> dict[str, Any]:
    """Accuracy of another forest map (1/0 at each sample) from the module 01 sample (Stehman).

    The strata are the module 01 classes, not the product's, so the stratified estimators of
    Stehman (2014) are used instead of the Olofsson confusion-matrix formulas.
    """
    final = labels[labels["status"].isin(["agreed", "resolved"])].merge(
        key[["sample_id"]].assign(hansen=product_forest), on="sample_id"
    )
    strata = final["map_class"].astype(int).to_numpy()
    sizes = {h: float(n) for h, n in enumerate(design["mapped_pixels"])}
    ref = final["label"].astype(int).to_numpy()
    han = final["hansen"].astype(int).to_numpy()
    agree = stratified_mean((ref == han).astype(float), strata, sizes)
    ref_share = stratified_mean(ref.astype(float), strata, sizes)
    han_share = stratified_mean(han.astype(float), strata, sizes)
    both = ((ref == 1) & (han == 1)).astype(float)
    ua = stratified_ratio(both, (han == 1).astype(float), strata, sizes)
    pa = stratified_ratio(both, (ref == 1).astype(float), strata, sizes)
    return {
        "definition": definition,
        "n_used": len(final),
        "oa": round(agree.mean, 4),
        "oa_ci95": ci95(agree.mean, agree.se),
        "users_forest": round(ua.mean, 4),
        "users_forest_ci95": ci95(ua.mean, ua.se),
        "producers_forest": round(pa.mean, 4),
        "producers_forest_ci95": ci95(pa.mean, pa.se),
        "reference_forest_share": round(ref_share.mean, 4),
        "hansen_forest_share_at_sample": round(han_share.mean, 4),
        "estimator": "stratified (Stehman 2014); strata = module 01 map classes",
    }


def accuracy_report(labels: pd.DataFrame, design: dict[str, Any]) -> dict[str, Any]:
    """Olofsson estimates from compiled labels (rows = map class, columns = reference)."""
    cfg = load_config()["m01_mapping"]
    counts_by_status = labels["status"].value_counts().to_dict()
    both = labels[labels["a"].isin(VALID_LABELS) & labels["b"].isin(VALID_LABELS)]
    inter = {
        "n_double_labelled": len(both),
        "agreement": round(float(np.mean(both["a"] == both["b"])), 4) if len(both) else None,
        "kappa_reference_only": (
            round(float(cohen_kappa_score(both["a"], both["b"])), 4) if len(both) > 1 else None
        ),
    }
    report: dict[str, Any] = {
        "year": design["year"],
        "status_counts": {str(k): int(v) for k, v in counts_by_status.items()},
        "interpreters": inter,
    }
    open_n = int(counts_by_status.get("pending", 0) + counts_by_status.get("disagree", 0))
    if open_n:
        report["complete"] = False
        report["confidence"] = confidence_level(
            None, float(cfg["target_oa"]), float(cfg["medium_confidence_margin"])
        )
        return report
    final = labels[labels["status"].isin(["agreed", "resolved"])]
    k = len(design["classes"])
    n = np.zeros((k, k), dtype=int)
    for m, r in zip(final["map_class"].astype(int), final["label"].astype(int), strict=True):
        n[m, r] += 1
    weights = np.asarray(design["weights"], dtype=float)
    cell_ha = float(design.get("cell_ha_ellipsoid", design["pixel_ha"]))
    total_ha = float(np.sum(design["mapped_pixels"])) * cell_ha
    est = estimate(n, weights / weights.sum(), total_ha)
    forest = design["classes"].index("forest")
    ua, pa = est.users[forest], est.producers[forest]
    report.update(
        {
            "complete": True,
            "n_used": int(n.sum()),
            "confusion_rows_map_cols_reference": n.tolist(),
            "oa": round(est.oa, 4),
            "oa_ci95": [round(est.oa - 1.96 * est.se_oa, 4), round(est.oa + 1.96 * est.se_oa, 4)],
            "users": [round(v, 4) for v in est.users],
            "producers": [round(v, 4) for v in est.producers],
            "users_ci95": [ci95(v, s) for v, s in zip(est.users, est.se_users, strict=True)],
            "producers_ci95": [
                ci95(v, s) for v, s in zip(est.producers, est.se_producers, strict=True)
            ],
            "cell_ha": round(cell_ha, 6),
            "f1_forest": round(2 * ua * pa / (ua + pa), 4) if ua + pa else None,
            "forest_area_ha": round(est.area[forest], 1),
            "forest_area_ci95_ha": [round(v, 1) for v in est.area_ci95[forest]],
            "total_mapped_ha": round(total_ha, 1),
            "confidence": confidence_level(
                est.oa, float(cfg["target_oa"]), float(cfg["medium_confidence_margin"])
            ),
        }
    )
    return report


def current_map_at(key: pd.DataFrame, year: int) -> np.ndarray:
    """Class (1 forest / 0 non-forest) of the current module 01 map at each sample."""
    import rasterio
    from pyproj import Transformer

    from pipelines.layers.cog import cog_dir

    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        xs, ys = Transformer.from_crs("EPSG:4326", src.crs.to_wkt(), always_xy=True).transform(
            key["lon"].to_numpy(), key["lat"].to_numpy()
        )
        values = np.array([v[0] for v in src.sample(list(zip(xs, ys, strict=True)))])
    return values.astype(int)


def stehman_classes(
    key: pd.DataFrame, labels: pd.DataFrame, design: dict[str, Any], current: np.ndarray
) -> dict[str, Any]:
    """OA and per-class UA / PA of the current map with the sampled map's strata (Stehman)."""
    final = labels[labels["status"].isin(["agreed", "resolved"])].merge(
        key[["sample_id"]].assign(current=current), on="sample_id"
    )
    strata = final["map_class"].astype(int).to_numpy()
    sizes = {h: float(n) for h, n in enumerate(design["mapped_pixels"])}
    ref = final["label"].astype(int).to_numpy()
    cur = final["current"].astype(int).to_numpy()
    oa = stratified_mean((ref == cur).astype(float), strata, sizes)
    users, producers, se_u, se_p = [], [], [], []
    for k in (0, 1):
        hit = ((ref == k) & (cur == k)).astype(float)
        ua = stratified_ratio(hit, (cur == k).astype(float), strata, sizes)
        pa = stratified_ratio(hit, (ref == k).astype(float), strata, sizes)
        users.append(ua.mean)
        producers.append(pa.mean)
        se_u.append(ua.se)
        se_p.append(pa.se)
    n = np.zeros((2, 2), dtype=int)
    for m, r in zip(cur, ref, strict=True):
        n[m, r] += 1
    # Rows of the current map's classes whose row shares are the *weighted* (Stehman) rates
    # P(reference | map class) = UA, scaled to the samples in each class: the synthetic estimate
    # of sub-areas (backend estimators.synthetic_area) reads f_i = n_i1 / n_i. from them.
    totals = n.sum(axis=1)
    rates = [[users[0], 1 - users[0]], [1 - users[1], users[1]]]
    weighted = [[round(float(totals[i]) * rates[i][j], 3) for j in (0, 1)] for i in (0, 1)]
    ua1, pa1 = users[1], producers[1]
    return {
        "oa": round(oa.mean, 4),
        "oa_ci95": ci95(oa.mean, oa.se),
        "users": [round(v, 4) for v in users],
        "producers": [round(v, 4) for v in producers],
        "users_ci95": [ci95(v, s) for v, s in zip(users, se_u, strict=True)],
        "producers_ci95": [ci95(v, s) for v, s in zip(producers, se_p, strict=True)],
        "f1_forest": round(2 * ua1 * pa1 / (ua1 + pa1), 4) if ua1 + pa1 else None,
        "confusion_rows_map_cols_reference": weighted,
        "sample_counts_rows_map_cols_reference": n.tolist(),
        "map_changed_samples": int(np.sum(cur != final["map_class"].astype(int).to_numpy())),
        "accuracy_estimator": "Stehman (2014); strata = sampled map (key.csv), map re-made",
    }


def hansen_at(key: pd.DataFrame, year: int) -> np.ndarray:
    """Hansen-based forest (1/0) at each reference sample, read on the module 01 grid."""
    import rasterio

    from pipelines.layers.cog import cog_dir
    from pipelines.models.m03_features import forest_frame, hansen_on_grid

    forest = forest_frame(hansen_on_grid("treecover2000"), hansen_on_grid("lossyear"), year + 1)
    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        from pyproj import Transformer

        xs, ys = Transformer.from_crs("EPSG:4326", src.crs.to_wkt(), always_xy=True).transform(
            key["lon"].to_numpy(), key["lat"].to_numpy()
        )
        rows, cols = rasterio.transform.rowcol(src.transform, xs, ys)
    return forest[np.asarray(rows), np.asarray(cols)].astype(int)


def worldcover_at(key: pd.DataFrame) -> np.ndarray:
    """WorldCover 2021 tree class (1/0) at each sample, from the downloaded 10 m tiles."""
    import rasterio
    from shapely.geometry import MultiPoint

    from pipelines.layers.national import TREE_CLASS, fetch_worldcover, tile_box

    pts = list(zip(key["lon"].to_numpy(), key["lat"].to_numpy(), strict=True))
    out = np.zeros(len(pts), dtype=int)
    for path in fetch_worldcover(MultiPoint(pts).envelope.buffer(0.01)):
        tile = tile_box(path.stem)
        inside = [i for i, (x, y) in enumerate(pts) if tile.contains(Point(x, y))]
        if not inside:
            continue
        with rasterio.open(path) as src:
            values = [v[0] for v in src.sample([pts[i] for i in inside])]
        out[inside] = (np.asarray(values) == TREE_CLASS).astype(int)
    return out


def main() -> None:
    """Compile labels and write ``accuracy.json`` next to the sample."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    year = int(load_config()["m01_mapping"]["feature_year"])
    root = reference_dir() / "m01" / f"reference_{year}"
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    key = pd.read_csv(root / "key.csv")
    consensus_path = root / "consensus.csv"
    consensus = _labels(consensus_path) if consensus_path.exists() else None
    rcfg = load_config()["m01_mapping"]["reference"]
    single = int(rcfg.get("interpreters", 2)) == 1
    a = _labels(root / "interpreter_a.csv")
    b = a if single else _labels(root / "interpreter_b.csv")
    labels = compile_labels(key, a, b, consensus)
    labels.to_csv(root / "compiled_labels.csv", index=False)
    disagreements = labels[labels["status"] == "disagree"]
    if len(disagreements):
        disagreements.to_csv(root / "to_discuss.csv", index=False)
    design["cell_ha_ellipsoid"] = areal_cell_ha(year)
    report = accuracy_report(labels, design)
    if report.get("complete"):
        current = current_map_at(key, year)
        if np.any(current != key["map_class"].astype(int).to_numpy()):
            cfg = load_config()["m01_mapping"]
            report.update(stehman_classes(key, labels, design, current))
            report["confidence"] = confidence_level(
                float(report["oa"]), float(cfg["target_oa"]), float(cfg["medium_confidence_margin"])
            )
        report["hansen_accuracy"] = product_report(
            key,
            labels,
            design,
            hansen_at(key, year),
            "Hansen GFC v1.13 treecover2000 >= forest_treecover_min, no loss <= year",
        )
        report["worldcover_accuracy"] = product_report(
            key, labels, design, worldcover_at(key), "ESA WorldCover v200 2021 class 10 (tree)"
        )
    if single:
        report["interpreters"] = {
            "n_interpreters": 1,
            "n_labelled": int(a.isin(VALID_LABELS | {UNUSABLE}).sum()),
            "agreement": None,
            "kappa_reference_only": None,
            "deviation": "single interpreter; §8 asks for two independent interpreters",
        }
        cap = str(rcfg.get("single_interpreter_max_confidence", "medium"))
        report["confidence"] = cap_confidence(str(report["confidence"]), cap)
    report["compiled_at"] = datetime.now(UTC).date().isoformat()
    (root / "accuracy.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

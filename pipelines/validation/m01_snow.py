"""Audit the annual Khentii map's forest recall by observed winter snow at reference points."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import ee
import numpy as np
import pandas as pd

from pipelines.common.config import load_config, load_datasets, reference_dir
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.models.m01_embedding import reference_labels
from pipelines.models.m01_gee import sample_cached
from pipelines.validation.area_estimation import stratified_ratio
from pipelines.validation.m01_accuracy import ci95, current_map_at


def winter_at(points: ee.FeatureCollection, region: ee.Geometry, year: int) -> ee.FeatureCollection:
    """Count clear S2 observations and the subset classified as snow (SCL 11), Jan-Feb."""
    scenes = (
        ee.ImageCollection(load_datasets()["sentinel2_l2a"]["gee_id"])
        .filterBounds(region)
        .filterDate(f"{year}-01-01", f"{year}-03-01")
    )

    def snow(img: ee.Image) -> ee.Image:
        scl = img.select("SCL")
        clear = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6)).Or(scl.eq(11))
        return scl.eq(11).updateMask(clear)

    observations = scenes.map(snow)
    counts = observations.count().rename("clear").addBands(observations.sum().rename("snow"))
    crs = load_config()["crs"]["storage_utm_khentii"]
    return counts.unmask(0).sampleRegions(
        collection=points, projection=ee.Projection(crs), scale=20
    )


def main() -> None:
    """Estimate recall within each domain using the original design strata and weights."""
    initialize()
    year = int(load_config()["m01_mapping"]["feature_year"])
    root = reference_dir() / "m01" / f"reference_{year}"
    key = pd.read_csv(root / "key.csv")
    coords = key[["sample_id", "lon", "lat"]]
    digest = hashlib.sha256(coords.to_csv(index=False).encode()).hexdigest()[:12]
    obs = sample_cached(
        coords, "sample_id", root / f"jan_feb_scl_{digest}", winter_at, aoi_geometry(), year
    ).rename(columns={"pid": "sample_id"})
    labels = reference_labels(root)
    df = (
        labels[labels.status.isin(["agreed", "resolved"])]
        .merge(key[["sample_id"]].assign(pred=current_map_at(key, year)), validate="one_to_one")
        .merge(obs, on="sample_id", how="left", validate="one_to_one")
    )
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    sizes = dict(enumerate(design["mapped_pixels"]))
    valid = df.clear >= 3
    frequent = 2 * df.snow >= df.clear
    forest = df.label.astype(int) == 1
    report: dict[str, Any] = {
        "year": year,
        "n_used": len(df),
        "insufficient_obs": int((~valid).sum()),
    }
    for name, domain in [
        ("frequent_snow", valid & frequent),
        ("less_frequent_snow", valid & ~frequent),
    ]:
        denom = domain & forest
        hit = denom & (df.pred == 1)
        stats: dict[str, Any] = {
            "points": int(domain.sum()),
            "reference_forest": int(denom.sum()),
            "detected_reference_forest": int(hit.sum()),
            "recall": None,
            "ci95": None,
        }
        if denom.any():
            ratio = stratified_ratio(
                hit.to_numpy(), denom.to_numpy(), df.map_class.to_numpy(), sizes
            )
            stats["recall"] = round(ratio.mean, 4)
            if 0 < hit.sum() < denom.sum() and np.isfinite(ratio.se):
                stats["ci95"] = np.clip(ci95(ratio.mean, ratio.se), 0, 1).tolist()
        report[name] = stats
    (root / "snow_audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

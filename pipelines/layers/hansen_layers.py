"""Hansen GFC v1.13 reference layers for the pilot AOI (module 02 reference, CLAUDE.md §4.1).

Builds ``loss-year`` (1-25 = 2001-2025; 0 = no stand-replacement loss) clipped to the AOI in the
local UTM zone, as a COG + manifest entry. Pixel counts from this layer are **not** reported as
areas (§7.8); module 02 reports area-adjusted estimates instead.

Usage::

    python -m pipelines.layers.hansen_layers
"""

from __future__ import annotations

import argparse
import json
import logging

from shapely.geometry import shape
from shapely.ops import unary_union

from pipelines.common.config import aoi_dir, load_config, load_datasets
from pipelines.common.grid import grid_for
from pipelines.ingest.hansen import fetch_tiles
from pipelines.layers.cog import (
    LayerRecord,
    clip_reproject,
    cog_dir,
    sha256_file,
    update_manifest,
    write_cog,
)

log = logging.getLogger("hansen_layers")

RESOLUTION_M = 30.0
LOSS_NODATA = 0  # 0 = no loss: transparent on the map


def build_loss_year() -> LayerRecord:
    """Create the AOI-clipped Hansen loss-year COG and return its manifest record."""
    ds = load_datasets()["hansen_gfc"]
    version = str(ds["version"])
    crs = str(load_config()["crs"]["storage_utm_khentii"])
    fc = json.loads((aoi_dir() / "pilot.geojson").read_text(encoding="utf-8"))
    aoi = unary_union([shape(f["geometry"]) for f in fc["features"]])
    tiles = fetch_tiles("lossyear", aoi.bounds)
    grid = grid_for(aoi, crs, RESOLUTION_M)  # shared AOI grid (aligned with DEM features)
    array, transform = clip_reproject(
        tiles,
        aoi,
        crs,
        RESOLUTION_M,
        nodata=LOSS_NODATA,
        outside_value=LOSS_NODATA,
        dst_grid=(grid.transform, grid.width, grid.height),
    )
    rel = f"m02/hansen_lossyear_{version}.tif"
    dest = write_cog(
        array,
        transform,
        crs,
        cog_dir() / rel,
        nodata=LOSS_NODATA,
        tags={"source": "Hansen GFC " + version, "values": "1-25 = 2001-2025"},
    )
    return LayerRecord(
        module="m02",
        slug="loss-year",
        title_mn="Ой хорогдсон он (Hansen, лавлах)",
        title_en="Year of forest loss (Hansen, reference)",
        unit="year",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"Hansen GFC {version}",
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="magma",
        legend_json={
            "type": "ramp",
            "colormap": "magma",
            "rescale": [1, 25],
            "value_offset": 2000,
            "labels": {"1": "2001", "25": "2025"},
            "temporal": "cumulative",
        },
        date_start="2001-01-01",
        date_end="2025-12-31",
        sha256=sha256_file(dest),
    )


def main(argv: list[str] | None = None) -> None:
    """CLI entry point."""
    argparse.ArgumentParser(description=__doc__.split("\n\n")[0]).parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    record = build_loss_year()
    path = update_manifest([record])
    print(f"{record.slug}: {record.cog_path} sha256={record.sha256[:12]}… -> {path}")


if __name__ == "__main__":
    main()

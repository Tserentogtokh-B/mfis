"""Ready-made global products as national layers (plan 2026-11-30, #7, #8, #10; methods 3d.2).

Rather than computing these ourselves, the best open products are reused, then checked
against independent data before they inform any number (``global_checks.py``):

* ``canopy-height`` - ETH Global Canopy Height 2020 (Lang et al. 2023; Sentinel-2 + GEDI,
  10 m), averaged onto the 3 arc-second national grid, uint8 metres.
* ``biomass-cci`` - ESA CCI Above-Ground Biomass v6.0 (Santoro & Cartus), 2022, 100 m:
  ``agb`` and its per-pixel standard deviation ``agb_sd`` (Mg/ha), uint16.
* ``burn-year`` - GABAM (Long et al. 2019), annual 30 m Landsat burned area: the latest year
  of ``gabam_years`` in which at least ``gabam_burned_min`` of the cell burned. The burned
  share is the Earth Engine mask pyramid of the 30 m burned pixels at the output scale.

All share the grid of the national DEM (``terrain.national_dem_grid``: 1/1200 deg, EPSG:4326)
and are downloaded in cached chunks (``pipelines.gee.download``), like the DEM.

Usage::

    python -m pipelines.layers.global_products [--only canopy-height,biomass-cci,burn-year]
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable

import ee
import numpy as np

from pipelines.common.config import load_config, load_datasets
from pipelines.gee.download import download
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.mask_cogs import clip_to_extent
from pipelines.layers.terrain import national_dem_grid

log = logging.getLogger("global_products")

FETCH_NODATA = -9999.0
U8_NODATA = 255
U16_NODATA = 65535


def _cfg() -> dict[str, object]:
    cfg: dict[str, object] = load_config()["global_products"]
    return cfg


def gabam_years() -> tuple[int, int]:
    """First and last GABAM year of the burn-year layer (``global_products.gabam_years``)."""
    first, last = (int(v) for v in list(_cfg()["gabam_years"]))  # type: ignore[call-overload]
    return first, last


def canopy_height() -> LayerRecord:
    """ETH 2020 canopy height (m) on the national grid."""
    ds = load_datasets()["canopy_height_eth"]
    grid = national_dem_grid()
    image = ee.Image(str(next(iter(ds["gee_id"])))).select([0], ["height_m"]).toFloat()

    def to_uint8(arr: np.ndarray) -> np.ndarray:
        # ETH's own gaps (~0.8 % of the grid, mostly lakes) are stored as 0 m: the map draws 0
        # transparent through TiTiler ``nodata=0``, which would otherwise override the file's
        # 255 and paint the gaps in the top colour. Checks therefore read gaps as "no trees".
        return np.clip(np.round(arr), 0, 254).astype(np.uint8)

    out = download(
        image,
        grid,
        ["height_m"],
        dtype="uint8",
        nodata=FETCH_NODATA,
        chunk_px=2048,
        workers=6,
        encode=to_uint8,
        out_fill=U8_NODATA,
    )[0]
    rel = "national/canopy_height_eth_2020.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=U8_NODATA,
        band_names=["height_m"],
        overview_resampling="average",
        tags={"source": "ETH Global Canopy Height 2020 (Lang et al. 2023)", "unit": "m"},
    )
    clip_to_extent(dest)  # downloaded on Mongolia's bounding box
    vmax = int(str(_cfg()["canopy_height_max_m"]))
    return LayerRecord(
        module="m06",
        slug="canopy-height",
        title_mn="Модны өндөр, 2020 (ETH, дэлхийн бүтээгдэхүүн)",
        title_en="Canopy height, 2020 (ETH, global product)",
        unit="m",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"{ds['title']}; mean on a 3 arc-second grid",
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="viridis",
        legend_json={
            "type": "ramp",
            "colormap": "viridis",
            "bidx": 1,
            "rescale": [0, vmax],
            "label_min": "0",
            "label_max": f"{vmax} м",
            "temporal": "static",
            # Continuous ramp (values above vmax take the top colour); 0 = no trees, drawn
            # transparent by passing it to TiTiler as nodata.
            "continuous": True,
            "display_nodata": 0,
        },
        year=2020,
        sha256=sha256_file(dest),
        extent="national",
    )


def to_uint16(arr: np.ndarray) -> np.ndarray:
    """Round a float chunk to whole Mg/ha in uint16; fetch nodata becomes ``U16_NODATA``."""
    out = np.clip(np.round(arr), 0, 65534).astype(np.uint16)
    out[arr == FETCH_NODATA] = U16_NODATA
    return out


def biomass_cci() -> LayerRecord:
    """ESA CCI AGB v6 of ``cci_year`` (Mg/ha) and its standard deviation, two bands."""
    ds = load_datasets()["esa_cci_biomass"]
    year = int(str(_cfg()["cci_year"]))
    grid = national_dem_grid()
    image = ee.Image(f"{ds['gee_id']}/{year}").select(["agb", "agb_sd"]).toFloat()
    # Chunks are encoded to uint16 as they arrive: a national float32 band is ~2 GB and the
    # Docker VM has ~8 GB, so no full-grid float copy is ever held.
    out = np.empty((2, grid.height, grid.width), dtype=np.uint16)
    for i, band in enumerate(("agb", "agb_sd")):
        out[i] = download(
            image.select([band]),
            grid,
            [band],
            dtype="uint16",
            nodata=FETCH_NODATA,
            chunk_px=2048,
            workers=6,
            encode=to_uint16,
            out_fill=U16_NODATA,
        )[0]
    rel = f"national/biomass_cci_v6_{year}.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=U16_NODATA,
        band_names=["agb_mg_ha", "agb_sd_mg_ha"],
        overview_resampling="average",
        tags={"source": f"ESA CCI Biomass v6.0 {year}", "unit": "Mg/ha"},
    )
    clip_to_extent(dest)
    vmax = int(str(_cfg()["biomass_max_mg_ha"]))
    return LayerRecord(
        module="m06",
        slug="biomass-cci",
        title_mn=f"Газар дээрх биомасс, {year} (ESA CCI v6, дэлхийн бүтээгдэхүүн)",
        title_en=f"Above-ground biomass, {year} (ESA CCI v6, global product)",
        unit="Mg/ha",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"ESA CCI Above-Ground Biomass v6.0, {year}, 100 m",
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="viridis",
        legend_json={
            "type": "ramp",
            "colormap": "viridis",
            "bidx": 1,
            "rescale": [0, vmax],
            "label_min": "0",
            "label_max": f"{vmax} Mg/га",
            "temporal": "static",
            # Continuous ramp (values above vmax take the top colour). CCI stores areas without
            # biomass as nodata (65535, ~80 % of the grid), which the file's nodata already
            # hides; no display_nodata override (it would paint them in the top colour).
            "continuous": True,
            "sd_bidx": 2,
        },
        year=year,
        sha256=sha256_file(dest),
        extent="national",
    )


def burn_year_image() -> ee.Image:
    """Latest GABAM year (minus 2000) with at least ``gabam_burned_min`` of the cell burned."""
    ds = load_datasets()["gabam"]
    first, last = gabam_years()
    share = float(str(_cfg()["gabam_burned_min"]))
    col = ee.ImageCollection(str(ds["gee_id"]))
    layers = []
    for year in range(first, last + 1):
        burned = col.filterDate(f"{year}-01-01", f"{year + 1}-01-01").mosaic().select("b1").mask()
        layers.append(burned.gte(share).multiply(year - 2000).toByte())
    return ee.ImageCollection(layers).max().rename("burn_year")


def burn_year() -> LayerRecord:
    """GABAM latest burn year on the national grid (0 = no burn recorded)."""
    ds = load_datasets()["gabam"]
    first, last = gabam_years()
    grid = national_dem_grid()
    out = download(
        burn_year_image().toFloat(),
        grid,
        ["burn_year"],
        dtype="uint8",
        nodata=FETCH_NODATA,
        chunk_px=2048,
        workers=6,
        encode=lambda arr: np.where(arr == FETCH_NODATA, 0, arr).astype(np.uint8),
        out_fill=0,
    )[0]
    rel = f"national/burn_year_gabam_{first}_{last}.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=0,
        band_names=["burn_year"],
        overview_resampling="nearest",
        tags={"source": f"GABAM {first}-{last}", "value": "year - 2000"},
    )
    clip_to_extent(dest)  # also rebuilds overviews with "average" (mask_cogs.TARGETS)
    return LayerRecord(
        module="m02",
        slug="burn-year",
        title_mn=f"Шатсан он, {first}–{last} (GABAM, Landsat 30 м)",
        title_en=f"Burn year, {first}-{last} (GABAM, Landsat 30 m)",
        unit="year",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"GABAM {first}-{last}; latest burn year on a 3 arc-second grid",
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="magma",
        legend_json={
            "type": "ramp",
            "colormap": "magma",
            "bidx": 1,
            "rescale": [first - 2000, last - 2000],
            "value_offset": 2000,
            "labels": {str(first - 2000): str(first), str(last - 2000): str(last)},
            "temporal": "cumulative",
        },
        date_start=f"{first}-01-01",
        date_end=f"{last}-12-31",
        sha256=sha256_file(dest),
        extent="national",
    )


BUILDERS: dict[str, Callable[[], LayerRecord]] = {
    "canopy-height": canopy_height,
    "biomass-cci": biomass_cci,
    "burn-year": burn_year,
}


def main() -> None:
    """CLI entry point: build the selected layers and register them in the manifest."""
    parser = argparse.ArgumentParser(description="Global products as national layers")
    parser.add_argument("--only", default=",".join(BUILDERS))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    records = []
    for slug in args.only.split(","):
        log.info("building %s", slug)
        records.append(BUILDERS[slug.strip()]())
        update_manifest(records)
        print(f"{slug}: {records[-1].cog_path}")


if __name__ == "__main__":
    main()

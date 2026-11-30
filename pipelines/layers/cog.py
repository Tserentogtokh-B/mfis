"""Shared helpers: clip a geographic raster to the AOI, reproject to UTM, write a COG, register it.

Layers are described in ``data/cog/layers.json`` (a manifest), which the backend loads with
``manage.py load_layers``. Keeping the manifest file-based decouples pipelines from Django.
"""

from __future__ import annotations

import hashlib
import json
import logging
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.io import MemoryFile
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import calculate_default_transform, reproject, transform_geom
from rio_cogeo.cogeo import cog_translate, cog_validate
from rio_cogeo.profiles import cog_profiles
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry

from pipelines.common.config import data_dir

log = logging.getLogger(__name__)

MANIFEST_NAME = "layers.json"
LARGE_COG_BYTES = 256 * 1024 * 1024  # above this, rio-cogeo uses temp files instead of RAM


@dataclass(frozen=True, slots=True)
class LayerRecord:
    """One entry of ``data/cog/layers.json`` (mirrors the backend ``layer`` table, §10)."""

    module: str
    slug: str
    title_mn: str
    title_en: str
    unit: str
    cog_path: str
    dataset_version: str
    source_attribution: str
    license: str
    palette: str
    legend_json: dict[str, Any] = field(default_factory=dict)
    year: int | None = None
    date_start: str | None = None
    date_end: str | None = None
    sha256: str = ""
    # Where the COG holds data: "pilot" (default) or "national" (backend Layer.extent_name).
    extent: str = "pilot"


def cog_dir() -> Path:
    """Root folder of Cloud-Optimized GeoTIFFs (served read-only by TiTiler at /data/cog)."""
    return data_dir() / "cog"


def sha256_file(path: Path) -> str:
    """Hex SHA-256 of a file (used to prove reruns are identical)."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clip_reproject(
    sources: list[Path],
    aoi: BaseGeometry,
    dst_crs: str,
    resolution_m: float,
    *,
    nodata: int,
    outside_value: int,
    buffer_deg: float = 0.01,
    dst_grid: tuple[Affine, int, int] | None = None,
) -> tuple[np.ndarray, Affine]:
    """Mosaic EPSG:4326 tiles over the AOI, reproject (nearest) and mask outside the AOI.

    Args:
        sources: GeoTIFF tiles in EPSG:4326 covering the AOI.
        aoi: AOI polygon in EPSG:4326.
        dst_crs: Storage CRS (local UTM, CLAUDE.md §3).
        resolution_m: Output pixel size in metres.
        nodata: Nodata value of the output.
        outside_value: Value written outside the AOI (usually ``nodata``).
        buffer_deg: Read margin around the AOI bounds.
        dst_grid: Optional ``(transform, width, height)`` of a shared AOI grid
            (``pipelines.gee.download.grid_for``) so every layer is pixel-aligned.

    Returns:
        (array, transform) in ``dst_crs``.
    """
    minx, miny, maxx, maxy = aoi.bounds
    bounds = (minx - buffer_deg, miny - buffer_deg, maxx + buffer_deg, maxy + buffer_deg)
    readers = [rasterio.open(p) for p in sources]
    try:
        src_arr, src_transform = merge(readers, bounds=bounds, nodata=nodata)
        src_crs = readers[0].crs
        dtype = readers[0].dtypes[0]
    finally:
        for r in readers:
            r.close()
    src = src_arr[0]
    height, width = src.shape
    if dst_grid is not None:
        dst_transform, dst_w, dst_h = dst_grid
    else:
        dst_transform, dst_w, dst_h = calculate_default_transform(
            src_crs, dst_crs, width, height, *bounds, resolution=resolution_m
        )
    dst = np.full((dst_h, dst_w), nodata, dtype=dtype)
    reproject(
        src,
        dst,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=nodata,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        dst_nodata=nodata,
        resampling=Resampling.nearest,
    )
    aoi_dst = transform_geom("EPSG:4326", dst_crs, mapping(aoi))
    outside = geometry_mask([aoi_dst], out_shape=dst.shape, transform=dst_transform)
    dst[outside] = outside_value
    return dst, dst_transform


def write_cog(
    array: np.ndarray,
    transform: Affine,
    crs: str,
    dest: Path,
    *,
    nodata: int,
    tags: dict[str, str] | None = None,
    band_names: list[str] | None = None,
    overview_resampling: Literal["nearest", "average"] = "nearest",
) -> Path:
    """Write a deflate COG with internal overviews and validate it.

    ``array`` is ``(height, width)`` or ``(bands, height, width)``. Use ``nearest`` overviews
    for classes and ``average`` for continuous values (NDVI, reflectance).
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    stack = array[np.newaxis, ...] if array.ndim == 2 else array
    profile = {
        "driver": "GTiff",
        "height": stack.shape[1],
        "width": stack.shape[2],
        "count": stack.shape[0],
        "dtype": str(array.dtype),
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
    }
    cog_profile = dict(cog_profiles.get("deflate"))  # type: ignore[no-untyped-call]
    cog_profile.update({"blockxsize": 512, "blockysize": 512})
    large = stack.nbytes >= LARGE_COG_BYTES

    def translate(src: Any) -> None:
        cog_translate(
            src,
            str(dest),
            cog_profile,
            overview_resampling=overview_resampling,
            in_memory=not large,
            quiet=True,
            # Fixed creation options keep reruns byte-identical (no timestamps).
            config={"GDAL_TIFF_INTERNAL_MASK": True},
        )

    def fill(tmp: Any) -> None:
        tmp.write(stack)
        if tags:
            tmp.update_tags(**tags)
        if band_names:
            tmp.descriptions = tuple(band_names)

    if large:
        # A national grid is ~2 GB per band: an in-RAM GTiff copy would double that inside an
        # ~8 GB Docker VM, so the intermediate goes to the container's local temp disk.
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "stack.tif"
            with rasterio.open(path, "w", **profile) as tmp:
                fill(tmp)
            with rasterio.open(path) as tmp:
                translate(tmp)
    else:
        with MemoryFile() as mem:
            with mem.open(**profile) as tmp:
                fill(tmp)
            with mem.open() as tmp:
                translate(tmp)
    is_valid, errors, _warnings = cog_validate(str(dest))
    if not is_valid:
        msg = f"invalid COG {dest}: {errors}"
        raise RuntimeError(msg)
    log.info(
        "wrote COG %s (%d band(s), %dx%d)", dest, stack.shape[0], stack.shape[2], stack.shape[1]
    )
    return dest


def update_manifest(records: list[LayerRecord]) -> Path:
    """Upsert records (by slug + year) into ``data/cog/layers.json``."""
    path = cog_dir() / MANIFEST_NAME
    existing: list[dict[str, Any]] = []
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))["layers"]
    keyed = {(r["slug"], r.get("year")): r for r in existing}
    for rec in records:
        keyed[(rec.slug, rec.year)] = asdict(rec)
    layers = sorted(keyed.values(), key=lambda r: (r["module"], r["slug"], r.get("year") or 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"layers": layers}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return path

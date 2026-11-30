"""Tiled, cached downloads of Earth Engine images onto a fixed UTM grid (CLAUDE.md §3, §11).

``ee.data.computePixels`` returns at most ~48 MB per request, so the AOI grid is split into
chunks. Every chunk is cached on disk under a key derived from the serialized image and the
chunk window, so reruns never recompute (quota rule §11, rule 13.7) and give identical bytes.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ee
import numpy as np

from pipelines.common.config import reference_dir
from pipelines.common.grid import Grid, chunk_windows

log = logging.getLogger(__name__)

DEFAULT_CHUNK_PX = 1024
MAX_RETRIES = 5
READ_RETRIES = 4


def _request(
    image: ee.Image, grid: Grid, window: tuple[int, int, int, int], bands: list[str]
) -> np.ndarray:
    r, c, h, w = window
    x0, y0 = grid.transform @ (c, r)
    body = {
        "expression": image,
        "fileFormat": "NUMPY_NDARRAY",
        "bandIds": bands,
        "grid": {
            "dimensions": {"width": w, "height": h},
            "affineTransform": {
                "scaleX": grid.scale,
                "shearX": 0,
                "translateX": x0,
                "shearY": 0,
                "scaleY": -grid.scale,
                "translateY": y0,
            },
            "crsCode": grid.crs,
        },
    }
    for attempt in range(MAX_RETRIES):
        try:
            structured = ee.data.computePixels(body)
            return np.stack([structured[b] for b in bands])
        except ee.EEException as exc:
            if attempt == MAX_RETRIES - 1:
                raise
            wait = 2.0 ** (attempt + 1)
            log.warning("computePixels failed (%s); retry in %.0fs", str(exc)[:80], wait)
            time.sleep(wait)
    msg = "unreachable"
    raise RuntimeError(msg)


def _load_cached(path: Path, window: tuple[int, int, int, int]) -> np.ndarray | None:
    """A cached chunk, or None when it is missing, unreadable or of another chunk size.

    A chunk cached with another chunk size (e.g. a --profile run) is refetched. The Docker
    Desktop bind mount sometimes returns a short read of a complete file under heavy parallel
    reads, so a failed read is retried before the chunk is refetched from Earth Engine.
    """
    if not path.exists():
        return None
    for attempt in range(READ_RETRIES):
        try:
            arr = np.load(path)
            break
        except (ValueError, EOFError, OSError) as exc:
            if attempt == READ_RETRIES - 1:
                log.warning("cached chunk %s unreadable (%s); refetching", path.name, str(exc)[:60])
                return None
            time.sleep(0.5 * (attempt + 1))
    if arr.shape[1:] != (window[2], window[3]):
        return None
    return arr


def _save_cached(path: Path, arr: np.ndarray) -> None:
    """Write a chunk atomically and flush it to disk before it becomes visible."""
    tmp = path.with_suffix(".tmp.npy")
    with tmp.open("wb") as fh:
        np.save(fh, arr)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)


def cache_key(image: ee.Image, grid: Grid, bands: list[str]) -> str:
    """Stable key for an image request on a grid."""
    payload = "|".join([image.serialize(), grid.crs, repr(tuple(grid.transform)[:6]), *bands])
    return hashlib.sha256(payload.encode()).hexdigest()[:20]


def download(
    image: ee.Image,
    grid: Grid,
    bands: list[str],
    *,
    dtype: str,
    nodata: float,
    chunk_px: int = DEFAULT_CHUNK_PX,
    workers: int = 4,
    cache_root: Path | None = None,
    encode: Callable[[np.ndarray], np.ndarray] | None = None,
    out_fill: float | None = None,
    out_bands: int | None = None,
) -> np.ndarray:
    """Download ``bands`` of ``image`` on ``grid`` as ``(bands, height, width)``.

    Masked pixels become ``nodata``. Chunks are cached as ``.npy`` files.

    ``encode`` (optional) converts each float chunk to the final ``dtype`` as it arrives, so
    large grids never hold a full float32 copy in memory (the 10 m RGB grid is ~2.9 GB as
    float32 but ~0.7 GB as uint8). ``out_fill`` is the initial value of the output array
    (default ``nodata``). ``out_bands`` is the band count ``encode`` returns (default: one
    per downloaded band), e.g. 1 when ``encode`` turns 43 features into a probability.
    """
    image = image.select(bands).unmask(nodata, sameFootprint=False).toFloat()
    key = cache_key(image, grid, bands)
    cache = (cache_root or reference_dir() / "gee_cache") / key
    cache.mkdir(parents=True, exist_ok=True)
    fill = nodata if out_fill is None else out_fill
    n_out = out_bands if out_bands is not None else len(bands)
    out = np.full((n_out, grid.height, grid.width), fill, dtype=dtype)
    windows = list(chunk_windows(grid, chunk_px))

    def fetch(window: tuple[int, int, int, int]) -> tuple[tuple[int, int, int, int], np.ndarray]:
        path = cache / f"{window[0]}_{window[1]}.npy"
        arr = _load_cached(path, window)
        if arr is not None:
            return window, arr
        arr = _request(image, grid, window, bands)
        _save_cached(path, arr)
        return window, arr

    cached = sum((cache / f"{w[0]}_{w[1]}.npy").exists() for w in windows)
    log.info("GEE download %s: %d chunks (%d cached)", key, len(windows), cached)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for (r, c, h, w), arr in pool.map(fetch, windows):
            chunk = encode(arr) if encode is not None else arr
            out[:, r : r + h, c : c + w] = chunk.astype(dtype, copy=False)
    return out


def _chunk(
    image: ee.Image,
    grid: Grid,
    bands: list[str],
    cache: Path,
    window: tuple[int, int, int, int],
) -> np.ndarray:
    """One cached chunk of an already prepared image (same cache layout as ``download``)."""
    path = cache / f"{window[0]}_{window[1]}.npy"
    cached = _load_cached(path, window)
    if cached is not None:
        return cached
    arr = _request(image, grid, window, bands)
    _save_cached(path, arr)
    return arr


def download_stacked(
    parts: list[tuple[ee.Image, list[str]]],
    grid: Grid,
    *,
    dtype: str,
    nodata: float,
    encode: Callable[[np.ndarray], np.ndarray],
    out_bands: int,
    out_fill: float,
    chunk_px: int = DEFAULT_CHUNK_PX,
    workers: int = 4,
) -> np.ndarray:
    """Like ``download`` for several images whose chunks are cached separately.

    Each window's chunks of all ``parts`` are concatenated along the band axis (in order) and
    passed to ``encode``. A part that was downloaded before with the same image, grid, bands and
    chunk size is read from its existing cache, so adding inputs to a model only fetches the new
    ones (§11: never recompute).
    """
    prepared = []
    for image, bands in parts:
        img = image.select(bands).unmask(nodata, sameFootprint=False).toFloat()
        cache = reference_dir() / "gee_cache" / cache_key(img, grid, bands)
        cache.mkdir(parents=True, exist_ok=True)
        prepared.append((img, bands, cache))
    windows = list(chunk_windows(grid, chunk_px))
    for _, bands, cache in prepared:
        cached = sum((cache / f"{w[0]}_{w[1]}.npy").exists() for w in windows)
        log.info(
            "GEE stacked part %s (%d bands): %d chunks (%d cached)",
            cache.name,
            len(bands),
            len(windows),
            cached,
        )
    out = np.full((out_bands, grid.height, grid.width), out_fill, dtype=dtype)

    def fetch(window: tuple[int, int, int, int]) -> tuple[tuple[int, int, int, int], np.ndarray]:
        arrays = [_chunk(img, grid, bands, cache, window) for img, bands, cache in prepared]
        return window, np.concatenate(arrays, axis=0)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for (r, c, h, w), arr in pool.map(fetch, windows):
            out[:, r : r + h, c : c + w] = encode(arr).astype(dtype, copy=False)
    return out

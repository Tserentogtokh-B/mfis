"""Hansen tile naming (upper-left corner convention)."""

from __future__ import annotations

from pipelines.ingest.hansen import tile_url, tiles_for_bbox


def test_khentii_bbox_needs_two_tiles() -> None:
    assert tiles_for_bbox(108.0, 46.5, 112.5, 49.9) == ["50N_100E", "50N_110E"]


def test_bbox_crossing_50n_adds_northern_row() -> None:
    assert tiles_for_bbox(105.0, 49.0, 106.0, 50.5) == ["50N_100E", "60N_100E"]


def test_western_and_southern_labels() -> None:
    assert tiles_for_bbox(-5.0, -15.0, -4.0, -14.0) == ["10S_010W"]


def test_tile_url_uses_pinned_version() -> None:
    url = tile_url("treecover2000", "50N_100E")
    assert url.endswith("GFC-2025-v1.13/Hansen_GFC-2025-v1.13_treecover2000_50N_100E.tif")

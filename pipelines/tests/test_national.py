"""National layer helpers: WorldCover tiles, tree share and per-zone sums."""

from __future__ import annotations

import numpy as np

from pipelines.layers.national import NODATA, tree_share, worldcover_tile_names, zone_sums


def test_worldcover_tiles_cover_mongolia_bbox() -> None:
    names = worldcover_tile_names((87.74, 41.58, 119.93, 52.15))
    assert names[0] == "N39E087"
    assert "N51E117" in names
    assert len(names) == 5 * 11


def test_tree_share_marks_nodata() -> None:
    wc = np.array([[10, 30, 0, 10]], dtype=np.uint8)
    assert tree_share(wc).tolist() == [[100, 0, NODATA, 100]]


def test_zone_sums_counts_area_tree_and_loss() -> None:
    ids = np.array([[1, 1, 2, 0]], dtype=np.int32)
    share = np.array([[100, 50, NODATA, 100]], dtype=np.uint8)
    loss = np.array([[0, 19, 25, 3]], dtype=np.uint8)
    count, tree, by_year = zone_sums(ids, share, loss, 2)
    assert count.tolist() == [0, 2, 1]  # zone 0 = outside, ignored
    assert tree.tolist() == [0.0, 1.5, 0.0]  # zone 2 has no WorldCover data
    assert by_year[1, 19] == 1
    assert by_year[2, 25] == 1
    assert by_year.sum() == 2  # the loss outside every zone is not counted

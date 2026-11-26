"""Config files are complete and consistent with CLAUDE.md §4, §7."""

from __future__ import annotations

from pipelines.common.config import load_config, load_datasets


def test_every_dataset_has_license_and_title() -> None:
    for slug, ds in load_datasets().items():
        assert ds.get("title"), slug
        assert ds.get("license") or ds.get("levels"), slug
        assert isinstance(ds.get("verified"), bool), slug


def test_mandatory_attributions_present() -> None:
    ds = load_datasets()
    for slug in (
        "sentinel2_l2a",
        "copernicus_dem_glo30",
        "esa_worldcover",
        "hansen_gfc",
        "era5_land",
        "soilgrids",
        "firms_viirs",
        "osm",
    ):
        assert ds[slug].get("attribution"), slug


def test_landtrendr_parameters_match_spec() -> None:
    lt = load_config()["m02_change"]["landtrendr"]
    assert lt == {
        "maxSegments": 6,
        "spikeThreshold": 0.9,
        "vertexCountOvershoot": 3,
        "preventOneYearRecovery": True,
        "recoveryThreshold": 0.25,
        "pvalThreshold": 0.05,
        "bestModelProportion": 0.75,
        "minObservationsNeeded": 6,
    }


def test_dnbr_thresholds_key_benson() -> None:
    classes = load_config()["m02_change"]["dnbr_classes"]
    assert [classes[k] for k in ("low", "moderate_low", "moderate_high", "high")] == [
        0.10,
        0.27,
        0.44,
        0.66,
    ]


def test_crs_choices() -> None:
    crs = load_config()["crs"]
    assert crs["equal_area"] == "EPSG:6933"
    assert crs["storage_utm_khentii"] == "EPSG:32649"

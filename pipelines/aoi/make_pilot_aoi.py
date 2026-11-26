"""Build the pilot AOI (``data/aoi/pilot.geojson``) and the admin-unit search layer.

Pilot A (CLAUDE.md §2, §14): the forested north of Khentii aimag, ~10,000 km².

Selection rule (deterministic, documented in docs/methods.md):
1. Sums (ADM2) of the target aimag = ADM2 polygons whose representative point lies inside
   the aimag (ADM1) polygon.
2. Forest fraction per sum from Hansen v1.13 ``treecover2000 >= threshold`` (see
   ``forest_fraction.py``).
3. Enumerate every *connected* combination of up to ``max_sums`` adjacent sums whose total
   area lies within ``target x area_tolerance`` and pick the one with the largest forest
   area (ties: closer to the target area).

Usage (from the repo root, inside the pipelines container)::

    python -m pipelines.aoi.make_pilot_aoi --aimag Khentii --target-km2 10000
"""

from __future__ import annotations

import argparse
import difflib
import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from shapely import make_valid
from shapely.geometry import MultiPolygon, mapping
from shapely.ops import unary_union

from pipelines.aoi.forest_fraction import forest_fraction
from pipelines.common.config import aoi_dir, load_config, load_datasets
from pipelines.common.geo import area_km2, equal_area_crs
from pipelines.ingest.geoboundaries import fetch_level
from pipelines.ingest.hansen import fetch_tiles
from pipelines.ingest.osm_admin import fetch_admin_names

log = logging.getLogger("make_pilot_aoi")

ADJACENCY_BUFFER_M = 100.0
SIMPLIFY_TOLERANCE_DEG = 0.0008  # ~60-90 m; display/search layer only
COORD_PRECISION = 5
NAME_SEARCH_DEG = 1.0  # fallback name search radius (degrees, planar; approximate)
NAME_MIN_SCORE = 0.75


def _norm_latin(name: str) -> str:
    """Normalise Mongolian Latin spellings (geoBoundaries 'Mo'ron', 'Cenxermandal' vs OSM
    'Mörön', 'Tsenkhermandal') so they can be compared."""
    s = name.casefold()
    for src, dst in (("ö", "o"), ("ü", "u"), ("ä", "a"), ("kh", "x"), ("ts", "c"), ("'", "")):
        s = s.replace(src, dst)
    s = re.sub(r"\b(sum|soum|aimag|aimak|province|district)\b", "", s)
    return re.sub(r"[^a-z]", "", s)


def _name_score(osm_name: str | None, latin_name: str) -> float:
    if not osm_name:
        return 0.0
    return difflib.SequenceMatcher(None, _norm_latin(osm_name), _norm_latin(latin_name)).ratio()


def _best_name_match(
    candidates: pd.DataFrame, latin_name: str, min_score: float = 0.0
) -> pd.Series | None:
    """Pick the OSM relation whose English name best matches a geoBoundaries name."""
    if candidates.empty:
        return None
    scores = candidates["name_en"].map(lambda n: _name_score(n, latin_name))
    if scores.max() < min_score:
        return None
    return candidates.loc[scores.idxmax()]


def attach_mongolian_names(
    units: gpd.GeoDataFrame, osm: gpd.GeoDataFrame, admin_level: int
) -> gpd.GeoDataFrame:
    """Add ``name_mn`` to geoBoundaries units from OSM relation centres.

    Pass 1: OSM centres inside the unit polygon (best name match).
    Pass 2: for units still unnamed (an OSM bbox centre can fall outside a concave unit, e.g.
    Töv aimag's centre lies in Ulaanbaatar), OSM centres within ``NAME_SEARCH_DEG`` whose
    normalised Latin name matches with score >= ``NAME_MIN_SCORE``.
    """
    pts = osm[osm["admin_level"] == admin_level]
    joined = gpd.sjoin(pts, units[["shapeID", "geometry"]], predicate="within", how="inner")
    names: dict[str, str | None] = {}
    for shape_id, row in units.set_index("shapeID").iterrows():
        cands = joined[joined["shapeID"] == shape_id]
        best = _best_name_match(cands, str(row["shapeName"]))
        names[str(shape_id)] = None if best is None else best["name_mn"]
    for shape_id, row in units.set_index("shapeID").iterrows():
        if names[str(shape_id)]:
            continue
        near = pts[pts.distance(row.geometry) <= NAME_SEARCH_DEG]
        best = _best_name_match(near, str(row["shapeName"]), min_score=NAME_MIN_SCORE)
        if best is not None:
            names[str(shape_id)] = best["name_mn"]
    out = units.copy()
    out["name_mn"] = out["shapeID"].map(names)
    missing = int(out["name_mn"].isna().sum())
    if missing:
        log.warning(
            "level %d: %d units without OSM Cyrillic name (Latin used)", admin_level, missing
        )
    out["name_mn"] = out["name_mn"].fillna(out["shapeName"])
    return out


def sums_in_aimag(adm1: gpd.GeoDataFrame, adm2: gpd.GeoDataFrame, aimag: str) -> gpd.GeoDataFrame:
    """ADM2 units whose representative point falls inside the named ADM1 unit."""
    match = adm1[adm1["shapeName"].str.casefold() == aimag.casefold()]
    if match.empty:
        msg = f"aimag {aimag!r} not found; available: {sorted(adm1['shapeName'])}"
        raise ValueError(msg)
    aimag_geom = match.geometry.iloc[0]
    inside = adm2.geometry.representative_point().within(aimag_geom)
    return adm2[inside].copy()


def adjacency(sums: gpd.GeoDataFrame) -> dict[str, set[str]]:
    """Map each sum id to the ids of sums sharing a border (100 m tolerance)."""
    projected = sums.to_crs(equal_area_crs())
    buffered = projected.geometry.buffer(ADJACENCY_BUFFER_M)
    ids = list(sums["shapeID"])
    neighbours: dict[str, set[str]] = {}
    for i, sid in enumerate(ids):
        hits = buffered.intersects(buffered.iloc[i]).to_numpy()
        neighbours[sid] = {ids[j] for j, hit in enumerate(hits) if hit and j != i}
    return neighbours


def connected_combinations(
    neighbours: dict[str, set[str]], area: dict[str, float], max_size: int, max_area: float
) -> set[frozenset[str]]:
    """All connected sets of at most ``max_size`` units with total area <= ``max_area``."""
    found: set[frozenset[str]] = set()
    frontier = {frozenset([s]) for s in neighbours if area[s] <= max_area}
    while frontier:
        found |= frontier
        grown: set[frozenset[str]] = set()
        for combo in frontier:
            if len(combo) >= max_size:
                continue
            total = sum(area[s] for s in combo)
            for nb in set().union(*(neighbours[s] for s in combo)) - combo:
                if total + area[nb] <= max_area:
                    grown.add(combo | {nb})
        frontier = grown - found
    return found


def select_sums(
    sums: gpd.GeoDataFrame, target_km2: float, tolerance: tuple[float, float], max_sums: int
) -> tuple[list[str], pd.DataFrame]:
    """Pick the connected combination with the most forest area (module docstring, step 3).

    Returns:
        The chosen sum ids and a table of the ten best candidate combinations.
    """
    neighbours = adjacency(sums)
    area = dict(zip(sums["shapeID"], sums["area_km2"], strict=True))
    forest = dict(zip(sums["shapeID"], sums["forest_km2"].fillna(0.0), strict=True))
    lo, hi = tolerance[0] * target_km2, tolerance[1] * target_km2
    combos = [
        c
        for c in connected_combinations(neighbours, area, max_sums, hi)
        if sum(area[s] for s in c) >= lo
    ]
    if not combos:
        msg = f"no connected combination of sums within {lo:.0f}-{hi:.0f} km²"
        raise ValueError(msg)
    names = dict(zip(sums["shapeID"], sums["name_mn"], strict=True))
    table = pd.DataFrame(
        {
            "sums": [" + ".join(sorted(names[s] for s in c)) for c in combos],
            "area_km2": [sum(area[s] for s in c) for c in combos],
            "forest_km2": [sum(forest[s] for s in c) for c in combos],
            "ids": [sorted(c) for c in combos],
        }
    )
    table["forest_fraction"] = table["forest_km2"] / table["area_km2"]
    table["target_gap_km2"] = (table["area_km2"] - target_km2).abs()
    table = table.sort_values(["forest_km2", "target_gap_km2"], ascending=[False, True])
    best = list(table["ids"].iloc[0])
    best.sort(key=lambda s: -forest[s])
    return best, table.head(10).reset_index(drop=True)


def _round_coords(geom_json: dict[str, Any], ndigits: int) -> dict[str, Any]:
    def rnd(obj: Any) -> Any:
        if isinstance(obj, (list, tuple)):
            return [rnd(o) for o in obj]
        if isinstance(obj, float):
            return round(obj, ndigits)
        return obj

    return {**geom_json, "coordinates": rnd(geom_json["coordinates"])}


def write_admin_units(
    adm0: gpd.GeoDataFrame, adm1: gpd.GeoDataFrame, adm2: gpd.GeoDataFrame, dest: Path
) -> None:
    """Write the simplified admin-unit layer loaded by ``manage.py load_admin_units``."""
    parent_of: dict[str, str] = {}
    for _, unit in adm2.iterrows():
        pt = unit.geometry.representative_point()
        hit = adm1[adm1.contains(pt)]
        if not hit.empty:
            parent_of[str(unit["shapeID"])] = str(hit["shapeID"].iloc[0])
    country_id = str(adm0["shapeID"].iloc[0])
    features = []
    for level_name, gdf in (("country", adm0), ("aimag", adm1), ("sum", adm2)):
        for _, unit in gdf.iterrows():
            sid = str(unit["shapeID"])
            parent = None
            if level_name == "aimag":
                parent = country_id
            elif level_name == "sum":
                parent = parent_of.get(sid)
            geom = make_valid(
                unit.geometry.simplify(SIMPLIFY_TOLERANCE_DEG, preserve_topology=True)
            )
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "code": sid,
                        "iso": unit.get("shapeISO") or None,
                        "name_mn": unit.get("name_mn") or unit["shapeName"],
                        "name_en": unit["shapeName"],
                        "level": level_name,
                        "parent_code": parent,
                    },
                    "geometry": _round_coords(mapping(geom), COORD_PRECISION),
                }
            )
    attribution = load_datasets()["geoboundaries_mng"]["attribution"]
    fc = {"type": "FeatureCollection", "attribution": attribution, "features": features}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        json.dumps(fc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    log.info("wrote %s (%d units)", dest, len(features))


def build(
    aimag: str,
    target_km2: float,
    threshold_pct: int,
    out_dir: Path,
    tolerance: tuple[float, float] = (0.8, 1.3),
    max_sums: int = 5,
) -> dict[str, Any]:
    """Run the full AOI build; returns the pilot feature properties."""
    adm0, _ = fetch_level("ADM0")
    adm1, _ = fetch_level("ADM1")
    adm2, _ = fetch_level("ADM2")
    osm = fetch_admin_names()
    adm1 = attach_mongolian_names(adm1, osm, admin_level=4)
    adm2 = attach_mongolian_names(adm2, osm, admin_level=6)
    adm0 = adm0.assign(name_mn="Монгол Улс")

    sums = sums_in_aimag(adm1, adm2, aimag)
    sums["area_km2"] = area_km2(sums)
    minx, miny, maxx, maxy = (float(v) for v in sums.total_bounds)
    tiles = fetch_tiles("treecover2000", (minx, miny, maxx, maxy))
    fr = forest_fraction(sums, tiles, threshold_pct=threshold_pct)
    sums = sums.join(fr)
    sums["forest_km2"] = sums["area_km2"] * sums["forest_fraction"]

    chosen, candidates = select_sums(sums, target_km2, tolerance, max_sums)
    log.info("top candidate combinations:\n%s", candidates.drop(columns="ids").to_string())
    sel = sums[sums["shapeID"].isin(chosen)].copy()
    sel["order"] = sel["shapeID"].map({s: i for i, s in enumerate(chosen)})
    sel = sel.sort_values("order")

    ranking = sums.drop(columns="geometry").sort_values("forest_fraction", ascending=False)
    ranking["selected"] = ranking["shapeID"].isin(chosen)
    out_dir.mkdir(parents=True, exist_ok=True)
    ranking.to_csv(out_dir / "pilot_selection.csv", index=False)
    candidates.to_csv(out_dir / "pilot_candidates.csv", index=False)

    union = make_valid(unary_union(list(sel.geometry)))
    if union.geom_type == "Polygon":
        union = MultiPolygon([union])
    total_km2 = float(sel["area_km2"].sum())
    forest_km2 = float(sel["forest_km2"].sum())
    aimag_mn = str(
        adm1.loc[adm1["shapeName"].str.casefold() == aimag.casefold(), "name_mn"].iloc[0]
    )
    props: dict[str, Any] = {
        "id": f"pilot_{aimag.lower()}",
        "name_mn": f"{aimag_mn} — туршилтын бүс",
        "name_en": f"{aimag} pilot area",
        "source": "admin",
        "area_km2": round(total_km2, 1),
        "hansen_forest_km2": round(forest_km2, 1),
        "hansen_forest_fraction": round(forest_km2 / total_km2, 4),
        "treecover_threshold_pct": threshold_pct,
        "sums": [
            {
                "code": r.shapeID,
                "name_mn": r.name_mn,
                "name_en": r.shapeName,
                "area_km2": round(float(r.area_km2), 1),
                "forest_fraction": round(float(r.forest_fraction), 4),
            }
            for r in sel.itertuples()
        ],
        "method": "max forest area over connected sum combinations; Hansen v1.13 "
        f"treecover2000 >= {threshold_pct} % (pipelines/aoi/make_pilot_aoi.py)",
        "sources": ["geoboundaries_mng", "hansen_gfc", "osm"],
        "created_on": datetime.now(UTC).date().isoformat(),
    }
    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": props, "geometry": _round_coords(mapping(union), 6)}
        ],
    }
    pilot_path = out_dir / "pilot.geojson"
    pilot_path.write_text(json.dumps(fc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log.info(
        "wrote %s: %.0f km², forest %.1f %%", pilot_path, total_km2, 100 * forest_km2 / total_km2
    )

    write_admin_units(adm0, adm1, adm2, out_dir / "admin_units.geojson")
    return props


def main(argv: list[str] | None = None) -> None:
    """CLI entry point."""
    cfg = load_config()["aoi"]
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--aimag", default="Khentii")
    parser.add_argument("--target-km2", type=float, default=float(cfg["target_area_km2"]))
    parser.add_argument("--threshold", type=int, default=int(cfg["treecover_threshold_pct"]))
    parser.add_argument("--out-dir", type=Path, default=aoi_dir())
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    lo, hi = (float(x) for x in cfg["area_tolerance"])
    props = build(
        args.aimag,
        args.target_km2,
        args.threshold,
        args.out_dir,
        tolerance=(lo, hi),
        max_sums=int(cfg["max_sums"]),
    )
    summary = {k: v for k, v in props.items() if k != "sums"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for s in props["sums"]:
        pct = 100 * s["forest_fraction"]
        print(f"  {s['name_mn']:<20} {s['area_km2']:>9.1f} km²  forest {pct:5.1f} %")


if __name__ == "__main__":
    main()

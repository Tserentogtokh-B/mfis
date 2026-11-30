"""Module 01 forest / non-forest baseline: sample, Random Forest, spatial block CV (§7.2, §8).

1. Stratified sample of silver labels with the 43 features (``m01_gee.stratified_samples``),
   downloaded with ``ee.data.computeFeatures`` and cached as CSV.
2. 10 x 10 km blocks in the storage UTM zone -> ``GroupKFold(k=5)`` (never random pixels).
3. ``RandomForestClassifier`` (``rf_trees`` trees, balanced class weights, fixed seed):
   pooled out-of-fold OA, F1, UA/PA per class, Cohen's kappa (reported only for reference).
4. Writes ``data/reference/m01/metrics.json``, ``docs/model_cards/m01.md`` and the model
   registry manifest ``data/models/registry.json`` (loaded by ``manage.py load_models``).

The metrics compare against *silver labels* held out by space; they are an internal skill
check, not the map accuracy required by §8 (that needs the interpreted reference sample).

Usage::

    python -m pipelines.models.m01_train
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import ee
import joblib
import numpy as np
import pandas as pd
from pyproj import Transformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import cohen_kappa_score, confusion_matrix, f1_score
from sklearn.model_selection import GroupKFold

from pipelines.common.config import REPO_ROOT, data_dir, load_config, reference_dir
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.models import registry
from pipelines.models.m01_gee import (
    embedding_at,
    feature_names,
    label_points,
    s2_features_at,
    sample_cached,
    use_embedding,
)

log = logging.getLogger("m01_train")

MODEL_NAME = "m01_rf_forest"
# v1: 43 S2 / terrain features; v2: + AlphaEarth embedding (m01_mapping.model_version).
MODEL_VERSION = str(load_config()["m01_mapping"].get("model_version", "v1"))


def block_ids(lon: np.ndarray, lat: np.ndarray, crs: str, block_m: float) -> np.ndarray:
    """10 km block id ``"<col>_<row>"`` of each point in the storage UTM zone (§8)."""
    x, y = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
    cols = np.floor(np.asarray(x) / block_m).astype(int)
    rows = np.floor(np.asarray(y) / block_m).astype(int)
    return np.array([f"{c}_{r}" for c, r in zip(cols, rows, strict=True)])


def download_samples(year: int, seed: int, batch: int = 500) -> pd.DataFrame:
    """Silver-label points, then features in batches (each cached; interactive-size calls)."""
    root = reference_dir() / "m01" / f"samples_{year}_seed{seed}"
    root.mkdir(parents=True, exist_ok=True)
    region = aoi_geometry()
    pts_path = root / "points.csv"
    if pts_path.exists():
        pts = pd.read_csv(pts_path)
    else:
        fc = label_points(region, seed).map(
            lambda f: f.set(
                {
                    "lon": f.geometry().coordinates().get(0),
                    "lat": f.geometry().coordinates().get(1),
                }
            )
        )
        pts = ee.data.computeFeatures({"expression": fc, "fileFormat": "PANDAS_DATAFRAME"})
        pts = pts[["lon", "lat", "label"]]
        pts.to_csv(pts_path, index=False)
        log.info("label points: %s", pts["label"].value_counts().to_dict())
    parts = []
    for i in range(0, len(pts), batch):
        part_path = root / f"features_{i:06d}.csv"
        if not part_path.exists():
            chunk = pts.iloc[i : i + batch]
            fc = ee.FeatureCollection(
                [
                    ee.Feature(
                        ee.Geometry.Point([r.lon, r.lat]), {"pid": int(idx), "label": int(r.label)}
                    )
                    for idx, r in chunk.iterrows()
                ]
            )
            got = ee.data.computeFeatures(
                {"expression": s2_features_at(fc, region, year), "fileFormat": "PANDAS_DATAFRAME"}
            )
            got = got.drop(columns=[c for c in ("geo",) if c in got.columns])
            got.to_csv(part_path, index=False)
            log.info("features %d-%d: %d rows", i, i + len(chunk), len(got))
        parts.append(pd.read_csv(part_path))
    feats = pd.concat(parts, ignore_index=True)
    return feats.merge(pts.reset_index(names="pid")[["pid", "lon", "lat"]], on="pid")


def training_frame(year: int, seed: int) -> pd.DataFrame:
    """Silver-label points with the model's features (S2 cache + embedding cache if enabled)."""
    df = download_samples(year, seed)
    if not use_embedding():
        return df
    emb_year = int(load_config()["m01_mapping"]["embedding_year"])
    df = df.assign(pid=df["pid"].astype(str))
    emb = sample_cached(
        df[["pid", "lon", "lat"]],
        "pid",
        reference_dir() / "m01" / f"samples_{year}_seed{seed}" / f"embedding_{emb_year}",
        embedding_at,
        aoi_geometry(),
        emb_year,
    )
    return df.merge(emb, on="pid", how="left")


def oof_predictions(
    x: np.ndarray, y: np.ndarray, groups: np.ndarray, *, trees: int, seed: int, folds: int
) -> tuple[np.ndarray, np.ndarray]:
    """Out-of-fold class predictions and forest probabilities with GroupKFold by block."""
    pred = np.zeros_like(y)
    prob = np.zeros(y.shape, dtype=float)
    for train, test in GroupKFold(n_splits=folds).split(x, y, groups):
        rf = RandomForestClassifier(
            n_estimators=trees, class_weight="balanced", n_jobs=-1, random_state=seed
        )
        rf.fit(x[train], y[train])
        prob[test] = rf.predict_proba(x[test])[:, 1]
        pred[test] = (prob[test] >= 0.5).astype(int)
    return pred, prob


def class_metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, Any]:
    """OA, F1, kappa and user's / producer's accuracy per class (sample-based)."""
    cm = confusion_matrix(y, pred, labels=[0, 1])
    oa = float(np.trace(cm) / cm.sum())
    ua = {
        str(k): float(cm[k, k] / cm[:, k].sum()) if cm[:, k].sum() else float("nan") for k in (0, 1)
    }
    pa = {
        str(k): float(cm[k, k] / cm[k, :].sum()) if cm[k, :].sum() else float("nan") for k in (0, 1)
    }
    return {
        "n": int(cm.sum()),
        "oa": oa,
        "f1_forest": float(f1_score(y, pred, pos_label=1)),
        "kappa_reference_only": float(cohen_kappa_score(y, pred)),
        "user_accuracy": ua,
        "producer_accuracy": pa,
        "confusion_matrix_rows_true_cols_pred": cm.tolist(),
    }


def git_commit() -> str:
    """Short git commit of the repository (reproducibility, §8).

    Containers have no git: ``MFIS_GIT_COMMIT`` (set by the caller) takes precedence.
    """
    if os.environ.get("MFIS_GIT_COMMIT"):
        return os.environ["MFIS_GIT_COMMIT"]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main() -> None:
    """Sample, cross-validate, fit, and write metrics + model card + registry entry."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    mcfg = cfg["m01_mapping"]
    seed = int(cfg["validation"]["random_seed"])
    year = int(mcfg["feature_year"])
    df = training_frame(year, seed)
    feats = feature_names()
    df = df.dropna(subset=[*feats, "label"])
    x = df[feats].to_numpy(dtype=float)
    y = df["label"].to_numpy(dtype=int)
    block_m = float(cfg["validation"]["block_size_km"]) * 1000
    groups = block_ids(
        df["lon"].to_numpy(), df["lat"].to_numpy(), str(cfg["crs"]["storage_utm_khentii"]), block_m
    )
    folds = int(cfg["validation"]["cv_folds"])
    pred, prob = oof_predictions(x, y, groups, trees=int(mcfg["rf_trees"]), seed=seed, folds=folds)
    metrics = class_metrics(y, pred)
    lo, hi = (float(v) for v in mcfg["low_confidence_band"])
    metrics["low_confidence_share"] = float(np.mean((prob > lo) & (prob < hi)))
    rf = RandomForestClassifier(
        n_estimators=int(mcfg["rf_trees"]), class_weight="balanced", n_jobs=-1, random_state=seed
    ).fit(x, y)
    model_path = data_dir() / "models" / f"{MODEL_NAME}_{MODEL_VERSION}.joblib"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": rf, "features": feats}, model_path)
    importance = sorted(
        zip(feats, rf.feature_importances_, strict=True), key=lambda kv: kv[1], reverse=True
    )
    report = {
        "model": MODEL_NAME,
        "version": MODEL_VERSION,
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "random_seed": seed,
        "feature_year": year,
        "embedding_year": int(mcfg["embedding_year"]) if use_embedding() else None,
        "n_features": len(feats),
        "label": "silver labels (WorldCover 2021 + Dynamic World 2021 + Hansen v1.13 agreement)",
        "validation": f"GroupKFold(k={folds}) on {int(block_m / 1000)} km blocks; n_blocks="
        f"{len(set(groups))}",
        "class_counts": {
            str(k): int(v) for k, v in zip(*np.unique(y, return_counts=True), strict=True)
        },
        "metrics_vs_silver_labels": metrics,
        "top_features": [[n, round(float(v), 4)] for n, v in importance[:10]],
    }
    out_dir = reference_dir() / "m01"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_model_card(report)
    register(report)
    print(json.dumps({k: report[k] for k in ("class_counts", "validation")}, indent=2))
    print(json.dumps(metrics, indent=2))


CONFIDENCE_MN = {"high": "Өндөр", "medium": "Дунд", "low": "Бага"}


def _ci(acc: dict[str, Any], key: str) -> str:
    """Forest-class 95 % interval of ``acc[key]`` as text, or a dash."""
    ci = acc.get(key)
    return f"{ci[1][0]:.3f}–{ci[1][1]:.3f}" if ci else "—"


def reference_section(year: int) -> list[str]:
    """Model-card lines for the interpreted reference sample (``m01_accuracy.py`` output)."""
    path = reference_dir() / "m01" / f"reference_{year}" / "accuracy.json"
    if not path.exists():
        return ["- Лавлах түүвэр тэмдэглэгдээгүй байна; итгэлийн түвшин «Бага».", ""]
    acc = json.loads(path.read_text(encoding="utf-8"))
    if not acc.get("complete"):
        counts = acc.get("status_counts", {})
        return [f"- Тэмдэглэлт дуусаагүй: {counts}; итгэлийн түвшин «Бага».", ""]
    inter = acc.get("interpreters", {})
    lo, hi = acc["oa_ci95"]
    changed = int(acc.get("map_changed_samples", 0))
    # A re-made map is scored with Stehman (2014) on the strata of the sampled map (methods 1b.8).
    estimator = (
        f"Stehman 2014; түүвэр авсан зургаас {changed} цэг дээр өөр"
        if changed
        else "Olofsson 2014 eq. 5–7"
    )
    counts = acc.get(
        "sample_counts_rows_map_cols_reference", acc["confusion_rows_map_cols_reference"]
    )
    a_lo, a_hi = acc["forest_area_ci95_ha"]
    lines = [
        f"- {acc['n_used']} цэг (давхарласан санамсаргүй түүвэр, §7.8),"
        f" тэмдэглэх боломжгүй {acc['status_counts'].get('unusable', 0)}; эмхэтгэсэн"
        f" {acc.get('compiled_at', '—')}.",
        f"- OA {acc['oa']:.3f} (95% CI {lo:.3f}–{hi:.3f}); ой: UA {acc['users'][1]:.3f}"
        f" ({_ci(acc, 'users_ci95')}), PA {acc['producers'][1]:.3f}"
        f" ({_ci(acc, 'producers_ci95')}), F1 {acc['f1_forest']:.3f} ({estimator}).",
        f"- Ойн талбай {acc['forest_area_ha']:,.0f} га (95% CI {a_lo:,.0f}–{a_hi:,.0f}),"
        f" зураглагдсан нийт {acc['total_mapped_ha']:,.0f} га.",
        "- Талбай: UTM-ийн талбайн масштабаар засварласан нүдний талбай"
        f" {acc.get('cell_ha', 0.09):.6f} га (900 м² / k²).",
        f"- Алдааны матриц, түүврийн тоо (мөр = зураг, багана = лавлах; 0 ой бус, 1 ой): {counts}.",
        f"- Итгэлийн түвшин: {CONFIDENCE_MN.get(acc['confidence'], acc['confidence'])}.",
    ]
    han = acc.get("hansen_accuracy")
    if han:
        lines += [
            f"- Харьцуулалт — Hansen-д суурилсан ой (treecover2000 ≥ 10%, хорогдолгүй), ижил"
            f" түүврээр (Stehman 2014): OA {han['oa']:.3f}, ой UA {han['users_forest']:.3f},"
            f" PA {han['producers_forest']:.3f} — сийрэг шинэсэн ойн ихэнхийг алддаг.",
        ]
    wc = acc.get("worldcover_accuracy")
    if wc:
        lines += [
            f"- Харьцуулалт — ESA WorldCover 2021 «мод», ижил түүврээр: OA {wc['oa']:.3f},"
            f" ой UA {wc['users_forest']:.3f}, PA {wc['producers_forest']:.3f} — улсын хэмжээний"
            " давхаргад ашигласан (methods 3d).",
        ]
    if inter.get("n_interpreters") == 1:
        lines += [
            "- **§8-аас зөрүү:** лавлах цэгийг нэг хүн тэмдэглэсэн (хоёр дахь хүн байхгүй,",
            "  2026-11-27-ны шийдвэр). Тэмдэглэгч хоорондын тохирлыг тооцох боломжгүй тул",
            "  итгэлийн түвшинг «Дунд»-аас дээш гаргахгүй.",
        ]
    return [*lines, ""]


def write_model_card(report: dict[str, Any]) -> Path:
    """docs/model_cards/m01.md from the template sections (§9.4)."""
    m = report["metrics_vs_silver_labels"]
    lines = [
        f"# Загварын карт — {report['model']} {report['version']}",
        "",
        "## Зорилго",
        "Туршилтын бүсийн ой / ой бус зураг (модуль 01, §7.2). Талбайн тоог зөвхөн лавлах",
        "түүврээр (Olofsson 2014) тооцно; пиксел тоолохгүй.",
        "",
        "## Өгөгдөл",
        f"- Шинж чанар: {report['feature_year']} оны 3 улирлын Sentinel-2 композит",
        "  (8 суваг + 5 индекс) + Copernicus DEM рельеф = 43 шинж"
        + (
            f"; + AlphaEarth Satellite Embedding {report['embedding_year']} (64 суваг)"
            f" = {report['n_features']} шинж."
            if report.get("embedding_year")
            else "."
        ),
        f"- Шошго: {report['label']}; анги: {report['class_counts']}.",
        f"- Seed {report['random_seed']}, git {report['git_commit']},",
        f"  сургасан {report['trained_at']}.",
        "",
        "## Арга",
        "Random Forest (scikit-learn), ангийн жин тэнцвэржүүлсэн. Газрын зургийг яг энэ",
        "загвараар 30 м-ийн торонд таамаглана (pipelines/models/m01_predict.py).",
        "",
        "## Хэмжуур (мөнгөн шошготой харьцуулсан, орон зайн блок CV)",
        f"- {report['validation']}",
        f"- OA {m['oa']:.3f}, F1 (ой) {m['f1_forest']:.3f},",
        f"  κ (лавлах) {m['kappa_reference_only']:.3f}",
        f"- UA ой {m['user_accuracy']['1']:.3f}, PA ой {m['producer_accuracy']['1']:.3f}",
        f"- Магадлал 0.4–0.6 (итгэл бага) хувь: {m['low_confidence_share']:.3f}",
        "",
        "## Хэмжуур (лавлах түүвэр, давхаргаар жинлэсэн — Olofsson 2014 / Stehman 2014)",
        *reference_section(int(report["feature_year"])),
        "## Хязгаарлалт",
        "- Мөнгөн шошго нь гурван бүтээгдэхүүн санал нийлсэн «итгэлтэй» пикселүүд —",
        "  ойн зах, сийрэг шинэс, залуу ой дутуу төлөөлөгдөнө; дээрх хэмжуур бодит газрын",
        "  зургийн нарийвчлалаас",
        "  өндөр гарах магадлалтай.",
        "- §8-ын OA ≥ 90% шалгуурыг зөвхөн лавлах түүврээр баталгаажуулна; UI-ийн итгэлийн",
        "  түвшин лавлах түүврийн OA-аас автоматаар тогтоно.",
        "",
        "## Хэрэглэж болохгүй нөхцөл",
        "- Албан ёсны ойн сангийн бүртгэл, хууль эрх зүйн шийдвэрт шууд ашиглахгүй.",
        "- Туршилтын бүсээс гадна дахин сургалтгүйгээр хэрэглэхгүй.",
        "",
        "## Гол шинжүүд (impurity importance)",
        *[f"- {n}: {v}" for n, v in report["top_features"]],
        "",
    ]
    path = REPO_ROOT / "docs" / "model_cards" / "m01.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def register(report: dict[str, Any]) -> Path:
    """Upsert this model (card + brief) in ``data/models/registry.json``."""
    return registry.upsert("m01", MODEL_NAME, MODEL_VERSION, report)


if __name__ == "__main__":
    main()

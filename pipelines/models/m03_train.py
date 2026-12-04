"""Module 03 fire susceptibility: XGBoost, event-level CV, calibration, holdout (§7.4, §8).

1. Samples from ``m03_region`` over the training region (Khentii, Selenge, Töv + enclaves):
   MODIS burned forest 2001-2023 (training) and VIIRS forest detections 2024-2026 (temporal
   holdout), each with 1:3 random forest negatives per year. The holdout is reported for the
   whole region (primary, decides publication) and for the pilot AOI alone.
2. Candidate designs (feature set x sample weighting, ``m03_risk.candidates``) are compared by
   **leave-one-fire-year-out** ROC-AUC on training years only: a fire year is one or a few
   events, so this measures transfer to an unseen event. 10 km block CV is also reported, but
   pixels of one fire fall into several blocks, so it is optimistic (docs/methods.md 3.1).
3. The best candidate's leave-one-year-out scores fit the isotonic calibration; the final
   model is trained on all training years and evaluated once on the holdout. ROC-AUC and PR-AUC
   use the raw model score (the map ranks the raw score; isotonic steps create ties that would
   change the AUC), Brier and the calibration curve use the calibrated probability. 95 % CIs
   come from a cluster bootstrap over 10 km blocks (fire pixels of one event are not
   independent, so an iid bootstrap would be too narrow). §8 target AUC >= 0.80.
4. SHAP (TreeExplainer) global mean |SHAP| and partial dependence of the top 3 features.
5. Writes ``data/reference/m03/metrics.json``, ``docs/model_cards/m03.md``, the model bundle
   ``data/models/m03_xgb_susceptibility_v3.joblib`` and the registry entry.

Calibrated probabilities refer to the 1:3 case-control design (prevalence 0.25): they rank
locations (relative susceptibility), not an absolute annual probability.

Usage::

    python -m pipelines.models.m03_train
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.calibration import calibration_curve
from sklearn.inspection import partial_dependence
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from xgboost import XGBClassifier

from pipelines.aoi.region import load_training_region
from pipelines.common.config import REPO_ROOT, data_dir, load_config, reference_dir
from pipelines.gee.session import initialize
from pipelines.models import registry
from pipelines.models.m01_train import git_commit
from pipelines.models.m03_region import CLIMATE, FEATURES, LABELS_MN
from pipelines.models.m03_region import build as build_samples
from pipelines.validation.m01_accuracy import confidence_level

log = logging.getLogger("m03_train")

MODEL_NAME = "m03_xgb_susceptibility"
MODEL_VERSION = "v3"

FEATURE_SETS = {
    "all": FEATURES,
    "no_climatology": [f for f in FEATURES if f not in CLIMATE],
}


def holdout_scores(
    y: np.ndarray, raw: np.ndarray, cal: np.ndarray, groups: np.ndarray, n_boot: int, seed: int
) -> dict[str, Any] | None:
    """Scores with block-bootstrap CIs, or None when a class has fewer than 2 samples."""
    if min(int((y == 1).sum()), int((y == 0).sum())) < 2:
        return None
    return {
        **scores(y, raw, cal),
        "ci95": bootstrap_ci(y, raw, cal, groups, n_boot, seed),
        "positives": int((y == 1).sum()),
        "negatives": int((y == 0).sum()),
        "blocks": int(np.unique(groups).size),
    }


def make_model(params: dict[str, Any], seed: int) -> XGBClassifier:
    """XGBoost binary:logistic with the configured hyper-parameters (§7.4)."""
    return XGBClassifier(
        objective="binary:logistic",
        eval_metric="logloss",
        tree_method="hist",
        random_state=seed,
        n_jobs=-1,
        **params,
    )


def scores(y: np.ndarray, raw: np.ndarray, cal: np.ndarray) -> dict[str, float]:
    """ROC-AUC and PR-AUC (average precision) of the raw score; Brier of the calibrated one."""
    return {
        "roc_auc": float(roc_auc_score(y, raw)),
        "pr_auc": float(average_precision_score(y, raw)),
        "brier": float(brier_score_loss(y, cal)),
    }


def bootstrap_ci(
    y: np.ndarray, raw: np.ndarray, cal: np.ndarray, groups: np.ndarray, n: int, seed: int
) -> dict[str, list[float]]:
    """Percentile 95 % CIs of :func:`scores` from ``n`` cluster resamples of ``groups``.

    Whole 10 km blocks are drawn with replacement, which keeps the spatial dependence of the
    pixels of one fire inside each resample; resamples with a single class are redrawn.
    """
    rng = np.random.default_rng(seed)
    labels, inverse = np.unique(groups, return_inverse=True)
    members = [np.flatnonzero(inverse == g) for g in range(labels.size)]
    draws: dict[str, list[float]] = {"roc_auc": [], "pr_auc": [], "brier": []}
    while len(draws["roc_auc"]) < n:
        pick = rng.integers(0, labels.size, labels.size)
        idx = np.concatenate([members[g] for g in pick])
        if np.unique(y[idx]).size < 2:
            continue
        for k, v in scores(y[idx], raw[idx], cal[idx]).items():
            draws[k].append(v)
    return {
        k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in draws.items()
    }


def region_area_km2() -> float:
    """Area of the training region in the equal-area projection EPSG:6933 (§3)."""
    from pyproj import Transformer
    from shapely.ops import transform

    project = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform
    return float(transform(project, load_training_region()).area / 1e6)


def sample_weights(years: pd.Series, mode: str) -> np.ndarray:
    """``none`` = 1; ``year_balanced`` = every year carries the same total weight (mean 1)."""
    if mode == "none":
        return np.ones(len(years))
    if mode != "year_balanced":
        msg = f"unknown weighting {mode!r}"
        raise ValueError(msg)
    w = 1.0 / years.map(years.value_counts()).to_numpy(dtype=float)
    return w / w.mean()


def leave_year_out(
    df: pd.DataFrame,
    feats: list[str],
    weighting: str,
    eval_years: list[int],
    params: dict[str, Any],
    seed: int,
) -> tuple[dict[str, float], np.ndarray]:
    """Per-year ROC-AUC with each eval year held out, and the out-of-year scores (NaN else)."""
    oof = np.full(len(df), np.nan)
    aucs: dict[str, float] = {}
    for year in eval_years:
        held = (df["year"] == year).to_numpy()
        fit = df[~held]
        model = make_model(params, seed).fit(
            fit[feats], fit["label"], sample_weight=sample_weights(fit["year"], weighting)
        )
        oof[held] = model.predict_proba(df.loc[held, feats])[:, 1]
        aucs[str(year)] = float(roc_auc_score(df.loc[held, "label"], oof[held]))
    return aucs, oof


def block_cv_auc(
    df: pd.DataFrame, feats: list[str], weighting: str, params: dict[str, Any], seed: int, k: int
) -> float:
    """Pooled out-of-fold ROC-AUC with 10 km block ``GroupKFold`` (optimistic, module doc)."""
    oof = np.zeros(len(df))
    w = sample_weights(df["year"], weighting)
    x, y = df[feats].to_numpy(), df["label"].to_numpy()
    for tr, te in GroupKFold(n_splits=k).split(x, y, df["block_id"]):
        model = make_model(params, seed).fit(x[tr], y[tr], sample_weight=w[tr])
        oof[te] = model.predict_proba(x[te])[:, 1]
    return float(roc_auc_score(y, oof))


def shap_summary(model: XGBClassifier, x: pd.DataFrame) -> list[dict[str, Any]]:
    """Global mean |SHAP| per feature (log-odds units), sorted descending."""
    values = shap.TreeExplainer(model).shap_values(x)
    mean_abs = np.abs(np.asarray(values)).mean(axis=0)
    order = np.argsort(mean_abs)[::-1]
    feats = list(x.columns)
    return [
        {
            "feature": feats[i],
            "label_mn": LABELS_MN[feats[i]],
            "mean_abs_shap": round(float(mean_abs[i]), 4),
        }
        for i in order
    ]


def pdp(model: XGBClassifier, x: pd.DataFrame, features: list[str]) -> dict[str, Any]:
    """Partial dependence (raw probability) on a 20-point grid for ``features``."""
    out: dict[str, Any] = {}
    for f in features:
        res = partial_dependence(model, x, [f], kind="average", grid_resolution=20)
        out[f] = {
            "grid": [round(float(v), 4) for v in res["grid_values"][0]],
            "average": [round(float(v), 4) for v in res["average"][0]],
        }
    return out


def _curve(y: np.ndarray, p: np.ndarray, bins: int) -> dict[str, list[float]]:
    frac, mean = calibration_curve(y, p, n_bins=bins, strategy="quantile")
    return {
        "mean_predicted": [round(float(v), 4) for v in mean],
        "fraction_positive": [round(float(v), 4) for v in frac],
    }


def select_candidate(
    train_df: pd.DataFrame, mcfg: dict[str, Any], eval_years: list[int], seed: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Best (feature set, weighting) by mean leave-one-year-out AUC; all candidates' scores."""
    params = dict(mcfg["xgb"])
    candidates: list[dict[str, Any]] = []
    for set_name in mcfg["candidates"]["feature_sets"]:
        for weighting in mcfg["candidates"]["weighting"]:
            feats = FEATURE_SETS[str(set_name)]
            aucs, oof = leave_year_out(train_df, feats, str(weighting), eval_years, params, seed)
            mean_auc = round(float(np.mean(list(aucs.values()))), 4)
            log.info("%s / %s: leave-one-year-out AUC %.3f", set_name, weighting, mean_auc)
            candidates.append(
                {
                    "feature_set": str(set_name),
                    "weighting": str(weighting),
                    "loyo_auc_mean": mean_auc,
                    "loyo_auc_by_year": {k: round(v, 4) for k, v in aucs.items()},
                    "oof": oof,
                }
            )
    best = max(candidates, key=lambda c: float(c["loyo_auc_mean"]))
    public = [{k: v for k, v in c.items() if k != "oof"} for c in candidates]
    return best, public


def train() -> dict[str, Any]:
    """Select, calibrate, fit and evaluate the module 03 model."""
    cfg = load_config()
    mcfg = cfg["m03_risk"]
    seed = int(cfg["validation"]["random_seed"])
    folds = int(cfg["validation"]["cv_folds"])
    params = dict(mcfg["xgb"])
    df = build_samples().dropna(subset=FEATURES).reset_index(drop=True)
    t0, t1 = (int(v) for v in mcfg["train_years"])
    s0, s1 = (int(v) for v in mcfg["test_years"])
    train_df = df[df["year"].between(t0, t1)].reset_index(drop=True)
    test_df = df[df["year"].between(s0, s1)].reset_index(drop=True)
    pos_per_year = train_df[train_df["label"] == 1].groupby("year").size()
    min_pos = int(mcfg["min_positives_eval_year"])
    eval_years = [int(y) for y, n in pos_per_year.items() if n >= min_pos]

    best, candidates = select_candidate(train_df, mcfg, eval_years, seed)
    feats = FEATURE_SETS[best["feature_set"]]
    weighting = best["weighting"]
    has = ~np.isnan(best["oof"])
    y_oof = train_df["label"].to_numpy()[has]
    oof = best["oof"][has]
    calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(oof, y_oof)
    model = make_model(params, seed).fit(
        train_df[feats],
        train_df["label"],
        sample_weight=sample_weights(train_df["year"], weighting),
    )
    y_te = test_df["label"].to_numpy(dtype=int)
    raw_te = model.predict_proba(test_df[feats])[:, 1]
    cal_te = calibrator.predict(raw_te)
    g_te = test_df["block_id"].to_numpy()
    n_boot = int(mcfg["bootstrap_resamples"])
    pilot = test_df["in_pilot"].to_numpy(dtype=bool)
    by_year = {
        str(y): holdout_scores(y_te[m], raw_te[m], cal_te[m], g_te[m], n_boot, seed)
        for y in sorted(test_df["year"].unique())
        if (m := (test_df["year"] == y).to_numpy()).any()
    }
    test_metrics = scores(y_te, raw_te, cal_te)
    importance = shap_summary(model, train_df[feats])
    target = float(mcfg["target_auc"])
    auc = test_metrics["roc_auc"]
    report: dict[str, Any] = {
        "model": MODEL_NAME,
        "version": MODEL_VERSION,
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "random_seed": seed,
        "features": feats,
        "feature_set": best["feature_set"],
        "weighting": weighting,
        "xgb_params": params,
        "samples": {
            "train": {
                "years": [t0, t1],
                "region_km2": round(region_area_km2()),
                "label_source": "MODIS MCD64A1 burned area",
                "positives": int(train_df["label"].sum()),
                "negatives": int((train_df["label"] == 0).sum()),
            },
            "test": {
                "years": [s0, s1],
                "label_source": "VIIRS active fires (confidence n/h)",
                "positives": int(y_te.sum()),
                "negatives": int((y_te == 0).sum()),
            },
            "positives_per_year": {
                str(k): int(v) for k, v in df[df["label"] == 1].groupby("year").size().items()
            },
        },
        "selection": {
            "criterion": "mean leave-one-fire-year-out ROC-AUC (training years only)",
            "eval_years": eval_years,
            "candidates": candidates,
        },
        "leave_year_out_train": {**scores(y_oof, oof, oof), "by_year": best["loyo_auc_by_year"]},
        "block_cv_train": {
            "roc_auc": block_cv_auc(train_df, feats, weighting, params, seed, folds),
            "folds": folds,
            "block_km": 10,
            "note": "optimistic: one fire spans several blocks",
        },
        "temporal_holdout": {
            **test_metrics,
            "raw_brier": float(brier_score_loss(y_te, raw_te)),
            "calibrated_roc_auc": float(roc_auc_score(y_te, cal_te)),
            "ci95": bootstrap_ci(y_te, raw_te, cal_te, g_te, n_boot, seed),
            "bootstrap_resamples": n_boot,
            "bootstrap": "cluster (10 km blocks)",
            "blocks": int(np.unique(g_te).size),
            "calibration_curve": _curve(y_te, cal_te, 5),
            "region": "training region (Khentii, Selenge, Töv + enclaves)",
            "pilot": holdout_scores(
                y_te[pilot], raw_te[pilot], cal_te[pilot], g_te[pilot], n_boot, seed
            ),
            "by_year": by_year,
        },
        "oof_calibration_curve": _curve(y_oof, calibrator.predict(oof), 10),
        "target_auc": target,
        "meets_target": bool(auc >= target),
        "confidence": confidence_level(auc, target, 0.05),
        "shap_global": importance,
        "pdp_top3": pdp(model, train_df[feats], [d["feature"] for d in importance[:3]]),
    }
    bundle_path = data_dir() / "models" / f"{MODEL_NAME}_{MODEL_VERSION}.joblib"
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "calibrator": calibrator, "features": feats}, bundle_path)
    out = reference_dir() / "m03"
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_model_card(report)
    register(report)
    return report


CONFIDENCE_MN = {"high": "Өндөр", "medium": "Дунд", "low": "Бага"}


def _fmt_ci(ci: list[float]) -> str:
    return f"{ci[0]:.3f}–{ci[1]:.3f}"


def map_publishable(report: dict[str, Any]) -> bool:
    """Publish the map only if the holdout AUC is significantly above chance (CI low > 0.5)."""
    return float(report["temporal_holdout"]["ci95"]["roc_auc"][0]) > 0.5


def write_model_card(report: dict[str, Any]) -> Path:
    """docs/model_cards/m03.md (§9.4)."""
    tr = report["samples"]["train"]
    te = report["samples"]["test"]
    loyo = report["leave_year_out_train"]
    ho = report["temporal_holdout"]
    ci = ho["ci95"]
    verdict = "хангасан" if report["meets_target"] else "хангаагүй"
    cands = "; ".join(
        f"{c['feature_set']}/{c['weighting']} {c['loyo_auc_mean']:.3f}"
        for c in report["selection"]["candidates"]
    )
    by_year = ", ".join(f"{y}: {v:.2f}" for y, v in loyo["by_year"].items())
    lines = [
        f"# Загварын карт — {report['model']} {report['version']}",
        "",
        "## Зорилго",
        "Ойн түймрийн мэдрэмтгий байдал (модуль 03, §7.4): аль ойн хэсэгт түймэр гарах",
        "магадлал харьцангуй өндөр вэ. Өдрийн адгийн анги = энэ анги × тухайн өдрийн FWI анги.",
        "",
        "## Өгөгдөл",
        "- Сургалтын бүс: Хэнтий, Сэлэнгэ, Төв аймаг + Улаанбаатар, Дархан-Уул"
        f" ({tr['region_km2']:,} км², EPSG:6933); газрын зургийг туршилтын бүсэд гаргана.",
        f"- Сургалт {tr['years'][0]}–{tr['years'][1]}: MODIS MCD64A1 шатсан ойн пиксел"
        f" (~450 м нүдэнд нэг, жилд ≤ 1,500) — {tr['positives']} эерэг,"
        f" {tr['negatives']} сөрөг.",
        f"- Шалгалт {te['years'][0]}–{te['years'][1]}: NASA FIRMS VIIRS (итгэл n/h), ойд, 375 м"
        f" нүдэнд жилд нэг — {te['positives']} эерэг, {te['negatives']} сөрөг.",
        "- Сөрөг: жил бүр 1:3, ойн пикселээс жигд санамсаргүй, тухайн жилийн шатсан талбай,"
        " галын цэгээс ≥ 1 км.",
        "- Ой: Hansen treecover2000 ≥ 10% ба тухайн оноос өмнө хорогдолгүй.",
        "- Шинж: рельеф (GLO-30), Hansen модны бүрхэц 2000, OSM зам/суурин хүртэлх зай,",
        "  ERA5-Land-ийн 4–7-р сарын олон жилийн дундаж (2012–2023: хамгийн их температур,",
        "  хур тунадас, хөрсний чийг), өмнөх зуны Landsat 5/7/8/9 NDVI/NDMI.",
        f"- Seed {report['random_seed']}, git {report['git_commit']},"
        f" сургасан {report['trained_at']}.",
        "",
        "## Арга",
        "XGBoost (binary:logistic). Шинжийн багц, жинг сургалтын онуудын «нэг түймрийн оныг",
        f"хасах» CV-ээр сонгосон: {cands} → {report['feature_set']}/{report['weighting']}.",
        "Isotonic калибрацийг тэр CV-ийн out-of-year оноогоор тааруулсан.",
        f"Параметр: {report['xgb_params']}.",
        "",
        "## Хэмжуур",
        f"- Нэг оныг хасах CV (сургалт): ROC-AUC {loyo['roc_auc']:.3f} (он бүрээр: {by_year}).",
        f"- 10 км блок CV (сургалт): ROC-AUC {report['block_cv_train']['roc_auc']:.3f} —"
        " нэг түймэр олон блокт хуваагддаг тул хэт өөдрөг.",
        f"- Цаг хугацааны holdout {te['years'][0]}–{te['years'][1]}: ROC-AUC {ho['roc_auc']:.3f}"
        f" ({_fmt_ci(ci['roc_auc'])}), PR-AUC {ho['pr_auc']:.3f} ({_fmt_ci(ci['pr_auc'])}),"
        f" Brier {ho['brier']:.3f} ({_fmt_ci(ci['brier'])}); 95% CI — 10 км блокийн cluster"
        f" bootstrap ({ho['bootstrap_resamples']} удаа, {ho.get('blocks', '—')} блок); бүс"
        " даяар. AUC нь газрын зургийн эрэмбэлдэг raw оноогоор, Brier нь калибрацилсан"
        " магадлалаар.",
        (
            f"- Зөвхөн туршилтын бүс: ROC-AUC {ho['pilot']['roc_auc']:.3f}"
            f" ({_fmt_ci(ho['pilot']['ci95']['roc_auc'])}), эерэг {ho['pilot']['positives']}."
            if ho.get("pilot")
            else "- Зөвхөн туршилтын бүс: шалгах түүвэр хангалтгүй."
        ),
        f"- §8 зорилт AUC ≥ {report['target_auc']:.2f}: {verdict}. Итгэлийн түвшин:"
        f" {CONFIDENCE_MN[report['confidence']]}.",
        "- Газрын зураг: "
        + (
            "нийтэлсэн (holdout AUC-ийн 95% CI-ийн доод хязгаар > 0.5)."
            if map_publishable(report)
            else "нийтлээгүй — holdout AUC-ийн 95% CI-ийн доод хязгаар 0.5-аас бага, өөрөөр"
            " хэлбэл санамсаргүй таамаглалаас илүү гэж батлагдаагүй."
            " Ийм зурагт тулгуурлан шийдэл гаргавал төөрөгдөх эрсдэлтэй."
        ),
        "",
        "## Хязгаарлалт",
        "- Шалгалтын онууд (2024–2026) цөөн түймрийн үйл явдалтай; CI өргөн.",
        "- Сургалтын шошго (MODIS 500 м шатсан талбай) ба шалгалтын шошго (VIIRS идэвхтэй гал)",
        "  өөр төрлийн; MODIS нь жижиг, газрын түймрийг алддаг, 500 м пиксел хэсэгчлэн шатсан",
        "  байж болно.",
        "- Калибрацилсан магадлал нь 1:3 загварын (25% давтамж) харьцангуй үнэлгээ; жилийн",
        "  бодит магадлал биш; газрын зурагт 5 квантиль ангиар (Маш бага … Маш өндөр).",
        *(
            [
                "- Нэг оныг хасах CV 0.6-аас доош: түймрийн байршил жил бүр өөр орчинд гардаг тул",
                "  статик шинж (рельеф, бүрхэц, хүртээмж) үйл явдал хооронд муу шилждэг.",
            ]
            if loyo["roc_auc"] < 0.6
            else []
        ),
        "- Ойн төрөл (зүйл) одоогоор шинж болоогүй (тооллогын өгөгдөл хүлээгдэж байна).",
        "- Уур амьсгалын шинж ERA5-Land 0.1° (~9 км, bilinear): газрын зурагт ангийн хил торны",
        "  дагуу шулуун хэлбэртэй гарч болно.",
        "- v1 (зөвхөн VIIRS, туршилтын бүс): holdout AUC 0.34; v2 (MCD64A1, туршилтын бүс):",
        "  нэг оныг хасах AUC 0.52, holdout 0.31 — үйл явдал цөөн (methods 3.3–3.5).",
        "",
        "## Хэрэглэж болохгүй нөхцөл",
        "- Нэг өдрийн түймрийн таамаг биш (тэр нь FWI-тэй хослуулсан адгийн анги).",
        "- Туршилтын бүсээс гадна дахин сургалтгүйгээр хэрэглэхгүй.",
        "",
        "## Гол хүчин зүйлс (дундаж |SHAP|)",
        *[
            f"- {d['label_mn']} ({d['feature']}): {d['mean_abs_shap']}"
            for d in report["shap_global"][:8]
        ],
        "",
    ]
    path = REPO_ROOT / "docs" / "model_cards" / "m03.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def register(report: dict[str, Any]) -> Path:
    """Upsert this model (card + brief) in ``data/models/registry.json``."""
    return registry.upsert("m03", MODEL_NAME, MODEL_VERSION, report)


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()  # samples may still need Earth Engine on the first run
    report = train()
    keys = ("samples", "selection", "leave_year_out_train", "block_cv_train", "temporal_holdout")
    print(json.dumps({k: report[k] for k in keys}, indent=2))


if __name__ == "__main__":
    main()

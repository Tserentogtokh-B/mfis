"""Rule-based recommendations of the module 07 report (CLAUDE.md §2, §9.6).

Every rule is a transparent condition on numbers already shown in the report; the PDF prints
the condition next to the recommendation. The thresholds are project rules for decision
support (configurable here), not scientific constants: the output is a draft that needs an
expert's review (§1 principle 5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Project rule thresholds (shown verbatim in the report).
RECENT_LOSS_YEARS = 5
RECENT_LOSS_SHARE = 0.01  # loss in the last 5 years >= 1 % of the tree-cover area
SEVERE_HEALTH_SHARE = 0.10  # >= 10 % of forest in the "severe" anomaly class
FWI_HIGH_CLASS = 3  # EFFIS/GWIS "high" or above


@dataclass(frozen=True, slots=True)
class Recommendation:
    """One triggered rule: its id, the condition text and the advice (both localised)."""

    rule: str
    condition: str
    advice: str


TEXT: dict[str, dict[str, str]] = {
    "mn": {
        "fires_cond": "Сүүлийн 7 хоногт ойд {n} идэвхтэй галын илрэл (VIIRS NRT)",
        "fires_adv": "Газар дээр шалгаж, Онцгой байдлын байгууллагад мэдээлэх; илрэлийн"
        " цэгүүдийг газрын зурагт харах.",
        "fwi_cond": "Сүүлийн улирлын өдрийн FWI {value:.1f} ≥ «Өндөр» анги (EFFIS/GWIS)",
        "fwi_adv": "Түймрээс урьдчилан сэргийлэх эргүүл, гал түлэхийг хязгаарлах арга хэмжээг"
        " төлөвлөх.",
        "loss_cond": "Сүүлийн {years} жилийн модны бүрхэвчийн хорогдол {loss:,.0f} га ="
        " бүрхэвчийн {share:.1%} ≥ {limit:.0%}",
        "loss_adv": "Хорогдлын шалтгааныг (түймэр, огтлолт, хортон шавж) хээрийн шалгалтаар"
        " тогтоож, нөхөн сэргээлтийн хэрэгцээг үнэлэх.",
        "health_cond": "Хүнд стресстэй ойн хувь {share:.1%} ≥ {limit:.0%} (NDVI z ≤ −2)",
        "health_adv": "Хортон шавж, ган, өвчний шалтгааныг газар дээр шалгах; тэмцлийн"
        " талбайтай харьцуулах.",
        "none_cond": "Дээрх нөхцөлүүдийн аль нь ч биелээгүй",
        "none_adv": "Ердийн хяналтыг үргэлжлүүлэх; дараагийн улиралд дахин үнэлэх.",
    },
    "en": {
        "fires_cond": "{n} active-fire detections in forest in the last 7 days (VIIRS NRT)",
        "fires_adv": "Verify on the ground and notify the emergency agency; check the"
        " detection points on the map.",
        "fwi_cond": 'Latest in-season FWI {value:.1f} at or above the "High" class (EFFIS/GWIS)',
        "fwi_adv": "Plan fire-prevention patrols and restrictions on open fires.",
        "loss_cond": "Tree-cover loss in the last {years} years {loss:,.0f} ha ="
        " {share:.1%} of tree cover >= {limit:.0%}",
        "loss_adv": "Establish the causes of loss (fire, logging, pests) in the field and"
        " assess restoration needs.",
        "health_cond": "Share of severely stressed forest {share:.1%} >= {limit:.0%}"
        " (NDVI z <= -2)",
        "health_adv": "Check pests, drought or disease on the ground; compare with treated areas.",
        "none_cond": "None of the conditions above is met",
        "none_adv": "Continue routine monitoring; reassess next season.",
    },
}


def _metric(summary: dict[str, Any], module: str, key: str) -> dict[str, Any] | None:
    for m in summary["modules"]:
        if m["module"] == module:
            for metric in m["metrics"]:
                if metric["key"] == key:
                    return dict(metric)
    return None


def recommendations(summary: dict[str, Any], locale: str) -> list[Recommendation]:
    """Triggered rules for an AOI summary (``apps.analysis.summary.build_summary``)."""
    tx = TEXT.get(locale, TEXT["mn"])
    out: list[Recommendation] = []

    recent = _metric(summary, "m03", "recent_fire_detections")
    if recent is not None:
        forest = int(recent.get("forest", 0) or 0)
        if forest > 0:
            out.append(Recommendation("fires", tx["fires_cond"].format(n=forest), tx["fires_adv"]))

    fwi = _metric(summary, "m03", "fwi_latest")
    if fwi is not None:
        bounds = (fwi.get("series") or {}).get("thresholds") or [11.2, 21.3, 38.0, 50.0]
        cls = 1 + sum(float(fwi["value"]) >= float(b) for b in bounds)
        if cls >= FWI_HIGH_CLASS:
            out.append(
                Recommendation(
                    "fwi", tx["fwi_cond"].format(value=float(fwi["value"])), tx["fwi_adv"]
                )
            )

    loss = _metric(summary, "m02", "tree_cover_loss")
    tree = _metric(summary, "m01", "tree_cover_area")
    if loss is not None and tree is not None and float(tree["value"]) > 0:
        series = loss.get("series") or {}
        years = list(series.get("x", []))[-RECENT_LOSS_YEARS:]
        values = [float(v or 0) for v in list(series.get("y", []))[-RECENT_LOSS_YEARS:]]
        recent_loss = sum(values)
        share = recent_loss / float(tree["value"])
        if years and share >= RECENT_LOSS_SHARE:
            out.append(
                Recommendation(
                    "loss",
                    tx["loss_cond"].format(
                        years=len(years), loss=recent_loss, share=share, limit=RECENT_LOSS_SHARE
                    ),
                    tx["loss_adv"],
                )
            )

    health = _metric(summary, "m04", "forest_ndvi_z")
    if health is not None and health.get("severe_share") is not None:
        severe = float(health["severe_share"])
        if severe >= SEVERE_HEALTH_SHARE:
            out.append(
                Recommendation(
                    "health",
                    tx["health_cond"].format(share=severe, limit=SEVERE_HEALTH_SHARE),
                    tx["health_adv"],
                )
            )

    if not out:
        out.append(Recommendation("none", tx["none_cond"], tx["none_adv"]))
    return out

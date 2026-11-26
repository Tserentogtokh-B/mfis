"""Generate ``docs/data_sources.md`` from ``pipelines/config/datasets.yaml`` (CLAUDE.md §12).

Usage::

    python -m pipelines.common.gen_data_sources
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipelines.common.config import REPO_ROOT, load_datasets

HEADER = """# Өгөгдлийн эх сурвалж (автоматаар үүсгэсэн)

> Энэ файлыг `python -m pipelines.common.gen_data_sources` үүсгэнэ — гараар бүү засаарай.
> Үнэн эх: `pipelines/config/datasets.yaml`. «Шалгасан» = хувилбарыг каталогоос баталгаажуулсан.

| Өгөгдөл | Хандах зам | Нарийвчлал | Модуль | Лиценз | Шалгасан |
| --- | --- | --- | --- | --- | --- |
"""


def _access(ds: dict[str, Any]) -> str:
    for key in ("gee_id", "api", "http", "http_tiles", "cds_dataset"):
        value = ds.get(key)
        if value:
            values = value if isinstance(value, list) else [value]
            return "<br>".join(f"`{v}`" for v in values)
    return "—"


def _resolution(ds: dict[str, Any]) -> str:
    if "resolution_m" in ds:
        return f"{ds['resolution_m']} м"
    if "resolution_deg" in ds:
        return f"{ds['resolution_deg']}°"
    return "—"


def _license(ds: dict[str, Any]) -> str:
    if ds.get("license"):
        return str(ds["license"])
    levels = ds.get("levels") or {}
    return "; ".join(f"{k}: {v['license']}" for k, v in levels.items()) or "—"


def render(datasets: dict[str, dict[str, Any]]) -> str:
    """Markdown table + attribution list for all datasets."""
    rows = []
    for ds in datasets.values():
        modules = ", ".join(str(m) for m in ds.get("modules", []))
        verified = f"✔ {ds.get('verified_on', '')}".strip() if ds.get("verified") else "тодруулах"
        rows.append(
            f"| {ds['title']} | {_access(ds)} | {_resolution(ds)} | {modules} | "
            f"{_license(ds)} | {verified} |"
        )
    attributions = [
        f"- **{ds['title']}:** {ds['attribution']}"
        for ds in datasets.values()
        if ds.get("attribution")
    ]
    notes = [f"- **{ds['title']}:** {ds['notes']}" for ds in datasets.values() if ds.get("notes")]
    return (
        HEADER
        + "\n".join(rows)
        + "\n\n## Заавал харуулах эшлэл (§4.3)\n\n"
        + "\n".join(attributions)
        + "\n\n## Анхааруулга\n\n"
        + "\n".join(notes)
        + "\n"
    )


def main() -> None:
    """Write docs/data_sources.md."""
    out: Path = REPO_ROOT / "docs" / "data_sources.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(load_datasets()), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

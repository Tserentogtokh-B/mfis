"""Final reference labels of the national sample: A/B agreement plus a joint decision.

Two interpreters labelled the 600 national points blind (agreement 95.3 %, kappa 0.91). Where
they disagree, block CV showed the disputed points decide the result: 19 of the model's 68
errors sit on them, and the single disputed point of the ``far`` stratum alone stands for
about 2.3 million ha of forest. CLAUDE.md §5.4 asks the two to discuss and decide those
points together; this module turns that into a labelling set and a single label table.

* ``resolve`` (``--resolve-set``) writes ``national_<year>_resolve/``: the disputed points
  under ids ``R…`` (the original id kept in ``source_id``), both answers shown to the pair
  (``info.a``, ``info.b``), the same chips, and an empty sheet ``interpreter_a.csv`` for the
  joint decision.
* :func:`final_labels` merges everything (statuses below); accuracy and the national model
  read only this table.
* ``--pilot`` does the same for the pilot (Khentii) sample, whose second interpreter labelled
  all 661 points on 2026-12-01 (agreement 94.2 %, 38 disputes + 2 "don't know" against an
  answer): set ``m01-resolve`` (ids ``R-m01-…``), and the decisions are written to the pilot's
  ``consensus.csv``, which ``m01_accuracy`` already reads. After all are decided, set
  ``m01_mapping.reference.interpreters: 2`` and rerun ``m01_accuracy``.

A sample is in the resolve set when both gave 0/1 differently or one gave 0/1 and the other
"don't know".

Status of each sample:

* ``agreed``   — A and B gave the same 0/1 answer;
* ``resolved`` — they differed and the joint decision (0/1) is recorded;
* ``disputed`` — they differed and no decision yet: interpreter A's answer is used and the
  confidence badge cannot be «Өндөр»;
* ``single``   — only one usable 0/1 answer (the other ``x`` or missing): that answer;
* ``unusable`` — no usable answer, or the joint decision was ``x``: left out.

Usage::

    python -m pipelines.validation.national_labels                 # status + disagreements.csv
    python -m pipelines.validation.national_labels --resolve-set   # (re)write the resolve set
    python -m pipelines.validation.national_labels --pilot --resolve-set
    python -m pipelines.validation.national_labels --pilot         # + consensus.csv
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import pandas as pd

from pipelines.common.config import load_config, reference_dir
from pipelines.validation.national_sample import out_dir
from pipelines.validation.reference_sample import write_blind_sheet

VALID = ("0", "1")


def resolve_dir(root: Path | None = None) -> Path:
    """Folder of the joint-decision set next to the national sample folder ``root``."""
    root = out_dir() if root is None else root
    return root.with_name(root.name + "_resolve")


def _sheet(path: Path) -> pd.Series:
    if not path.exists():
        return pd.Series(dtype="string")
    df = pd.read_csv(path, dtype={"label": "string", "sample_id": "string"})
    return df.set_index("sample_id")["label"].fillna("").str.strip().str.lower()


def disputed_ids(a: pd.Series, b: pd.Series) -> list[str]:
    """Samples to decide together (sorted): both answered 0/1 differently, or one answered
    0/1 and the other "don't know" (``x``)."""
    bb = b.reindex(a.index).fillna("")
    a_ok, b_ok = a.isin(VALID), bb.isin(VALID)
    differ = a_ok & b_ok & (a != bb)
    half = (a_ok & (bb == "x")) | (b_ok & (a == "x"))
    return sorted(str(i) for i in a.index[differ | half])


def resolved_id(source_id: str) -> str:
    """Id of a disputed sample in the resolve set (``N0093`` -> ``R0093``; pilot ids such as
    ``m01-2025-0062`` -> ``R-m01-2025-0062``). Ids are unique across all sets."""
    return "R" + source_id[1:] if source_id[:1] == "N" else "R-" + source_id


def combine(a: pd.Series, b: pd.Series, decision: pd.Series) -> pd.DataFrame:
    """``sample_id, a, b, decision, label, status`` for every sample of sheet A (pure)."""
    out = pd.DataFrame({"a": a})
    out["b"] = b.reindex(out.index).fillna("")
    out["decision"] = decision.reindex(out.index).fillna("")
    out["label"] = ""
    out["status"] = "unusable"
    a_ok, b_ok = out["a"].isin(VALID), out["b"].isin(VALID)
    agreed = a_ok & b_ok & (out["a"] == out["b"])
    differ = a_ok & b_ok & (out["a"] != out["b"])
    out.loc[agreed, "label"] = out.loc[agreed, "a"]
    out.loc[agreed, "status"] = "agreed"
    decided = differ & out["decision"].isin(VALID)
    out.loc[decided, "label"] = out.loc[decided, "decision"]
    out.loc[decided, "status"] = "resolved"
    gave_up = differ & (out["decision"] == "x")
    out.loc[gave_up, "status"] = "unusable"
    open_ = differ & ~out["decision"].isin([*VALID, "x"])
    out.loc[open_, "label"] = out.loc[open_, "a"]
    out.loc[open_, "status"] = "disputed"
    single = a_ok ^ b_ok
    out.loc[single, "label"] = out.loc[single, "a"].where(a_ok[single], out.loc[single, "b"])
    out.loc[single, "status"] = "single"
    single_decided = single & out["decision"].isin([*VALID, "x"])  # one said "don't know"
    out.loc[single_decided, "label"] = out.loc[single_decided, "decision"].where(
        out.loc[single_decided, "decision"] != "x", ""
    )
    out.loc[single_decided, "status"] = out.loc[single_decided, "decision"].map(
        {"0": "resolved", "1": "resolved", "x": "unusable"}
    )
    out.index.name = "sample_id"
    return out.reset_index()


def decisions(root: Path) -> pd.Series:
    """Joint decisions keyed by the original sample id (empty where not decided)."""
    dest = resolve_dir(root)
    if not (dest / "key.csv").exists():
        return pd.Series(dtype="string")
    key = pd.read_csv(dest / "key.csv", dtype={"sample_id": "string", "source_id": "string"})
    joint = _sheet(dest / "interpreter_a.csv")
    source = key.set_index("sample_id")["source_id"]
    return pd.Series(
        {str(source[k]): v for k, v in joint.items() if k in source.index}, dtype="string"
    )


def final_labels(root: Path | None = None) -> pd.DataFrame:
    """Final label table of a two-interpreter sample (see the module docstring for statuses)."""
    root = out_dir() if root is None else root
    a = _sheet(root / "interpreter_a.csv")
    b = _sheet(root / "interpreter_b.csv")
    return combine(a, b, decisions(root))


def write_consensus(root: Path) -> Path:
    """Pilot: the joint decisions as ``consensus.csv`` (read by ``m01_accuracy``)."""
    rows = [
        {"sample_id": sid, "label": v, "reason": "joint A+B decision (resolve set)"}
        for sid, v in decisions(root).items()
        if v in (*VALID, "x")
    ]
    path = root / "consensus.csv"
    pd.DataFrame(rows, columns=["sample_id", "label", "reason"]).to_csv(path, index=False)
    return path


def status_counts(labels: pd.DataFrame) -> dict[str, int]:
    """Number of samples per status (all statuses present, zero when absent)."""
    names = ("agreed", "resolved", "disputed", "single", "unusable")
    counts = labels["status"].value_counts()
    return {s: int(counts.get(s, 0)) for s in names}


def write_disagreements(root: Path, labels: pd.DataFrame) -> Path:
    """``disagreements.csv``: every A/B dispute with the joint decision (if made)."""
    key = pd.read_csv(root / "key.csv", dtype={"sample_id": "string"})
    by_id = labels.set_index("sample_id")
    rows = labels[labels["sample_id"].isin(disputed_ids(by_id["a"], by_id["b"]))]
    rows = rows.merge(key[["sample_id", "lon", "lat"]], on="sample_id")
    path = root / "disagreements.csv"
    rows.rename(columns={"a": "label_a", "b": "label_b", "decision": "resolved"})[
        ["sample_id", "lon", "lat", "label_a", "label_b", "resolved"]
    ].to_csv(path, index=False)
    return path


def build_resolve_set(root: Path | None = None) -> dict[str, Any]:
    """Write the joint-decision set of the current disputes (answers already typed are kept)."""
    root = out_dir() if root is None else root
    a = _sheet(root / "interpreter_a.csv")
    b = _sheet(root / "interpreter_b.csv")
    ids = disputed_ids(a, b)
    dest = resolve_dir(root)
    (dest / "chips").mkdir(parents=True, exist_ok=True)
    key = pd.read_csv(root / "key.csv", dtype={"sample_id": "string"}).set_index("sample_id")
    sub = key.loc[ids].reset_index()
    sub = sub.assign(source_id=sub["sample_id"], sample_id=sub["sample_id"].map(resolved_id))
    sub[["sample_id", "source_id", "lon", "lat", "block_id"]].to_csv(dest / "key.csv", index=False)
    fc = json.loads((root / "footprints.geojson").read_text(encoding="utf-8"))
    features = [
        {**f, "properties": {"sample_id": resolved_id(f["properties"]["sample_id"])}}
        for f in fc["features"]
        if f["properties"]["sample_id"] in set(ids)
    ]
    (dest / "footprints.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}) + "\n", encoding="utf-8"
    )
    public_src = root / "public.json"
    public_all = json.loads(public_src.read_text(encoding="utf-8")) if public_src.exists() else {}
    public: dict[str, Any] = {}
    for sid in ids:
        chips = []
        for c in public_all.get(sid, {}).get("chips", []):
            src = root / "chips" / c["file"]
            if src.exists():
                name = resolved_id(sid) + src.name[len(sid) :]
                shutil.copyfile(src, dest / "chips" / name)
                chips.append({"kind": c["kind"], "file": name})
        public[resolved_id(sid)] = {
            "chips": chips,
            "info": {"a": str(a.get(sid, "")), "b": str(b.get(sid, ""))},
        }
    (dest / "public.json").write_text(json.dumps(public, indent=1) + "\n", encoding="utf-8")
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    (dest / "design.json").write_text(
        json.dumps(
            {
                "year": design["year"],
                "source": root.name,
                "n": len(ids),
                "purpose": "joint A+B decision on disputed reference points (CLAUDE.md §5.4)",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    sheet = dest / "interpreter_a.csv"
    if not sheet.exists():  # never overwrite decisions
        write_blind_sheet(sheet, sub[["sample_id", "lon", "lat"]])
    return {"folder": str(dest), "disputed": len(ids)}


def pilot_dir() -> Path:
    """Folder of the pilot (Khentii) reference sample."""
    year = int(load_config()["m01_mapping"]["feature_year"])
    return reference_dir() / "m01" / f"reference_{year}"


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Reference labels (A, B, joint decision)")
    parser.add_argument("--resolve-set", action="store_true", help="write the resolve set")
    parser.add_argument("--pilot", action="store_true", help="the pilot sample, not national")
    args = parser.parse_args()
    root = pilot_dir() if args.pilot else out_dir()
    if args.resolve_set:
        print(json.dumps(build_resolve_set(root), indent=2))
    labels = final_labels(root)
    out: dict[str, Any] = {
        "status": status_counts(labels),
        "disagreements": str(write_disagreements(root, labels)),
    }
    if args.pilot and decisions(root).isin([*VALID, "x"]).any():
        out["consensus"] = str(write_consensus(root))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

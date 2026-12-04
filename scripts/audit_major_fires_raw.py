"""Replay original FIRMS archive responses into the local incident audit. No permanent writes."""

import csv
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/reference/firms/national"
# Inclusive UTC dates covering both the official response and its preceding control window.
PERIODS = [
    ("2019-03-30", "2019-05-14"),
    ("2024-04-19", "2024-04-21"),
    ("2025-04-24", "2025-05-02"),
    ("2025-06-14", "2025-06-29"),
]


def main():
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", newline="") as sql:
        sql.write(
            "CREATE TEMP TABLE audit_input (source text, acq_datetime timestamptz, "
            "lon float8, lat float8, raw_type int);\nCOPY audit_input FROM STDIN WITH CSV;\n"
        )
        writer = csv.writer(sql, lineterminator="\n")
        for product in ("VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_SP"):
            expected = set()
            for first, last in PERIODS:
                start, end = date.fromisoformat(first), date.fromisoformat(last)
                if product == "VIIRS_NOAA21_SP" and end.year == 2019:
                    continue
                expected.update(start + timedelta(days=n) for n in range((end - start).days + 1))
            covered = set()
            for path in sorted((CACHE / product).glob("*.csv")):
                day, length = path.stem.split("_")
                start = date.fromisoformat(day)
                days = {start + timedelta(days=n) for n in range(int(length))} & expected
                if not days:
                    continue
                with path.open(encoding="utf-8-sig", newline="") as fh:
                    reader = csv.DictReader(fh)
                    if "type" not in (reader.fieldnames or []):
                        raise ValueError(f"Missing archive header: {path}")
                    for row in reader:
                        if date.fromisoformat(row["acq_date"]) in days:
                            hhmm = row["acq_time"].zfill(4)
                            writer.writerow(
                                (
                                    product,
                                    f"{row['acq_date']} {hhmm[:2]}:{hhmm[2:]}+00",
                                    row["longitude"],
                                    row["latitude"],
                                    row["type"],
                                )
                            )
                covered.update(days)
            if missing := sorted(expected - covered):
                raise ValueError(f"{product}: missing cached response for {missing[0]}")
        sql.write(
            "\\.\nCREATE TEMP TABLE audit_raw AS SELECT DISTINCT source, acq_datetime, "
            "ST_Point(lon,lat,4326) AS geom, raw_type FROM audit_input;\nANALYZE audit_raw;\n"
        )
        sql.write((ROOT / "scripts/audit_major_fires.sql").read_text(encoding="utf-8"))
        sql.seek(0)
        subprocess.run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "postgis",
                "psql",
                "-Xq",
                "-v",
                "ON_ERROR_STOP=1",
                "-v",
                "raw_audit=1",
                "-U",
                "mfis",
                "-d",
                "mfis",
                "--csv",
            ],
            cwd=ROOT,
            stdin=sql,
            check=True,
        )


if __name__ == "__main__":
    main()

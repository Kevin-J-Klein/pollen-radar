"""Load MeteoSwiss raw files into the local bronze layer (DuckDB).

Usage:
    python -m ingestion.load_duckdb --mode initial            # historical + recent from the API
    python -m ingestion.load_duckdb --mode daily              # recent only (daily refresh)
    python -m ingestion.load_duckdb --source fixtures         # offline test data (CI)

Bronze is append-only: every run appends the raw rows plus _source_file/_loaded_at.
Deduplication (latest load wins) happens in the dbt staging models.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import duckdb
import pandas as pd

from ingestion.meteoswiss import (
    COLLECTION_POLLEN,
    COLLECTION_SMN,
    FileSpec,
    fetch,
    fetch_meta,
)

ROOT = Path(__file__).resolve().parents[1]
MAPPING = ROOT / "dbt" / "seeds" / "station_mapping.csv"
FIXTURES = ROOT / "ingestion" / "fixtures"
DEFAULT_DB = ROOT / "data" / "pollen.duckdb"


def station_lists() -> tuple[list[str], list[str]]:
    """Pollen + weather stations to load, taken from the dbt seed (single source of truth)."""
    with MAPPING.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    pollen = sorted({r["pollen_station_abbr"].lower() for r in rows})
    weather = sorted({r["weather_station_abbr"].lower() for r in rows})
    return pollen, weather


def append(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame) -> None:
    """Append a DataFrame; new source columns are added automatically (schema evolution)."""
    con.register("incoming", df)
    exists = con.execute(
        "select count(*) from information_schema.tables where table_name = ?", [table]
    ).fetchone()[0]
    if not exists:
        con.execute(f"create table {table} as select * from incoming")
    else:
        existing = {r[0] for r in con.execute(f"describe {table}").fetchall()}
        for col in df.columns:
            if col not in existing:
                con.execute(f'alter table {table} add column "{col}" varchar')
        con.execute(f"insert into {table} by name select * from incoming")
    con.unregister("incoming")
    print(f"  {table:<28} +{len(df):>6} rows")


def run(mode: str, source: str, db_path: Path) -> None:
    fixtures = FIXTURES if source == "fixtures" else None
    updates = ["historical", "recent"] if mode == "initial" else ["recent"]
    pollen_stations, weather_stations = station_lists()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))

    print(f"Loading bronze ({mode}, source={source}) -> {db_path}")

    # metadata: always full refresh (small tables)
    for collection, table in [
        (COLLECTION_POLLEN, "bronze_pollen_stations"),
        (COLLECTION_SMN, "bronze_weather_stations"),
    ]:
        con.execute(f"drop table if exists {table}")
        append(con, table, fetch_meta(collection, "stations", fixtures))

    for collection, stations, table in [
        (COLLECTION_POLLEN, pollen_stations, "bronze_pollen_daily"),
        (COLLECTION_SMN, weather_stations, "bronze_weather_daily"),
    ]:
        frames = []
        for station in stations:
            for update in updates:
                df = fetch(FileSpec(collection, station, "d", update), fixtures)
                if df is not None:
                    frames.append(df)
                elif fixtures is None:
                    print(f"  (no file: {collection} {station} {update})")
        if frames:
            append(con, table, pd.concat(frames, ignore_index=True))

    con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["initial", "daily"], default="daily")
    parser.add_argument("--source", choices=["api", "fixtures"], default="api")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    run(args.mode, args.source, args.db)


if __name__ == "__main__":
    main()

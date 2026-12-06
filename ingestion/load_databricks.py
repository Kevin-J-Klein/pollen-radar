"""Load MeteoSwiss raw files into Databricks: landing volume -> bronze Delta tables.

Why from outside Databricks? Databricks Free Edition restricts outbound internet
access from serverless compute, so the download runs here (laptop / CI agent)
and the files are uploaded into a Unity Catalog volume ("landing zone").

    landing  /Volumes/<catalog>/bronze/landing/<dataset>/<load_ts>/<file>.csv   (immutable raw files)
    bronze   <catalog>.bronze.bronze_<dataset>                                  (Delta, rebuilt from landing)

Usage:
    python -m ingestion.load_databricks --mode initial    # historical + recent
    python -m ingestion.load_databricks --mode daily      # recent only
    python -m ingestion.load_databricks --source fixtures # synthetic test files

Authentication (Databricks SDK): environment variables DATABRICKS_HOST and
DATABRICKS_TOKEN, or a profile created with `databricks auth login`.
"""

from __future__ import annotations

import argparse
import io
import os
import time
from datetime import UTC, datetime

from databricks.sdk import WorkspaceClient

from ingestion.load_duckdb import FIXTURES, station_lists
from ingestion.meteoswiss import (
    COLLECTION_POLLEN,
    COLLECTION_SMN,
    FileSpec,
    fetch_meta_raw,
    fetch_raw,
)

CATALOG = os.environ.get("DATABRICKS_CATALOG", "workspace")
SCHEMA = "bronze"
VOLUME = "landing"
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"


# --- Databricks helpers -------------------------------------------------------------------------


def warehouse_id(w: WorkspaceClient) -> str:
    """SQL warehouse to run statements on: env var, otherwise the first one in the workspace."""
    if wid := os.environ.get("DATABRICKS_WAREHOUSE_ID"):
        return wid
    warehouses = list(w.warehouses.list())
    if not warehouses:
        raise RuntimeError("No SQL warehouse found. Set DATABRICKS_WAREHOUSE_ID.")
    return warehouses[0].id


def run_sql(w: WorkspaceClient, wid: str, statement: str) -> None:
    """Execute one SQL statement and wait until it has finished."""
    resp = w.statement_execution.execute_statement(statement=statement, warehouse_id=wid, wait_timeout="30s")
    status = resp.status
    while status.state.value in ("PENDING", "RUNNING"):
        time.sleep(2)
        status = w.statement_execution.get_statement(resp.statement_id).status
    if status.state.value != "SUCCEEDED":
        msg = status.error.message if status.error else status.state.value
        raise RuntimeError(f"SQL failed: {msg}\n---\n{statement}")


def upload(w: WorkspaceClient, path: str, content: bytes) -> None:
    w.files.upload(path, io.BytesIO(content), overwrite=True)


# --- bronze tables ------------------------------------------------------------------------------


def bronze_sql(dataset: str, pattern: str) -> str:
    """Bronze = all landing files of a dataset, all columns as strings, plus load metadata.

    Bronze is rebuilt from the immutable landing files on every run, so it can
    always be reproduced. Duplicates (same day in several loads) are intended;
    the dbt staging models keep the latest load per station and day.
    """
    return f"""
        create or replace table {CATALOG}.{SCHEMA}.bronze_{dataset} as
        select
            *,
            _metadata.file_path              as _source_file,
            _metadata.file_modification_time as _loaded_at
        from read_files(
            '{LANDING}/{dataset}/{pattern}',
            format => 'csv',
            header => true,
            sep => ';',
            encoding => 'windows-1252',
            inferColumnTypes => false
        )
    """


def run(mode: str, source: str) -> None:
    fixtures = FIXTURES if source == "fixtures" else None
    updates = ["historical", "recent"] if mode == "initial" else ["recent"]
    load_ts = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    pollen_stations, weather_stations = station_lists()

    w = WorkspaceClient()
    wid = warehouse_id(w)
    print(f"Workspace: {w.config.host}  warehouse: {wid}  landing: {LANDING}")

    run_sql(w, wid, f"create schema if not exists {CATALOG}.{SCHEMA}")
    run_sql(w, wid, f"create volume if not exists {CATALOG}.{SCHEMA}.{VOLUME}")

    # 1. landing: upload raw files ------------------------------------------------------------
    for collection, dataset in [(COLLECTION_POLLEN, "pollen_stations"), (COLLECTION_SMN, "weather_stations")]:
        filename, raw = fetch_meta_raw(collection, "stations", fixtures)
        upload(w, f"{LANDING}/{dataset}/current/{filename}", raw)  # metadata: always latest version
        print(f"  uploaded {dataset}/current/{filename}")

    for collection, stations, dataset in [
        (COLLECTION_POLLEN, pollen_stations, "pollen_daily"),
        (COLLECTION_SMN, weather_stations, "weather_daily"),
    ]:
        n = 0
        for station in stations:
            for update in updates:
                spec = FileSpec(collection, station, "d", update)
                raw = fetch_raw(spec, fixtures)
                if raw is None:
                    continue
                upload(w, f"{LANDING}/{dataset}/{load_ts}/{spec.filename}", raw)
                n += 1
        print(f"  uploaded {n:>3} files to {dataset}/{load_ts}/")

    # 2. bronze: rebuild Delta tables from landing -------------------------------------------
    for dataset, pattern in [
        ("pollen_stations", "current/*.csv"),
        ("weather_stations", "current/*.csv"),
        ("pollen_daily", "*/*.csv"),
        ("weather_daily", "*/*.csv"),
    ]:
        run_sql(w, wid, bronze_sql(dataset, pattern))
        print(f"  bronze_{dataset} rebuilt")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--mode", choices=["initial", "daily"], default="daily")
    parser.add_argument("--source", choices=["api", "fixtures"], default="api")
    args = parser.parse_args()
    run(args.mode, args.source)


if __name__ == "__main__":
    main()

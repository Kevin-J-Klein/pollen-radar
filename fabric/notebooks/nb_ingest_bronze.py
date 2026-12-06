# Fabric notebook: nb_ingest_bronze
# ---------------------------------------------------------------------------
# Loads MeteoSwiss raw files into the bronze layer of the Lakehouse (Delta tables).
# Same logic as ingestion/load_duckdb.py, but writes with Spark to OneLake.
#
# Setup (once):
#   1. Attach the Lakehouse "lh_pollen" as default lakehouse of this notebook.
#   2. Upload to the Lakehouse under Files/code/:
#        - ingestion/meteoswiss.py
#        - dbt/seeds/station_mapping.csv
#   3. Call this notebook from the Data Factory pipeline "pl_pollen_daily"
#      with the parameter mode = "daily" (or "initial" for the first load).
# ---------------------------------------------------------------------------

# PARAMETERS CELL (mark as parameter cell in Fabric)
mode = "daily"  # "initial" = historical + recent, "daily" = recent only

# ---------------------------------------------------------------------------
import sys

import pandas as pd
from pyspark.sql import functions as F

sys.path.append("/lakehouse/default/Files/code")
from meteoswiss import COLLECTION_POLLEN, COLLECTION_SMN, FileSpec, fetch, fetch_meta  # noqa: E402

mapping = pd.read_csv("/lakehouse/default/Files/code/station_mapping.csv")
pollen_stations = sorted(mapping["pollen_station_abbr"].str.lower().unique())
weather_stations = sorted(mapping["weather_station_abbr"].str.lower().unique())
updates = ["historical", "recent"] if mode == "initial" else ["recent"]


def write_bronze(df: pd.DataFrame, table: str, write_mode: str = "append") -> None:
    sdf = spark.createDataFrame(df.astype({c: "string" for c in df.columns if c != "_loaded_at"}))  # noqa: F821
    sdf = sdf.withColumn("_loaded_at", F.col("_loaded_at").cast("timestamp"))
    (
        sdf.write.format("delta")
        .mode(write_mode)
        .option("mergeSchema", "true")  # new source columns are added automatically
        .saveAsTable(table)
    )
    print(f"{table:<28} +{len(df):>6} rows ({write_mode})")


# metadata: full refresh
write_bronze(fetch_meta(COLLECTION_POLLEN, "stations"), "bronze_pollen_stations", "overwrite")
write_bronze(fetch_meta(COLLECTION_SMN, "stations"), "bronze_weather_stations", "overwrite")

# measurements: append-only (dedup in dbt staging)
for collection, stations, table in [
    (COLLECTION_POLLEN, pollen_stations, "bronze_pollen_daily"),
    (COLLECTION_SMN, weather_stations, "bronze_weather_daily"),
]:
    frames = [
        df
        for station in stations
        for update in updates
        if (df := fetch(FileSpec(collection, station, "d", update))) is not None
    ]
    if frames:
        write_bronze(pd.concat(frames, ignore_index=True), table)

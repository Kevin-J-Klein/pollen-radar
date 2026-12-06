"""Download and parse MeteoSwiss Open Government Data (OGD) station files.

Source: MeteoSwiss (CC-BY, "Source: MeteoSwiss" must be cited).
Docs:   https://opendatadocs.meteoswiss.ch

File conventions (per MeteoSwiss docs):
- one CSV per station, e.g. ogd-pollen_pzh_d_recent.csv
- granularity: t (10 min), h (hourly), d (daily), m, y
- update frequency: historical (since start), recent (current year until yesterday), now
- separator ';', decimal '.', encoding Windows-1252
- timestamps 'dd.mm.yyyy HH:MM' in UTC; empty field = missing value

This module is deliberately free of any database code so it can be reused
locally (DuckDB) and in a Microsoft Fabric notebook (Spark / Delta).
"""

from __future__ import annotations

import io
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

STAC_BASE = "https://data.geo.admin.ch/api/stac/v1"
DATA_BASE = "https://data.geo.admin.ch"

COLLECTION_POLLEN = "ch.meteoschweiz.ogd-pollen"
COLLECTION_SMN = "ch.meteoschweiz.ogd-smn"  # automatic weather stations (SwissMetNet)

PREFIX = {COLLECTION_POLLEN: "ogd-pollen", COLLECTION_SMN: "ogd-smn"}

USER_AGENT = "pollen-radar/0.1 (portfolio project)"


@dataclass(frozen=True)
class FileSpec:
    collection: str
    station: str  # lowercase station abbreviation, e.g. "pzh"
    granularity: str = "d"
    update: str = "recent"  # "historical" | "recent" | "now"

    @property
    def filename(self) -> str:
        return f"{PREFIX[self.collection]}_{self.station}_{self.granularity}_{self.update}.csv"

    @property
    def fallback_url(self) -> str:
        return f"{DATA_BASE}/{self.collection}/{self.station}/{self.filename}"


def _get(url: str, *, retries: int = 5, timeout: int = 60) -> requests.Response:
    """GET with truncated exponential backoff + jitter (as recommended by MeteoSwiss)."""
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if resp.status_code < 500 and resp.status_code != 429:
                resp.raise_for_status()
                return resp
        except requests.ConnectionError:
            if attempt == retries - 1:
                raise
        sleep = min(30, 2**attempt) + random.uniform(0, 1)
        time.sleep(sleep)
    resp.raise_for_status()
    return resp


def resolve_url(spec: FileSpec) -> str:
    """Look up the file URL via the STAC item assets; fall back to the known URL pattern."""
    try:
        item = _get(f"{STAC_BASE}/collections/{spec.collection}/items/{spec.station}").json()
        for name, asset in item.get("assets", {}).items():
            if name == spec.filename:
                return asset["href"]
    except requests.HTTPError:
        pass
    return spec.fallback_url


def meta_url(collection: str, kind: str) -> str:
    """kind: 'stations' | 'parameters' | 'datainventory'"""
    return f"{DATA_BASE}/{collection}/{PREFIX[collection]}_meta_{kind}.csv"


def parse_csv(raw: bytes, source_file: str, loaded_at: datetime | None = None) -> pd.DataFrame:
    """Parse a MeteoSwiss CSV into an all-string DataFrame (bronze = raw, no typing).

    Typing (dates, floats) happens in dbt staging models, so bronze stays a
    faithful copy of the source and can be re-processed at any time.
    """
    df = pd.read_csv(
        io.BytesIO(raw),
        sep=";",
        encoding="cp1252",
        dtype=str,
        keep_default_na=False,  # keep empty strings as '' -> NULL handling in staging
    )
    df.columns = [c.strip().lower() for c in df.columns]
    df["_source_file"] = source_file
    df["_loaded_at"] = (loaded_at or datetime.now(UTC)).replace(tzinfo=None)
    return df


def fetch_raw(spec: FileSpec, fixtures_dir: Path | None = None) -> bytes | None:
    """Raw file content from the API (or a local fixtures folder). None = file does not exist."""
    if fixtures_dir is not None:
        path = fixtures_dir / spec.filename
        return path.read_bytes() if path.exists() else None

    try:
        return _get(resolve_url(spec)).content
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return None  # station has no file for this granularity/update
        raise


def fetch(spec: FileSpec, fixtures_dir: Path | None = None) -> pd.DataFrame | None:
    """Fetch one station file and parse it into an all-string DataFrame."""
    raw = fetch_raw(spec, fixtures_dir)
    return None if raw is None else parse_csv(raw, spec.filename)


def fetch_meta_raw(collection: str, kind: str, fixtures_dir: Path | None = None) -> tuple[str, bytes]:
    """Raw metadata file (stations, parameters, ...) -> (filename, content)."""
    filename = f"{PREFIX[collection]}_meta_{kind}.csv"
    if fixtures_dir is not None:
        return filename, (fixtures_dir / filename).read_bytes()
    return filename, _get(meta_url(collection, kind)).content


def fetch_meta(collection: str, kind: str, fixtures_dir: Path | None = None) -> pd.DataFrame:
    filename, raw = fetch_meta_raw(collection, kind, fixtures_dir)
    return parse_csv(raw, filename)

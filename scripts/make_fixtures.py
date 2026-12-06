"""Generate small, synthetic test files in the exact MeteoSwiss OGD format.

They let the whole pipeline (ingestion + dbt build + tests) run offline,
e.g. in the Azure DevOps CI pipeline. Values are invented but follow
realistic seasonal patterns. Real data: see ingestion/meteoswiss.py.

    python scripts/make_fixtures.py
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "ingestion" / "fixtures"
random.seed(42)

# pollen station -> (name, canton, lat, lon, weather station)
POLLEN_STATIONS = {
    "PZH": ("Zürich", "ZH", 47.378, 8.565, "SMA"),
    "PBS": ("Basel", "BS", 47.558, 7.584, "BAS"),
    "PLU": ("Luzern", "LU", 47.044, 8.301, "LUZ"),
}
WEATHER_STATIONS = {
    "SMA": ("Zürich / Fluntern", "ZH", 47.378, 8.566, 556),
    "BAS": ("Basel / Binningen", "BL", 47.541, 7.584, 316),
    "LUZ": ("Luzern", "LU", 47.036, 8.301, 454),
}

# taxon code stem -> (peak day of year, spread in days, peak concentration)
TAXA = {
    "kacory": (45, 14, 180),   # hazel
    "kaalnu": (60, 12, 350),   # alder
    "kafrax": (90, 10, 400),   # ash
    "kabetu": (105, 8, 900),   # birch
    "kaquer": (120, 9, 250),   # oak
    "kafagu": (118, 7, 150),   # beech
    "khpoac": (160, 20, 120),  # grasses
}

HISTORICAL = (date(2024, 1, 1), date(2025, 12, 31))
RECENT = (date(2025, 12, 31), date(2026, 12, 4))  # 31.12.2025 overlaps on purpose (dedup test)


def days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def fmt_ts(d: date) -> str:
    return d.strftime("%d.%m.%Y 00:00")


def fmt(x: float | None, decimals: int = 1) -> str:
    return "" if x is None else f"{x:.{decimals}f}"


def pollen_value(doy: int, peak: int, spread: int, height: float, shift: int) -> float:
    v = height * math.exp(-((doy - peak - shift) ** 2) / (2 * spread**2))
    v *= random.uniform(0.3, 1.6)  # weather noise
    return round(v) if v >= 1 else 0.0


def temperature(d: date, altitude: int) -> tuple[float, float, float]:
    doy = d.timetuple().tm_yday
    mean = 9.5 - 10.5 * math.cos(2 * math.pi * (doy - 15) / 365) - (altitude - 400) * 0.0065
    mean += random.gauss(0, 2.5)
    amp = random.uniform(3, 7)
    return round(mean, 1), round(mean - amp, 1), round(mean + amp, 1)


def write(path: Path, header: list[str], rows: list[list[str]]) -> None:
    text = "\r\n".join(";".join(r) for r in [header, *rows]) + "\r\n"
    path.write_bytes(text.encode("cp1252"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    meta_header = [
        "station_abbr", "station_name", "station_canton", "station_height_masl",
        "station_coordinates_wgs84_lat", "station_coordinates_wgs84_lon",
    ]
    write(OUT / "ogd-pollen_meta_stations.csv", meta_header, [
        [abbr, name, canton, "400", str(lat), str(lon)]
        for abbr, (name, canton, lat, lon, _) in POLLEN_STATIONS.items()
    ])
    write(OUT / "ogd-smn_meta_stations.csv", meta_header, [
        [abbr, name, canton, str(alt), str(lat), str(lon)]
        for abbr, (name, canton, lat, lon, alt) in WEATHER_STATIONS.items()
    ])

    pollen_header = ["station_abbr", "reference_timestamp"] + [
        f"{stem}d{suffix}" for stem in TAXA for suffix in ("0", "1")
    ]
    for abbr in POLLEN_STATIONS:
        shift = random.randint(-5, 5)
        for update, (start, end) in [("historical", HISTORICAL), ("recent", RECENT)]:
            rows = []
            for d in days(start, end):
                doy = d.timetuple().tm_yday
                values = []
                for peak, spread, height in TAXA.values():
                    v1 = pollen_value(doy, peak, spread, height, shift)
                    v0 = pollen_value(doy, peak, spread, height, shift)
                    # simulate occasional instrument outages
                    if random.random() < 0.01:
                        v1 = None
                    values += [fmt(v0, 0), fmt(v1, 0)]
                rows.append([abbr, fmt_ts(d), *values])
            write(OUT / f"ogd-pollen_{abbr.lower()}_d_{update}.csv", pollen_header, rows)

    weather_header = ["station_abbr", "reference_timestamp", "tre200d0", "tre200dn", "tre200dx", "rre150d0"]
    for abbr, (*_, alt) in WEATHER_STATIONS.items():
        for update, (start, end) in [("historical", HISTORICAL), ("recent", RECENT)]:
            rows = []
            for d in days(start, end):
                t, tmin, tmax = temperature(d, alt)
                rain = max(0.0, random.gauss(-1, 6))
                rows.append([abbr, fmt_ts(d), fmt(t), fmt(tmin), fmt(tmax), fmt(rain)])
            write(OUT / f"ogd-smn_{abbr.lower()}_d_{update}.csv", weather_header, rows)

    print(f"Fixtures written to {OUT}")


if __name__ == "__main__":
    main()

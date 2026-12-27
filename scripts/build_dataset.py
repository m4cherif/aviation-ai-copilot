"""Build the bundled samples from public source files and the optimization project (read-only).

Only needed to regenerate ``data/samples``; the results are committed.

    python scripts/build_dataset.py --bts <folder with monthly ZIP files> --airports airports.csv
    python scripts/build_dataset.py --optimization ../ai-flight-operations-optimization

``--bts`` expects the unmodified monthly downloads from BTS TranStats, saved as ``2026_10.zip``.
``--airports`` expects the unmodified ``airports.csv`` of OurAirports.

Flights: every flight between the ten airports with the most departures, for twelve months.
Nothing is sampled or imputed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pandas as pd
from aviation_copilot.integrations.optimization import parse_run_result

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"
AIRPORT_COUNT = 10
MONTH_COUNT = 12
AIRLINES = {
    "AA": "American Airlines",
    "AS": "Alaska Airlines",
    "B6": "JetBlue Airways",
    "DL": "Delta Air Lines",
    "F9": "Frontier Airlines",
    "MQ": "Envoy Air",
    "NK": "Spirit Airlines",
    "OH": "PSA Airlines",
    "OO": "SkyWest Airlines",
    "UA": "United Airlines",
    "WN": "Southwest Airlines",
    "YX": "Republic Airways",
}
BTS_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)
BTS_FIELDS = {
    "FlightDate": "flight_date",
    "Reporting_Airline": "airline",
    "Flight_Number_Reporting_Airline": "flight_number",
    "Origin": "origin",
    "Dest": "destination",
    "CRSDepTime": "sched_dep_min",
    "CRSArrTime": "sched_arr_min",
    "DepDelay": "dep_delay_min",
    "ArrDelay": "arr_delay_min",
    "Cancelled": "cancelled",
    "Diverted": "diverted",
    "CancellationCode": "cancellation_code",
    "Distance": "distance_mi",
    "CarrierDelay": "cause_carrier_min",
    "WeatherDelay": "cause_weather_min",
    "NASDelay": "cause_nas_min",
    "SecurityDelay": "cause_security_min",
    "LateAircraftDelay": "cause_late_aircraft_min",
}
TEXT_FIELDS = ("Reporting_Airline", "Origin", "Dest", "CancellationCode")
COLUMNS = [
    "flight_id",
    "flight_date",
    "airline",
    "flight_number",
    "origin",
    "destination",
    "sched_dep_min",
    "sched_arr_min",
    "dep_delay_min",
    "arr_delay_min",
    "cancelled",
    "diverted",
    "cancellation_code",
    "distance_mi",
    "cause_carrier_min",
    "cause_weather_min",
    "cause_nas_min",
    "cause_security_min",
    "cause_late_aircraft_min",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_month(path: Path) -> pd.DataFrame:
    """Read the needed fields of one unmodified BTS monthly file."""
    with zipfile.ZipFile(path) as archive:
        (name,) = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        with archive.open(name) as handle:
            df = pd.read_csv(
                handle,
                usecols=list(BTS_FIELDS),
                dtype=dict.fromkeys(TEXT_FIELDS, "string"),
                parse_dates=["FlightDate"],
            )
    df = df.rename(columns=BTS_FIELDS)
    for column in ("sched_dep_min", "sched_arr_min"):  # local time as hhmm, midnight may be 2400
        df[column] = (df[column] // 100 * 60 + df[column] % 100) % 1440
    for column in ("cancelled", "diverted"):
        df[column] = df[column] == 1
    return df


def build_flights(bts: Path, airports_file: Path) -> None:
    files = sorted(bts.glob("*_*.zip"))[-MONTH_COUNT:]
    df = pd.concat([read_month(f) for f in files], ignore_index=True)
    airports = df["origin"].value_counts().head(AIRPORT_COUNT).index
    df = df[df["origin"].isin(airports) & df["destination"].isin(airports)].copy()
    df["flight_id"] = (
        df["airline"]
        + df["flight_number"].astype("string")
        + "-"
        + df["flight_date"].dt.strftime("%Y%m%d")
        + "-"
        + df["origin"]
    )
    df = df.sort_values(["flight_date", "airline", "flight_number", "sched_dep_min"])
    repeat = df.groupby("flight_id").cumcount()
    df.loc[repeat > 0, "flight_id"] += "-" + (repeat[repeat > 0] + 1).astype("string")
    assert df["flight_id"].is_unique
    minutes = [c for c in df.columns if c.endswith("_min")] + ["distance_mi"]
    df[minutes] = df[minutes].astype("Int16")
    df["flight_date"] = df["flight_date"].dt.date
    target = SAMPLES / "flights.parquet"
    df[COLUMNS].to_parquet(target, index=False, compression="zstd", compression_level=19)

    reference = pd.read_csv(airports_file, keep_default_na=False)
    reference = reference[
        reference["iata_code"].isin(airports) & (reference["type"] == "large_airport")
    ]
    reference = reference.rename(
        columns={
            "iata_code": "airport",
            "municipality": "city",
            "iso_region": "region",
            "latitude_deg": "latitude",
            "longitude_deg": "longitude",
        }
    )[["airport", "name", "city", "region", "latitude", "longitude"]].sort_values("airport")
    assert len(reference) == AIRPORT_COUNT
    reference.to_csv(SAMPLES / "airports.csv", index=False, lineterminator="\n")
    codes = sorted(df["airline"].unique())
    pd.DataFrame({"airline": codes, "name": [AIRLINES[c] for c in codes]}).to_csv(
        SAMPLES / "airlines.csv", index=False, lineterminator="\n"
    )
    raw = []
    for f in files:
        year, month = f.stem.split("_")
        raw.append(
            {
                "source": "US DOT Bureau of Transportation Statistics",
                "url": BTS_URL.format(year=year, month=int(month)),
                "bytes": f.stat().st_size,
                "sha256": sha256(f),
            }
        )
    metadata = {
        "dataset_id": "us_hub_flights",
        "name": "US hub-to-hub flights (BTS on-time records)",
        "kind": "historical_public",
        "rows": len(df),
        "date_start": str(df["flight_date"].min()),
        "date_end": str(df["flight_date"].max()),
        "airports": sorted(airports),
        "sha256": sha256(target),
        "license": "US government work, https://www.usa.gov/government-works",
        "raw_files": raw,
        "airports_file": {
            "source": "OurAirports (public domain)",
            "url": "https://davidmegginson.github.io/ourairports-data/airports.csv",
            "bytes": airports_file.stat().st_size,
            "sha256": sha256(airports_file),
        },
    }
    (SAMPLES / "flights.metadata.json").write_text(json.dumps(metadata, indent=1) + "\n", "utf-8")
    print(len(df), "flights", target.stat().st_size // 1024, "KiB")


def build_optimization(source: Path) -> None:
    target = SAMPLES / "optimization"
    (target / "details").mkdir(parents=True, exist_ok=True)
    for name in ("results.json", "results.csv"):
        shutil.copyfile(source / "benchmarks" / name, target / name)
    report = json.loads((target / "results.json").read_text("utf-8"))
    for entry in report["entries"]:
        name = f"{entry['scenario_id']}.json"
        raw = json.loads((source / "frontend/public/demo" / name).read_text("utf-8"))
        detail = parse_run_result(raw)
        (target / "details" / name).write_text(detail.model_dump_json(indent=1) + "\n", "utf-8")
    for name in ("flights", "aircraft", "gates"):
        shutil.copyfile(source / f"datasets/synthetic/{name}.csv", target / f"schedule_{name}.csv")
    metadata = {
        "source": "https://github.com/m4cherif/ai-flight-operations-optimization",
        "license": "MIT",
        "generated_at": report["generated_at"],
        "sha256": {n: sha256(target / n) for n in ("results.json", "results.csv")},
    }
    (target / "metadata.json").write_text(json.dumps(metadata, indent=1) + "\n", "utf-8")
    print(len(report["entries"]), "scenarios")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bts", type=Path)
    parser.add_argument("--airports", type=Path)
    parser.add_argument("--optimization", type=Path)
    args = parser.parse_args()
    if (args.bts is None) != (args.airports is None):
        parser.error("--bts and --airports belong together")
    if args.bts:
        build_flights(args.bts, args.airports)
    if args.optimization:
        build_optimization(args.optimization)

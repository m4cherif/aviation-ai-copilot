"""Dataset loading, integrity, query safety and calculations."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from aviation_copilot.agent.service import Copilot
from aviation_copilot.analytics.database import (
    AnalyticsDatabase,
    DatasetError,
    QueryTimeoutError,
)
from aviation_copilot.analytics.flights import FlightFilter, UnknownCodeError
from pydantic import ValidationError


def test_dataset_matches_its_metadata(copilot: Copilot, frame: pd.DataFrame) -> None:
    metadata = copilot.database.metadata
    assert len(frame) == metadata["rows"] == copilot.flights.overall(FlightFilter()).flights
    assert str(frame["flight_date"].min())[:10] == metadata["date_start"]


def test_tampered_or_missing_data_is_rejected(data_dir: Path, tmp_path: Path) -> None:
    samples = tmp_path / "samples"
    shutil.copytree(data_dir / "samples", samples)
    with (samples / "flights.parquet").open("ab") as handle:
        handle.write(b"x")
    with pytest.raises(DatasetError, match="checksum"):
        AnalyticsDatabase(samples, tmp_path / "cache")
    (samples / "airports.csv").unlink()
    with pytest.raises(DatasetError):
        AnalyticsDatabase(samples, tmp_path / "cache")


def test_invalid_records_are_rejected(data_dir: Path, tmp_path: Path) -> None:
    import hashlib

    samples = tmp_path / "samples"
    shutil.copytree(data_dir / "samples", samples)
    path = samples / "flights.parquet"
    broken = pd.read_parquet(path).head(50)
    broken = pd.concat([broken, broken.head(1)])
    broken.to_parquet(path)
    metadata = json.loads((samples / "flights.metadata.json").read_text("utf-8"))
    metadata["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (samples / "flights.metadata.json").write_text(json.dumps(metadata), "utf-8")
    with pytest.raises(DatasetError, match="duplicate flight_id"):
        AnalyticsDatabase(samples, tmp_path / "cache")


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM flights",
        "CREATE TABLE x AS SELECT 1",
        "DROP TABLE flights",
        "SELECT * FROM read_csv('C:/Windows/win.ini')",
        "COPY flights TO 'out.csv'",
        "ATTACH 'other.duckdb'",
        "SET enable_external_access = true",
    ],
)
def test_connection_cannot_write_or_reach_files(copilot: Copilot, sql: str) -> None:
    with pytest.raises(duckdb.Error):
        copilot.database.query(sql)


def test_long_query_is_interrupted(data_dir: Path) -> None:
    database = AnalyticsDatabase(data_dir / "samples", data_dir / "cache", timeout_seconds=0.2)
    with pytest.raises(QueryTimeoutError):
        database.query("SELECT count(*) FROM range(100000000) a, range(100000) b")
    assert database.query("SELECT 1 AS one") == [{"one": 1}]
    database.close()


def test_result_size_is_bounded(copilot: Copilot) -> None:
    assert len(copilot.database.query("SELECT * FROM flights", limit=7)) == 7


@pytest.mark.parametrize("value", ["ORD' OR '1'='1", "ORD; DROP TABLE flights", "XXX", ""])
def test_filter_values_cannot_inject_sql(copilot: Copilot, value: str) -> None:
    with pytest.raises((UnknownCodeError, ValueError)):
        copilot.flights.overall(FlightFilter(origin=value))


def test_overall_figures_match_pandas(copilot: Copilot, frame: pd.DataFrame) -> None:
    subset = frame[(frame["airline"] == "UA") & (frame["origin"] == "DEN")]
    stats = copilot.flights.overall(FlightFilter(airline="UA", origin="DEN"))
    assert stats.flights == len(subset)
    assert stats.cancelled == subset["cancelled"].sum()
    assert stats.avg_dep_delay == pytest.approx(subset["dep_delay_min"].mean(), abs=0.01)
    arrivals = subset["arr_delay_min"].dropna()
    assert stats.late_arr_pct == pytest.approx(100 * (arrivals >= 15).mean(), abs=0.01)


def test_date_range_is_inclusive(copilot: Copilot, frame: pd.DataFrame) -> None:
    f = FlightFilter(start_date=date(2026, 1, 1), end_date=date(2026, 1, 2))
    days = pd.to_datetime(frame["flight_date"]).dt.strftime("%Y-%m-%d")
    assert copilot.flights.overall(f).flights == days.isin(["2026-01-01", "2026-01-02"]).sum()
    with pytest.raises(ValidationError):
        FlightFilter(start_date=date(2026, 2, 1), end_date=date(2026, 1, 1))


def test_groups_sum_to_total(copilot: Copilot) -> None:
    total = copilot.flights.overall(FlightFilter()).flights
    for group in ("month", "airline", "origin", "hour", "weekday"):
        assert sum(g.flights for g in copilot.flights.grouped(FlightFilter(), group)) == total


def test_distribution_counts_every_arrival_once(copilot: Copilot, frame: pd.DataFrame) -> None:
    result = copilot.flights.distribution(FlightFilter(), "arrival")
    assert sum(n for _, n in result["bins"]) == frame["arr_delay_min"].notna().sum()


def test_empty_selection_gives_no_figures(copilot: Copilot) -> None:
    stats = copilot.flights.overall(
        FlightFilter(start_date=date(2019, 1, 1), end_date=date(2019, 2, 1))
    )
    assert stats.flights == 0
    assert stats.avg_dep_delay is None


def test_rows_are_paginated_and_filtered(copilot: Copilot) -> None:
    f = FlightFilter(origin="ORD", destination="LAX")
    first, total = copilot.flights.rows(f, status="cancelled", limit=5)
    second, _ = copilot.flights.rows(f, status="cancelled", limit=5, offset=5)
    assert total > 10
    assert all(r["cancelled"] and r["origin"] == "ORD" for r in first + second)
    assert not {r["flight_id"] for r in first} & {r["flight_id"] for r in second}


def test_provenance_names_public_sources_only(copilot: Copilot) -> None:
    metadata = copilot.database.metadata
    assert len(metadata["raw_files"]) == 12
    assert all(
        f["url"].startswith("https://transtats.bts.gov/PREZIP/") for f in metadata["raw_files"]
    )
    assert metadata["airports_file"]["source"].startswith("OurAirports")


def test_departed_then_cancelled_flights_count_as_documented(
    copilot: Copilot, frame: pd.DataFrame
) -> None:
    """docs/data-provenance.md states this number."""
    assert int((frame["cancelled"] & frame["dep_delay_min"].notna()).sum()) == 205
    average = copilot.flights.overall(FlightFilter()).avg_dep_delay
    assert average == pytest.approx(float(frame["dep_delay_min"].mean()))

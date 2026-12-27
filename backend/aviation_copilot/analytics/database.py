"""Read-only DuckDB access.

The database file is built once from the bundled samples and named after their content hash.
After the build it is opened read-only with external access disabled and the configuration
locked, so no statement can write, read other files or load extensions.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb

from aviation_copilot.schemas import DataKind, Provenance

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "1"
REQUIRED_COLUMNS = {
    "flight_id",
    "flight_date",
    "airline",
    "origin",
    "destination",
    "dep_delay_min",
    "arr_delay_min",
    "cancelled",
}


class DatasetError(RuntimeError):
    """A dataset is missing or violates its schema."""


class QueryTimeoutError(RuntimeError):
    """A query exceeded the configured time limit."""


def _reader(path: Path) -> str:
    """Table function for a source file. CSV, Parquet and JSON are supported."""
    functions = {".parquet": "read_parquet", ".csv": "read_csv", ".json": "read_json"}
    try:
        return functions[path.suffix.lower()]
    except KeyError:
        raise DatasetError(f"Unsupported file type: {path.name}") from None


class AnalyticsDatabase:
    def __init__(
        self,
        samples_dir: Path,
        cache_dir: Path,
        *,
        threads: int = 2,
        timeout_seconds: float = 15,
    ):
        self._timeout = timeout_seconds
        try:
            self.metadata: dict[str, Any] = json.loads(
                (samples_dir / "flights.metadata.json").read_text("utf-8")
            )
        except (OSError, ValueError) as error:
            raise DatasetError(f"Dataset metadata unavailable: {error}") from error
        sources = {
            "flights": samples_dir / "flights.parquet",
            "airports": samples_dir / "airports.csv",
            "airlines": samples_dir / "airlines.csv",
            "schedule_flights": samples_dir / "optimization" / "schedule_flights.csv",
        }
        digest = hashlib.sha256(SCHEMA_VERSION.encode())
        for name, path in sources.items():
            if not path.is_file():
                raise DatasetError(f"Missing data file: {path.name}")
            content = path.read_bytes()
            if name == "flights" and hashlib.sha256(content).hexdigest() != self.metadata["sha256"]:
                raise DatasetError("flights.parquet does not match its recorded checksum")
            digest.update(content)
        self.path = cache_dir / f"analytics-{digest.hexdigest()[:16]}.duckdb"
        if not self.path.exists():
            self._build(sources)
        self._connection = duckdb.connect(
            str(self.path),
            read_only=True,
            config={
                "threads": threads,
                "enable_external_access": "false",
                "lock_configuration": "true",
            },
        )

    def _build(self, sources: dict[str, Path]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        with duckdb.connect(str(temporary)) as connection:
            for name, path in sources.items():
                # Table names and functions are constants above; only the path is a value.
                connection.execute(
                    f"CREATE TABLE {name} AS SELECT * FROM {_reader(path)}(?)",
                    [str(path)],
                )
            self._validate(connection)
        try:
            os.replace(temporary, self.path)
        except PermissionError:  # another process finished the same build first
            temporary.unlink(missing_ok=True)
        logger.info("Built analytics database %s", self.path.name)

    @staticmethod
    def _validate(connection: duckdb.DuckDBPyConnection) -> None:
        columns = {row[0] for row in connection.execute("DESCRIBE flights").fetchall()}
        if missing := REQUIRED_COLUMNS - columns:
            raise DatasetError(f"flights lacks columns: {sorted(missing)}")
        checks = {
            "duplicate flight_id": "SELECT count(*) - count(DISTINCT flight_id) FROM flights",
            "missing key values": "SELECT count(*) FROM flights WHERE flight_date IS NULL "
            "OR airline IS NULL OR origin IS NULL OR destination IS NULL OR cancelled IS NULL",
            "origin equals destination": "SELECT count(*) FROM flights WHERE origin = destination",
            "delay on a cancelled flight": "SELECT count(*) FROM flights "
            "WHERE cancelled AND arr_delay_min IS NOT NULL",
            "unknown airport": "SELECT count(*) FROM flights WHERE origin NOT IN "
            "(SELECT airport FROM airports) OR destination NOT IN (SELECT airport FROM airports)",
            "unknown airline": "SELECT count(*) FROM flights WHERE airline NOT IN "
            "(SELECT airline FROM airlines)",
        }
        for label, sql in checks.items():
            row = connection.execute(sql).fetchone()
            if row is None or row[0]:
                raise DatasetError(f"flights failed validation: {label}")

    def query(
        self, sql: str, params: Sequence[Any] = (), limit: int = 1_000
    ) -> list[dict[str, Any]]:
        """Run a predefined statement with bound parameters. ``limit`` bounds fetched rows."""
        cursor = self._connection.cursor()
        expired = threading.Event()

        def interrupt() -> None:
            expired.set()
            cursor.interrupt()

        timer = threading.Timer(self._timeout, interrupt)
        timer.daemon = True
        timer.start()
        try:
            result = cursor.execute(sql, list(params))
            names = [d[0] for d in result.description or []]
            return [dict(zip(names, row, strict=True)) for row in result.fetchmany(limit)]
        except duckdb.InterruptException as error:
            if expired.is_set():
                raise QueryTimeoutError(f"Query exceeded {self._timeout:g} s") from error
            raise
        finally:
            timer.cancel()
            cursor.close()

    def close(self) -> None:
        self._connection.close()

    def flight_provenance(self) -> Provenance:
        m = self.metadata
        return Provenance(
            dataset_id=m["dataset_id"],
            name=m["name"],
            kind=DataKind.HISTORICAL_PUBLIC,
            source="US DOT Bureau of Transportation Statistics, Reporting Carrier On-Time Performance",
            license="US government work",
            coverage=(
                f"{m['rows']:,} flights between {len(m['airports'])} airports, "
                f"{m['date_start']} to {m['date_end']}"
            ),
        )

    def schedule_provenance(self) -> Provenance:
        return Provenance(
            dataset_id="synthetic_hub_schedule",
            name="Synthetic hub schedule",
            kind=DataKind.SYNTHETIC,
            source="https://github.com/m4cherif/ai-flight-operations-optimization",
            license="MIT",
            coverage="96 generated flight legs over two days; describes no real airline",
        )

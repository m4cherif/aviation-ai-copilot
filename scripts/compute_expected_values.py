"""Reference values for the evaluation, computed with pandas straight from the source files.

Independent of the DuckDB queries and tools under test:

    python scripts/compute_expected_values.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"


def main() -> None:
    f: Any = pd.read_parquet(SAMPLES / "flights.parquet")
    f["month"] = pd.to_datetime(f["flight_date"]).dt.strftime("%Y-%m")
    f["route"] = f["origin"] + "-" + f["destination"]
    f["cancelled"] = f["cancelled"].astype(bool)

    def late(x: Any) -> float:
        valid = x.dropna()
        return float(100 * (valid >= 15).sum() / len(valid))

    def cancelled(x: pd.DataFrame) -> float:
        return float(100 * x["cancelled"].sum() / len(x))

    arrivals = f["arr_delay_min"].dropna().astype(float)
    routes = f.groupby("route")["dep_delay_min"].mean().astype(float)
    hours = f.groupby(f["sched_dep_min"] // 60)["dep_delay_min"].agg(["mean", "size"])
    hours = hours[hours["size"] >= 100]["mean"].astype(float)
    causes = f[[c for c in f.columns if c.startswith("cause_")]].sum().astype(float)
    ord_lax = f[f["route"] == "ORD-LAX"]
    den = f[(f["origin"] == "DEN") | (f["destination"] == "DEN")]
    july = f[f["month"] == "2026-07"]
    ua = f[f["airline"] == "UA"]
    values: dict[str, Any] = {
        "all.flights": len(f),
        "all.avg_dep_delay": f["dep_delay_min"].mean(),
        "all.avg_arr_delay": arrivals.mean(),
        "all.late_arr_pct": late(f["arr_delay_min"]),
        "all.cancelled": f["cancelled"].sum(),
        "all.cancelled_pct": cancelled(f),
        "all.arr_p50": arrivals.quantile(0.5),
        "all.arr_p90": arrivals.quantile(0.9),
        "routes.max_avg_dep_delay": routes.max(),
        "hours.max_avg_dep_delay": hours.max(),
        "hours.min_avg_dep_delay": hours.min(),
        "causes.late_aircraft_pct": 100 * causes["cause_late_aircraft_min"] / causes.sum(),
        "ord_lax.flights": len(ord_lax),
        "ord_lax.avg_dep_delay": ord_lax["dep_delay_min"].mean(),
        "den.flights": len(den),
        "den.avg_arr_delay": den["arr_delay_min"].mean(),
        "july.flights": len(july),
        "july.late_arr_pct": late(july["arr_delay_min"]),
        "ua.late_arr_pct": late(ua["arr_delay_min"]),
        "wn.late_arr_pct": late(f[f["airline"] == "WN"]["arr_delay_min"]),
        "dl.cancelled_pct": cancelled(f[f["airline"] == "DL"]),
        "jan.cancelled_pct": cancelled(f[f["month"] == "2026-01"]),
        "sea.dep.avg_dep_delay": f[f["origin"] == "SEA"]["dep_delay_min"].mean(),
    }
    for code in ("ORD", "DEN", "ATL", "PHX"):
        values[f"{code.lower()}.dep.avg_dep_delay"] = f[f["origin"] == code]["dep_delay_min"].mean()

    b = pd.read_csv(SAMPLES / "optimization" / "results.csv")
    table: Any = b.set_index(["scenario_id", "metric"])
    for scenario in ("combined_moderate", "combined_severe", "gate_closure_severe"):
        for metric in ("operational_cost", "cancelled_flights", "total_delay_minutes"):
            for side in ("baseline", "optimized"):
                values[f"{scenario}.{metric}.{side}"] = table.loc[(scenario, metric), side]
        gap = table.loc[(scenario, "operational_cost"), "optimality_gap"]
        values[f"{scenario}.gap_pct"] = 100 * float(gap)
    cost = b[b["metric"] == "operational_cost"]
    values["cost.max_reduction"] = -cost["difference"].min()
    values["status.optimal"] = (cost["solver_status"] == "OPTIMAL").sum()
    values["status.feasible"] = (cost["solver_status"] == "FEASIBLE").sum()

    target = ROOT / "evaluations" / "cases" / "expected_values.json"
    content = {
        "method": "scripts/compute_expected_values.py (pandas), independent of the tools",
        "values": {k: round(float(v), 4) for k, v in values.items()},
    }
    target.write_text(json.dumps(content, indent=1) + "\n", "utf-8", newline="\n")
    print(len(values), "values")


if __name__ == "__main__":
    main()

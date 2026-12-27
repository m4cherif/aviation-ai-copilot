# Tool registry

A tool has a name, a description, an input model, an output model and a handler. The registry is the only way to run one.

- Unknown names are rejected. Unknown or invalid arguments are rejected with an explanation.
- All tools are read-only. None accepts SQL, file paths, URLs or commands.
- Flight queries are fixed SQL statements with bound parameters, a timeout and a row limit.
- Failures become part of the execution record. Internal error details stay in the server log.

| Tool | Purpose | Arguments |
|---|---|---|
| `get_flight_summary` | Overall flight count, average and median delays, share of late flights and cancellation rate for any filter | flight filter |
| `get_flight_details` | List individual flights with their times, delays and status | flight filter, `flight_id`, `flight_number`, `status`, `limit` |
| `analyze_departure_delays` | Departure delays broken down by month, weekday, scheduled departure hour, airline, origin, destination or route | flight filter, `group_by`, `min_flights` |
| `analyze_arrival_delays` | Arrival delays broken down by month, weekday, scheduled departure hour, airline, origin, destination or route | flight filter, `group_by`, `min_flights` |
| `analyze_delay_causes` | Airline-reported causes of late arrivals: Late-arriving aircraft, Air carrier, National Aviation System, Extreme weather, Security | flight filter |
| `compare_airports` | Compare two or more airports on departure delay, arrival delay and cancellations | `airports`, `airline`, `start_date`, `end_date` |
| `compare_airlines` | Compare selected airlines, or rank all of them, on punctuality and cancellations | flight filter, `airlines`, `min_flights` |
| `analyze_route_performance` | Statistics of one route (set origin and destination), or a ranking of routes by a chosen metric | flight filter, `sort_by`, `descending`, `limit`, `min_flights` |
| `get_cancellation_statistics` | Cancellation rate, reported reasons and a breakdown by the chosen dimension | flight filter, `group_by` |
| `get_delay_distribution` | Histogram and percentiles of departure or arrival delays | flight filter, `kind` |
| `get_operational_trends` | Month-by-month volume, punctuality and cancellations | flight filter |
| `list_optimization_scenarios` | List the disruption scenarios with severity, solver status and optimality gap | none |
| `get_optimization_results` | Full baseline and optimized results of one scenario, including schedule changes | `scenario_id` |
| `compare_baseline_optimized` | Compare one metric across several scenarios, a disruption family or a severity level, and find the largest improvement | `scenario_ids`, `family`, `severity`, `metric` |
| `explain_optimization_tradeoffs` | Explain why metrics improve or get worse in one scenario, using the objective's cost components | `scenario_id` |
| `search_aviation_knowledge` | Search educational documents on delay terminology, airline operations, rotations, gate allocation, disruption recovery, performance indicators, predictive and prescriptive analytics, constraint programming, CP-SAT, solver status and model limitations | `query`, `top_k`, `category` |
| `generate_analytical_report` | Generate a complete structured report | `report_type`, `airports`, `airline`, `origin`, `destination`, `start_date`, `end_date`, `scenario_id` |

"Flight filter" means `airline`, `airport`, `origin`, `destination`, `start_date` and `end_date`. The full JSON schemas are at `GET /api/v1/tools` and in Agent Studio.

## Adding a tool

1. Define an input model and a `ToolOutput` subclass.
2. Return provenance, and state limitations where they matter.
3. Register the tool in the matching `register_…` function.
4. Add an example call to `backend/tests/test_tools.py`. The test suite fails if one is missing.
5. For the offline mode, add a routing rule and an evaluation question.

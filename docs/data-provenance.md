# Data provenance

Every tool result names its dataset, source, licence and coverage. Historical, synthetic and optimization data are never combined into one figure.

## Flights (historical)

- **Source:** US DOT Bureau of Transportation Statistics, Reporting Carrier On-Time Performance, a US government work. No endorsement is implied.
- **Selection:** every flight between the ten airports with the most departures (ATL, CLT, DEN, DFW, LAS, LAX, MCO, ORD, PHX, SEA), 2025-11-01 to 2026-10-31. Nothing is sampled or imputed.
- **Path:** `scripts/build_dataset.py` reads the unmodified monthly ZIP files published by BTS. It selects 18 columns, renames them, converts clock times to minutes and adds a `flight_id`. No values are corrected.
- **Integrity:** `data/samples/flights.metadata.json` lists each source file with its URL, size and SHA-256. The backend verifies the checksum of the bundled file and checks the records before use.
- **Definitions:** a delay is actual minus scheduled time, so early flights are negative. "Late" means 15 minutes or more. Arrival figures exclude cancelled and diverted flights. Departure figures cover every flight with a reported departure delay, including 205 that were cancelled after leaving the gate. Airlines report the delay causes, and only for late arrivals.
- **Not included:** flights to other airports, airlines that do not report, passengers, crews, aircraft and weather observations.

## Airports and airlines (reference)

City, name, region and coordinates of the ten airports come from [OurAirports](https://ourairports.com/data/), which releases its data to the public domain. The names of the twelve airlines were added by hand.

## Relation to Flight Data Intelligence

The author's separate project Flight Data Intelligence uses the same public BTS and OurAirports downloads and reserves all rights in its own work. The unmodified downloads were read from its local folder to avoid fetching them again. Nothing else was used: no code, documents, models, cleaned data or results.

An earlier build of the sample started from that project's converted monthly files. The release review replaced it with the direct build above. Both builds contain the same values in all 471,722 rows.

## Optimization (synthetic input, imported results)

- **Source:** [ai-flight-operations-optimization](https://github.com/m4cherif/ai-flight-operations-optimization), MIT, run of 2026-12-26.
- `results.json` and `results.csv` are unchanged copies. The backend rejects them if the two files disagree.
- `details/` is derived from the project's stored schedules. The benchmark was not rerun.
- Schedule, fleet, passengers and disruptions are generated. Costs are weights of an objective function, not money.

## Knowledge base

16 documents written for this project (MIT) and 2 documents from the optimization project (MIT). Documents added by users stay in `data/user_documents`, which Git ignores.

## Demo data

`frontend/public/demo` contains unmodified responses of the offline backend, written by `scripts/export_demo.py`. The status file is the exception: its mode is set to "static". The flight list is an evenly spaced sample of 600 flights and is labelled as such; all other figures cover the full dataset.

## Licences

See [third-party data and software](../THIRD_PARTY_NOTICES.md) for terms and redistribution conditions.

## Rebuilding the samples

```bash
python scripts/build_dataset.py --bts <folder with 2025_11.zip … 2026_10.zip> --airports <airports.csv>
python scripts/build_dataset.py --optimization ../ai-flight-operations-optimization
```

The download addresses are in `data/samples/flights.metadata.json`.

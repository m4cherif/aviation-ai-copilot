---
document_id: optimization-project-evaluation
title: "Optimization Project: Evaluation Methodology"
category: project-documentation
source: "https://github.com/m4cherif/ai-flight-operations-optimization/blob/main/docs/evaluation-methodology.md (commit 11e1381)"
license: "MIT, Copyright (c) 2026 Mohamed Cherif"
version: "0.1.0"
---
# Evaluation methodology

Baseline and optimized schedules are computed from the same disrupted dataset, with the same
recovery rules. They pass the same validator and are measured by the same function,
`evaluation/metrics.py`.

## Baseline

`optimization/baseline.py` is a deterministic, single-pass rule set. Rotations are handled in
scheduled order.

1. Use the published aircraft at its earliest possible time.
2. If it is unusable, or later than 60 min (`baseline_swap_threshold_minutes`), use the compatible
   aircraft that allows the earliest departure. A known delay on the rotation raises the threshold.
3. Keep the published gate if it is free, otherwise use the first free compatible gate, otherwise
   wait for one.
4. Cancel the rotation if no option is within the maximum delay.

Earlier decisions are never revised. The baseline is a reference for simple rules, not a model of a
real operations control centre. Improvements over it do not transfer to an airline.

## Metrics

| Metric | Definition |
|---|---|
| Scheduled flights | All legs in the dataset |
| Operated, cancelled flights | Legs with and without a departure |
| On-time departure rate | Operated flights at most 15 min late ÷ operated flights |
| Average, median, maximum delay | Departure delay over operated flights, including on-time ones |
| Total delay | Sum of departure delays of operated flights |
| Passenger-weighted delay | Sum of delay × booked passengers |
| Aircraft utilization | Block minutes ÷ available aircraft minutes |
| Gate utilization | Handling minutes ÷ open gate minutes |
| Aircraft reassignments | Operated rotations not flown by the published aircraft |
| Gate reassignments | Operated flights not using the published hub gate |
| Operational cost | Objective function recomputed from the schedule, in hypothetical units |
| Solver execution time | Wall time reported by CP-SAT, without model building |

Utilization is measured between the first scheduled departure and the last scheduled arrival.
Numerator and denominator are clipped to that window, which is the same for both schedules.

**Undefined values.** If nothing is operated, the on-time rate and the delay statistics are `null`,
not zero.

**Survivorship effect.** On-time rate and delay statistics ignore cancelled flights. A schedule can
improve them by cancelling late flights, and operating more flights can make them worse. Read them
with the number of cancellations.

## Comparison

- Difference = optimized − baseline.
- Improvement = difference ÷ baseline, signed so that positive is better.
- It is `null` if the baseline is zero or a value is undefined.
- Utilization has no preferred direction, so it gets no improvement value.

## Benchmark

```bash
flightops benchmark --time-limit 60
```

This runs all 16 scenarios and writes:

- `benchmarks/results.json`: statistics, configuration, environment and comparisons.
- `benchmarks/results.csv`: one row per scenario and metric.
- `benchmarks/summary.md`: the table used in the README.
- `frontend/public/demo/*.json`: full results for the static demonstration.

All four come from the same runs. `backend/tests/test_artifacts.py` checks this: it validates every
published schedule again, recomputes all metrics and compares them with the report and the README.

`results.json` records the complete solver configuration, the Python and OR-Tools versions and the
number of logical CPUs. The published run used an Intel Core i7-1355U laptop (10 cores, 12 threads,
16 GB RAM) with Windows 11.

### Repeatability

| Part | Reproducible |
|---|---|
| Dataset, scenarios, baseline | Exactly, from the seeds |
| Metrics of a given schedule | Exactly |
| Cost of an `OPTIMAL` result | Exactly; the schedule itself may be a different one of equal cost |
| `FEASIBLE` result, solve time, gap | No; they depend on hardware, load and thread timing |

The benchmark was repeated once with the same settings on the same machine. Baseline costs were
identical. Optimized costs:

| Scenario | Published run | Repeat run | Difference |
|---|---:|---:|---:|
| normal | 310.4 (OPTIMAL) | 310.4 (OPTIMAL) | 0.0% |
| aircraft_unavailability_low | 2,300.8 (OPTIMAL) | 2,300.8 (OPTIMAL) | 0.0% |
| aircraft_unavailability_moderate | 9,017.1 (FEASIBLE) | 9,017.1 (FEASIBLE) | 0.0% |
| aircraft_unavailability_severe | 20,435.1 (FEASIBLE) | 20,601.7 (FEASIBLE) | +0.8% |
| gate_closure_low | 30.0 (OPTIMAL) | 30.0 (OPTIMAL) | 0.0% |
| gate_closure_moderate | 90.0 (OPTIMAL) | 90.0 (OPTIMAL) | 0.0% |
| gate_closure_severe | 150.0 (OPTIMAL) | 150.0 (OPTIMAL) | 0.0% |
| incoming_delays_low | 852.4 (OPTIMAL) | 852.4 (OPTIMAL) | 0.0% |
| incoming_delays_moderate | 3,114.8 (FEASIBLE) | 3,114.8 (FEASIBLE) | 0.0% |
| incoming_delays_severe | 8,004.9 (FEASIBLE) | 8,004.9 (FEASIBLE) | 0.0% |
| turnaround_increase_low | 785.0 (OPTIMAL) | 785.0 (OPTIMAL) | 0.0% |
| turnaround_increase_moderate | 2,058.6 (FEASIBLE) | 1,997.8 (FEASIBLE) | -3.0% |
| turnaround_increase_severe | 4,328.8 (FEASIBLE) | 4,444.4 (FEASIBLE) | +2.7% |
| combined_low | 3,101.9 (OPTIMAL) | 3,101.9 (FEASIBLE) | 0.0% |
| combined_moderate | 11,706.5 (FEASIBLE) | 11,543.9 (FEASIBLE) | -1.4% |
| combined_severe | 29,783.1 (FEASIBLE) | 29,800.8 (FEASIBLE) | +0.1% |

Two runs show the size of the variation, but are too few for statistics. A slower machine can also
return `FEASIBLE` where the published run returned `OPTIMAL`.

## Explanations

`explainability/engine.py` compares the finished schedule with the published plan.

- **Observed** reasons are facts in the input or the schedule. Examples are a closure that overlaps
  the planned gate time, or a departure at exactly the previous arrival plus the turnaround.
- **Inferred** reasons are used when no such fact exists, and say so.

For a cancelled rotation, the engine tests whether a compatible aircraft has a sufficient time gap
while all other assignments stay fixed. This is a local test, not a proof that the rotation could not
be operated in a different schedule.

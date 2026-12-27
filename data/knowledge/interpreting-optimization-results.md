---
document_id: interpreting-optimization-results
title: "Interpreting Optimization Results"
category: optimization
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Interpreting Optimization Results

## Compare with a baseline

An objective value has little meaning by itself. The comparison with a baseline on the same input shows the difference that the optimization makes. The baseline should be described, because a weak baseline makes any method look good.

## Look at every metric

A weighted objective can improve while individual metrics get worse. A recovery plan may operate two more flights and accept more delay minutes. A complete report lists improved and worsened metrics and explains which part of the objective caused the change.

## Weights express priorities

The weights decide how many minutes of delay are worth one cancellation or one aircraft change. Different weights lead to different optimal plans. A sensitivity analysis repeats the optimization with other weights and shows which decisions are stable.

## Hypothetical cost units

If the weights are chosen for research, the objective is a score in hypothetical units. It is not money, and a reduction must not be reported as financial savings. Monetary statements would need calibrated cost data for fuel, crew, passenger compensation and other items.

## Feasible results

For results without an optimality proof, report the gap and the time limit together with the improvement. Small differences between two FEASIBLE runs can be caused by solver timing alone.

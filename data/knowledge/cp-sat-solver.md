---
document_id: cp-sat-solver
title: "The CP-SAT Solver"
category: optimization
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# The CP-SAT Solver

## What CP-SAT is

CP-SAT is the constraint programming solver of Google OR-Tools, an open-source optimization library. It works with integer variables and combines techniques from constraint programming, Boolean satisfiability and linear programming. Several search strategies run in parallel and share the bounds and solutions that they find.

## Integer coefficients

All variables and coefficients are integers. Models with decimal weights multiply the weights by a scaling factor and round them. Times are usually expressed in whole minutes.

## Hints

A hint is a suggested value for variables, often taken from a heuristic or a previous plan. It can help the solver to find a good first solution quickly. A hint is not a constraint and not a bound: it does not guarantee that the final solution is at least as good as the hinted one when the solver stops early.

## Time limits and reproducibility

A time limit is common because proving optimality can take much longer than finding a good solution. When a run stops at the limit, the result can depend on the hardware, the number of workers and thread timing, even with a fixed random seed.

---
document_id: solver-status-and-optimality
title: "Solver Status, Feasibility and Optimality"
category: optimization
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Solver Status, Feasibility and Optimality

## Status values

CP-SAT reports one of five statuses. OPTIMAL means that a solution was found and no better one exists for this model. FEASIBLE means that a valid solution was found, but optimality was not proven before the search stopped. INFEASIBLE means it was proven that no solution satisfies all constraints. UNKNOWN means that the search stopped without a solution and without a proof. MODEL_INVALID means that the model itself contains an error.

## What FEASIBLE means in practice

A FEASIBLE result satisfies every constraint and can be used as a candidate plan. It may even be optimal, but this is not known. It must not be described as the best possible solution. It also carries no guarantee of being better than a baseline, so a comparison with the baseline is always needed.

## Bounds and the optimality gap

For a minimization problem the solver keeps a lower bound: no solution can cost less. The relative optimality gap is the difference between the objective value and the lower bound, divided by the objective value. A gap of 0% proves optimality. A gap of 37% means that a better solution could cost up to 37% less; it does not mean that such a solution exists, because the bound may be weak.

## Optimal for the model

Optimality always refers to the model, the input data and the objective weights. If the model omits crew rules or uses arbitrary weights, the optimal plan of the model can still be a poor plan in reality.

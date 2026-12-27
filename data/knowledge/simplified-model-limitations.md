---
document_id: simplified-model-limitations
title: "Limitations of Simplified Aviation Models"
category: limitations
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Limitations of Simplified Aviation Models

## What simplified models leave out

Research models often omit crew duty rules, maintenance planning, passenger connections, airport slots, air traffic flow restrictions, weather, fuel planning, towing and ground equipment. Each omission makes the problem easier. A plan that is feasible in the model may be impossible or illegal in practice.

## Synthetic data

Synthetic schedules allow open and reproducible experiments, but their demand, block times and disruptions do not follow the statistics of a real airline. Improvements measured on synthetic data show how a method behaves. They do not predict the benefit for an airline.

## Perfect information

Many recovery models assume that all disruptions and their durations are known at the start. In reality information arrives gradually, and the end of a disruption is uncertain. Rolling re-optimization and robust or stochastic models address this problem.

## Before applying results to real operations

At least the following steps are needed: validation with real operational data, inclusion of crew, maintenance and regulatory constraints, calibration of the cost weights, testing with experienced controllers, assessment of failure cases, and approval under the applicable safety management process. Until then results are suitable for research, teaching and discussion only.

## Historical data

Historical on-time records describe past schedules and conditions. They do not include cost, passengers or causes in detail, and patterns can change with new schedules, fleets or infrastructure.

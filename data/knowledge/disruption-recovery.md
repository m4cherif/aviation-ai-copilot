---
document_id: disruption-recovery
title: "Disruption Recovery"
category: operations
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Disruption Recovery

## Types of disruption

Common disruptions are an aircraft that becomes unavailable, a gate or runway closure, late inbound flights, longer turnarounds, crew shortages and reduced airport capacity because of weather. Combined disruptions are harder than the sum of their parts, because each one removes the spare resources that would absorb the others.

## Recovery actions

The main actions are to delay flights, swap aircraft, change gates, use spare aircraft, reroute passengers and cancel flights. Recovery is often solved in stages: first aircraft, then crew, then passengers. Integrated approaches give better plans but are harder to compute in time.

## Delay or cancel

Cancelling a flight removes its delay from the statistics but leaves passengers without transport. Operating it late adds delay minutes. For this reason total delay can increase while the number of cancellations decreases: flights that were cancelled in one plan operate late in the other. Neither number is meaningful alone.

## Severity levels

A useful analysis repeats the same disruption at several severity levels. Costs often grow faster than severity, because the schedule first uses its spare aircraft and buffers and then has to cancel or delay flights. The result also shows at which level a recovery method stops being effective.

## Recovery horizon

Recovery aims to return to the published schedule within a defined period, often by the next morning. A plan that solves today's problem by leaving aircraft at the wrong airports overnight moves the disruption to the next day.

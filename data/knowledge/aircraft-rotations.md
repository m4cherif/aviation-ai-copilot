---
document_id: aircraft-rotations
title: "Aircraft Rotations and Allocation"
category: operations
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Aircraft Rotations and Allocation

## What a rotation is

An aircraft rotation is the sequence of flights that one aircraft operates. In a hub-and-spoke network the basic unit is often a round trip: hub to outstation and back. Treating the round trip as one unit keeps the aircraft position consistent. If only one leg were cancelled, the aircraft would be at the wrong airport for its next flight.

## Constraints on aircraft allocation

Several operational constraints decide whether an aircraft can operate a flight:

- Location: the aircraft must be at the departure airport.
- Time: flights of the same aircraft cannot overlap, and a minimum turnaround must fit between them.
- Capacity: the seats must cover the booked passengers.
- Range and type: the aircraft type must be suitable for the sector and permitted at the airport.
- Availability: maintenance or technical faults can remove an aircraft for some hours.
- Gate compatibility: the assigned gate must accept the aircraft type.

Real operations add crew qualification, maintenance deadlines, equipment for over-water flights and other restrictions.

## Minimum turnaround

The turnaround covers disembarking, cleaning, catering, fuelling, loading and boarding. The minimum depends on aircraft size, flight type and station. Planning below the minimum creates an infeasible schedule on paper and a delay in practice.

## Aircraft swaps

A swap exchanges the aircraft of two flights or gives a flight to an idle aircraft. Swaps can stop a delay from spreading, but they may cause gate changes, seat changes, crew changes and maintenance conflicts. Optimization models therefore usually give each swap a small cost, so that swaps occur only when they bring a benefit.

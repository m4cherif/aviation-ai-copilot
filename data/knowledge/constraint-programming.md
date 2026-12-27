---
document_id: constraint-programming
title: "Constraint Programming Basics"
category: optimization
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Constraint Programming Basics

## Variables, domains and constraints

A constraint programming model consists of variables, a finite domain for each variable, and constraints that restrict the combinations of values. A solution gives every variable a value so that all constraints hold. An optional objective ranks the solutions.

## Propagation and search

The solver alternates between propagation and search. Propagation removes values that cannot be part of any solution. If gate 5 is closed from 10:00 to 12:00, all assignments of flights to gate 5 in that period disappear. Search then fixes a variable, propagates again and backtracks when a contradiction appears.

## Scheduling constraints

Constraint programming is strong in scheduling because it has specialised constraints. An interval variable represents an activity with a start, a duration and an end. A no-overlap constraint states that the intervals on one resource do not overlap, which describes one aircraft or one gate. A cumulative constraint limits the simultaneous use of a resource with several units. Optional intervals represent activities that may or may not take place on a resource.

## Hard and soft constraints

Hard constraints must hold in every solution, for example the minimum turnaround. Soft constraints may be violated at a cost in the objective, for example keeping the published gate. Choosing between hard and soft is a modelling decision with a strong influence on the result.

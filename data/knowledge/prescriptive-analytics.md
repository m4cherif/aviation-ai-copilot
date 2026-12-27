---
document_id: prescriptive-analytics
title: "Prescriptive Analytics and Decision Support"
category: analytics
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Prescriptive Analytics and Decision Support

## Purpose

Prescriptive analytics recommends actions. It combines a description of the possible decisions, the constraints that must hold and an objective that measures how good a plan is. Mathematical optimization, constraint programming, simulation and heuristics are common methods.

## Predictive compared with prescriptive analytics

Predictive analytics answers "what is likely to happen?", for example that a flight has a high risk of arriving late. Prescriptive analytics answers "what should we do about it?", for example which aircraft swap gives the lowest total cost. A forecast can be an input to an optimization model, but a forecast is not a decision, and an optimal plan is only as good as its inputs and assumptions.

## The descriptive foundation

Descriptive analytics summarizes what has happened, and diagnostic analytics looks for reasons. They provide the data quality and the understanding that predictive and prescriptive methods need.

## Decision support rather than automation

A recommendation should show its assumptions, its alternatives and the metrics that get worse. Decision-makers can then judge whether the model covers the situation. In safety-related domains, qualified people keep the decision and use approved procedures.

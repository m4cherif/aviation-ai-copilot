---
document_id: predictive-analytics
title: "Predictive Analytics in Aviation"
category: analytics
source: "Written for Aviation AI Copilot by Mohamed Cherif (educational, not official guidance)"
license: "MIT"
version: "1.0 (2026-12)"
---
# Predictive Analytics in Aviation

## Purpose

Predictive analytics estimates what is likely to happen. Typical targets are the probability that a flight arrives late, the expected delay in minutes, passenger demand, no-show rates or the remaining life of a component. The output is a forecast with uncertainty. It does not say what should be done.

## Features and leakage

Useful features for delay prediction are scheduled time, route, airline, season, airport load, historical delay rates and weather forecasts. Every feature must be known at the time of the prediction. Using the actual weather or the actual departure delay to predict delay one day ahead is data leakage and produces results that cannot be reproduced in practice.

## Evaluation

Time-based splits are preferred: train on earlier months and test on later ones. Accuracy alone is misleading because most flights are not late. Precision, recall, the area under the ROC curve, the area under the precision-recall curve and calibration give a more complete picture. A simple baseline, such as the historical late rate of the route, shows whether the model adds value.

## Limits

Delay depends on events that are not visible in schedules, so even good models leave a large part of the variation unexplained. Performance also changes when schedules, airlines or weather patterns change, which makes monitoring necessary.

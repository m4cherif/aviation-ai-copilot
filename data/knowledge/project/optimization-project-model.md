---
document_id: optimization-project-model
title: "Optimization Project: Mathematical Model"
category: project-documentation
source: "https://github.com/m4cherif/ai-flight-operations-optimization/blob/main/docs/mathematical-model.md (commit 11e1381)"
license: "MIT, Copyright (c) 2026 Mohamed Cherif"
version: "0.1.0"
---
# Mathematical model

The implementation is `backend/flightops/optimization/cpsat.py`. Tags such as `[C6]` appear in the
code next to the matching constraint and follow the numbering of the project specification.

## Sets and parameters

| Symbol | Meaning |
|---|---|
| $R$, $F$, $A$, $G$ | Rotations, flights, aircraft, hub gates |
| $F_r$ | Legs of rotation $r$, in order; $\text{first}(r)$ and $\text{last}(r)$ are its end legs |
| $s_f$, $b_f$ | Scheduled departure and block time of flight $f$ |
| $e_f$ | Known initial delay |
| $\tau_f$ | Minimum turnaround before departure |
| $o_f$ | Gate handling time |
| $n_f$, $\pi_f$ | Passenger demand and priority (1 to 3) |
| $D$ | Maximum recovery delay |
| $H$ | Planning horizon |
| $U_a$, $U_g$ | Unavailable periods of an aircraft, closure periods of a gate |
| $\bar a_r$, $\bar g_f$ | Published aircraft and gate |

All times are integer minutes from the start of the horizon.

## Decision variables

- $z_r \in \lbrace 0,1\rbrace$: rotation $r$ is operated.
- $d_f \in \lbrace 0,\dots,D\rbrace$: departure delay. Departure is $t_f = s_f + d_f$, arrival is $t_f + b_f$.
- $x_{ar} \in \lbrace 0,1\rbrace$: aircraft $a$ operates rotation $r$.
- $y_{gf} \in \lbrace 0,1\rbrace$: gate $g$ handles flight $f$.

## Constraints

**Compatibility [C3, C4].** $x_{ar}$ exists only if the type of $a$ is permitted for every leg, every
block time is within the type's maximum, and the seats of $a$ cover $n_f$ on every leg.

**Assignment [C7, C15].** A cancelled rotation uses no aircraft and no gate.

```math
\sum_{a} x_{ar} = z_r \quad \forall r, \qquad \sum_{g} y_{gf} = z_r \quad \forall r,\ f \in F_r
```

**Delay bounds [C11, C13].**

```math
e_f z_r \le d_f \le D z_r
```

If $e_f > D$, the rotation is forced to be cancelled.

**Block time [C12].** Arrival is an expression of departure, so the block time cannot change.

**Outstation turnaround [C6].** For a two-leg rotation with legs $f, f'$, if $z_r = 1$:

```math
t_{f'} \ge t_f + b_f + \tau_{f'}
```

**Aircraft time [C1, C2, C6, C14].** Rotation $r$ on aircraft $a$ occupies the interval

```math
I_{ar} = [\,t_{\text{first}(r)} - \tau_{\text{first}(r)},\ \ t_{\text{last}(r)} + b_{\text{last}(r)}\,)
```

For each aircraft, the optional intervals $I_{ar}$ (present if $x_{ar}=1$) and the fixed intervals
$U_a$ do not overlap. Because the turnaround is part of the interval, an aircraft released from an
outage must also complete its turnaround before departure.

**Location [C5].** Every rotation ends at the hub. If aircraft $a$ starts at outstation $q$, it can
operate hub rotations only after one inbound rotation $r'$ that starts at $q$:

```math
x_{ar} \Rightarrow \bigvee_{r'} x_{ar'}, \qquad x_{ar} \wedge x_{ar'} \Rightarrow \text{start}(I_{ar}) \ge \text{end}(I_{ar'})
```

A rotation that starts at $q$ can be operated only by an aircraft that starts at $q$.

**Gates [C8, C9, C10].** A hub departure occupies its gate during $[t_f - o_f, t_f)$, a hub arrival
during $[t_f + b_f,\ t_f + b_f + o_f)$. For each gate, these intervals and $U_g$ do not overlap.
Compatibility depends on the aircraft that is actually assigned:

```math
y_{gf} \le \sum_{a:\ \text{type}(a) \in \text{types}(g)} x_{ar} \qquad f \in F_r
```

**Horizon.** The first turnaround starts at or after 0; the last handling ends by $H$.

### Redundant constraints

These remove no feasible schedule. They improve the lower bound.

- **[R1]** $d_{\text{first}(r)} \ge \sum_a m_{ar} x_{ar}$, where $m_{ar}$ is the smallest delay possible on
  aircraft $a$ given its outages.
- **[R2]** For each aircraft, rotations that cannot follow each other in either order, even at
  delay $D$, form cliques. At most one rotation per clique is assigned.
- **[R3]** For a group of aircraft, a cumulative constraint limits the simultaneous rotations that
  only this group can operate to the number of available aircraft in it.

In a development experiment with a 20 s limit, [R3] closed the gap on `turnaround_increase_low`
in 8 s. Without it the solver stopped at a 47% gap. A path-flow formulation over
successive rotations was also tried and rejected: it made the model larger and the results worse.

## Objective

```math
\begin{aligned}
\min\ & \sum_{r}\sum_{f \in F_r} (w_d + w_p n_f)\, d_f \\
& + \sum_r (1 - z_r) \sum_{f \in F_r} (w_c + w_{cp} n_f)\bigl(1 + w_\pi(\pi_f - 1)\bigr) \\
& + w_a \sum_r (z_r - x_{\bar a_r r}) + w_g \sum_f (z_{r(f)} - y_{\bar g_f f})
\end{aligned}
```

| Weight | Field | Default |
|---|---|---:|
| $w_d$ | `delay_minute` | 1 |
| $w_p$ | `passenger_delay_minute` | 0.02 |
| $w_c$ | `cancelled_flight` | 1500 |
| $w_{cp}$ | `cancelled_passenger` | 8 |
| $w_a$ | `aircraft_reassignment` | 60 |
| $w_g$ | `gate_reassignment` | 15 |
| $w_\pi$ | `priority_step` | 0.25 |

Values are hypothetical cost units, not money. Coefficients are multiplied by 1000 and rounded,
because CP-SAT needs integers.

**Scale of the trade-offs.** For two legs with 150 passengers each and priority 1:

- One minute of delay on both legs costs $2(1 + 0.02 \cdot 150) = 8$.
- Delaying both legs to the 240 min limit costs 1,920.
- Cancelling the rotation costs $2(1500 + 8 \cdot 150) = 5{,}400$.
- An aircraft change costs as much as 7.5 min of delay, a gate change about 2 min.

Cancelling therefore costs more than any permitted delay of the same rotation. The model cancels
when no aircraft can fit the rotation, or when fitting it would delay several other rotations.

## Solver behaviour

| Status | Meaning | Schedule returned |
|---|---|---|
| `OPTIMAL` | Optimality proven for this model and these weights | yes |
| `FEASIBLE` | Valid schedule, optimality not proven within the time limit | yes |
| `INFEASIBLE` | Proven that no schedule exists | no |
| `UNKNOWN` | Time limit reached without a schedule or a proof | no |
| `MODEL_INVALID` | CP-SAT rejected the model | no |

With cancellation allowed, a feasible schedule always exists: cancel everything. `INFEASIBLE` can
occur only with `allow_cancellation = false`.

The gap is $(\text{objective} - \text{bound}) / \text{objective}$, or 0 if the objective is 0.

**Relation to the baseline.** The baseline is a feasible solution of this model. An `OPTIMAL` result
therefore costs no more than the baseline. For a `FEASIBLE` result there is no such guarantee: the
baseline is only a search hint, not an objective bound.

**Reproducibility.** Data, scenarios and the baseline are deterministic. A run that ends with
`OPTIMAL` always has the same objective value, although equally good schedules may differ. A run that
stops at the time limit depends on hardware and thread timing.

## Assumptions and limits

- One hub; outstation gates and capacity are unlimited.
- An aircraft may use different gates for arrival and departure. The dataset loader requires hub
  turnarounds long enough to contain both handling periods. Towing itself is not modelled.
- Turnaround and gate handling times belong to the flight, not to the assigned aircraft type.
- All disruptions are known at the start of the horizon.
- Crew, maintenance planning, passenger connections, fuel, slots, air traffic control and
  regulatory rules are not modelled.

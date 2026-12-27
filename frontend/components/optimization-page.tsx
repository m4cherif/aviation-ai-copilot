"use client";

import { MessageSquareText } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { IS_STATIC, postJson, resource } from "@/lib/api";
import { formatMs, formatNumber, formatValue, titleCase } from "@/lib/format";
import type { LiveRun, Scenario, ScenarioList, ScenarioSummary, Status } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { Chart } from "./chart";
import { ErrorNote, Figure, Loaded, PageHeader, Section, SolverStatus } from "./ui";

const metric = (s: ScenarioSummary, key: string) => s.comparison.find((c) => c.metric === key);
const pair = (s: ScenarioSummary, key: string) => {
  const m = metric(s, key);
  return `${formatValue(m?.baseline)} → ${formatValue(m?.optimized)}`;
};
const gapText = (gap: number | null | undefined) => (gap == null ? "n/a" : `${formatNumber(gap * 100, 1)}%`);

export function OptimizationPage() {
  const list = useResource<ScenarioList>(resource("/api/v1/optimization/scenarios", "scenarios.json"));
  const [family, setFamily] = useState("");
  const [selected, setSelected] = useState("combined_moderate");
  const detail = useResource<Scenario>(
    resource(`/api/v1/optimization/scenarios/${selected}`, `scenarios/${selected}.json`),
  );
  return (
    <>
      <PageHeader title="Optimization Intelligence">
        Imported results of a CP-SAT recovery model on synthetic disruption scenarios, compared with a
        rule-based baseline. Costs are hypothetical units, not money.
      </PageHeader>
      <Loaded of={list}>
        {(data) => {
          const families = [...new Set(data.scenarios.map((s) => s.family))];
          const shown = data.scenarios.filter((s) => !family || s.family === family);
          return (
            <Section
              title="Scenarios"
              aside={
                <label className="flex items-center gap-2 text-sm">
                  Disruption
                  <select className="field" value={family} onChange={(e) => setFamily(e.target.value)}>
                    <option value="">All</option>
                    {families.map((f) => (
                      <option key={f} value={f}>{titleCase(f)}</option>
                    ))}
                  </select>
                </label>
              }
            >
              <div className="panel overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-soft">
                      {["Scenario", "Severity", "Solver status", "Gap", "Cost units", "Cancelled", "Total delay (min)"].map((h) => (
                        <th key={h} scope="col" className="px-3 py-1.5 font-normal whitespace-nowrap">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((s) => (
                      <tr key={s.scenario_id} className={`border-b border-line tabular-nums last:border-0 ${s.scenario_id === selected ? "bg-tool" : ""}`}>
                        <td className="px-3 py-1.5">
                          <button
                            type="button"
                            aria-pressed={s.scenario_id === selected}
                            className="text-left text-accent hover:underline"
                            onClick={() => setSelected(s.scenario_id)}
                          >
                            {s.name}
                          </button>
                        </td>
                        <td className="px-3 py-1.5">{s.severity}</td>
                        <td className="px-3 py-1.5"><SolverStatus status={s.status} /></td>
                        <td className="px-3 py-1.5">{gapText(s.optimality_gap)}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">{pair(s, "operational_cost")}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">{pair(s, "cancelled_flights")}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">{pair(s, "total_delay_minutes")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-soft">
                Values read baseline → optimized. Imported, not rerun. Generated {data.generated_at.slice(0, 10)}.{" "}
                Source: <a className="underline" href={data.source}>optimization project</a> ({data.license}).
              </p>
            </Section>
          );
        }}
      </Loaded>
      <Loaded of={detail}>{(s) => <Detail key={s.summary.scenario_id} scenario={s} />}</Loaded>
    </>
  );
}

function Detail({ scenario: s }: { scenario: Scenario }) {
  const { summary, optimized_stats: stats, detail } = s;
  const base = detail?.baseline_cost;
  const best = detail?.optimized_cost;
  const parts = base ? (Object.keys(base) as (keyof typeof base)[]).filter((k) => k !== "total") : [];
  const changed = detail?.changes.filter((c) => c.cancelled || (c.delay_min ?? 0) > 0 || c.assigned_aircraft !== c.planned_aircraft || c.assigned_gate !== c.planned_gate) ?? [];
  return (
    <Section
      title={`${summary.name}, ${summary.severity === "none" ? "no disruption" : summary.severity}`}
      aside={
        <Link className="btn btn-primary" prefetch={false} href={`/?scenario=${summary.scenario_id}`}>
          <MessageSquareText aria-hidden size={15} /> Ask the Copilot about it
        </Link>
      }
    >
      <div className="space-y-6">
        {detail && <p className="max-w-3xl">{detail.description}</p>}
        <dl className="flex flex-wrap gap-x-6 gap-y-3">
          <div className="border-l-2 border-line pl-3">
            <dt className="text-xs text-soft">Solver status</dt>
            <dd><SolverStatus status={stats.status} explain /></dd>
          </div>
          <Figure label="Optimality gap" value={gapText(stats.optimality_gap)} note={stats.best_bound != null ? `lower bound ${formatNumber(stats.best_bound, 1)}` : null} />
          <Figure label="Solve time" value={formatMs(stats.wall_time_seconds * 1000)} />
          <Figure label="Disruptions" value={String(summary.disruptions)} />
          <Figure label="Independent validation" value={s.optimized_valid ? "passed" : "not passed"} note={detail ? `${detail.validation_rules.length} rules` : null} />
        </dl>
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <div className="panel overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="px-3 py-2 text-left font-bold">Baseline and optimized schedule</caption>
              <thead>
                <tr className="border-y border-line text-left text-xs text-soft">
                  <th scope="col" className="px-3 py-1.5 font-normal">Metric</th>
                  <th scope="col" className="px-3 py-1.5 text-right font-normal">Baseline</th>
                  <th scope="col" className="px-3 py-1.5 text-right font-normal">Optimized</th>
                  <th scope="col" className="px-3 py-1.5 font-normal">Effect</th>
                </tr>
              </thead>
              <tbody>
                {summary.comparison.map((m) => {
                  const change = m.improvement_percent;
                  const better = m.difference === null || m.difference === 0 || m.higher_is_better === null ? null : m.higher_is_better === m.difference > 0;
                  return (
                    <tr key={m.metric} className="border-b border-line tabular-nums last:border-0">
                      <th scope="row" className="px-3 py-1.5 text-left font-normal">
                        {m.label} <span className="text-xs text-soft">{m.unit}</span>
                      </th>
                      <td className="px-3 py-1.5 text-right">{formatValue(m.baseline)}</td>
                      <td className="px-3 py-1.5 text-right">{formatValue(m.optimized)}</td>
                      <td className={`px-3 py-1.5 whitespace-nowrap ${better === null ? "text-soft" : better ? "text-good" : "text-bad"}`}>
                        {better === null ? (m.difference ? "changed" : "unchanged") : better ? "better" : "worse"}
                        {better !== null && change !== null && ` by ${formatNumber(Math.abs(change), 1)}%`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="space-y-4">
            {base && best && (
              <Chart
                chart={{
                  id: "cost-parts",
                  title: "Hypothetical cost by component",
                  kind: "bar",
                  horizontal: true,
                  x_key: "part",
                  unit: "cost units",
                  series: [{ key: "baseline", label: "Baseline" }, { key: "optimized", label: "Optimized" }],
                  data: parts.map((k) => ({ part: titleCase(k), baseline: base[k], optimized: best[k] })),
                  evidence_id: null,
                }}
              />
            )}
          </div>
        </div>
        <div className="grid gap-6 xl:grid-cols-2">
          <div>
            <h3 className="mb-1">Trade-offs</h3>
            <ul className="list-disc space-y-1 pl-5">
              {[...s.explanation, ...s.recommendations].map((t) => <li key={t}>{t}</li>)}
            </ul>
          </div>
          <div>
            <h3 className="mb-1">Read this result with care</h3>
            <ul className="list-disc space-y-1 pl-5 text-soft">
              {s.limitations.map((t) => <li key={t}>{t}</li>)}
            </ul>
          </div>
        </div>
        {changed.length > 0 && (
          <details className="panel">
            <summary className="px-3 py-2 text-sm font-bold">{changed.length} flights differ from the plan</summary>
            <div className="max-h-96 overflow-auto border-t border-line">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-soft">
                    {["Flight", "Route", "Passengers", "Delay", "Aircraft", "Gate"].map((h) => (
                      <th key={h} scope="col" className="px-3 py-1.5 font-normal">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {changed.map((c) => (
                    <tr key={c.flight_id} className="border-t border-line tabular-nums">
                      <td className="px-3 py-1 font-mono">{c.flight_id}</td>
                      <td className="px-3 py-1 font-mono">{c.route}</td>
                      <td className="px-3 py-1">{c.passengers}</td>
                      <td className="px-3 py-1">{c.cancelled ? "cancelled" : `${c.delay_min} min`}</td>
                      <td className="px-3 py-1 font-mono whitespace-nowrap">{move(c.planned_aircraft, c.assigned_aircraft)}</td>
                      <td className="px-3 py-1 font-mono whitespace-nowrap">{move(c.planned_gate, c.assigned_gate)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
        {!IS_STATIC && <LiveRunPanel id={summary.scenario_id} />}
      </div>
    </Section>
  );
}

const move = (from: string | null | undefined, to: string | null | undefined) =>
  from === to || !to ? (from ?? "–") : `${from ?? "–"} → ${to}`;

/** Optional: runs the scenario on a separately started optimization service, after confirmation. */
function LiveRunPanel({ id }: { id: string }) {
  const status = useResource<Status>(resource("/api/v1/status", "status.json"));
  const [confirmed, setConfirmed] = useState(false);
  const [state, setState] = useState<{ running?: boolean; run?: LiveRun; error?: string }>({});
  if (!status.data?.optimization_api_configured) return null;
  async function start() {
    setState({ running: true });
    try {
      setState({ run: await postJson<LiveRun>(`/api/v1/optimization/scenarios/${id}/run`, { confirm: true }) });
    } catch (error) {
      setState({ error: error instanceof Error ? error.message : "The run failed." });
    }
  }
  return (
    <div className="panel space-y-3 p-4">
      <h3>Run this scenario now</h3>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1.5" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
        I confirm a solver run on the configured service. It uses several CPU cores until its time limit.
      </label>
      <button type="button" className="btn" disabled={!confirmed || state.running} onClick={() => void start()}>
        {state.running ? "Solving…" : "Start run"}
      </button>
      {state.error && <ErrorNote message={state.error} />}
      {state.run && (
        <p role="status">
          <SolverStatus status={state.run.status} explain />, {formatValue(state.run.objective_value, "cost units")}, gap{" "}
          {gapText(state.run.optimality_gap)}, {formatMs(state.run.wall_time_seconds * 1000)}. {state.run.notes.join(" ")}
        </p>
      )}
    </div>
  );
}

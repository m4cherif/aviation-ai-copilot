"use client";

import { useState } from "react";
import { IS_STATIC, resource } from "@/lib/api";
import { formatNumber, formatValue } from "@/lib/format";
import type { Chart as ChartData, Dataset, FlightRows, GroupStats, Overview, Scalar } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { Chart } from "./chart";
import { Figure, Loaded, Loading, PageHeader, Section } from "./ui";

const PAGE = 25;
const EMPTY = { airline: "", origin: "", destination: "", start: "", end: "", number: "", status: "any" };
export type Filters = typeof EMPTY;
const KIND = {
  historical_public: "Historical public data",
  synthetic: "Synthetic data",
  optimization_result: "Imported optimization results",
  knowledge: "Documents",
} as const;

/** Filters the recorded sample the way the backend filters the full dataset. */
export function filterRows(rows: FlightRows["rows"], f: Filters): FlightRows["rows"] {
  return rows.filter(
    (r) =>
      (!f.airline || r.airline === f.airline) &&
      (!f.origin || r.origin === f.origin) &&
      (!f.destination || r.destination === f.destination) &&
      (!f.start || String(r.flight_date) >= f.start) &&
      (!f.end || String(r.flight_date) <= f.end) &&
      (!f.number || r.flight_number === Number(f.number)) &&
      (f.status === "any" ||
        (f.status === "late" ? Number(r.arr_delay_min ?? -1) >= 15 : r[f.status] === true)),
  );
}

export function query(f: Filters, extra: Record<string, string | number> = {}): string {
  const params = new URLSearchParams();
  const names = { airline: "airline", origin: "origin", destination: "destination", start: "start_date", end: "end_date" };
  for (const [key, name] of Object.entries(names)) {
    const value = f[key as keyof Filters];
    if (value) params.set(name, value);
  }
  for (const [key, value] of Object.entries(extra)) params.set(key, String(value));
  return params.toString();
}

const chart = (id: string, title: string, stats: GroupStats[], more: Partial<ChartData>): ChartData => ({
  id,
  title,
  kind: "bar",
  x_key: "group",
  unit: "%",
  series: [{ key: "late_arr_pct", label: "Late arrivals" }],
  data: stats.map((s) => ({ ...s }) as unknown as Record<string, Scalar>),
  horizontal: false,
  evidence_id: null,
  ...more,
});

export function DataPage() {
  const [filters, setFilters] = useState(EMPTY);
  const [page, setPage] = useState(0);
  const set = (change: Partial<Filters>) => {
    setFilters({ ...filters, ...change });
    setPage(0);
  };
  const recorded = `overview/${filters.airline || "all"}-${filters.origin || "all"}.json`;
  const overview = useResource<Overview>(resource(`/api/v1/flights/overview?${query(filters)}`, recorded));
  const all = useResource<Overview>(resource("/api/v1/flights/overview", "overview/all-all.json"));
  const datasets = useResource<Dataset[]>(resource("/api/v1/datasets", "datasets.json"));
  const extra: Record<string, string | number> = { status: filters.status, limit: PAGE, offset: page * PAGE };
  if (/^[1-9]\d{0,3}$/.test(filters.number)) extra.flight_number = filters.number;
  const flights = useResource<FlightRows>(resource(`/api/v1/flights?${query(filters, extra)}`, "flights.json"));
  const o = overview.data;

  const select = (key: "airline" | "origin" | "destination", label: string, options: { code: string; name: string }[]) => (
    <label className="text-xs text-soft">
      <span className="mb-1 block">{label}</span>
      <select className="field w-44" value={filters[key]} onChange={(e) => set({ [key]: e.target.value })}>
        <option value="">All</option>
        {options.map((x) => (
          <option key={x.code} value={x.code}>
            {x.code} · {x.name}
          </option>
        ))}
      </select>
    </label>
  );
  const airports = (all.data?.airports ?? []).map((a) => ({ code: a.code, name: a.city }));

  return (
    <>
      <PageHeader title="Data Explorer">
        US hub-to-hub flights reported to the Bureau of Transportation Statistics, plus the synthetic
        schedule and results of the optimization project.
      </PageHeader>
      <div className="panel mb-6 flex flex-wrap items-end gap-3 p-4">
        {select("airline", "Airline", all.data?.airlines ?? [])}
        {select("origin", "From", airports)}
        {!IS_STATIC && (
          <>
            {select("destination", "To", airports)}
            <label className="text-xs text-soft">
              <span className="mb-1 block">First day</span>
              <input type="date" className="field" value={filters.start} max={filters.end} onChange={(e) => set({ start: e.target.value })} />
            </label>
            <label className="text-xs text-soft">
              <span className="mb-1 block">Last day</span>
              <input type="date" className="field" value={filters.end} min={filters.start} onChange={(e) => set({ end: e.target.value })} />
            </label>
          </>
        )}
        <button type="button" className="btn" onClick={() => set(EMPTY)}>
          Clear
        </button>
        {IS_STATIC && (
          <p className="text-xs text-soft">Destination and date filters need the local backend.</p>
        )}
      </div>

      <Section title="Performance">
        <Loaded of={overview}>
          {() =>
            o && o.overall.flights > 0 ? (
              <>
                <dl className="mb-5 flex flex-wrap gap-x-6 gap-y-3">
                  <Figure label="Flights" value={formatNumber(o.overall.flights)} />
                  <Figure label="Average departure delay" value={formatValue(o.overall.avg_dep_delay, "min")} note={`median ${formatValue(o.overall.median_dep_delay, "min")}`} />
                  <Figure label="Average arrival delay" value={formatValue(o.overall.avg_arr_delay, "min")} note={`median ${formatValue(o.overall.median_arr_delay, "min")}`} />
                  <Figure label="Late arrivals" value={formatValue(o.overall.late_arr_pct, "%")} note="15 minutes or more" />
                  <Figure label="Cancelled" value={formatValue(o.overall.cancelled_pct, "%")} note={`${formatNumber(o.overall.cancelled)} flights`} />
                  <Figure label="Diverted" value={formatNumber(o.overall.diverted)} />
                </dl>
                <div className="grid gap-4 xl:grid-cols-2">
                  <Chart chart={chart("late-month", "Late arrivals by month", o.by_month, { kind: "line" })} />
                  <Chart
                    chart={chart("cancel-month", "Cancelled flights by month", o.by_month, {
                      series: [{ key: "cancelled_pct", label: "Cancelled" }],
                    })}
                  />
                  {o.by_airline.length > 1 && (
                    <Chart chart={chart("late-airline", "Late arrivals by airline", [...o.by_airline].sort((a, b) => (b.late_arr_pct ?? 0) - (a.late_arr_pct ?? 0)), { horizontal: true })} />
                  )}
                  {o.by_origin.length > 1 && (
                    <Chart
                      chart={chart("delay-origin", "Average departure delay by origin", [...o.by_origin].sort((a, b) => (b.avg_dep_delay ?? 0) - (a.avg_dep_delay ?? 0)), {
                        horizontal: true,
                        unit: "min",
                        series: [{ key: "avg_dep_delay", label: "Average departure delay" }],
                      })}
                    />
                  )}
                </div>
              </>
            ) : (
              <p className="text-soft">No flights match this selection.</p>
            )
          }
        </Loaded>
      </Section>

      <Section title="Flights">
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <label className="text-xs text-soft">
            <span className="mb-1 block">Flight number</span>
            <input inputMode="numeric" maxLength={4} className="field w-28" value={filters.number} onChange={(e) => set({ number: e.target.value.replace(/\D/g, "") })} />
          </label>
          <label className="text-xs text-soft">
            <span className="mb-1 block">Status</span>
            <select className="field" value={filters.status} onChange={(e) => set({ status: e.target.value })}>
              <option value="any">Any</option>
              <option value="late">Arrived late</option>
              <option value="cancelled">Cancelled</option>
              <option value="diverted">Diverted</option>
            </select>
          </label>
        </div>
        <Loaded of={flights}>
          {(data) => {
            const matching = IS_STATIC ? filterRows(data.rows, filters) : data.rows;
            const rows = IS_STATIC ? matching.slice(page * PAGE, (page + 1) * PAGE) : matching;
            const total = IS_STATIC ? matching.length : data.total;
            return (
              <>
                {IS_STATIC && (
                  <p className="mb-2 text-sm text-soft">
                    The demo lists an evenly spaced sample of {data.rows.length} of {formatNumber(data.total)} flights.
                    The figures above cover all flights.
                  </p>
                )}
                <FlightTable rows={rows} />
                <div className="mt-3 flex items-center gap-3 text-sm">
                  <button type="button" className="btn" disabled={page === 0} onClick={() => setPage(page - 1)}>
                    Previous
                  </button>
                  <button type="button" className="btn" disabled={(page + 1) * PAGE >= total} onClick={() => setPage(page + 1)}>
                    Next
                  </button>
                  <span className="text-soft">
                    {total === 0
                      ? "No matching flights"
                      : `${formatNumber(page * PAGE + 1)}–${formatNumber(Math.min(total, (page + 1) * PAGE))} of ${formatNumber(total)}${IS_STATIC ? " in the sample" : ""}`}
                  </span>
                </div>
              </>
            );
          }}
        </Loaded>
      </Section>

      <Section title="Sources and coverage">
        {datasets.loading && <Loading />}
        <div className="grid gap-4 xl:grid-cols-3">
          {datasets.data?.map((d) => (
            <article key={d.dataset_id} className="panel space-y-2 p-4 text-sm">
              <h3>{d.name}</h3>
              <p className="font-bold text-accent">{KIND[d.kind]}</p>
              <p>{d.coverage}</p>
              <p className="text-soft">
                Source: {d.source}. Licence: {d.license}.
              </p>
              <ul className="list-disc pl-5 text-soft">
                {d.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
              {d.not_available.length > 0 && <p className="text-soft">Not included: {d.not_available.join(", ")}.</p>}
              <details>
                <summary className="text-accent">{d.fields.length} fields</summary>
                <p className="mt-1 font-mono text-xs break-words">{d.fields.map((x) => x.name).join(", ")}</p>
              </details>
            </article>
          ))}
        </div>
      </Section>
    </>
  );
}

const CANCELLATION: Record<string, string> = { A: "airline", B: "weather", C: "air traffic system", D: "security" };

function FlightTable({ rows }: { rows: FlightRows["rows"] }) {
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line text-left text-xs text-soft">
            {["Date", "Flight", "Route", "Departure", "Arrival", "Departure delay", "Arrival delay", "Status"].map((h) => (
              <th key={h} scope="col" className="px-3 py-1.5 font-normal whitespace-nowrap">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={String(r.flight_id)} className="border-b border-line tabular-nums last:border-0">
              <td className="px-3 py-1.5 whitespace-nowrap">{r.flight_date}</td>
              <td className="px-3 py-1.5 font-mono">{r.airline}{r.flight_number}</td>
              <td className="px-3 py-1.5 font-mono whitespace-nowrap">{r.origin}–{r.destination}</td>
              <td className="px-3 py-1.5">{r.sched_dep}</td>
              <td className="px-3 py-1.5">{r.sched_arr}</td>
              <td className="px-3 py-1.5">{formatValue(r.dep_delay_min, "min")}</td>
              <td className="px-3 py-1.5">{formatValue(r.arr_delay_min, "min")}</td>
              <td className="px-3 py-1.5">
                {r.cancelled
                  ? `Cancelled (${CANCELLATION[String(r.cancellation_code)] ?? "no reason"})`
                  : r.diverted
                    ? "Diverted"
                    : Number(r.arr_delay_min) >= 15
                      ? "Late"
                      : "On time"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

"use client";

import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { formatNumber, formatValue } from "@/lib/format";
import type { Chart as ChartData } from "@/lib/types";

const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)", "var(--s7)", "var(--s8)"];
const TICK = { fill: "var(--ink-soft)", fontSize: 12 };
const compact = (v: number) =>
  Math.abs(v) >= 10_000 ? `${formatNumber(v / 1000, 1)}k` : formatNumber(v, 1);

interface TipProps {
  active?: boolean;
  label?: string | number;
  payload?: readonly { name?: unknown; value?: unknown; color?: string }[];
  unit: string;
}

function Tip({ active, label, payload, unit }: TipProps) {
  if (!active || !payload?.length) return null;
  return (
    <div className="panel px-3 py-2 text-xs shadow-sm">
      <p className="font-bold">{label}</p>
      {payload.map((p) => (
        <p key={String(p.name)} className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-xs" style={{ background: p.color }} />
          {String(p.name)}: {formatValue(p.value as number | null, unit)}
        </p>
      ))}
    </div>
  );
}

export function Chart({ chart }: { chart: ChartData }) {
  const many = chart.series.length > 1;
  const tip = <Tooltip cursor={{ fill: "var(--line)", opacity: 0.4 }} content={(p) => <Tip {...(p as object)} unit={chart.unit} />} />;
  const margin = { top: 8, right: 16, bottom: 0, left: 0 };
  const height = chart.horizontal
    ? Math.max(160, chart.data.length * (many ? 22 * chart.series.length : 30) + 40)
    : 260;
  const longest = Math.max(...chart.data.map((d) => String(d[chart.x_key]).length));
  return (
    <figure className="panel min-w-0 p-3">
      <figcaption className="mb-2 text-sm">
        <span className="font-bold">{chart.title}</span>
        {chart.unit && <span className="text-soft"> ({chart.unit})</span>}
      </figcaption>
      {many && (
        <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {chart.series.map((s, i) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <span aria-hidden className="size-2.5 rounded-xs" style={{ background: COLORS[i % 8] }} />
              {s.label}
            </li>
          ))}
        </ul>
      )}
      <div aria-hidden>
        <ResponsiveContainer width="100%" height={height} initialDimension={{ width: 600, height }}>
          {chart.kind === "line" ? (
            <LineChart data={chart.data} margin={margin}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis dataKey={chart.x_key} tick={TICK} tickLine={false} axisLine={{ stroke: "var(--line)" }} minTickGap={16} />
              <YAxis tick={TICK} tickLine={false} axisLine={false} width={48} tickFormatter={compact} />
              {tip}
              {chart.series.map((s, i) => (
                <Line
                  key={s.key}
                  dataKey={s.key}
                  name={s.label}
                  stroke={COLORS[i % 8]}
                  strokeWidth={2}
                  dot={chart.data.length <= 14 ? { r: 3.5, fill: COLORS[i % 8], strokeWidth: 0 } : false}
                  isAnimationActive={false}
                />
              ))}
            </LineChart>
          ) : (
            <BarChart data={chart.data} margin={margin} layout={chart.horizontal ? "vertical" : "horizontal"} barGap={2}>
              <CartesianGrid vertical={chart.horizontal} horizontal={!chart.horizontal} stroke="var(--line)" />
              {chart.horizontal ? (
                <>
                  <XAxis type="number" tick={TICK} tickLine={false} axisLine={false} tickFormatter={compact} />
                  <YAxis
                    type="category"
                    dataKey={chart.x_key}
                    tick={TICK}
                    tickLine={false}
                    axisLine={{ stroke: "var(--line)" }}
                    width={Math.min(230, Math.max(70, longest * 7.2))}
                    interval={0}
                  />
                </>
              ) : (
                <>
                  <XAxis dataKey={chart.x_key} tick={TICK} tickLine={false} axisLine={{ stroke: "var(--line)" }} minTickGap={6} />
                  <YAxis tick={TICK} tickLine={false} axisLine={false} width={48} tickFormatter={compact} />
                </>
              )}
              {tip}
              {chart.series.map((s, i) => (
                <Bar
                  key={s.key}
                  dataKey={s.key}
                  name={s.label}
                  fill={COLORS[i % 8]}
                  maxBarSize={24}
                  radius={chart.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
      <details className="mt-2 text-xs">
        <summary className="text-accent">Values as table</summary>
        <div className="mt-2 max-h-64 overflow-auto">
          <table className="w-full">
            <thead>
              <tr className="text-left text-soft">
                <th scope="col" className="pr-3 font-normal">{chart.title}</th>
                {chart.series.map((s) => (
                  <th key={s.key} scope="col" className="pr-3 text-right font-normal">{s.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {chart.data.map((row, i) => (
                <tr key={i} className="border-t border-line">
                  <td className="py-0.5 pr-3">{formatValue(row[chart.x_key])}</td>
                  {chart.series.map((s) => (
                    <td key={s.key} className="pr-3 text-right tabular-nums">
                      {formatValue(row[s.key], chart.unit)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

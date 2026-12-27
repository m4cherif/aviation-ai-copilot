import type { Report } from "@/lib/types";
import { formatValue } from "@/lib/format";
import { Chart } from "./chart";
import { DataTable } from "./data-table";
import { Figure } from "./ui";

export function ReportView({ report: r }: { report: Report }) {
  return (
    <article className="space-y-6">
      <header>
        <h2 className="text-xl">{r.title}</h2>
        <p className="text-sm text-soft">
          {r.scope} · Generated {new Date(r.generated_at).toLocaleString("en-GB", { timeZone: "UTC" })} UTC from a
          template, without a language model
        </p>
      </header>
      <section>
        <h3 className="mb-2">Key findings</h3>
        <ul className="list-disc space-y-1 pl-5">
          {r.key_findings.map((f) => (
            <li key={f.text}>
              {f.text} <span className="font-mono text-xs text-soft">[{f.evidence_ids.join(", ")}]</span>
            </li>
          ))}
        </ul>
      </section>
      {r.sections.map((s) => (
        <section key={s.evidence_id} className="space-y-3 border-t border-line pt-4">
          <h3>
            {s.title} <span className="font-mono text-xs font-normal text-soft">[{s.evidence_id}] {s.tool}</span>
          </h3>
          {s.metrics.length > 0 && (
            <dl className="flex flex-wrap gap-x-6 gap-y-3">
              {s.metrics.slice(0, 6).map((m) => (
                <Figure key={m.key} label={m.label} value={formatValue(m.value, m.unit)} note={m.note} />
              ))}
            </dl>
          )}
          <ul className="list-disc space-y-1 pl-5">
            {s.findings.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
          {s.charts.map((c) => (
            <Chart key={c.id} chart={c} />
          ))}
          {s.tables.map((t) => (
            <DataTable key={t.id} table={t} />
          ))}
        </section>
      ))}
      {r.recommendations.length > 0 && (
        <section className="border-t border-line pt-4">
          <h3 className="mb-2">Recommendations</h3>
          <ul className="list-disc space-y-1 pl-5">
            {r.recommendations.map((f) => (
              <li key={f.text}>{f.text}</li>
            ))}
          </ul>
        </section>
      )}
      <section className="border-t border-line pt-4 text-sm">
        <h3 className="mb-2">Limitations</h3>
        <ul className="list-disc space-y-1 pl-5 text-soft">
          {r.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
        <h3 className="mt-4 mb-2">Data sources</h3>
        <ul className="list-disc space-y-1 pl-5 text-soft">
          {r.provenance.map((p) => (
            <li key={p.dataset_id}>
              {p.name}: {p.source}. {p.coverage}. Licence: {p.license}.
            </li>
          ))}
        </ul>
      </section>
    </article>
  );
}

"use client";

import { CircleAlert, CircleCheck, CircleHelp, CircleMinus, Download, ShieldAlert } from "lucide-react";
import { download, formatMs, formatValue, responseToMarkdown } from "@/lib/format";
import type { CopilotResponse, Evidence, ToolExecution } from "@/lib/types";
import { Chart } from "./chart";
import { DataTable } from "./data-table";
import { Markdown } from "./markdown";
import { ReportView } from "./report-view";
import { Figure } from "./ui";

const STATUS = {
  complete: [CircleCheck, "Answered from evidence", "text-good"],
  partial: [CircleMinus, "Partial answer", "text-warn"],
  insufficient_evidence: [CircleMinus, "Not enough evidence", "text-warn"],
  clarification: [CircleHelp, "Needs clarification", "text-accent"],
  refused: [ShieldAlert, "Outside the assistant's scope", "text-warn"],
  error: [CircleAlert, "Failed", "text-bad"],
} as const;

const argumentText = (args: Record<string, unknown>) =>
  Object.entries(args)
    .map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(",") : String(v)}`)
    .join("  ") || "no arguments";

function ToolStrip({ tool }: { tool: ToolExecution }) {
  return (
    <li className="grid gap-x-4 border-l-4 border-[var(--s1)] bg-tool px-3 py-1.5 font-mono text-xs sm:grid-cols-[17rem_1fr_auto]">
      <span className="font-bold break-all">{tool.tool}</span>
      <span className="min-w-0 break-words text-soft">
        {argumentText(tool.arguments)}
        {tool.message && <span className="block text-bad">{tool.message}</span>}
      </span>
      <span>
        {tool.status} · {formatMs(tool.duration_ms)}
      </span>
    </li>
  );
}

function EvidenceStrip({ item, scope, citation }: { item: Evidence; scope: string; citation?: string }) {
  const source = item.passage ?? item.provenance[0];
  return (
    <li id={`${scope}-${item.id}`} className="scroll-mt-6 border-l-4 border-[var(--s4)] bg-evidence px-3 py-1.5 text-xs target:outline-2 target:outline-accent">
      <p>
        <span className="mr-2 font-mono font-bold">{item.id}</span>
        <span className="font-bold">{item.title}</span>
      </p>
      {source && (
        <p className="text-soft">
          {source.source} · {source.license}
          {item.passage?.similarity != null && ` · similarity ${item.passage.similarity.toFixed(2)}`}
        </p>
      )}
      {citation && (
        <details>
          <summary className="text-accent">Excerpt</summary>
          <p className="mt-1 whitespace-pre-line">{citation}</p>
        </details>
      )}
    </li>
  );
}

export function Answer({
  response: r,
  onAsk,
}: {
  response: CopilotResponse;
  /** Asks a suggested question. Without it, suggestions are not offered. */
  onAsk?: (question: string) => void;
}) {
  const m = r.execution_metadata;
  const [Icon, label, color] = STATUS[m.status];
  const scope = `t${m.trace_id.slice(0, 8)}`;
  const excerpts = new Map(r.citations.map((c) => [c.evidence_id, c.excerpt]));
  // Several tools can report the same figure, for example the number of flights.
  const metrics = r.metrics.filter(
    (x, i) => r.metrics.findIndex((y) => y.key === x.key && y.value === x.value) === i,
  );
  return (
    <article className="space-y-4" aria-label={`Answer to: ${r.question}`}>
      <p className={`flex items-center gap-1.5 text-sm font-bold ${color}`}>
        <Icon aria-hidden size={16} /> {label}
      </p>
      <div className="max-w-3xl">
        <Markdown text={r.answer} scope={scope} />
      </div>
      {m.fallbacks.map((f) => (
        <p key={f} className="text-sm text-warn">{f}</p>
      ))}
      {m.validation.issues.map((i) => (
        <p key={i.message} className="text-sm text-warn">Check failed: {i.message}</p>
      ))}
      {!r.report && metrics.length > 0 && (
        <dl className="flex flex-wrap gap-x-6 gap-y-3">
          {metrics.slice(0, 6).map((x) => (
            <Figure key={`${x.evidence_id}-${x.key}`} label={x.label} value={formatValue(x.value, x.unit)} note={x.note} />
          ))}
        </dl>
      )}
      {r.report ? (
        <details className="panel p-4">
          <summary className="font-bold">Open the full report: {r.report.title}</summary>
          <div className="mt-4">
            <ReportView report={r.report} />
          </div>
        </details>
      ) : (
        <>
          <div className={`grid gap-4 ${r.charts.length > 1 ? "xl:grid-cols-2" : ""}`}>
            {r.charts.map((c) => (
              <Chart key={`${c.evidence_id}-${c.id}`} chart={c} />
            ))}
          </div>
          {r.tables.map((t) => (
            <DataTable key={`${t.evidence_id}-${t.id}`} table={t} />
          ))}
        </>
      )}
      {r.limitations.length > 0 && (
        <div className="max-w-3xl text-sm">
          <h3>Limitations</h3>
          <ul className="list-disc pl-5 text-soft">
            {r.limitations.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </div>
      )}
      {r.evidence.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm">Evidence</h3>
          <ul className="space-y-1">
            {r.evidence.map((e) => (
              <EvidenceStrip key={e.id} item={e} scope={scope} citation={excerpts.get(e.id)} />
            ))}
          </ul>
        </div>
      )}
      {r.executed_tools.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm">Tools executed</h3>
          <ul className="space-y-1">
            {r.executed_tools.map((t, i) => (
              <ToolStrip key={i} tool={t} />
            ))}
          </ul>
        </div>
      )}
      <div className="no-print flex flex-wrap items-center justify-between gap-3 border-t border-line pt-2 text-xs text-soft">
        <p>
          {m.generator === "llm" ? `Written by ${m.provider} / ${m.model}` : "Written from templates, no language model"}
          {" · "}
          {formatMs(m.duration_ms)}
          {m.usage && ` · ${m.usage.input_tokens + m.usage.output_tokens} tokens`}
        </p>
        <span className="flex gap-3">
          <button type="button" className="flex items-center gap-1 text-accent hover:underline" onClick={() => download("answer.md", responseToMarkdown(r), "text/markdown")}>
            <Download aria-hidden size={13} /> Markdown
          </button>
          <button type="button" className="flex items-center gap-1 text-accent hover:underline" onClick={() => download("answer.json", JSON.stringify(r, null, 2), "application/json")}>
            <Download aria-hidden size={13} /> JSON
          </button>
        </span>
      </div>
      {onAsk && r.suggestions.length > 0 && (
        <div className="no-print flex flex-wrap gap-2">
          {r.suggestions.map((s) => (
            <button key={s} type="button" className="btn" onClick={() => onAsk(s)}>
              {s}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

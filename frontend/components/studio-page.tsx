"use client";

import { IS_STATIC, resource } from "@/lib/api";
import { formatMs, formatNumber, titleCase } from "@/lib/format";
import type { Evaluation, GraphInfo, Status, ToolInfo, Traces } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { GraphView } from "./graph-view";
import { Figure, Loaded, PageHeader, Section } from "./ui";

export function StudioPage() {
  const status = useResource<Status>(resource("/api/v1/status", "status.json"));
  const graph = useResource<GraphInfo>(resource("/api/v1/agent/graph", "graph.json"));
  const tools = useResource<ToolInfo[]>(resource("/api/v1/tools", "tools.json"));
  const traces = useResource<Traces>(resource("/api/v1/agent/traces", "traces.json"));
  const evaluations = useResource<Evaluation[]>(resource("/api/v1/evaluations", "evaluations.json"));
  return (
    <>
      <PageHeader title="Agent Studio">
        How the agent is built, what it executed and how it scores. Model reasoning and credentials are never
        shown.
      </PageHeader>
      <Section title="Configuration">
        <Loaded of={status}>
          {(s) => (
            <dl className="flex flex-wrap gap-x-6 gap-y-4 break-words">
              <Figure label="Mode" value={titleCase(s.mode)} />
              <Figure label="Language model" value={s.model ?? "none configured"} note={s.provider} />
              <Figure label="Embedding model" value={s.retrieval.embedding_model.split("/").at(-1) ?? ""} note={s.retrieval.semantic_available ? s.retrieval.index : "unavailable; keyword search only"} />
              <Figure label="Knowledge base" value={`${s.retrieval.documents} documents`} note={`${s.retrieval.chunks} passages, top ${s.retrieval.top_k}, similarity ≥ ${s.retrieval.min_similarity}`} />
              <Figure label="Limits per question" value={`${s.limits.max_tool_calls} tool calls`} note={`${s.limits.max_llm_calls} model calls, ${s.limits.max_execution_seconds} s, ${s.limits.max_repair_attempts} repair`} />
            </dl>
          )}
        </Loaded>
      </Section>
      <Section title="Workflow">
        <Loaded of={graph}>
          {(g) => (
            <div className="grid items-start gap-6 xl:grid-cols-[3fr_2fr]">
              <div className="panel overflow-x-auto p-4">
                <GraphView graph={g} />
              </div>
              <dl className="space-y-2 text-sm">
                {g.nodes.map((n) => (
                  <div key={n.name}>
                    <dt className="font-mono text-xs font-bold">{n.name}</dt>
                    <dd className="text-soft">{n.description}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </Loaded>
      </Section>
      <Section title="Tools">
        <Loaded of={tools}>
          {(list) => (
            <ul className="panel divide-y divide-line">
              {list.map((t) => (
                <li key={t.name} className="px-4 py-2 text-sm">
                  <details>
                    <summary>
                      <span className="font-mono font-bold">{t.name}</span>{" "}
                      <span className="text-soft">{t.description.split(/(?<=\.)\s/)[0]}</span>
                    </summary>
                    <p className="mt-2 text-soft">{t.description}</p>
                    <pre className="mt-2 max-h-72 overflow-auto bg-tool p-3 font-mono text-xs">
                      {JSON.stringify(t.input_schema, null, 2)}
                    </pre>
                  </details>
                </li>
              ))}
            </ul>
          )}
        </Loaded>
      </Section>
      <Section title={IS_STATIC ? "Recorded executions" : "Recent executions"}>
        <Loaded of={traces}>
          {({ traces: list }) =>
            list.length === 0 ? (
              <p className="text-soft">Nothing executed since the backend started. Ask the Copilot a question first.</p>
            ) : (
              <>
                <p className="mb-2 text-sm text-soft">
                  {IS_STATIC && "Recorded while the demo conversations were generated. "}
                  Traces contain no questions, answers or session identifiers.
                </p>
                <div className="panel max-h-96 overflow-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-line text-left text-xs text-soft">
                        {["Time (UTC)", "Intent", "Status", "Tools", "Steps", "Duration", "Tokens"].map((h) => (
                          <th key={h} scope="col" className="px-3 py-1.5 font-normal">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {list.map((t) => (
                        <tr key={t.trace_id} className="border-b border-line align-top last:border-0">
                          <td className="px-3 py-1.5 whitespace-nowrap">{t.created_at.slice(11, 19)}</td>
                          <td className="px-3 py-1.5">{titleCase(t.intent)}</td>
                          <td className="px-3 py-1.5">{titleCase(t.status)}</td>
                          <td className="px-3 py-1.5 font-mono text-xs">
                            {t.tools.map((x, i) => (
                              <span key={i} className="block">
                                {String(x.tool)} · {String(x.status)} · {formatMs(Number(x.duration_ms))}
                              </span>
                            ))}
                          </td>
                          <td className="px-3 py-1.5">{t.nodes.length}</td>
                          <td className="px-3 py-1.5 whitespace-nowrap">{formatMs(t.duration_ms)}</td>
                          <td className="px-3 py-1.5">{t.usage ? formatNumber(t.usage.input_tokens + t.usage.output_tokens) : "no model"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )
          }
        </Loaded>
      </Section>
      <Loaded of={evaluations}>
        {(list) => (
          <>
            <TestKinds live={list.some((e) => e.evaluation === "live")} />
            {list.map((e) => <EvaluationView key={e.evaluation} evaluation={e} />)}
          </>
        )}
      </Loaded>
    </>
  );
}

function TestKinds({ live }: { live: boolean }) {
  const kinds = [
    ["Deterministic offline evaluation", "Rules, real tools and templates, without a language model. Scores below."],
    ["Mocked LLM integration tests", "The live workflow with scripted replies. Pass or fail in the test suite; no quality scores."],
    [
      "Live LLM evaluation",
      live ? "Answers of a real model. Scores below." : "Not executed. No provider was configured, so there are no scores for a real model.",
    ],
  ];
  return (
    <Section title="How it was tested">
      <dl className="panel grid gap-x-6 gap-y-3 p-4 text-sm md:grid-cols-3">
        {kinds.map(([name, text]) => (
          <div key={name}>
            <dt className="font-bold">{name}</dt>
            <dd className="text-soft">{text}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

function EvaluationView({ evaluation: e }: { evaluation: Evaluation }) {
  const names = [...new Set(e.scores.map((s) => s.name))];
  const splits = [...new Set(e.scores.map((s) => s.split))];
  const failed = e.cases.filter((c) => !c.passed);
  return (
    <Section title={e.evaluation === "live" ? "Live LLM evaluation" : "Deterministic offline evaluation"}>
      <p className="mb-3 text-sm text-soft">
        {e.description}. {e.cases.length} questions, run {e.generated_at.slice(0, 10)}.
      </p>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <div className="panel min-w-0 overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="px-3 py-2 text-left font-bold">Passed checks</caption>
            <thead>
              <tr className="border-y border-line text-left text-xs text-soft">
                <th scope="col" className="px-3 py-1.5 font-normal">Check</th>
                {splits.map((s) => (
                  <th key={s} scope="col" className="px-3 py-1.5 text-right font-normal">{titleCase(s)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {names.map((n) => (
                <tr key={n} className="border-b border-line last:border-0">
                  <th scope="row" className="px-3 py-1.5 text-left font-normal" title={e.scores.find((s) => s.name === n)?.description}>
                    {titleCase(n)}
                  </th>
                  {splits.map((split) => {
                    const s = e.scores.find((x) => x.name === n && x.split === split);
                    return (
                      <td key={split} className="px-3 py-1.5 text-right tabular-nums">
                        {s ? `${s.passed} / ${s.total}` : "–"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="min-w-0 space-y-4">
          <div className="panel min-w-0 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="px-3 py-2 text-left font-bold">Document retrieval, {e.retrieval[0]?.queries} queries</caption>
              <thead>
                <tr className="border-y border-line text-left text-xs text-soft">
                  {["Method", "Recall@1", "Recall@3", "Recall@5", "MRR"].map((h) => (
                    <th key={h} scope="col" className="px-3 py-1.5 font-normal">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {e.retrieval.map((r) => (
                  <tr key={r.mode} className="border-b border-line tabular-nums last:border-0">
                    <th scope="row" className="px-3 py-1.5 text-left font-normal">{titleCase(r.mode)}</th>
                    {[r.recall_at_1, r.recall_at_3, r.recall_at_5, r.mrr].map((v, i) => (
                      <td key={i} className="px-3 py-1.5">{v.toFixed(3)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <dl className="flex flex-wrap gap-6">
            <Figure label="Answer, median" value={formatMs(e.response_latency.p50_ms)} note={`95th percentile ${formatMs(e.response_latency.p95_ms)}`} />
            <Figure label="Tool call, median" value={formatMs(e.tool_latency.p50_ms)} note={`95th percentile ${formatMs(e.tool_latency.p95_ms)}`} />
          </dl>
        </div>
      </div>
      {failed.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="font-bold">{failed.length} failed questions</summary>
          <ul className="mt-2 space-y-2">
            {failed.map((c) => (
              <li key={c.id}>
                “{c.question}” <span className="text-soft">({titleCase(c.split)})</span>
                <span className="block font-mono text-xs break-words text-soft">
                  {c.checks.filter((x) => !x.passed).map((x) => `${x.check}: ${x.detail}`).join("; ")}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-soft">
        {e.notes.map((n) => <li key={n}>{n}</li>)}
      </ul>
    </Section>
  );
}

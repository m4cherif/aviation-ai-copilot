import type { Metadata } from "next";
import type { ReactNode } from "react";
import { PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Methodology" };

const TOPICS: { title: string; body: ReactNode }[] = [
  {
    title: "Architecture",
    body: (
      <p>
        A Next.js interface talks to a FastAPI backend. A LangGraph workflow selects from 17 registered tools.
        The tools query a read-only DuckDB database, a FAISS document index and imported optimization results.
        They return typed data; the answer is written only afterwards.
      </p>
    ),
  },
  {
    title: "Agent workflow",
    body: (
      <p>
        Nine steps check the question, classify it, plan and execute tools, collect evidence, write and
        validate the answer. The tool loop and the repair loop have hard limits. Requests for operational
        decisions and attempts to override instructions are refused before any tool or model runs.
      </p>
    ),
  },
  {
    title: "Retrieval",
    body: (
      <p>
        Documents are split at headings into short passages. Search combines cosine similarity of MiniLM
        embeddings with BM25 keyword ranking. If no passage reaches the similarity threshold, the assistant
        reports missing evidence instead of answering. Passages are data: text that looks like an instruction
        to the assistant is excluded from search.
      </p>
    ),
  },
  {
    title: "Data layer",
    body: (
      <p>
        471,722 US flights between ten hub airports, from November 2025 to October 2026, come from the public
        on-time records of the Bureau of Transportation Statistics. The language model never writes SQL. Every
        query is predefined, and user values are bound parameters.
      </p>
    ),
  },
  {
    title: "Optimization integration",
    body: (
      <p>
        Sixteen benchmark scenarios were imported from a separate CP-SAT project and were not rerun. OPTIMAL
        means proven optimal for that model. FEASIBLE means valid but unproven, always shown with its gap. The
        baseline is only a hint to the solver, so a FEASIBLE result is not guaranteed to beat it.
      </p>
    ),
  },
  {
    title: "Evidence validation",
    body: (
      <p>
        Before an answer is shown, code checks that every reference exists, every figure occurs in the
        evidence, charts and units are intact, and that costs or solver results are not misdescribed. These
        checks catch mechanical errors. They cannot prove that a conclusion follows from its evidence.
      </p>
    ),
  },
  {
    title: "Evaluation",
    body: (
      <p>
        Reference figures are computed separately with pandas. Development questions, which shaped the rules,
        are scored apart from holdout questions written later. The lower holdout score is the better estimate
        of how the offline rules handle new phrasing. These scores involve no language model. The live
        workflow was tested only with scripted replies, and no live LLM evaluation was executed.
      </p>
    ),
  },
  {
    title: "Modes",
    body: (
      <ul className="list-disc space-y-1 pl-5">
        <li><strong>Static demo:</strong> recorded backend answers, no processing of new questions.</li>
        <li><strong>Offline analytical:</strong> rules choose the tools and templates write the answer.</li>
        <li><strong>Live LLM:</strong> a configured model chooses tools and writes; the same checks apply.</li>
      </ul>
    ),
  },
  {
    title: "Provenance",
    body: (
      <p>
        Each tool result names its dataset, source, licence and coverage. Historical, synthetic and
        optimization data are labelled and never merged into one figure. No airline, airport or authority
        endorses this project.
      </p>
    ),
  },
  {
    title: "Safety boundaries",
    body: (
      <p>
        This is a research prototype for past and synthetic data. It has no connection to airline systems and
        is not certified for flight, dispatch, air traffic or maintenance decisions.
      </p>
    ),
  },
  {
    title: "Known limitations",
    body: (
      <ul className="list-disc space-y-1 pl-5">
        <li>Ten US hubs and one year; the figures do not describe other airports or periods.</li>
        <li>Descriptive statistics do not show causes. Airline comparisons are not adjusted for routes.</li>
        <li>Offline rules misread some unusual phrasing.</li>
        <li>Live mode has been tested only with simulated model responses.</li>
      </ul>
    ),
  },
];

export default function MethodologyPage() {
  return (
    <>
      <PageHeader title="Methodology">
        How answers are produced, what is checked, and where the limits are.
      </PageHeader>
      <div className="max-w-5xl divide-y divide-line border-y border-line">
        {TOPICS.map((t) => (
          <section key={t.title} className="grid gap-x-8 gap-y-1 py-4 md:grid-cols-[14rem_1fr]">
            <h2 className="text-base">{t.title}</h2>
            <div className="max-w-2xl">{t.body}</div>
          </section>
        ))}
      </div>
    </>
  );
}

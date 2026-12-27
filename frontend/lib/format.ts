import type { CopilotResponse, Report, Scalar, Table } from "./types";

export function formatNumber(value: number, digits = 2): string {
  const rounded = Number(value.toFixed(digits)) || 0; // avoids "-0"
  return rounded.toLocaleString("en-US", { maximumFractionDigits: digits });
}

export function formatValue(value: Scalar | undefined, unit = ""): string {
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return value;
  const text = formatNumber(value);
  return unit === "%" ? `${text}%` : unit ? `${text} ${unit}` : text;
}

export function formatMs(ms: number): string {
  return ms >= 1000 ? `${formatNumber(ms / 1000, 1)} s` : `${formatNumber(ms, ms < 10 ? 1 : 0)} ms`;
}

export function titleCase(text: string): string {
  const words = text.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** CSV text. Cells a spreadsheet would run as a formula are prefixed with an apostrophe. */
export function tableToCsv(table: Pick<Table, "columns" | "rows">): string {
  const cell = (value: Scalar | undefined) => {
    let text = value === null || value === undefined ? "" : String(value);
    if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const header = table.columns.map((c) => cell(c.unit ? `${c.label} (${c.unit})` : c.label));
  const rows = table.rows.map((row) => table.columns.map((c) => cell(row[c.key])).join(","));
  return [header.join(","), ...rows].join("\r\n") + "\r\n";
}

export function tableToMarkdown(table: Table): string {
  const line = (cells: string[]) => `| ${cells.map((c) => c.replaceAll("|", "\\|")).join(" | ")} |`;
  return [
    `**${table.title}**`,
    "",
    line(table.columns.map((c) => (c.unit ? `${c.label} (${c.unit})` : c.label))),
    line(table.columns.map((c) => (c.numeric ? "---:" : "---"))),
    ...table.rows.map((row) => line(table.columns.map((c) => formatValue(row[c.key])))),
  ].join("\n");
}

function generatorText(r: CopilotResponse): string {
  const m = r.execution_metadata;
  return m.generator === "llm"
    ? `${m.provider} / ${m.model}`
    : "rules and templates, without a language model";
}

/** One answer with its evidence as a Markdown document. */
export function responseToMarkdown(r: CopilotResponse): string {
  const m = r.execution_metadata;
  const list = (title: string, items: string[]) =>
    items.length ? [`### ${title}`, "", ...items.map((i) => `- ${i}`), ""] : [];
  return [
    `## ${r.question}`,
    "",
    r.answer,
    "",
    ...r.tables.flatMap((t) => [tableToMarkdown(t), ""]),
    ...list("Limitations", r.limitations),
    ...list("Evidence", r.evidence.map((e) => `[${e.id}] ${e.title} (${e.tool})`)),
    `*Status: ${m.status}. Written by: ${generatorText(r)}. ${m.created_at}*`,
    "",
  ].join("\n");
}

export function conversationToMarkdown(turns: CopilotResponse[]): string {
  return [
    "# Aviation AI Copilot: conversation",
    "",
    "Research prototype. Not certified for operational, dispatch, air traffic or safety use.",
    "",
    ...turns.map(responseToMarkdown),
  ].join("\n");
}

/** Client-side Markdown for a report. The backend and the demo files offer the same content. */
export function reportToMarkdown(r: Report): string {
  return [
    `# ${r.title}`,
    "",
    `Scope: ${r.scope}  `,
    `Generated: ${r.generated_at} (${r.generator})`,
    "",
    "## Key findings",
    "",
    ...r.key_findings.map((f) => `- ${f.text} [${f.evidence_ids.join(", ")}]`),
    "",
    ...r.sections.flatMap((s) => [
      `## ${s.title} [${s.evidence_id}]`,
      "",
      ...s.findings.map((f) => `- ${f}`),
      "",
      ...s.tables.flatMap((t) => [tableToMarkdown(t), ""]),
    ]),
    ...(r.recommendations.length
      ? ["## Recommendations", "", ...r.recommendations.map((f) => `- ${f.text}`), ""]
      : []),
    "## Limitations",
    "",
    ...r.limitations.map((l) => `- ${l}`),
    "",
    "## Data sources",
    "",
    ...r.provenance.map((p) => `- ${p.name}: ${p.source}. ${p.coverage}. Licence: ${p.license}.`),
    "",
  ].join("\n");
}

export function download(name: string, content: string, type = "text/plain"): void {
  const url = URL.createObjectURL(new Blob([content], { type: `${type};charset=utf-8` }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

import { afterEach, describe, expect, it, vi } from "vitest";
import { filterRows, query } from "@/components/data-page";
import { linkEvidence } from "@/components/markdown";
import { conversationToMarkdown, formatMs, formatValue, reportToMarkdown, tableToCsv } from "@/lib/format";
import type { FlightRows, Report } from "@/lib/types";
import { demo, recorded } from "./helpers";

const NONE = { airline: "", origin: "", destination: "", start: "", end: "", number: "", status: "any" };

describe("formatting", () => {
  it("formats values with units and missing values", () => {
    expect(formatValue(1234.567, "min")).toBe("1,234.57 min");
    expect(formatValue(24.2, "%")).toBe("24.2%");
    expect(formatValue(0)).toBe("0");
    expect(formatValue(-0.001)).toBe("0");
    expect(formatValue(null, "%")).toBe("n/a");
    expect(formatMs(3.14)).toBe("3.1 ms");
    expect(formatMs(60105)).toBe("60.1 s");
  });

  it("writes CSV with quoting and without live formulas", () => {
    const csv = tableToCsv({
      columns: [
        { key: "a", label: "Name", unit: "", numeric: false },
        { key: "b", label: "Delay", unit: "min", numeric: true },
      ],
      rows: [{ a: '=cmd|"x"', b: -5 }, { a: "x, y", b: null }],
    });
    expect(csv).toBe('Name,Delay (min)\r\n"\'=cmd|""x""",-5\r\n"x, y",\r\n');
  });

  it("links every evidence reference", () => {
    expect(linkEvidence("A [E1]. B [E1, E12].", "t")).toBe("A [E1](#t-E1). B [E1](#t-E1) [E12](#t-E12).");
    expect(linkEvidence("[Example] stays", "t")).toBe("[Example] stays");
  });
});

describe("exports", () => {
  it("keeps the source, status and evidence of an answer", () => {
    const text = conversationToMarkdown([recorded("Compare Chicago and Denver.")]);
    expect(text).toContain("## Compare Chicago and Denver.");
    expect(text).toContain("[E1]");
    expect(text).toContain("without a language model");
    expect(text).toContain("Not certified");
  });

  it("exports a report with limitations and data sources", () => {
    const report = demo<Report>("reports/delay_analysis.json");
    const text = reportToMarkdown(report);
    expect(text.startsWith(`# ${report.title}`)).toBe(true);
    for (const l of report.limitations) expect(text).toContain(l);
    for (const p of report.provenance) expect(text).toContain(p.name);
  });
});

describe("flight filters", () => {
  const { rows } = demo<FlightRows>("flights.json");

  it("combine and match the backend's definitions", () => {
    const late = filterRows(rows, { ...NONE, origin: "ORD", status: "late" });
    expect(late.length).toBeGreaterThan(0);
    expect(late.every((r) => r.origin === "ORD" && Number(r.arr_delay_min) >= 15)).toBe(true);
    const cancelled = filterRows(rows, { ...NONE, status: "cancelled" });
    expect(cancelled.every((r) => r.cancelled === true)).toBe(true);
    expect(filterRows(rows, NONE)).toHaveLength(rows.length);
    expect(filterRows(rows, { ...NONE, number: "99999" })).toHaveLength(0);
  });

  it("become query parameters without empty values", () => {
    expect(query({ ...NONE, airline: "UA", start: "2026-01-01" }, { limit: 25 })).toBe(
      "airline=UA&start_date=2026-01-01&limit=25",
    );
  });
});

describe("backend access", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  async function live() {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://127.0.0.1:8000/");
    vi.resetModules();
    return import("@/lib/api");
  }

  it("uses recorded files only without a configured backend", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "");
    vi.resetModules();
    const offline = await import("@/lib/api");
    expect(offline.resource("/api/v1/tools", "tools.json")).toBe("/demo/tools.json");
    const api = await live();
    expect(api.resource("/api/v1/tools", "tools.json")).toBe("http://127.0.0.1:8000/api/v1/tools");
  });

  it("reads a streamed answer that arrives in arbitrary pieces", async () => {
    const api = await live();
    const answer = recorded("Compare Chicago and Denver.");
    const text =
      ': accepted\n\nevent: node\ndata: {"node":"plan_task","duration_ms":1,"detail":null}\n\n' +
      `event: response\ndata: ${JSON.stringify(answer)}\n\n`;
    const bytes = new TextEncoder().encode(text);
    vi.stubGlobal("fetch", async () => {
      const body = new ReadableStream({
        start(controller) {
          for (let i = 0; i < bytes.length; i += 97) controller.enqueue(bytes.slice(i, i + 97));
          controller.close();
        },
      });
      return new Response(body, { status: 200 });
    });
    const nodes: string[] = [];
    expect(await api.askStream("q", null, (n) => nodes.push(n.node))).toEqual(answer);
    expect(nodes).toEqual(["plan_task"]);
  });

  it("reports interrupted streams, server messages and an unreachable backend", async () => {
    const api = await live();
    vi.stubGlobal("fetch", async () => new Response(": accepted\n\n", { status: 200 }));
    await expect(api.askStream("q", null, () => {})).rejects.toThrow("ended before");
    vi.stubGlobal("fetch", async () => new Response('{"detail":"Too many concurrent requests"}', { status: 429 }));
    await expect(api.postJson("/x", {})).rejects.toMatchObject({ status: 429, message: "Too many concurrent requests" });
    vi.stubGlobal("fetch", async () => new Response('{"detail":[{"loc":["body","question"],"msg":"Field required"}]}', { status: 422 }));
    await expect(api.postJson("/x", {})).rejects.toThrow("question: Field required");
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(api.getJson("/x")).rejects.toThrow("aviation-copilot serve");
  });
});

"use client";

import { Download, Printer } from "lucide-react";
import { type FormEvent, useState } from "react";
import { getJson, IS_STATIC, postJson, resource } from "@/lib/api";
import { download, reportToMarkdown } from "@/lib/format";
import type { Overview, Report, ReportRequest, ReportTemplate } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { ReportView } from "./report-view";
import { ErrorNote, Loaded, Loading, PageHeader } from "./ui";

export function ReportsPage() {
  const templates = useResource<ReportTemplate[]>(resource("/api/v1/reports/templates", "templates.json"));
  const codes = useResource<Overview>(resource("/api/v1/flights/overview", "overview/all-all.json"));
  const [type, setType] = useState<ReportRequest["report_type"]>("executive_summary");
  const [scope, setScope] = useState({ airport: "", airline: "", start_date: "", end_date: "" });
  const [state, setState] = useState<{ report?: Report; error?: string; busy?: boolean }>({});

  async function generate(event: FormEvent) {
    event.preventDefault();
    setState({ busy: true });
    try {
      const request: ReportRequest = {
        report_type: type,
        airports: scope.airport ? [scope.airport] : [],
        airline: scope.airline || null,
        start_date: scope.start_date || null,
        end_date: scope.end_date || null,
      };
      const report = IS_STATIC
        ? await getJson<Report>(resource("", `reports/${type}.json`))
        : await postJson<Report>("/api/v1/reports", request);
      setState({ report });
    } catch (error) {
      setState({ error: error instanceof Error ? error.message : "The report failed." });
    }
  }

  const { report } = state;
  const name = report ? `${report.report_type}-${report.generated_at.slice(0, 10)}` : "";
  return (
    <>
      <div className="no-print">
        <PageHeader title="Reports">
          Structured reports built by the analytical tools. Each section names the tool and evidence behind it.
        </PageHeader>
        <Loaded of={templates}>
          {(list) => (
            <form onSubmit={(e) => void generate(e)} className="panel mb-6 space-y-4 p-4">
              <fieldset>
                <legend className="mb-2 font-bold">Template</legend>
                <div className="grid gap-x-6 gap-y-2 md:grid-cols-2">
                  {list.map((t) => (
                    <label key={t.report_type} className="flex items-start gap-2 text-sm">
                      <input type="radio" name="type" className="mt-1.5" checked={type === t.report_type} onChange={() => setType(t.report_type)} />
                      <span>
                        <span className="font-bold">{t.title}</span>
                        <span className="block text-soft">{t.description}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>
              {!IS_STATIC && (
                <div className="flex flex-wrap gap-3">
                  {(["airport", "airline"] as const).map((key) => (
                    <label key={key} className="text-xs text-soft">
                      <span className="mb-1 block">{key === "airport" ? "Airport" : "Airline"}</span>
                      <select className="field w-44" value={scope[key]} onChange={(e) => setScope({ ...scope, [key]: e.target.value })}>
                        <option value="">All</option>
                        {(key === "airport"
                          ? codes.data?.airports.map((a) => ({ code: a.code, name: a.city }))
                          : codes.data?.airlines
                        )?.map((x) => (
                          <option key={x.code} value={x.code}>{x.code} · {x.name}</option>
                        ))}
                      </select>
                    </label>
                  ))}
                  {(["start_date", "end_date"] as const).map((key) => (
                    <label key={key} className="text-xs text-soft">
                      <span className="mb-1 block">{key === "start_date" ? "First day" : "Last day"}</span>
                      <input type="date" className="field" value={scope[key]} onChange={(e) => setScope({ ...scope, [key]: e.target.value })} />
                    </label>
                  ))}
                  <p className="w-full text-xs text-soft">Filters apply to flight data, not to optimization scenarios.</p>
                </div>
              )}
              <button type="submit" className="btn btn-primary" disabled={state.busy}>
                {IS_STATIC ? "Show recorded report" : "Generate report"}
              </button>
              {IS_STATIC && (
                <p className="text-xs text-soft">
                  The demo contains one recorded report per template. Filters need the local backend.
                </p>
              )}
            </form>
          )}
        </Loaded>
        {state.busy && <Loading label="Building the report" />}
        {state.error && <ErrorNote message={state.error} />}
      </div>
      {report && (
        <>
          <div className="no-print mb-3 flex flex-wrap gap-2">
            <button type="button" className="btn" onClick={() => download(`${name}.md`, reportToMarkdown(report), "text/markdown")}>
              <Download aria-hidden size={15} /> Markdown
            </button>
            <button type="button" className="btn" onClick={() => download(`${name}.json`, JSON.stringify(report, null, 2), "application/json")}>
              <Download aria-hidden size={15} /> JSON
            </button>
            <button type="button" className="btn" onClick={() => window.print()}>
              <Printer aria-hidden size={15} /> Print or save as PDF
            </button>
            <span className="self-center text-xs text-soft">Tables have their own CSV export.</span>
          </div>
          <div className="panel p-5 lg:p-8">
            <ReportView report={report} />
          </div>
        </>
      )}
    </>
  );
}

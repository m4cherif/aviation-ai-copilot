import type { components } from "./api-types";

type S = components["schemas"];

export type CopilotResponse = S["CopilotResponse"];
export type NodeExecution = S["NodeExecution"];
export type ToolExecution = S["ToolExecution"];
export type Metric = S["Metric"];
export type Table = S["Table"];
export type Chart = S["Chart"];
export type Citation = S["Citation"];
export type Evidence = S["Evidence"];
export type Provenance = S["Provenance"];
export type Report = S["AnalyticalReport"];
export type Mode = S["Mode"];
export type Status = S["StatusResponse"];
export type ToolInfo = S["ToolInfo"];
export type GraphInfo = S["GraphInfo"];
export type Traces = S["TracesResponse"];
export type Trace = S["Trace"];
export type Evaluation = S["EvaluationReport"];
export type Dataset = S["DatasetInfo"];
export type Overview = S["FlightOverview"];
export type GroupStats = S["GroupStats"];
export type FlightRows = S["RowsResponse"];
export type DocumentSummary = S["DocumentSummary"];
export type DocumentDetail = S["DocumentDetail"];
export type SearchResult = S["SearchResult"];
export type ScenarioList = S["ScenarioListResponse"];
export type ScenarioSummary = S["ScenarioSummary"];
export type Scenario = S["ScenarioResponse"];
export type LiveRun = S["LiveRunSummary"];
export type ReportRequest = Partial<S["ReportInput"]> & Pick<S["ReportInput"], "report_type">;
export type ReportTemplate = S["ReportTemplateInfo"];
export type Scalar = string | number | boolean | null;

/** Recorded answers for the static demonstration. */
export interface Conversations {
  generated_at: string;
  conversations: { title: string; turns: CopilotResponse[] }[];
}

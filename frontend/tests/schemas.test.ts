import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import Ajv from "ajv/dist/2020";
import { describe, expect, it } from "vitest";
import type { Conversations, CopilotResponse } from "@/lib/types";
import { demo } from "./helpers";

const openapi = JSON.parse(readFileSync(join(import.meta.dirname, "..", "openapi.json"), "utf8")) as {
  components: { schemas: Record<string, object> };
};
const ajv = new Ajv({ strict: false, allErrors: true, validateFormats: false });
ajv.addSchema({ $id: "api", components: openapi.components });

function check(schema: string, value: unknown) {
  const validate = ajv.getSchema(`api#/components/schemas/${schema}`);
  if (!validate) throw new Error(`Unknown schema ${schema}`);
  validate(value);
  expect(validate.errors ?? []).toEqual([]);
}

const files = (dir: string) => readdirSync(join(import.meta.dirname, "..", "public", "demo", dir));

describe("recorded data follows the API schema", () => {
  it.each([
    ["status.json", "StatusResponse"],
    ["graph.json", "GraphInfo"],
    ["flights.json", "RowsResponse"],
    ["scenarios.json", "ScenarioListResponse"],
    ["traces.json", "TracesResponse"],
  ])("%s", (file, schema) => check(schema, demo(file)));

  it.each([
    ["tools.json", "ToolInfo"],
    ["datasets.json", "DatasetInfo"],
    ["documents.json", "DocumentSummary"],
    ["templates.json", "ReportTemplateInfo"],
    ["evaluations.json", "EvaluationReport"],
  ])("%s", (file, schema) => demo<unknown[]>(file).forEach((x) => check(schema, x)));

  it.each([
    ["overview", "FlightOverview"],
    ["scenarios", "ScenarioResponse"],
    ["documents", "DocumentDetail"],
    ["reports", "AnalyticalReport"],
  ])("%s/*", (dir, schema) => {
    const names = files(dir);
    expect(names.length).toBeGreaterThan(5);
    names.forEach((f) => check(schema, demo(`${dir}/${f}`)));
  });

  it("answers, and each was produced without a language model", () => {
    const { conversations } = demo<Conversations>("conversations.json");
    const answers = Object.values(demo<Record<string, CopilotResponse>>("scenario-answers.json"));
    for (const r of [...conversations.flatMap((c) => c.turns), ...answers]) {
      check("CopilotResponse", r);
      expect(r.execution_metadata).toMatchObject({ mode: "offline", generator: "template", provider: null, usage: null });
      expect(r.execution_metadata.validation.passed).toBe(true);
    }
  });

  it("rejects a malformed answer", () => {
    const validate = ajv.getSchema("api#/components/schemas/CopilotResponse")!;
    expect(validate({ answer: "x" })).toBe(false);
  });
});

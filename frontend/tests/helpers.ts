import { readFileSync } from "node:fs";
import { join } from "node:path";
import { vi } from "vitest";
import type { Conversations, CopilotResponse } from "@/lib/types";

const ROOT = join(import.meta.dirname, "..", "public", "demo");

/** Recorded backend output, so that the components are tested with real response shapes. */
export const demo = <T>(file: string): T => JSON.parse(readFileSync(join(ROOT, file), "utf8")) as T;

export function recorded(question: string): CopilotResponse {
  const turns = demo<Conversations>("conversations.json").conversations.flatMap((c) => c.turns);
  const found = turns.find((t) => t.question === question);
  if (!found) throw new Error(`Not recorded: ${question}`);
  return found;
}

/** Serves /demo/* from disk, like the static export does. */
export function serveDemo() {
  const calls: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    calls.push(url);
    try {
      return new Response(readFileSync(join(ROOT, url.replace("/demo/", ""))), { status: 200 });
    } catch {
      return new Response("missing", { status: 404 });
    }
  });
  return calls;
}

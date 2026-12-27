import type { CopilotResponse, NodeExecution } from "./types";

const configured =
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "");

/** Backend address. Empty means that this build is the static demonstration. */
export const API_URL = configured.replace(/\/$/, "");
export const IS_STATIC = API_URL === "";
const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status = 0,
  ) {
    super(message);
  }
}

/** Address of a resource: the live endpoint, or the recorded file in the static build. */
export function resource(endpoint: string, recorded: string): string {
  return IS_STATIC ? `${BASE_PATH}/demo/${recorded}` : `${API_URL}${endpoint}`;
}

async function send(url: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(
      IS_STATIC
        ? "The recorded demo data could not be loaded."
        : `The backend at ${API_URL} is not reachable. Start it with "aviation-copilot serve".`,
    );
  }
  if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
  return response;
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const { detail } = (await response.json()) as { detail?: unknown };
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail.map((d: { loc?: unknown[]; msg?: string }) => `${d.loc?.at(-1)}: ${d.msg}`).join("; ");
    }
  } catch {
    // The body is not JSON; the status is all there is to report.
  }
  return `The request failed with HTTP ${response.status}.`;
}

export async function getJson<T>(url: string): Promise<T> {
  return (await (await send(url)).json()) as T;
}

export async function postJson<T>(endpoint: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await send(`${API_URL}${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  return (await response.json()) as T;
}

export async function upload<T>(endpoint: string, form: FormData): Promise<T> {
  return (await (await send(`${API_URL}${endpoint}`, { method: "POST", body: form })).json()) as T;
}

export async function remove(endpoint: string): Promise<void> {
  await send(`${API_URL}${endpoint}`, { method: "DELETE" });
}

/** Splits a server-sent event stream into events. Incomplete data stays in `rest`. */
export function parseEvents(buffer: string): { events: { event: string; data: string }[]; rest: string } {
  const blocks = buffer.replace(/\r\n/g, "\n").split("\n\n");
  const rest = blocks.pop() ?? "";
  const events = blocks.flatMap((block) => {
    let event = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    return data.length ? [{ event, data: data.join("\n") }] : [];
  });
  return { events, rest };
}

/** Asks the backend and reports each finished workflow step. */
export async function askStream(
  question: string,
  sessionId: string | null,
  onNode: (node: NodeExecution) => void,
  signal?: AbortSignal,
): Promise<CopilotResponse> {
  const response = await send(`${API_URL}/api/v1/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, session_id: sessionId }),
    signal,
  });
  const reader = response.body?.getReader();
  if (!reader) throw new ApiError("The backend sent no data.");
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
    const { events, rest } = parseEvents(buffer);
    buffer = rest;
    for (const { event, data } of events) {
      if (event === "node") onNode(JSON.parse(data) as NodeExecution);
      if (event === "response") return JSON.parse(data) as CopilotResponse;
      if (event === "error") throw new ApiError((JSON.parse(data) as { detail: string }).detail);
    }
    if (done) throw new ApiError("The connection ended before the answer was complete.");
  }
}

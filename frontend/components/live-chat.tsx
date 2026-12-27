"use client";

import { Download, LoaderCircle, RotateCcw, Send, Square } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { askStream, remove } from "@/lib/api";
import { conversation, useConversation } from "@/lib/conversation";
import { conversationToMarkdown, download, titleCase } from "@/lib/format";
import { Answer } from "./answer";
import { Turn } from "./recorded-chat";
import { ErrorNote } from "./ui";

const SUGGESTED = [
  "What are the main flight delay patterns in the available dataset?",
  "Which routes have the highest average departure delay?",
  "Compare Chicago and Denver.",
  "Compare baseline and optimized results for the combined moderate disruption scenario.",
  "What does a FEASIBLE CP-SAT result mean?",
  "Generate an operational performance report based on available evidence.",
];
const MAX_LENGTH = 2000;

export function LiveChat({ initialQuestion = "" }: { initialQuestion?: string }) {
  const { turns } = useConversation();
  const [draft, setDraft] = useState(initialQuestion);
  const [pending, setPending] = useState<{ question: string; step: string } | null>(null);
  const [failed, setFailed] = useState<{ question: string; message: string } | null>(null);
  const request = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function ask(question: string) {
    const text = question.trim();
    if (!text || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setDraft("");
    setFailed(null);
    setPending({ question: text, step: "Starting" });
    requestAnimationFrame(() => end.current?.scrollIntoView({ block: "nearest" }));
    try {
      const response = await askStream(
        text,
        conversation.get().sessionId,
        (node) => setPending({ question: text, step: node.node }),
        controller.signal,
      );
      conversation.add(response);
    } catch (error) {
      if (!controller.signal.aborted) {
        setFailed({ question: text, message: error instanceof Error ? error.message : "The request failed." });
      }
      setDraft((current) => current || text);
    } finally {
      request.current = null;
      setPending(null);
    }
  }

  function reset() {
    request.current?.abort();
    const { sessionId } = conversation.get();
    conversation.clear();
    setFailed(null);
    // The session also expires on the server, so a failure here needs no message.
    if (sessionId) remove(`/api/v1/sessions/${sessionId}`).catch(() => undefined);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(draft);
  }

  return (
    <>
      {turns.length === 0 && !pending && (
        <section className="mb-6">
          <h2 className="mb-2 text-sm">Suggested questions</h2>
          <ul className="grid gap-2 md:grid-cols-2">
            {SUGGESTED.map((q) => (
              <li key={q}>
                <button type="button" className="btn h-full w-full py-2 text-left" onClick={() => void ask(q)}>
                  {q}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ol className="space-y-10" aria-live="polite">
        {turns.map((r, i) => (
          <Turn key={r.execution_metadata.trace_id} question={r.question}>
            <Answer response={r} onAsk={i === turns.length - 1 && !pending ? (q) => void ask(q) : undefined} />
          </Turn>
        ))}
        {pending && (
          <Turn question={pending.question}>
            <p role="status" className="flex items-center gap-2 text-soft">
              <LoaderCircle aria-hidden size={18} className="animate-spin" />
              {titleCase(pending.step)}…
            </p>
          </Turn>
        )}
      </ol>
      {failed && (
        <div className="mt-6">
          <ErrorNote message={failed.message} onRetry={() => void ask(failed.question)} />
        </div>
      )}
      <div ref={end} />
      <form onSubmit={submit} className="no-print sticky bottom-0 mt-8 bg-paper py-3">
        <div className="panel flex items-end gap-2 p-2">
          <label className="flex-1">
            <span className="sr-only">Question</span>
            <textarea
              rows={2}
              maxLength={MAX_LENGTH}
              value={draft}
              placeholder="Ask about delays, routes, scenarios or concepts"
              className="block w-full resize-none bg-transparent px-2 py-1 outline-none"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
              }}
            />
          </label>
          {pending ? (
            <button type="button" className="btn" onClick={() => request.current?.abort()}>
              <Square aria-hidden size={14} /> Stop
            </button>
          ) : (
            <button type="submit" className="btn btn-primary" disabled={!draft.trim()}>
              <Send aria-hidden size={15} /> Ask
            </button>
          )}
        </div>
        {turns.length > 0 && (
          <div className="mt-2 flex gap-2">
            <button type="button" className="btn" onClick={reset}>
              <RotateCcw aria-hidden size={15} /> New conversation
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => download("conversation.md", conversationToMarkdown(turns), "text/markdown")}
            >
              <Download aria-hidden size={15} /> Export conversation
            </button>
          </div>
        )}
      </form>
    </>
  );
}

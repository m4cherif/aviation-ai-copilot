"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { resource } from "@/lib/api";
import { conversationToMarkdown, download } from "@/lib/format";
import type { Conversations, CopilotResponse } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { Answer } from "./answer";
import { Loaded } from "./ui";

export function Turn({ children, question }: { question: string; children: React.ReactNode }) {
  return (
    <li className="space-y-4">
      <p className="w-fit max-w-2xl rounded-md bg-accent px-4 py-2 text-accent-ink">{question}</p>
      {children}
    </li>
  );
}

/** Static mode: shows recorded answers and offers no free text input. */
export function RecordedChat({ scenario }: { scenario: string | null }) {
  const recorded = useResource<Conversations>(resource("", "conversations.json"));
  const answers = useResource<Record<string, CopilotResponse>>(
    scenario ? resource("", "scenario-answers.json") : null,
  );
  const [picked, setPicked] = useState<number | null>(null);
  const fromScenario = picked === null && scenario !== null;

  return (
    <Loaded of={recorded}>
      {(data) => {
        const answer = scenario ? answers.data?.[scenario] : undefined;
        const turns = fromScenario ? (answer ? [answer] : []) : (data.conversations[picked ?? 0]?.turns ?? []);
        return (
          <>
            <div className="panel mb-6 p-4 text-sm">
              <p>
                <strong>This is the static demo.</strong> It replays answers recorded from the real backend on{" "}
                {data.generated_at.slice(0, 10)} (rules, tools, retrieval and templates; no language model). It
                cannot process new questions. Run the backend locally to ask your own.
              </p>
              <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Recorded conversations">
                {data.conversations.map((c, i) => {
                  const active = !fromScenario && i === (picked ?? 0);
                  return (
                    <button
                      key={c.title}
                      type="button"
                      aria-pressed={active}
                      className={`btn ${active ? "btn-primary" : ""}`}
                      onClick={() => setPicked(i)}
                    >
                      {c.title}
                    </button>
                  );
                })}
              </div>
            </div>
            {fromScenario && !answer ? (
              <p className="text-soft">
                {answers.loading ? "Loading the recorded answer…" : `No answer is recorded for "${scenario}".`}
              </p>
            ) : (
              <>
                <ol className="space-y-10">
                  {turns.map((r) => (
                    <Turn key={r.execution_metadata.trace_id} question={r.question}>
                      <Answer response={r} />
                    </Turn>
                  ))}
                </ol>
                <button
                  type="button"
                  className="btn no-print mt-6"
                  onClick={() => download("conversation.md", conversationToMarkdown(turns), "text/markdown")}
                >
                  <Download aria-hidden size={15} /> Export conversation
                </button>
              </>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

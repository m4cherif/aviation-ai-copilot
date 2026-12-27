"use client";

import { useSearchParams } from "next/navigation";
import { IS_STATIC } from "@/lib/api";
import { LiveChat } from "./live-chat";
import { RecordedChat } from "./recorded-chat";
import { PageHeader } from "./ui";

export const scenarioQuestion = (id: string) => `Explain the trade-offs of scenario ${id}.`;

export function CopilotPage() {
  const scenario = useSearchParams().get("scenario");
  return (
    <>
      <PageHeader title="Copilot">
        Ask about historical flight performance, imported optimization results or aviation concepts. Every
        figure comes from an executed tool or a cited document.
      </PageHeader>
      {IS_STATIC ? (
        <RecordedChat scenario={scenario} />
      ) : (
        <LiveChat initialQuestion={scenario ? scenarioQuestion(scenario) : ""} />
      )}
    </>
  );
}

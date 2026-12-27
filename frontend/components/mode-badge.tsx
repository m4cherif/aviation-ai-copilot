import { CircleAlert, CircleDot, Cpu, FileClock } from "lucide-react";
import type { Status } from "@/lib/types";

export function ModeBadge({ status, error }: { status?: Status; error?: string }) {
  const [Icon, title, detail] = error
    ? [CircleAlert, "Not connected", "Backend not reachable"]
    : !status
      ? [CircleDot, "Connecting", "Reading status"]
      : status.mode === "live"
        ? [CircleDot, "Live LLM mode", `${status.provider} · ${status.model}`]
        : status.mode === "offline"
          ? [Cpu, "Offline analytical mode", "Rules, tools and templates; no language model"]
          : [FileClock, "Static demo", "Recorded backend results; no language model"];
  return (
    <div role="status" className="flex items-center gap-2.5 rounded border border-line px-3 py-1.5" title={error}>
      <Icon aria-hidden size={18} className={error ? "text-bad" : "text-accent"} />
      <div className="text-xs leading-snug">
        <p className="font-bold">{title}</p>
        <p className="text-soft">{detail}</p>
      </div>
    </div>
  );
}

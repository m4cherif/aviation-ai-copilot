import { useSyncExternalStore } from "react";
import type { CopilotResponse } from "./types";

interface Conversation {
  turns: CopilotResponse[];
  sessionId: string | null;
}

const EMPTY: Conversation = { turns: [], sessionId: null };
const listeners = new Set<() => void>();
let current = EMPTY;

function set(next: Conversation) {
  current = next;
  listeners.forEach((notify) => notify());
}

/** The live conversation. It survives page changes inside the app, but not a reload. */
export const conversation = {
  get: () => current,
  add: (r: CopilotResponse) => set({ turns: [...current.turns, r], sessionId: r.session_id }),
  clear: () => set(EMPTY),
};

export function useConversation(): Conversation {
  return useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    conversation.get,
    () => EMPTY,
  );
}

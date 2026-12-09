// The chat pieces the engine serves over the window's socket: message files, the rail's marks and
// starters.
import type { EngineClient } from "../../shared/engine-client";
import { NO_EXTRAS, type ChatSessionMark } from "./chat-extras";
import type { AtlasSources } from "./sources";

const MARKS: Readonly<Record<"working" | "needs_you", ChatSessionMark>> = {
  working: "working",
  needs_you: "needsYou",
};

export function chatSources(
  engine: EngineClient,
): Pick<AtlasSources, "chatExtras" | "sessionMarks" | "starters"> {
  return {
    chatExtras: async () => ({ ...NO_EXTRAS, messageFiles: true, marks: true }),
    sessionMarks: async () => {
      const { marks } = await engine.request("session.marks", {});
      return Object.fromEntries(
        Object.entries(marks).map(([session, mark]) => [session, MARKS[mark]]),
      );
    },
    starters: () => engine.request("starters.today", {}),
  };
}

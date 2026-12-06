// The chat pieces the engine serves over the window's socket: message files, the rail's marks and
// starters.
import type { EngineClient } from "../../shared/engine-client";
import { NO_EXTRAS, type SessionMark } from "./chat-extras";
import type { Reads } from "./source-map";

const MARKS: Readonly<Record<"working" | "needs_you", SessionMark>> = {
  working: "working",
  needs_you: "needsYou",
};

export function chatSources(engine: EngineClient): Reads<"chat"> {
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

// The chat pieces the engine serves over the window's socket: message files, the rail's marks and
// starters.
import type { StartersTodayResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { ChatExtras, ChatSessionMark } from "./chat-extras";
import { defineEngineApi, useEngineApi } from "./engine-api";
import { livePageAsks } from "./live-page-asks";
import type { AnswerAboutPage, KeptConversation, SuggestAsks, SuggestionReports } from "./page-ask";

export interface ChatApi {
  /** Which of the chat pieces the engine backs one by one this Atlas backs. */
  chatExtras(): Promise<ChatExtras>;
  /** The sessions Atlas works in, or that wait on the user, by id. */
  sessionMarks(): Promise<Record<string, ChatSessionMark>>;
  /** What an empty new chat offers from the user's day and to try, as Atlas wrote them ahead
   * (`starters.today`). */
  starters(): Promise<StartersTodayResult>;
  /** Atlas's answer about the page, given what was asked on it before; null where nothing answers
   * about a page yet, which hides every page's ask. */
  askAboutPage: AnswerAboutPage | null;
  /** What Atlas suggests asking on a page; null where Atlas suggests nothing, so no page shows a
   * suggestion. */
  suggestAsks: SuggestAsks | null;
  /** Where what the user was shown and picked of those suggestions is reported; null where
   * nothing records it. */
  reportSuggestions: SuggestionReports | null;
  /** What was asked in a page's kept conversation (a meeting's Chat tab) before. */
  keptConversation: KeptConversation;
  /** The page kinds Atlas answers about (`PageRef.kind`); absent, every page asks. */
  pageAsks?: readonly string[];
}

const MARKS: Readonly<Record<"working" | "needs_you", ChatSessionMark>> = {
  working: "working",
  needs_you: "needsYou",
};

export function chatSources(
  engine: EngineClient,
): Pick<ChatApi, "chatExtras" | "sessionMarks" | "starters"> {
  return {
    chatExtras: async () => ({ messageFiles: true, marks: true }),
    sessionMarks: async () => {
      const { marks } = await engine.request("session.marks", {});
      return Object.fromEntries(
        Object.entries(marks).map(([session, mark]) => [session, MARKS[mark]]),
      );
    },
    starters: () => engine.request("starters.today", {}),
  };
}

export const chatApi = defineEngineApi<ChatApi>("chat", (engine) => ({
  ...chatSources(engine),
  ...livePageAsks(engine),
}));

export function useChatApi(): ChatApi {
  return useEngineApi(chatApi);
}

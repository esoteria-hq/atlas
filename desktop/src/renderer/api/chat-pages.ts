// A chat's newest page as a kept read, so the page copy holds it: a chat opens at once with what it
// last showed, in this window or the next, while the engine is asked again behind it
// (docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md).
import { type QueryClient, queryOptions } from "@tanstack/react-query";
import type { SessionHistoryResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { kept } from "./page-copy";

/** How many of the user's messages, with the replies after them, a chat's newest page is: what
 * opening it reads, and what the page copy keeps. Twenty turns as short as a line each way still
 * fill a tall window with a screen to spare, and read a fifth of what a hundred did (as T3 Code
 * opens a thread on its newest turns). */
export const NEWEST_TURNS = 20;
/** How many turns each earlier page is, which the user asks for with "Show earlier messages". */
export const OLDER_TURNS = 100;

const CHAT_PAGE = "chat-page";
/** The kept reads of one chat, each keyed by the chat after its first word (`use-tasks.ts`,
 * `AtlasAsks.tsx`). */
const CHAT_READS: readonly unknown[] = [CHAT_PAGE, "durable-tasks", "answered-questions"];
/** How many chats' pages the window keeps, newest first: the chats the user opened, or Atlas read
 * ahead, last. Older ones let go, here and in the page copy, so memory and the next launch don't
 * grow with every chat ever opened. */
export const KEPT_CHAT_PAGES = 20;

/** The chat's page's key, typed with what it holds. */
const chatPageKey = (sessionId: string) =>
  queryOptions<SessionHistoryResult>({ queryKey: [CHAT_PAGE, sessionId] }).queryKey;

/** A chat's newest page, read from the engine and kept. */
export const chatPageQuery = (engine: EngineClient, sessionId: string) =>
  queryOptions({
    queryKey: chatPageKey(sessionId),
    queryFn: () =>
      engine.request("session.history", {
        session_id: sessionId,
        turns: NEWEST_TURNS,
        before: null,
      }),
    ...kept,
  });

/** The chat store's hold on each chat's kept newest page. */
export interface ChatCopies {
  /** The page the window holds for the chat, from this window or the page copy; else undefined. */
  read(sessionId: string): SessionHistoryResult | undefined;
  /** The chat's newest page as the engine just answered it. */
  write(sessionId: string, page: SessionHistoryResult): void;
  /** Lets a chat that is gone go, here and in the page copy: its page, its tasks and its answered
   * questions. */
  drop(sessionId: string): void;
}

export function chatCopies(queries: QueryClient): ChatCopies {
  // A page written straight into the cache keeps as one read by chatPageQuery does.
  queries.setQueryDefaults([CHAT_PAGE], kept);
  const cache = queries.getQueryCache();
  // Each page that arrives, read, written or restored from the page copy, lets the oldest go past
  // KEPT_CHAT_PAGES; a page a screen is showing stays.
  cache.subscribe((event) => {
    if (event.type !== "added" && !(event.type === "updated" && event.action.type === "success"))
      return;
    // The event types its query loosely (`any`); the cache hands back that same query, typed.
    if (cache.get(event.query.queryHash)?.queryKey[0] !== CHAT_PAGE) return;
    // A page still being read has no data yet: it is the newest, never the one to let go.
    const pages = cache
      .findAll({ queryKey: [CHAT_PAGE] })
      .filter((page) => page.state.dataUpdatedAt > 0)
      .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt);
    for (const old of pages.slice(KEPT_CHAT_PAGES)) {
      if (old.getObserversCount() === 0) cache.remove(old);
    }
  });
  return {
    read: (sessionId) => queries.getQueryData(chatPageKey(sessionId)),
    write: (sessionId, page) => queries.setQueryData(chatPageKey(sessionId), page),
    // Live 2026-11-27 (ESO-583) a deleted chat's tasks and answered questions, kept since ESO-484,
    // stayed in the copy for its week.
    drop: (sessionId) =>
      queries.removeQueries({
        predicate: ({ queryKey: [kind, owner] }) =>
          owner === sessionId && CHAT_READS.includes(kind),
      }),
  };
}

// A chat's newest page as a kept read, so the page copy holds it
// (docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md).
import { type QueryClient, queryOptions } from "@tanstack/react-query";
import type { SessionHistoryResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { kept } from "./page-copy";

/** How many of the user's messages, with the replies after them, a chat's newest page is. */
export const NEWEST_TURNS = 20;
/** How many turns each earlier page is, which the user asks for with "Show earlier messages". */
export const OLDER_TURNS = 100;

const CHAT_PAGE = "chat-page";
export const ANSWERED_QUESTIONS = "answered-questions";
/** The kept reads of one chat, each keyed by the chat after its first word. */
const CHAT_READS: readonly unknown[] = [CHAT_PAGE, "durable-tasks", ANSWERED_QUESTIONS];
/**
 * How many chats' pages the window keeps, newest first; older ones let go, here and in the page
 * copy.
 */
export const KEPT_CHAT_PAGES = 20;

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
  queries.setQueryDefaults([CHAT_PAGE], kept);
  const cache = queries.getQueryCache();
  cache.subscribe((event) => {
    if (event.type !== "added" && !(event.type === "updated" && event.action.type === "success"))
      return;
    // TanStack types the event's query loosely; the cache hands back that same query, typed.
    if (cache.get(event.query.queryHash)?.queryKey[0] !== CHAT_PAGE) return;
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
    drop: (sessionId) =>
      queries.removeQueries({
        predicate: ({ queryKey: [kind, owner] }) =>
          owner === sessionId && CHAT_READS.includes(kind),
      }),
  };
}

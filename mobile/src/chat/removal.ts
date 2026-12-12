import type { QueryClient } from "@tanstack/react-query";
import {
  RPC_ERROR_CODES,
  type SessionListResult,
  type SessionSearchResult,
} from "../../../desktop/src/contract/generated";
import type { namespace } from "../cache";
import { EngineError } from "../engine";
import { snapshot } from "../sync/pages";

export function sessionMissing(error: unknown) {
  return (
    error instanceof EngineError &&
    error.code === RPC_ERROR_CODES.SESSION_NOT_FOUND
  );
}

export function forgetChat(
  queries: QueryClient,
  cache: ReturnType<typeof namespace>,
  id: string,
) {
  queries.removeQueries({ queryKey: ["chats", id] });
  const keep = (chat: { id: string }) => chat.id !== id;
  queries.setQueriesData<
    SessionListResult["sessions"] | SessionSearchResult["sessions"]
  >({ queryKey: ["chats", "list"] }, (rows) =>
    rows?.some((row) => row.id === id) ? rows.filter(keep) : undefined,
  );
  queries.setQueryData<SessionListResult>(["chats", "home"], (home) =>
    home?.sessions.some((row) => row.id === id)
      ? { sessions: home.sessions.filter(keep) }
      : undefined,
  );
  cache.set("chat.draft." + id, null);
  cache.set("pages.v2", snapshot(queries));
  cache.set("pages.v1", null);
}

// The user's chat sessions for the rail and ⌘K, most recently active first, as the engine lists
// them.
import { hashKey, type QueryClient, queryOptions } from "@tanstack/react-query";
import { answerOf } from "../api";
import { atom, onMount, type ReadableAtom } from "nanostores";
import type {
  SessionListEntry,
  SessionSearchHit,
  SessionSetAreaParams,
} from "../../contract/generated";
import { type EngineClient, reason } from "../api";
import { keepNow, kept } from "../api/page-copy";
import { updater } from "./updater";

export interface SessionListState {
  /** Empty until the engine first answers; a session joins once its first message is stored. */
  sessions: SessionListEntry[];
  /** The engine has answered for the list at least once, or the page copy had it. */
  loaded: boolean;
  /** What the user is searching for; blank when they aren't. */
  query: string;
  /** The sessions the search for `query` found, best match first; null until it answers, or not
   * searching. */
  found: SessionSearchHit[] | null;
  /** Why the user's last change to a session didn't happen, in words for them; else null. */
  problem: string | null;
}

export interface SessionList {
  readonly $sessions: ReadableAtom<SessionListState>;
  /** Ask the engine for the list again, e.g. after a message changed which session is newest. */
  refresh(): void;
  /** Give a session the user's own title, which no automatic title replaces. */
  rename(sessionId: string, title: string): void;
  /** File a session under a work area, or clear its area back to none. */
  setArea(sessionId: string, area: SessionSetAreaParams["area"]): void;
  /** Find the sessions holding the user's words; a blank query goes back to the list. */
  search(query: string): void;
  /** Delete a session with its messages; resolves whether it is gone. */
  remove(sessionId: string): Promise<boolean>;
}

const AREA_QUERIES = [
  ["documents"],
  ["published-files", "all"],
  ["executions"],
  ["trail"],
  ["approval-list"],
] as const;

/** The list as the page copy keeps it: the one this window last showed. */
export const chatListQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["chat-list"],
    queryFn: async () => (await engine.request("session.list", {})).sessions,
    ...kept,
  });

/**
 * The session list over one engine connection: fetched whenever the connection opens, and while
 * observed it takes every `session.title` the engine sends. A deleted session is let go
 * (`forget`) as it leaves the list.
 */
export function createSessionList(
  engine: EngineClient,
  {
    forget,
    queries = null,
  }: { forget?: (sessionId: string) => void; queries?: QueryClient | null } = {},
): SessionList {
  const $sessions = atom<SessionListState>({
    sessions: [],
    loaded: false,
    query: "",
    found: null,
    problem: null,
  });
  let searches = 0;

  const copied = chatListQuery(engine);
  queries?.setQueryDefaults(copied.queryKey, { meta: kept.meta, gcTime: kept.gcTime });
  const set = updater($sessions);
  const update: typeof set = (next) => {
    const before = $sessions.get().sessions;
    set(next);
    const { sessions, loaded } = $sessions.get();
    if (loaded && sessions !== before) queries?.setQueryData(copied.queryKey, sessions);
  };
  const openWithCopy = () => {
    const sessions = queries?.getQueryData(copied.queryKey);
    if (sessions && !$sessions.get().loaded) set(() => ({ sessions, loaded: true }));
  };

  const change = (sessionId: string, edit: <T extends SessionListEntry>(entry: T) => T | null) =>
    update(({ sessions, found }) => {
      const apply = <T extends SessionListEntry>(entries: T[]) =>
        entries.flatMap((entry) => (entry.id === sessionId ? (edit(entry) ?? []) : [entry]));
      return { sessions: apply(sessions), found: found && apply(found) };
    });

  const reading = new Set<Map<string, string>>();

  const retitle = (sessionId: string, title: string) => {
    for (const landed of reading) landed.set(sessionId, title);
    change(sessionId, (entry) => ({ ...entry, title }));
  };

  const refresh = () => {
    const landed = new Map<string, string>();
    reading.add(landed);
    engine
      .request("session.list", {})
      .then(
        ({ sessions }) =>
          update(() => ({
            sessions: sessions.map((entry) => {
              const title = landed.get(entry.id);
              return title === undefined ? entry : { ...entry, title };
            }),
            loaded: true,
          })),
        () => undefined,
      )
      .finally(() => reading.delete(landed));
  };

  onMount($sessions, () => {
    openWithCopy();
    if (engine.state === "open") refresh();
    const stopCopy =
      queries?.getQueryCache().subscribe((event) => {
        if (event.query.queryHash === hashKey(copied.queryKey)) openWithCopy();
      }) ?? (() => undefined);
    const stopState = engine.onState((state) => {
      if (state === "open") refresh();
    });
    const stopTitles = engine.on("session.title", (event) =>
      retitle(event.session_id, event.payload.title),
    );
    const stopPages = engine.onProfileEvent("pages.changed", ({ payload: { pages } }) => {
      if (pages.includes("chats")) refresh();
    });
    return () => {
      stopCopy();
      stopState();
      stopTitles();
      stopPages();
    };
  });

  return {
    $sessions,
    refresh,
    rename(sessionId, title) {
      update(() => ({ problem: null }));
      engine
        .once("session.rename", { session_id: sessionId, title })
        .then(answerOf)
        .then(
          (renamed) => {
            retitle(sessionId, renamed.title);
            keepNow(copied.queryKey);
          },
          (error: unknown) =>
            update(() => ({ problem: `Atlas couldn't rename this session. ${reason(error)}` })),
        );
    },
    setArea(sessionId, area) {
      update(() => ({ problem: null }));
      engine
        .once("session.set_area", { session_id: sessionId, area })
        .then(answerOf)
        .then(
          (saved) => {
            change(sessionId, (entry) => ({ ...entry, area: saved.area }));
            keepNow(copied.queryKey);
            for (const queryKey of AREA_QUERIES) void queries?.invalidateQueries({ queryKey });
          },
          (error: unknown) =>
            update(() => ({ problem: `Atlas couldn't move this chat. ${reason(error)}` })),
        );
    },
    search(query) {
      const mine = ++searches;
      update(() => ({ query, found: null }));
      if (!query.trim()) return;
      engine.request("session.search", { query }).then(
        ({ sessions }) => {
          if (mine === searches) update(() => ({ found: sessions }));
        },
        () => undefined,
      );
    },
    async remove(sessionId) {
      update(() => ({ problem: null }));
      try {
        await engine.once("session.delete", { session_id: sessionId });
      } catch (error) {
        update(() => ({ problem: `Atlas couldn't delete this session. ${reason(error)}` }));
        return false;
      }
      forget?.(sessionId);
      change(sessionId, () => null);
      keepNow(copied.queryKey);
      refresh();
      return true;
    },
  };
}

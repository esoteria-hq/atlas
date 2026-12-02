// The rep's chat sessions for the rail and ⌘K, most recently active first, as the engine lists
// them: their titles as the engine gives them, and the rep's renames, searches and deletes.
// The list last shown is in the page copy, so the next window's rail opens with it at once, read
// again as Atlas answers.
import { hashKey, type QueryClient, queryOptions } from "@tanstack/react-query";
import { answerOf } from "../api";
import { atom, onMount, type ReadableAtom } from "nanostores";
import type { SessionListEntry, SessionSearchHit } from "../../contract/generated";
import { type EngineClient, reason } from "../api";
import { keepNow, kept } from "../api/page-copy";
import { updater } from "./updater";

export interface SessionListState {
  /** Empty until the engine first answers; a session joins once its first message is stored. */
  sessions: SessionListEntry[];
  /** The engine has answered for the list at least once, or the page copy had it (R117: no empty
   * list drawn before). */
  loaded: boolean;
  /** What the rep is searching for; blank when they aren't. */
  query: string;
  /** The sessions the search for `query` found, best match first; null until it answers, or not
   * searching. */
  found: SessionSearchHit[] | null;
  /** Why the rep's last change to a session didn't happen, in words for the rep; else null. */
  problem: string | null;
}

export interface SessionList {
  readonly $sessions: ReadableAtom<SessionListState>;
  /** Ask the engine for the list again, e.g. after a message changed which session is newest. */
  refresh(): void;
  /** Give a session the rep's own title, which no automatic title replaces. */
  rename(sessionId: string, title: string): void;
  /** Find the sessions holding the rep's words; a blank query goes back to the list. */
  search(query: string): void;
  /** Delete a session with its messages; resolves whether it is gone. */
  remove(sessionId: string): Promise<boolean>;
}

/** The list as the page copy keeps it: the one this window last showed, renames and deletes
 * included. Nothing reads it through a page; the store writes it and opens with it. */
export const chatListQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["chat-list"],
    queryFn: async () => (await engine.request("session.list", {})).sessions,
    ...kept,
  });

/**
 * The session list over one engine connection: it fetches whenever the connection opens and,
 * while observed, takes every `session.title` the engine sends. A deleted session is let go
 * (`forget`) as it leaves the list, before the window draws again. With the window's reads
 * (`queries`), the list is kept in the page copy and opens from it until the engine answers.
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
  /** Bumped by every search, so an answer to an older one is dropped. */
  let searches = 0;

  const copied = chatListQuery(engine);
  queries?.setQueryDefaults(copied.queryKey, { meta: kept.meta, gcTime: kept.gcTime });
  const set = updater($sessions);
  // The list shown, as it changes, is what the next window opens with.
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

  /** Change one session wherever it shows: the list and the matches. */
  const change = (sessionId: string, edit: <T extends SessionListEntry>(entry: T) => T | null) =>
    update(({ sessions, found }) => {
      const apply = <T extends SessionListEntry>(entries: T[]) =>
        entries.flatMap((entry) => (entry.id === sessionId ? (edit(entry) ?? []) : [entry]));
      return { sessions: apply(sessions), found: found && apply(found) };
    });

  /** The names that landed while each read of the list was on its way: that read left before
   * them, so its answer takes them (a name shown never goes back to the one before it). */
  const reading = new Set<Map<string, string>>();

  const retitle = (sessionId: string, title: string) => {
    for (const landed of reading) landed.set(sessionId, title);
    change(sessionId, (entry) => ({ ...entry, title }));
  };

  const refresh = () => {
    const landed = new Map<string, string>();
    reading.add(landed);
    // A refresh that fails keeps the last list; the next one, at the latest on reconnect, retries.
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
    // A copy restored after the window drew (a slow shelf) still opens the list.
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
    // The engine follows the chat list (pages.changed "chats"): a chat Atlas wrote in by itself,
    // a Comeback's among them, moves up though no mark the rail reads changed.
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
    search(query) {
      const mine = ++searches;
      // Matches for older words never show under new ones: none until this search answers.
      update(() => ({ query, found: null }));
      if (!query.trim()) return;
      engine.request("session.search", { query }).then(
        ({ sessions }) => {
          if (mine === searches) update(() => ({ found: sessions }));
        },
        // Not connected, or the engine refused it: the next keystroke searches again.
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
      // Let go in the same step as the list changes: a window drawing the open chat in between
      // reads its tasks again, into the page copy (ESO-583).
      forget?.(sessionId);
      change(sessionId, () => null);
      // The shorter list goes to the copy now, not a second on: a window closed straight after
      // opens on it. Live 2026-11-27 (ESO-583) the list was taken out of the copy here and the
      // shorter one written a second later, so a window closed between opened on grey bars.
      keepNow(copied.queryKey);
      refresh();
      return true;
    },
  };
}

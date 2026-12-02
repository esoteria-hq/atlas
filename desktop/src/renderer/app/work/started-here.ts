// What the user started from an area page (FIX-SPEC-AREAS 4.1 and 9, A; RULINGS-AREAS S-3, S-4):
// one record a start, made from the area's box or its start tiles, kept with the page copy (one
// sign-in's, api/page-copy.ts), newest first. An area keeps its newest 200, with no time limit, so a
// sheet or a piece made here weeks ago still finds its way to `Lists` or `Made` (S-4). A chat's id
// arrives only once the engine opens it, so a record is written at the press and its chat is filled
// in when the chat opens (`followChat`). The board (app/work/board/) reads these records: a running
// tile while the chat's tasks work (`jobWorks`), and the chat ids that place a published file on this
// area. With areas ask 1 (V29) the engine's own `area` on tasks and chats replaces this local rule.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import { after } from "../../lib/timers";
import { AREAS, type AreaId } from "./areas";

/** The most records an area keeps (S-4); the oldest go first. */
export const MOST_STARTED = 200;

export interface StartedHere {
  /** The window's own id for this start, made at the press. */
  id: string;
  area: AreaId;
  /** The starter pressed or chosen as the box's start key; null for `Anything`. */
  starterId: string | null;
  /** Everything said to Atlas at the start, as sent. */
  words: string;
  /** The chat it started; null until the engine opens it. */
  session: string | null;
  /** When it was started, in ms. */
  at: number;
}

/** Every area's records, newest first. */
export type StartedHereSet = Readonly<Partial<Record<AreaId, readonly StartedHere[]>>>;

export const STARTED_HERE_KEY = ["started-here"] as const;

/** The records, read from the window's own copy: nothing is asked of the engine. */
export const startedHereQuery = () =>
  queryOptions({
    queryKey: STARTED_HERE_KEY,
    queryFn: ({ client }): StartedHereSet =>
      client.getQueryData<StartedHereSet>(STARTED_HERE_KEY) ?? {},
    ...kept,
    staleTime: Infinity,
  });

/** The set with `record` added first in its area, the area held to its newest `MOST_STARTED`. */
export function withStarted(set: StartedHereSet, record: StartedHere): StartedHereSet {
  const were = set[record.area] ?? [];
  const kept = [record, ...were.filter((one) => one.id !== record.id)]
    .sort((a, b) => b.at - a.at)
    .slice(0, MOST_STARTED);
  return { ...set, [record.area]: kept };
}

/** The set with the record `id` given its chat; unchanged (the same object) when there is no such
 * record or it already has that chat. */
export function withSession(set: StartedHereSet, id: string, session: string): StartedHereSet {
  for (const { id: area } of AREAS) {
    const records = set[area] ?? [];
    const at = records.findIndex((one) => one.id === id);
    if (at < 0) continue;
    if (records[at]?.session === session) return set;
    const next = records.map((one, i) => (i === at ? { ...one, session } : one));
    return { ...set, [area]: next };
  }
  return set;
}

let made = 0;
const newId = (now: number) => `started-${now.toString(36)}-${(made++).toString(36)}`;

const write = (queries: QueryClient, edit: (set: StartedHereSet) => StartedHereSet) => {
  const was = queries.getQueryData<StartedHereSet>(STARTED_HERE_KEY) ?? {};
  const next = edit(was);
  if (next !== was) queries.setQueryData(STARTED_HERE_KEY, next);
};

/** Records a start made on `area`'s page; returns the record's id, for `noteSession`. */
export function noteStarted(
  queries: QueryClient,
  start: { area: AreaId; starterId: string | null; words: string; session?: string | null },
  now: number = Date.now(),
): string {
  const id = newId(now);
  write(queries, (set) =>
    withStarted(set, {
      id,
      area: start.area,
      starterId: start.starterId,
      words: start.words,
      session: start.session ?? null,
      at: now,
    }),
  );
  return id;
}

/** Gives the record `id` the chat it started. */
export function noteSession(queries: QueryClient, id: string, session: string): void {
  write(queries, (set) => withSession(set, id, session));
}

/** A chat store as following needs it: its open chat's id, which a fresh start sets once the
 * engine opens the chat. */
export interface ChatToFollow {
  $chat: {
    get(): { sessionId: string | null };
    subscribe(listener: (state: { sessionId: string | null }) => void): () => void;
  };
}

/** How long a start's chat is waited for before the record is left without one. */
export const FOLLOW_MS = 60_000;

/** Fills the record `id` with the chat `chat` opens next, then stops following. A chat already open
 * when following starts is not the new one (a start always opens a fresh chat). */
export function followChat(
  queries: QueryClient,
  chat: ChatToFollow,
  id: string,
  waitMs: number = FOLLOW_MS,
): () => void {
  const before = chat.$chat.get().sessionId;
  let stop: (() => void) | null = null;
  const cancelWait = after(waitMs, () => stop?.());
  const unsubscribe = chat.$chat.subscribe(({ sessionId }) => {
    if (!sessionId || sessionId === before) return;
    noteSession(queries, id, sessionId);
    stop?.();
  });
  stop = () => {
    cancelWait();
    unsubscribe();
    stop = null;
  };
  return () => stop?.();
}

/** `area`'s records, newest first. */
export function useStartedHere(area: AreaId): readonly StartedHere[] {
  return useQuery(startedHereQuery()).data?.[area] ?? [];
}

/** The chats started on `area`'s page, for placing what they made. */
export function startedChats(records: readonly StartedHere[]): ReadonlySet<string> {
  return new Set(records.flatMap((one) => (one.session ? [one.session] : [])));
}

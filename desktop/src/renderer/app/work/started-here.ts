// What the user started from an area page, kept with the page copy, newest first.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import { after } from "../../lib/timers";
import { AREAS, type AreaId } from "./areas";

/** The most records an area keeps; the oldest go first. */
export const MOST_STARTED = 200;

export interface StartedHere {
  id: string;
  area: AreaId;
  /** The starter pressed or chosen as the box's start key; null for `Anything`. */
  starterId: string | null;
  words: string;
  /** The chat it started; null until the engine opens it. */
  session: string | null;
  /** When it was started, in ms. */
  at: number;
}

export type StartedHereSet = Readonly<Partial<Record<AreaId, readonly StartedHere[]>>>;

export const STARTED_HERE_KEY = ["started-here"] as const;

export const startedHereQuery = () =>
  queryOptions({
    queryKey: STARTED_HERE_KEY,
    queryFn: ({ client }): StartedHereSet =>
      client.getQueryData<StartedHereSet>(STARTED_HERE_KEY) ?? {},
    ...kept,
    staleTime: Infinity,
  });

export function withStarted(set: StartedHereSet, record: StartedHere): StartedHereSet {
  const were = set[record.area] ?? [];
  const kept = [record, ...were.filter((one) => one.id !== record.id)]
    .sort((a, b) => b.at - a.at)
    .slice(0, MOST_STARTED);
  return { ...set, [record.area]: kept };
}

/** Record `id` given its chat; the same object when there is no such record or it has that chat. */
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

export function noteSession(queries: QueryClient, id: string, session: string): void {
  write(queries, (set) => withSession(set, id, session));
}

export interface ChatToFollow {
  $chat: {
    get(): { sessionId: string | null };
    subscribe(listener: (state: { sessionId: string | null }) => void): () => void;
  };
}

/** How long a start's chat is waited for before the record is left without one. */
export const FOLLOW_MS = 60_000;

/** Fills record `id` with the chat `chat` opens next; a chat open already isn't it. */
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

export function useStartedHere(area: AreaId): readonly StartedHere[] {
  return useQuery(startedHereQuery()).data?.[area] ?? [];
}

export function startedChats(records: readonly StartedHere[]): ReadonlySet<string> {
  return new Set(records.flatMap((one) => (one.session ? [one.session] : [])));
}

// Which starters are new, from the ids this profile has seen listed, kept with the page copy.
import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { kept } from "../../api/page-copy";

/** A set first written this recently is too young to call anything new. */
export const YOUNG_SET_MS = 60_000;
/** A starter stays new this long after it was first listed. */
export const NEW_FOR_MS = 14 * 24 * 60 * 60 * 1000;

export interface SeenStarters {
  /** When the set was first written, in ms. */
  firstAt: number;
  /** Every starter id ever listed, with when it was first listed. */
  seen: Readonly<Record<string, number>>;
  fresh: Readonly<Record<string, number>>;
  opened: readonly string[];
}

/** The set after `ids` were listed at `now`; unchanged (the same object) when none is unseen. */
export function noteListed(
  set: SeenStarters | null,
  ids: readonly string[],
  now: number,
): SeenStarters {
  if (!set) {
    return {
      firstAt: now,
      seen: Object.fromEntries(ids.map((id) => [id, now])),
      fresh: {},
      opened: [],
    };
  }
  const unseen = ids.filter((id) => !(id in set.seen));
  if (!unseen.length) return set;
  const old = now - set.firstAt > YOUNG_SET_MS;
  return {
    ...set,
    seen: { ...set.seen, ...Object.fromEntries(unseen.map((id) => [id, now])) },
    fresh: old ? { ...set.fresh, ...Object.fromEntries(unseen.map((id) => [id, now])) } : set.fresh,
  };
}

/** `addedAt`, the engine's date when it serves one (ms), replaces the first listing. */
export function isNewStarter(
  set: SeenStarters | null,
  id: string,
  now: number,
  addedAt?: number | null,
): boolean {
  if (set?.opened.includes(id)) return false;
  const since = addedAt ?? set?.fresh[id];
  return since !== undefined && now - since < NEW_FOR_MS;
}

export function markOpened(set: SeenStarters | null, id: string): SeenStarters | null {
  if (!set || set.opened.includes(id)) return set;
  return { ...set, opened: [...set.opened, id] };
}

/** New ones first, the rest in the order given. */
export function newFirst<T extends { id: string }>(
  starters: readonly T[],
  isNew: (id: string) => boolean,
): T[] {
  return [...starters.filter((one) => isNew(one.id)), ...starters.filter((one) => !isNew(one.id))];
}

export const SEEN_STARTERS_KEY = ["starters-seen"] as const;

export const seenStartersQuery = () =>
  queryOptions({
    queryKey: SEEN_STARTERS_KEY,
    queryFn: ({ client }): SeenStarters | null =>
      client.getQueryData<SeenStarters | null>(SEEN_STARTERS_KEY) ?? null,
    ...kept,
    staleTime: Infinity,
  });

const write = (queries: QueryClient, edit: (set: SeenStarters | null) => SeenStarters | null) => {
  const was = queries.getQueryData<SeenStarters | null>(SEEN_STARTERS_KEY) ?? null;
  const next = edit(was);
  if (next !== was) queries.setQueryData(SEEN_STARTERS_KEY, next);
};

/** Which of the starters listed now are new; listing them records them. */
export function useStarterNew(
  ids: readonly string[],
  visitStartedAt: number,
): { isNew: (id: string) => boolean; opened: (id: string) => void } {
  const queries = useQueryClient();
  const read = useQuery(seenStartersQuery());
  const set = read.data ?? null;
  const listed = ids.join("\n");
  useEffect(() => {
    if (!read.isFetched) return;
    write(queries, (was) => noteListed(was, listed ? listed.split("\n") : [], Date.now()));
  }, [queries, listed, read.isFetched]);
  return {
    isNew: (id) => isNewStarter(set, id, visitStartedAt),
    opened: (id) => write(queries, (was) => markOpened(was, id)),
  };
}

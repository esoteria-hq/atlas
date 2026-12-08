// What was made from Make's box, kept with the page copy so a piece's versions come back with the
// window.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept, keepNow } from "../../api/page-copy";
import type { Ratio } from "./kinds";

export interface MadeHere {
  id: string;
  session: string | null;
  kind: string;
  ratio: Ratio;
  words: string;
  files: readonly string[];
  startedAt: number;
  failed?: string;
}

export const MADE_HERE_KEY = ["made-here"] as const;
const KEEP_MOST = 200;

export const madeHereQuery = () =>
  queryOptions({
    queryKey: MADE_HERE_KEY,
    queryFn: ({ client }): MadeHere[] => client.getQueryData<MadeHere[]>(MADE_HERE_KEY) ?? [],
    ...kept,
    staleTime: Infinity,
  });

export function useMadeHere(): readonly MadeHere[] {
  return useQuery(madeHereQuery()).data ?? [];
}

const change = (queries: QueryClient, edit: (all: MadeHere[]) => MadeHere[]) =>
  queries.setQueryData<MadeHere[]>(MADE_HERE_KEY, (all = []) => edit(all).slice(0, KEEP_MOST));

/** Records `made`, or, already recorded under its id, takes it up again: the same make sent again
 * keeps its place and chat and is no longer failed. */
export const recordOrResume = (queries: QueryClient, made: MadeHere) =>
  change(queries, (all) =>
    all.some((one) => one.id === made.id)
      ? all.map((one) => (one.id === made.id ? { ...one, failed: undefined } : one))
      : [made, ...all],
  );

export const placeSession = (queries: QueryClient, id: string, session: string) =>
  change(queries, (all) => all.map((one) => (one.id === id ? { ...one, session } : one)));

export const markFailed = (queries: QueryClient, id: string, why: string) =>
  change(queries, (all) => all.map((one) => (one.id === id ? { ...one, failed: why } : one)));

export function replaceMade(queries: QueryClient, previous: string, made: MadeHere) {
  change(queries, (all) => [
    made,
    ...all.filter((one) => one.id !== previous && one.id !== made.id),
  ]);
  keepNow(MADE_HERE_KEY);
}

export function dismissMade(queries: QueryClient, id: string) {
  change(queries, (all) => all.filter((one) => one.id !== id));
  keepNow(MADE_HERE_KEY);
}

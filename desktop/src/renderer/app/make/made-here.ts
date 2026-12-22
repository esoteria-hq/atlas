// What was made from Make's box, kept with the page copy so a piece's versions come back with the
// window.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import type { Shape } from "./kinds";
import type { Maker } from "./makers";

export interface MadeHere {
  id: string;
  session: string | null;
  kind: string;
  ratio: Shape;
  /** Who was to make it; one kept from before there was a choice has none. */
  maker?: Maker;
  words: string;
  files: readonly string[];
  startedAt: number;
  failed?: string;
  /** The chat's job that ended with nothing, when this was asked again: it says nothing of now. */
  past?: string;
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
      ? all.map((one) => {
          if (one.id !== made.id) return one;
          const { failed: _failed, ...rest } = one;
          return rest;
        })
      : [made, ...all],
  );

/** The make goes again in its own chat, from now. */
export const makeAgain = (queries: QueryClient, id: string, past: string | undefined) =>
  change(queries, (all) =>
    all.map((one) => {
      if (one.id !== id) return one;
      const { failed: _failed, past: _past, ...rest } = one;
      return { ...rest, startedAt: Date.now(), ...(past && { past }) };
    }),
  );

export const placeSession = (queries: QueryClient, id: string, session: string) =>
  change(queries, (all) => all.map((one) => (one.id === id ? { ...one, session } : one)));

export const markFailed = (queries: QueryClient, id: string, why: string) =>
  change(queries, (all) => all.map((one) => (one.id === id ? { ...one, failed: why } : one)));

export const forgetMade = (queries: QueryClient, ids: ReadonlySet<string>) =>
  change(queries, (all) => all.filter((one) => !ids.has(one.id)));

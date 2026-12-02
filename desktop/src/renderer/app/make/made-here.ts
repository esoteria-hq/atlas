// What was made from Make's box (FIX-SPEC-R6 S11, S12): each make's chat, kind, ratio, words and
// reference files, kept with the page copy, which belongs to one sign-in (api/page-copy.ts), so a
// piece's versions and what was asked for come back with the window. It is lost on a second
// device; the engine's lineage (engine ask 5c, needs Vivek: V31) replaces it.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import type { Ratio } from "./kinds";

export interface MadeHere {
  /** This make's own id, given the moment it starts. */
  id: string;
  /** Its chat, once the engine has made it; null until then. */
  session: string | null;
  kind: string;
  ratio: Ratio;
  words: string;
  /** The reference pictures' names. */
  files: readonly string[];
  startedAt: number;
  /** The make never reached Atlas: why, in Atlas's words. */
  failed?: string;
}

export const MADE_HERE_KEY = ["made-here"] as const;
/** The newest this many are kept. */
const KEEP_MOST = 200;

/** The record, read from the window's own copy: nothing is asked of the engine. */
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

export const recordMade = (queries: QueryClient, made: MadeHere) =>
  change(queries, (all) => [made, ...all.filter((one) => one.id !== made.id)]);

export const placeSession = (queries: QueryClient, id: string, session: string) =>
  change(queries, (all) => all.map((one) => (one.id === id ? { ...one, session } : one)));

export const markFailed = (queries: QueryClient, id: string, why: string) =>
  change(queries, (all) => all.map((one) => (one.id === id ? { ...one, failed: why } : one)));

/** Lets go of makes that ended with nothing (S12: cleared when the user leaves the page). */
export const forgetMade = (queries: QueryClient, ids: ReadonlySet<string>) =>
  change(queries, (all) => all.filter((one) => !ids.has(one.id)));

// The routines the user added from an area's `Atlas noticed` (FIX-SPEC-AREAS A-R29): one record a
// press of `Add routine`, kept with the page copy (one sign-in's, api/page-copy.ts), newest first,
// the newest 200 an area. The record carries the suggestion's name and its `turnsOn` (the built-in
// routine Add switches back on), which is how the board's `Routines` shelf (Builder B) matches it to
// `routine.list`. Written at the press, before the engine answers: a press that fails leaves a
// record that matches no routine, and so draws nothing. Routines made elsewhere wait on V71. The
// shape is Builder B's proposal, confirmed at the foot of audit/RULINGS-AREAS.md.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import type { RoutineSuggestion } from "../../api/routines";
import type { AreaId } from "./areas";

/** The most records an area keeps; the oldest go first. */
export const MOST_ADDED = 200;

export interface AddedHere {
  /** The window's own id for this press. */
  id: string;
  area: AreaId;
  /** The suggestion's id (`routine.suggestions`). */
  suggestionId: string;
  /** The suggestion's name, as the routine it adds is named. */
  name: string;
  /** The built-in routine Add switches back on; null when it adds one of the user's own. */
  turnsOn: string | null;
  /** When `Add routine` was pressed, in ms. */
  at: number;
}

/** Every area's records, newest first. */
export type AddedHereSet = Readonly<Partial<Record<AreaId, readonly AddedHere[]>>>;

export const ADDED_HERE_KEY = ["added-here"] as const;

export const addedHereQuery = () =>
  queryOptions({
    queryKey: ADDED_HERE_KEY,
    queryFn: ({ client }): AddedHereSet => client.getQueryData<AddedHereSet>(ADDED_HERE_KEY) ?? {},
    ...kept,
    staleTime: Infinity,
  });

/** The set with `record` first in its area; a second press of the same suggestion replaces the
 * first, so a suggestion is recorded once. */
export function withAdded(set: AddedHereSet, record: AddedHere): AddedHereSet {
  const were = set[record.area] ?? [];
  const next = [record, ...were.filter((one) => one.suggestionId !== record.suggestionId)]
    .sort((a, b) => b.at - a.at)
    .slice(0, MOST_ADDED);
  return { ...set, [record.area]: next };
}

let made = 0;
const newId = (now: number) => `added-${now.toString(36)}-${(made++).toString(36)}`;

/** The record a press of `Add routine` on `suggestion`, on `area`'s page, writes. */
export function addedRecord(
  area: AreaId,
  suggestion: Pick<RoutineSuggestion, "id" | "name" | "turnsOn">,
  now: number = Date.now(),
): AddedHere {
  return {
    id: newId(now),
    area,
    suggestionId: suggestion.id,
    name: suggestion.name,
    turnsOn: suggestion.turnsOn ?? null,
    at: now,
  };
}

/** Records `record`, written once at the press of `Add routine`. */
export function noteAdded(queries: QueryClient, record: AddedHere): void {
  const was = queries.getQueryData<AddedHereSet>(ADDED_HERE_KEY) ?? {};
  queries.setQueryData(ADDED_HERE_KEY, withAdded(was, record));
}

/** `area`'s records, newest first. */
export function useAddedHere(area: AreaId): readonly AddedHere[] {
  return useQuery(addedHereQuery()).data?.[area] ?? [];
}

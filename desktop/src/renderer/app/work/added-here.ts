// Routines the user added from an area's `Atlas noticed`, newest first, kept with the page copy.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import type { RoutineSuggestion } from "../../api/routines";
import type { AreaId } from "./areas";

/** The most records an area keeps; the oldest go first. */
export const MOST_ADDED = 200;

export interface AddedHere {
  id: string;
  area: AreaId;
  suggestionId: string;
  name: string;
  /** The built-in routine Add switches back on; null when it adds one of the user's own. */
  turnsOn: string | null;
  /** When `Add routine` was pressed, in ms. */
  at: number;
}

export type AddedHereSet = Readonly<Partial<Record<AreaId, readonly AddedHere[]>>>;

export const ADDED_HERE_KEY = ["added-here"] as const;

export const addedHereQuery = () =>
  queryOptions({
    queryKey: ADDED_HERE_KEY,
    queryFn: ({ client }): AddedHereSet => client.getQueryData<AddedHereSet>(ADDED_HERE_KEY) ?? {},
    ...kept,
    staleTime: Infinity,
  });

/** The set with `record` first in its area; a second press of one suggestion replaces the first. */
export function withAdded(set: AddedHereSet, record: AddedHere): AddedHereSet {
  const were = set[record.area] ?? [];
  const next = [record, ...were.filter((one) => one.suggestionId !== record.suggestionId)]
    .sort((a, b) => b.at - a.at)
    .slice(0, MOST_ADDED);
  return { ...set, [record.area]: next };
}

let made = 0;
const newId = (now: number) => `added-${now.toString(36)}-${(made++).toString(36)}`;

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

export function noteAdded(queries: QueryClient, record: AddedHere): void {
  const was = queries.getQueryData<AddedHereSet>(ADDED_HERE_KEY) ?? {};
  queries.setQueryData(ADDED_HERE_KEY, withAdded(was, record));
}

export function useAddedHere(area: AreaId): readonly AddedHere[] {
  return useQuery(addedHereQuery()).data?.[area] ?? [];
}

// The starters the user pinned on an area page, up to four an area, kept with the page copy.
import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import type { AreaId } from "./areas";

export const MOST_PINS = 4;

export type StarterPins = Readonly<Partial<Record<AreaId, readonly string[]>>>;

export const STARTER_PINS_KEY = ["starter-pins"] as const;

export const starterPinsQuery = () =>
  queryOptions({
    queryKey: STARTER_PINS_KEY,
    queryFn: ({ client }): StarterPins => client.getQueryData<StarterPins>(STARTER_PINS_KEY) ?? {},
    ...kept,
    staleTime: Infinity,
  });

/** Pins or unpins `id` on `area`; the same object when a fifth pin is refused. */
export function togglePin(pins: StarterPins, area: AreaId, id: string): StarterPins {
  const mine = pins[area] ?? [];
  if (mine.includes(id)) return { ...pins, [area]: mine.filter((one) => one !== id) };
  if (mine.length >= MOST_PINS) return pins;
  return { ...pins, [area]: [...mine, id] };
}

const write = (queries: QueryClient, edit: (pins: StarterPins) => StarterPins): boolean => {
  const was = queries.getQueryData<StarterPins>(STARTER_PINS_KEY) ?? {};
  const next = edit(was);
  if (next === was) return false;
  queries.setQueryData(STARTER_PINS_KEY, next);
  return true;
};

/** `area`'s pins, and the toggle, which answers false when a fifth pin is refused. */
export function useStarterPins(area: AreaId): {
  pinned: readonly string[];
  toggle: (id: string) => boolean;
} {
  const queries = useQueryClient();
  const pinned = useQuery(starterPinsQuery()).data?.[area] ?? [];
  return { pinned, toggle: (id) => write(queries, (pins) => togglePin(pins, area, id)) };
}

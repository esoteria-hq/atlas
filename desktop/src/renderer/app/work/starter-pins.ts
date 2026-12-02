// The starters the user pinned on an area page (FIX-SPEC-AREAS A-R12, 4.3): up to four an area, in
// the order pinned, kept with the page copy (one sign-in's, api/page-copy.ts). Pinned starters lead
// `Start something`. A fifth pin is refused: nothing changes. With areas ask 2 (V30, `can.list`'s
// `pinned`) the engine keeps them, so they follow the user to a second device.
import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";
import type { AreaId } from "./areas";

/** The most starters an area keeps pinned. */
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

/** The pins with `id` pinned on `area`, or unpinned when it was; the same object when a fifth pin
 * is refused. */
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

/** `area`'s pins, and the way to pin or unpin one (false when a fifth pin is refused). */
export function useStarterPins(area: AreaId): {
  pinned: readonly string[];
  toggle: (id: string) => boolean;
} {
  const queries = useQueryClient();
  const pinned = useQuery(starterPinsQuery()).data?.[area] ?? [];
  return { pinned, toggle: (id) => write(queries, (pins) => togglePin(pins, area, id)) };
}

// An area's starts as the engine serves them (`can.list`): its rows, the ones the user pinned (four
// at most, in the order pinned), when each came to Atlas and when a chat was last started with it.
// Pins and what is new are the profile's, so they follow the user to any Mac. Until the engine
// answers, or where it can't, the table (`area-starters.ts`) stands in, with nothing pinned, new or
// used. A start is new for 14 days from the day it came to Atlas, until a chat is started with it.
import {
  type QueryClient,
  queryOptions,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { CanListResult, CanStart } from "../../../contract/generated";
import { kept } from "../../api/page-copy";
import { type AtlasSources, useSources } from "../../api/sources";
import { isIconName } from "../../components/icon";
import type { Area, AreaId, Starter } from "./areas";

/** The most starts an area keeps pinned; the engine refuses a fifth. */
export const MOST_PINS = 4;
/** A start stays new this long after it came to Atlas. */
export const NEW_FOR_MS = 14 * 24 * 60 * 60 * 1000;

export const AREA_STARTS_KEY = ["area-starts"] as const;

export interface AreaStarts {
  starters: readonly Starter[];
  /** In the order pinned. */
  pinned: readonly string[];
  /** When each came to Atlas, in ms, by id. */
  addedAt: ReadonlyMap<string, number>;
  /** When a chat was last started with each, in ms, by id; one never used is absent. */
  lastUsedAt: ReadonlyMap<string, number>;
}

const rowOf = (start: CanStart): Starter => ({
  id: start.id,
  skill: start.skill,
  title: start.title,
  say: start.say,
  whole: start.whole,
  kind: start.kind,
  acts: start.acts,
  ...(start.ends ? { ends: start.ends } : {}),
  ...(start.needs ? { needs: start.needs } : {}),
  ...(start.app ? { app: start.app } : {}),
  ...(start.mark && isIconName(start.mark) ? { mark: start.mark } : {}),
});

export function startsFrom({ starts }: CanListResult): AreaStarts {
  return {
    starters: starts.map(rowOf),
    pinned: starts.filter((one) => one.pinned).map((one) => one.id),
    addedAt: new Map(starts.map((one) => [one.id, one.added_at * 1000])),
    lastUsedAt: new Map(
      starts.flatMap((one) =>
        one.last_used_at === null ? [] : [[one.id, one.last_used_at * 1000]],
      ),
    ),
  };
}

const NONE: ReadonlyMap<string, number> = new Map();

/** The table's rows, while the engine's read hasn't answered. */
export const tableStarts = (area: Pick<Area, "starters">): AreaStarts => ({
  starters: area.starters,
  pinned: [],
  addedAt: NONE,
  lastUsedAt: NONE,
});

export function isNewStart(starts: AreaStarts, id: string, now: number): boolean {
  const added = starts.addedAt.get(id);
  return added !== undefined && !starts.lastUsedAt.has(id) && now - added < NEW_FOR_MS;
}

export const startsQuery = (sources: Pick<AtlasSources, "starts">, area: AreaId) =>
  queryOptions({
    queryKey: [...AREA_STARTS_KEY, area],
    queryFn: () => sources.starts(area),
    ...kept,
  });

/** `area`'s starts: the engine's once it answers, else the table's. */
export function useAreaStarts(area: Pick<Area, "id" | "starters">): AreaStarts {
  const read = useQuery({ ...startsQuery(useSources(), area.id), select: startsFrom });
  return read.data ?? tableStarts(area);
}

/** Each of `areas`' starts, from one read an area: an area's the engine's once it answers, else
 * the table's. */
export function useEveryAreaStarts(
  areas: readonly Pick<Area, "id">[],
): (area: Pick<Area, "id" | "starters">) => AreaStarts {
  const sources = useSources();
  const reads = useQueries({
    queries: areas.map((area) => ({ ...startsQuery(sources, area.id), select: startsFrom })),
  });
  return (area) => reads[areas.findIndex((one) => one.id === area.id)]?.data ?? tableStarts(area);
}

const pinned = (queries: QueryClient, area: AreaId): readonly string[] =>
  startsFrom(queries.getQueryData<CanListResult>([...AREA_STARTS_KEY, area]) ?? { starts: [] })
    .pinned;

/** Pins `id` on `area`, or unpins it: the engine's answer becomes the area's starts. A fifth pin
 * is never sent, and one the engine refuses changes nothing. */
export function usePinStart(area: AreaId): (id: string) => void {
  const queries = useQueryClient();
  const { pinStart } = useSources();
  return (id) => {
    const mine = pinned(queries, area);
    const pin = !mine.includes(id);
    if (pin && mine.length >= MOST_PINS) return;
    const key = [...AREA_STARTS_KEY, area];
    pinStart(area, id, pin).then(
      // A read still going was asked before the pin: its answer would undo it.
      async (answer) => {
        await queries.cancelQueries({ queryKey: key, exact: true });
        queries.setQueryData(key, answer);
      },
      () => {},
    );
  };
}

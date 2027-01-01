// The Results in Home's Today's output, and telling the engine which ones Home drew
// (`trail.shown`).
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import type { TrailListResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { useRepZone } from "./settings";
import { recordOf } from "./engine-trail";
import { dayStartIn } from "../lib/time";
import { followed } from "./followed-pages";
import { useReachNow } from "../store/reach";
import type { TrailEntry } from "./trail";

export const homeResultsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["trail", "home", "unseen-results"],
    queryFn: async () => {
      const records: TrailEntry[] = [];
      let before: string | null = null;
      do {
        const page: TrailListResult = await engine.request("trail.list", {
          before,
          unseen_results: true,
        });
        records.push(...page.records.map(recordOf));
        before = page.next;
      } while (before !== null);
      return records;
    },
    ...followed("trail"),
  });

export function useHomeResults() {
  const open = useReachNow() === "open";
  return useQuery({ ...homeResultsQuery(useEngine()), enabled: open });
}

/** Today's records on the user's clock (`zone`), seen or not, newest first, read only as far back
 * as the start of today, so Home's Today count never falls when the user reads one. */
export const todayRecordsQuery = (engine: EngineClient, zone: string | undefined) =>
  queryOptions({
    queryKey: ["trail", "home", "today", zone],
    queryFn: async () => {
      const start = dayStartIn(Date.now(), zone);
      const records: TrailEntry[] = [];
      let before: string | null = null;
      do {
        const page: TrailListResult = await engine.request("trail.list", { before });
        const mapped = page.records.map(recordOf);
        records.push(...mapped);
        const last = mapped.at(-1);
        before = last?.at && Date.parse(last.at) < start ? null : page.next;
      } while (before !== null);
      return records;
    },
    ...followed("trail"),
  });

export function useTodayRecords() {
  const open = useReachNow() === "open";
  return useQuery({ ...todayRecordsQuery(useEngine(), useRepZone()), enabled: open });
}

const MOST_SHOWN = 500;

/** Tells the engine, once per Result while Home stays open, which Results it drew. One the engine
 * didn't take is told again on the next draw. */
export function useResultsShown(ids: readonly string[]) {
  const engine = useEngine();
  const told = useRef(new Set<string>());
  useEffect(() => {
    const fresh = ids.filter((id) => !told.current.has(id));
    for (let at = 0; at < fresh.length; at += MOST_SHOWN) {
      const some = fresh.slice(at, at + MOST_SHOWN);
      for (const id of some) told.current.add(id);
      engine.once("trail.shown", { ids: some }).catch(() => {
        for (const id of some) told.current.delete(id);
      });
    }
  }, [engine, ids]);
}

// The Results in Home's Today's output: unseen work that went with no card, filtered before paging
// so ordinary Trail activity never hides them; and the ones Home drew, told to the engine
// (`trail.shown`), which is what starts a card Result's money research. Reading them starts none:
// Home reads them ahead and draws six until the user asks for the rest.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import type { TrailListResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { recordOf } from "./engine-trail";
import { followed } from "./followed-pages";
import type { TrailRecord } from "./trail";

export const homeResultsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["trail", "home", "unseen-results"],
    queryFn: async () => {
      const records: TrailRecord[] = [];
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
  return useQuery(homeResultsQuery(useEngine()));
}

/** R104: today's records, seen or not, newest first, read page by page only as far back as the
 * start of today: what Atlas produced today, so Home's Today count never falls when the user reads
 * one. Seen tells a row's weight only. */
export const todayRecordsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["trail", "home", "today"],
    queryFn: async () => {
      const start = new Date();
      start.setHours(0, 0, 0, 0);
      const records: TrailRecord[] = [];
      let before: string | null = null;
      do {
        const page: TrailListResult = await engine.request("trail.list", { before });
        const mapped = page.records.map(recordOf);
        records.push(...mapped);
        const last = mapped.at(-1);
        before = last?.at && Date.parse(last.at) < start.getTime() ? null : page.next;
      } while (before !== null);
      return records;
    },
    // Read again whenever the engine names the trail page changed, as Home's results are.
    ...followed("trail"),
  });

export function useTodayRecords() {
  return useQuery(todayRecordsQuery(useEngine()));
}

/** The most ids one `trail.shown` takes (`TrailShownParams`). */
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

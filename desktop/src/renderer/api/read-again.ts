// Reads the engine's events ask for again run one at a time: live 2026-11-11 a busy profile's
// financial.changed came 33-52 times in 15-30 s, each starting another read of Needs you's card
// list (2 s each under that load), and the engine's other reads went from 2 ms to seconds.
import type {
  InvalidateQueryFilters,
  Query,
  QueryClient,
  QueryFilters,
} from "@tanstack/react-query";
import { EngineError } from "../../shared/engine-client";

const nothing = async (): Promise<void> => undefined;

/** How long to wait before the next try of a read that failed `tries` times before: 1 s, 2 s,
 * 4 s and so on, never more than 30 s (R2: one retry with backoff for Needs you's two reads). */
export const retryDelay = (tries: number): number => Math.min(1000 * 2 ** tries, 30_000);

/** Whether Atlas never answered the request: it was never sent, its answer was lost with the
 * connection, or none came in time. An answer Atlas gave, a refusal included, has a code. */
export const unanswered = (error: unknown): boolean =>
  error instanceof EngineError && error.code === null;

/** A read Atlas never answered is asked again three times, 1 s, 2 s and 4 s apart, so a moment's
 * drop doesn't stand as the read's answer; past that it fails, so a stalled Atlas isn't asked over
 * and over. A failed read goes again when the window's socket opens (`useReachChanges`), the
 * window is shown again, or its page is opened again. Atlas's own answer is final. */
export const AGAIN_IF_UNANSWERED = {
  retry: (tries: number, error: unknown) => unanswered(error) && tries < 3,
  retryDelay,
} as const;

/** `read` wrapped so a call while it runs starts nothing: it asks for one more read once the
 * running one lands, however many calls come meanwhile. `ready` is waited on before each read
 * (a read already going, say), and calls while it waits are answered by the read that follows. */
export function oneReadAtATime(
  read: () => Promise<unknown>,
  ready: () => Promise<unknown> = nothing,
): () => void {
  let reading = false;
  let again = false;
  const start = (): void => {
    reading = true;
    void ready()
      .catch(nothing)
      .then(() => {
        again = false;
        return read();
      })
      .then(landed, landed);
  };
  const landed = (): void => {
    reading = false;
    if (again) start();
  };
  return () => {
    if (reading) again = true;
    else start();
  };
}

/** Whether `query` can be read again here: a page has asked for it with its read. A read the page
 * copy restored that no page has asked for yet has nothing to read it by and fails if read (the
 * Calendar opened on "Atlas can't reach your calendar" so, ESO-484); it is read as its page
 * opens, the copy shown meanwhile. */
export const readable = (query: Query): boolean => query.options.queryFn !== undefined;

/** `filters`, less the reads that can't be read again here (`readable`). */
export const readableOf = <F extends QueryFilters>(filters: F): F => ({
  ...filters,
  predicate: (query: Query) => readable(query) && (filters.predicate?.(query) ?? true),
});

/** Invalidates the queries `named` names: each that can be read here is read again as
 * `invalidateQueries` reads it, and each that can't (`readable`) is marked stale, so its page reads
 * it as it opens rather than taking what the copy restored as fresh. */
export function invalidateHere(
  queries: QueryClient,
  named: InvalidateQueryFilters,
  options?: { cancelRefetch?: boolean },
): Promise<void> {
  void queries.invalidateQueries({
    ...named,
    predicate: (query: Query) => !readable(query) && (named.predicate?.(query) ?? true),
    refetchType: "none",
  });
  return queries.invalidateQueries(readableOf(named), options);
}

/** Reads the queries `filters` names again, one read at a time: a read of them already going (the
 * page's own) lands first, since it may have begun before the change, then one more is read,
 * never cancelling a read to start another. A read restored from the copy and not asked for yet
 * is marked stale and left for its page (`invalidateHere`). */
export function readAgainOneAtATime(
  queries: QueryClient,
  named: InvalidateQueryFilters,
): () => void {
  const filters = readableOf(named);
  return oneReadAtATime(
    () => invalidateHere(queries, named, { cancelRefetch: false }),
    () => queries.refetchQueries({ ...filters, fetchStatus: "fetching" }, { cancelRefetch: false }),
  );
}

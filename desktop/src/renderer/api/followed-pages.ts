// The pages the engine follows (pages.changed), read again only when the engine names them
// (docs/adr/2026-11-10-the-engine-tells-the-desktop-what-changed.md).
import { useEffect } from "react";
import type { Query, QueryClient } from "@tanstack/react-query";
import type { ChangedPage } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { kept } from "./page-copy";
import { invalidateHere, readAgainOneAtATime } from "./read-again";

const following = new Set<ChangedPage>();
let disconnected = false;

/** Spread into a read of what `page` shows (or every page of a list, for a read that rests on
 * several), in place of `kept` and its timer: kept as `kept` is, read again `every` ms (or never,
 * or as often as `every` says of the query) like any read until the engine names each of its
 * pages on this connection (`followPages`), and from then on only when it names one again. */
export function followed<Q>(
  page: ChangedPage | readonly ChangedPage[],
  every: number | false | ((query: Q) => number | false) = false,
) {
  const pages: readonly ChangedPage[] = typeof page === "string" ? [page] : page;
  const told = () => pages.every((each) => following.has(each));
  return {
    ...kept,
    meta: { ...kept.meta, pages },
    staleTime: () => (disconnected || told() ? Infinity : kept.staleTime),
    refetchInterval: (query: Q) =>
      disconnected || told() ? false : typeof every === "function" ? every(query) : every,
  };
}

const pagesOf = (query: Query): readonly unknown[] => {
  const pages = query.meta?.pages;
  return Array.isArray(pages) ? pages : [];
};

/** Whether `query` reads no page the engine follows on this connection. One it follows it names
 * itself when what the page shows changes, money among it, so a read again on another event
 * (financial.changed) skips it. */
export const unfollowed = (query: Query): boolean =>
  ![...following].some((page) => pagesOf(query).includes(page));

/** Follows what the engine says it follows: each page it names is followed, and its reads, held
 * ones too, are read again. The first naming on a connection joins a read already going (sent on
 * this connection, after what it names); a later one is a change, read one read at a time
 * (`readAgainOneAtATime`), so a burst of namings while a read goes reads once more after it lands.
 * A dropped connection follows nothing until the engine names its pages again. Returns the stop. */
export function followPages(engine: EngineClient, queries: QueryClient): () => void {
  const reads = new Map<ChangedPage, () => void>();
  const filters = (page: ChangedPage) => ({
    predicate: (query: Query) => pagesOf(query).includes(page),
    refetchType: "active" as const,
  });
  const readAgain = (page: ChangedPage): void => {
    let read = reads.get(page);
    if (!read) {
      read = readAgainOneAtATime(queries, filters(page));
      reads.set(page, read);
    }
    read();
  };
  const offEvent = engine.onProfileEvent("pages.changed", ({ payload: { pages } }) => {
    for (const page of pages) {
      if (following.has(page)) readAgain(page);
      else void invalidateHere(queries, filters(page), { cancelRefetch: false });
      following.add(page);
    }
  });
  disconnected = engine.state !== "open";
  const offState = engine.onState((state) => {
    disconnected = state !== "open";
    if (disconnected) following.clear();
  });
  return () => {
    offEvent();
    offState();
    following.clear();
    disconnected = false;
  };
}

/** Tracks `pages.changed` events from `engine` for all mounted followed queries. */
export function useFollowPages(engine: EngineClient, queries: QueryClient): void {
  useEffect(() => followPages(engine, queries), [engine, queries]);
}

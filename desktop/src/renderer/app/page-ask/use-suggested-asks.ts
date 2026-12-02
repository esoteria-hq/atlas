// What Atlas suggests asking on a page (`page.suggest`; .scratch/atlas-suggestions/spec.md,
// .scratch/personal-suggestions/spec.md), read on each visit: the asks a page gives when it has
// its own, else Atlas's from the page's lines and its subject. None while Atlas answers, when it
// can't, or when
// nothing on the page earns one: a page never falls back to a fixed list (the one example sentence
// on the Calendar, What Atlas did and Documents is the line's, not a suggestion: N1, page-asks.ts).
// A page skimmed past asks nothing: Atlas is asked once it has stayed open a moment, as each ask is
// a model call. What Atlas suggested last for the page is kept (the page copy) and shown at once,
// before the stay, and kept while its words change, until Atlas answers for the words it shows.
import { type QueryClient, type QueryKey, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { AskChip, PageRef } from "../../api/page-ask";
import { kept } from "../../api/page-copy";
import { useSources } from "../../api/sources";
import { after } from "../../lib/timers";

const NONE: readonly AskChip[] = [];
/** How long a page stays open before Atlas is asked; at once under test, where nothing skims. */
const STAYED_MS = import.meta.env.MODE === "test" ? 0 : 800;

export function useSuggestedAsks(
  page: PageRef,
  { given, enabled = true }: { given?: readonly AskChip[]; enabled?: boolean } = {},
): readonly AskChip[] {
  const { suggestAsks } = useSources();
  const queries = useQueryClient();
  const stayed = useStayed();
  const ofPage = [
    "page-suggest",
    page.kind,
    page.title,
    page.subject?.kind ?? null,
    page.subject?.id ?? null,
  ];
  const asked = useQuery({
    queryKey: [...ofPage, digest(page.lines)],
    queryFn: async ({ queryKey }) => {
      const asks = await (suggestAsks?.(page) ?? NONE);
      letOlderGo(queries, ofPage, queryKey);
      return asks;
    },
    ...kept,
    enabled: enabled && stayed && !given && !!suggestAsks,
    placeholderData: () => lastFor(queries, ofPage),
    // Asked again on each visit, as a fact they rest on may have changed since (a promise done):
    // the engine keeps them while their facts stand, so a visit with nothing changed costs no
    // model call. Within a visit they hold.
    staleTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  });
  // A read that failed keeps what Atlas suggested last for the page rather than clearing the line.
  const shown = asked.data ?? (asked.isError ? lastFor(queries, ofPage) : undefined);
  // Switched off, none: not even what another place on screen read for the same page.
  return given ?? (enabled ? shown : undefined) ?? NONE;
}

/** A short digest of what the page shows, the same for the same lines in every window. */
function digest(lines: readonly string[]): string {
  let hash = 0x811c9dc5;
  for (const char of lines.join("\n")) {
    hash ^= char.codePointAt(0) ?? 0;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(36);
}

/** What Atlas suggested last for the page, for any of its words. */
function lastFor(queries: QueryClient, ofPage: QueryKey): readonly AskChip[] | undefined {
  return queries
    .getQueriesData<readonly AskChip[]>({ queryKey: ofPage })
    .flatMap(([key, asks]) =>
      asks ? [{ asks, at: queries.getQueryState(key)?.dataUpdatedAt ?? 0 }] : [],
    )
    .sort((a, b) => b.at - a.at)[0]?.asks;
}

/** Lets go what Atlas suggested for the page's older words, here and in the page copy, once it has
 * answered for `current`: the copy keeps one answer a page. */
function letOlderGo(queries: QueryClient, ofPage: QueryKey, current: QueryKey): void {
  const answered = JSON.stringify(current);
  queries.removeQueries({
    queryKey: ofPage,
    predicate: (query) =>
      JSON.stringify(query.queryKey) !== answered && query.getObserversCount() === 0,
  });
}

/** Whether the page has stayed open `STAYED_MS`. */
function useStayed(): boolean {
  const [stayed, setStayed] = useState(STAYED_MS === 0);
  useEffect(() => {
    if (stayed) return;
    return after(STAYED_MS, () => setStayed(true));
  }, [stayed]);
  return stayed;
}

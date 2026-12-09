// What Atlas suggests asking on a page (`page.suggest`), read on each visit.
import { type QueryClient, type QueryKey, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useChatApi } from "../../api/chat-engine";
import type { AskChip, PageRef } from "../../api/page-ask";
import { kept } from "../../api/page-copy";
import { after } from "../../lib/timers";

const NONE: readonly AskChip[] = [];
const ASK_AFTER_STAYING_MS = import.meta.env.MODE === "test" ? 0 : 800;

export function useSuggestedAsks(
  page: PageRef,
  { given, enabled = true }: { given?: readonly AskChip[]; enabled?: boolean } = {},
): readonly AskChip[] {
  const { suggestAsks } = useChatApi();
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
    placeholderData: (_previous) => lastFor(queries, ofPage),
    staleTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  });
  const shown = asked.data ?? (asked.isError ? lastFor(queries, ofPage) : undefined);
  return given ?? (enabled ? shown : undefined) ?? NONE;
}

function digest(lines: readonly string[]): string {
  let hash = 0x811c9dc5;
  for (const char of lines.join("\n")) {
    hash ^= char.codePointAt(0) ?? 0;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(36);
}

function lastFor(queries: QueryClient, ofPage: QueryKey): readonly AskChip[] | undefined {
  return queries
    .getQueriesData<readonly AskChip[]>({ queryKey: ofPage })
    .flatMap(([key, asks]) =>
      asks ? [{ asks, at: queries.getQueryState(key)?.dataUpdatedAt ?? 0 }] : [],
    )
    .sort((a, b) => b.at - a.at)[0]?.asks;
}

function letOlderGo(queries: QueryClient, ofPage: QueryKey, current: QueryKey): void {
  const answered = JSON.stringify(current);
  queries.removeQueries({
    queryKey: ofPage,
    predicate: (query) =>
      JSON.stringify(query.queryKey) !== answered && query.getObserversCount() === 0,
  });
}

function useStayed(): boolean {
  const [stayed, setStayed] = useState(ASK_AFTER_STAYING_MS === 0);
  useEffect(() => {
    if (stayed) return undefined;
    return after(ASK_AFTER_STAYING_MS, () => setStayed(true));
  }, [stayed]);
  return stayed;
}

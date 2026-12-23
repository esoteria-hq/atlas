// The facts Atlas added to a picture that the user has said are right, kept on this computer so
// they aren't asked about again, in this version or the next.
import { type QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "../../api/page-copy";

const RIGHT_FACTS_KEY = ["picture-facts-right"] as const;
const KEEP_MOST = 500;

const rightFactsQuery = () =>
  queryOptions({
    queryKey: RIGHT_FACTS_KEY,
    queryFn: ({ client }): string[] => client.getQueryData<string[]>(RIGHT_FACTS_KEY) ?? [],
    ...kept,
    staleTime: Infinity,
  });

/** A picture's versions share their chat, so a fact is right for all of them. */
const factOf = (chat: string, line: string) => `${chat} ${line}`;

/** Those of `lines` the user hasn't said are right. */
export function useUnsettled(chat: string, lines: readonly string[]): readonly string[] {
  const right = useQuery(rightFactsQuery()).data ?? [];
  return lines.filter((line) => !right.includes(factOf(chat, line)));
}

export const sayRight = (queries: QueryClient, chat: string, lines: readonly string[]): void => {
  queries.setQueryData<string[]>(RIGHT_FACTS_KEY, (all = []) =>
    [...new Set([...lines.map((line) => factOf(chat, line)), ...all])].slice(0, KEEP_MOST),
  );
};

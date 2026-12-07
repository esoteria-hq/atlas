// The lists Atlas fills, as Sales' Lists shelf and the list view read them: `prospect_list.list`,
// kept by the page copy, and `prospect_list.rows` when a list opens. While Atlas fills a column of
// any list, both are read again every few seconds, so the work shows as it comes in.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { ProspectListView, ProspectRowView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

/** How often a list Atlas is filling is read again. */
export const FILLING_EVERY_MS = 5_000;

/** The most rows the list view reads: a list's most, as the engine holds it by default. */
export const ROWS_READ = 1_000;

export const isFilling = (list: Pick<ProspectListView, "columns">) =>
  list.columns.some((column) => column.filling);

export const prospectListsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["prospect-lists"] as const,
    queryFn: async (): Promise<ProspectListView[]> =>
      (await engine.request("prospect_list.list", {})).lists,
    ...kept,
    refetchOnWindowFocus: true,
    refetchInterval: (query) => (query.state.data?.some(isFilling) ? FILLING_EVERY_MS : false),
  });

export function useProspectLists(enabled = true) {
  return useQuery({ ...prospectListsQuery(useEngine()), enabled });
}

export interface ProspectRows {
  rows: ProspectRowView[];
  total: number;
}

export function useProspectRows(listId: string, filling: boolean) {
  const engine = useEngine();
  return useQuery({
    queryKey: ["prospect-rows", listId] as const,
    queryFn: async (): Promise<ProspectRows> =>
      engine.request("prospect_list.rows", { list_id: listId, limit: ROWS_READ }),
    refetchInterval: filling ? FILLING_EVERY_MS : false,
  });
}

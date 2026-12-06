// Atlas's open items as Operations' `Still open` draws them (`open_item.list`): read only while
// Operations is open, kept by the page copy, and read again as the page opens and when the window
// comes back to the front.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { OpenItemListResult, OpenItemView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

/** How many the board reads, the most a page holds: the table shows a few and opens the rest. */
export const OPEN_ITEM_ROWS = 50;

export const OPEN_ITEMS_KEY = ["open-items"] as const;

export interface OpenItems {
  items: OpenItemView[];
  total: number;
}

export const openItemsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: OPEN_ITEMS_KEY,
    queryFn: async (): Promise<OpenItems> => {
      const { items, total } = await engine.request("open_item.list", { limit: OPEN_ITEM_ROWS });
      return { items, total };
    },
    ...kept,
    refetchOnWindowFocus: true,
  });

export function useOpenItems(enabled: boolean) {
  return useQuery({ ...openItemsQuery(useEngine()), enabled });
}

/** The open items after the first `from`, page after page until the engine has no more: read only
 * once the user opens `All` on Still open, and not kept. */
export function useRestOfOpenItems(from: number, enabled: boolean) {
  const engine = useEngine();
  return useQuery({
    queryKey: [...OPEN_ITEMS_KEY, "rest", from],
    queryFn: async (): Promise<OpenItemView[]> => {
      const items: OpenItemView[] = [];
      let offset: number | null = from;
      while (offset !== null) {
        const page: OpenItemListResult = await engine.request("open_item.list", {
          limit: OPEN_ITEM_ROWS,
          offset,
        });
        items.push(...page.items);
        offset = page.next_offset;
      }
      return items;
    },
    enabled,
  });
}

// Auto Review's last 30 days as Settings → Auto-review shows them (`auto_review.numbers`), read
// each time the page opens.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const AUTO_REVIEW_NUMBERS_KEY = ["auto-review-numbers"] as const;

export const autoReviewNumbersQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: AUTO_REVIEW_NUMBERS_KEY,
    queryFn: () => engine.request("auto_review.numbers", {}),
    ...kept,
  });

export function useAutoReviewNumbers() {
  return useQuery(autoReviewNumbersQuery(useEngine()));
}

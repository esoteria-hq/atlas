// The user's Auto Review rules as Settings → Auto-review shows them, and each change the user makes
// there.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { AutoReviewSettings, RpcMethods } from "../../contract/generated";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const AUTO_REVIEW_KEY = ["auto-review"] as const;

export const autoReviewQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: AUTO_REVIEW_KEY,
    queryFn: () => engine.request("auto_review.read", {}),
    ...kept,
  });

export function useAutoReview() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.on("approval.update", ({ payload: { card } }) => {
        if (
          (card.kind === "rule.change" && card.status === "sent") ||
          (card.lifecycle.status === "dismissed" && card.lifecycle.allow_next_time === "saved") ||
          card.draft_rule_outcome === "added"
        )
          void queries.invalidateQueries({ queryKey: AUTO_REVIEW_KEY });
      }),
    [engine, queries],
  );
  return useQuery(autoReviewQuery(engine));
}

type AutoReviewChange =
  "auto_review.add_rule" | "auto_review.edit_rule" | "auto_review.remove_rule";

/** Sends one change and keeps what the engine answers; throws when it wasn't saved. */
export function useAutoReviewChange() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async <M extends AutoReviewChange>(method: M, params: RpcMethods[M]["params"]) => {
    const settings = await engine.once(method, params);
    if (settings instanceof AlreadyDone) return;
    queries.setQueryData<AutoReviewSettings>(AUTO_REVIEW_KEY, settings);
  };
}

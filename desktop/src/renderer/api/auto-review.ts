// The user's Auto Review rules as Settings → Auto-review shows them (`auto_review.read`; Auto
// Review itself is always on), and each change the user makes there (`auto_review.add_rule`,
// `edit_rule`, `remove_rule`): each answers both lists as the engine now keeps them, which
// replace what the window holds. An "Add rule?" card pressed in a chat changes them too, and so do
// an expired card's Always allow next time and a draft's Allow these recipients once its Send went:
// the lists are read again once it went or saved, so an open Settings shows the rule at once (a
// closed one reads them on opening).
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
          card.allow_next_time === "saved" ||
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
    // Done before, its answer gone: every page reads again (`onLanded`).
    if (settings instanceof AlreadyDone) return;
    queries.setQueryData<AutoReviewSettings>(AUTO_REVIEW_KEY, settings);
  };
}

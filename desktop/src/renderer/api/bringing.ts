// Settings › What Atlas brings you, as the engine serves it; each change answers the whole page.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import type { BringingPage, RpcMethods } from "../../contract/generated";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const BRINGING_KEY = ["bringing"] as const;

export type BringingLevel = BringingPage["level"];
export type WritingHours = NonNullable<BringingPage["hours"]>;
export type DecisionProvider = BringingPage["decision"]["provider"];
export type WebhookMode = BringingPage["webhooks"]["mode"];

const bringingQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: BRINGING_KEY,
    queryFn: () => engine.request("bringing.read", {}),
    ...kept,
  });

export function useBringing() {
  return useQuery(bringingQuery(useEngine()));
}

type Change =
  | "bringing.set_level"
  | "bringing.set_card_valuation"
  | "bringing.set_automated_alerts"
  | "bringing.set_writing_first"
  | "bringing.add_check"
  | "bringing.remove_check"
  | "bringing.remove_lesson"
  | "bringing.correct_lesson"
  | "bringing.undo"
  | "bringing.set_decision"
  | "bringing.set_webhooks";

/** Makes one change and keeps the page as the engine answers (read again when it was made before
 * and its answer is gone); throws when it wasn't made. */
export function useBringingChange() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async <M extends Change>(method: M, params: RpcMethods[M]["params"]): Promise<void> => {
    const page = await engine.once(method, params);
    if (page instanceof AlreadyDone)
      await queries.invalidateQueries({ queryKey: BRINGING_KEY, exact: true });
    else queries.setQueryData<BringingPage>(BRINGING_KEY, page);
  };
}

// Settings › Models › Decision over `/ws`.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  DecisionChooseParams,
  DecisionRemoveKeyParams,
  DecisionView,
} from "../../contract/generated";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

const DECISION_KEY = ["decision"] as const;

const decisionQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: DECISION_KEY,
    queryFn: () => engine.request("decision.get", {}),
    staleTime: 10_000,
  });

export function useDecision() {
  return useQuery(decisionQuery(useEngine()));
}

/** Mutations for choosing a decision model or removing a saved decision provider key. */
export function useDecisionActions() {
  const engine = useEngine();
  const queries = useQueryClient();

  const apply = async (next: DecisionView | AlreadyDone): Promise<DecisionView | null> => {
    if (next instanceof AlreadyDone) {
      await queries.invalidateQueries({ queryKey: DECISION_KEY, exact: true });
      return null;
    }
    queries.setQueryData<DecisionView>(DECISION_KEY, next);
    return next;
  };

  return {
    choose: async (params: Omit<DecisionChooseParams, "request_key">) =>
      apply(await engine.once("decision.choose", params)),
    removeKey: async (params: Omit<DecisionRemoveKeyParams, "request_key">) =>
      apply(await engine.once("decision.remove_key", params)),
  };
}

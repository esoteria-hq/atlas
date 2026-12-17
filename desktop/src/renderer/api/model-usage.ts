// The composer's live model usage (`model_key.usage`): the subscription's quota windows as the
// provider last reported them, and the tokens and spend Atlas recorded today, this week and in this
// chat. Read again as each reply or coding job finishes. And the composer's own model and effort
// changes, on the same engine calls as Settings › Models.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { ReasoningEffort } from "../../contract/generated";
import { useEngine } from "./engine-context";
import { MODEL_KEY, modelKeyQuery } from "./model-key";

export const MODEL_USAGE_KEY = (sessionId: string | null) => ["model-usage", sessionId] as const;

/** The events after which usage has moved: a reply done, a coding job's card. */
const USAGE_MOVES: ReadonlySet<string> = new Set(["message.complete", "coding_job.card"]);

export function useModelUsage(sessionId: string | null = null) {
  const engine = useEngine();
  const queries = useQueryClient();
  // Subscribes to the engine's events, which live outside React, to read usage again.
  useEffect(() => {
    if (typeof engine.onEvent !== "function") return;
    return engine.onEvent((event) => {
      if (USAGE_MOVES.has(event.type))
        void queries.invalidateQueries({ queryKey: ["model-usage"] });
    });
  }, [engine, queries]);
  return useQuery({
    queryKey: MODEL_USAGE_KEY(sessionId),
    queryFn: () => engine.request("model_key.usage", { session_id: sessionId }),
    staleTime: 30_000,
  });
}

/** Changes the effort or model the next replies use, then reads the model and usage again. */
export function useModelEffortActions() {
  const engine = useEngine();
  const queries = useQueryClient();
  const refresh = async () => {
    await Promise.all([
      queries.invalidateQueries({ queryKey: MODEL_KEY }),
      queries.invalidateQueries({ queryKey: ["model-usage"] }),
    ]);
  };
  const setEffort = async (effort: ReasoningEffort): Promise<void> => {
    await engine.once("model_key.set_effort", { effort });
    await refresh();
  };
  const switchModel = async (model: string): Promise<void> => {
    const view = await queries.fetchQuery(modelKeyQuery(engine));
    if (view.use === "claude-subscription" || view.use === "chatgpt-subscription") {
      const name =
        view.subscription?.name ?? (view.use === "claude-subscription" ? "claude" : "chatgpt");
      await engine.once("model_key.use_subscription", { name, model });
    } else if (view.use === "own-key" && view.provider) {
      await engine.once("model_key.save", {
        provider: view.provider,
        model,
        key: null,
        ...(view.address ? { address: view.address } : {}),
      });
    } else {
      throw new Error("Choose the model in Settings › Models.");
    }
    await refresh();
  };
  return { setEffort, switchModel };
}

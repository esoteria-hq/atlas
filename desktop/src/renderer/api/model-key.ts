// Settings › Model's read: whose key the model calls go out on; the key itself never reaches this
// computer.
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const MODEL_KEY = ["model_key"] as const;

export const modelKeyQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: MODEL_KEY, queryFn: () => engine.request("model_key.get", {}) });

// Settings › Model's read: whose key the profile's model calls go out on, the saved key's provider
// and model, and the providers a key can be brought to (`model_key.get`). It says whether a key is
// saved and never holds the key itself, which stays on the server and never reaches this computer.
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const MODEL_KEY = ["model_key"] as const;

export const modelKeyQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: MODEL_KEY, queryFn: () => engine.request("model_key.get", {}) });

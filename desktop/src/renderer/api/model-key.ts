// Settings › Model's reads: whose key the profile's model calls go out on, the saved key's provider
// and model, and the providers a key can be brought to (`model_key.get`); and the models a
// provider serves to the user's key that Atlas can run (`model_key.models`). Neither answer holds
// the key, which stays on the server: one the user types goes to the engine for that read alone,
// and never into a query's key.
import { queryOptions } from "@tanstack/react-query";
import type { ModelProviderName } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";

export const MODEL_KEY = ["model_key"] as const;

export const modelKeyQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: MODEL_KEY, queryFn: () => engine.request("model_key.get", {}) });

/** What the model list was last asked with: the key typed (empty: the one saved for the
 * provider), the model server's address, and `asked`, which counts the asks, so a new key is read
 * again while the query's key never holds it. */
export type ModelsAsked = { key: string; address: string; asked: number };

/** The models to choose from for `provider`; for the user's own model server (`server`), only once
 * an address is typed. */
export const modelListQuery = (
  engine: EngineClient,
  provider: ModelProviderName,
  { key, address, asked }: ModelsAsked,
  server: boolean,
) =>
  queryOptions({
    queryKey: ["model_key.models", provider, server ? address : "", asked] as const,
    queryFn: () =>
      engine.request("model_key.models", {
        provider,
        key: key || null,
        ...(server ? { address } : {}),
      }),
    enabled: !server || address !== "",
    staleTime: 5 * 60_000,
  });

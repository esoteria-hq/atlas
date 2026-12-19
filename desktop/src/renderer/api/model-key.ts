// Settings › Language's reads: whose key the profile's model calls go out on, the saved key's
// provider and model, and the providers a key can be brought to (`model_key.get`); and the models a
// provider serves to the user's key that Atlas can run (`model_key.models`). Neither answer holds
// the key, which stays on the server: one the user types goes to the engine for that read alone,
// and never into a query's key.
// And whether the user's own Claude Code and Codex are on the engine's computer, and the accounts
// they are signed in to (`model_key.programs`), for Which AI and Settings › Language.
import { queryOptions } from "@tanstack/react-query";
import type { ModelProviderName } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";

export const MODEL_KEY = ["model_key"] as const;

export const modelKeyQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: MODEL_KEY, queryFn: () => engine.request("model_key.get", {}) });

/** What the model list was last asked with: the key typed (empty: the one saved for the
 * provider), the model server's address, and `asked`, which counts the asks, so a new key is read
 * again while the query's key never holds it. */
export type ModelsAsked = { key: string; address: string; asked: number; refresh?: boolean };

/** The models to choose from for `provider`; for the user's own model server (`server`), only once
 * an address is typed. An answer is kept only while the form that asked is open: its `asked`
 * counts from 0 again in the next one, where the saved key may differ. */
export const modelListQuery = ({
  engine,
  provider,
  asked: { key, address, asked, refresh },
  server,
}: {
  engine: EngineClient;
  provider: ModelProviderName;
  asked: ModelsAsked;
  server: boolean;
}) =>
  queryOptions({
    queryKey: ["model_key.models", provider, server ? address : "", asked] as const,
    queryFn: () =>
      engine.request("model_key.models", {
        provider,
        key: key || null,
        ...(server ? { address } : {}),
        ...(refresh ? { refresh: true } : {}),
      }),
    enabled: !server || address !== "",
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });

export const PROGRAMS = ["model_key.programs"] as const;

/** Claude Code and Codex on the engine's computer, each with the account it is signed in to and
 * the one it keeps for Atlas alone, as the program says them. */
export const programsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: PROGRAMS,
    queryFn: () => engine.request("model_key.programs", {}),
  });

export const LOCAL_SERVERS = ["model_key.local_servers"] as const;

/** Local model servers (Ollama, LM Studio) detected on standard loopback ports on self-hosted
 * Atlas. */
export const localServersQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: LOCAL_SERVERS,
    queryFn: () => engine.request("model_key.local_servers", {}),
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });

export const PROFILE_COSTS = ["profile-costs"] as const;

/** Profile-wide recorded model spend and token totals (`cost.read` with empty params). */
export const profileCostsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: PROFILE_COSTS,
    queryFn: () => engine.request("cost.read", {}),
  });

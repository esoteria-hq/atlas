// Settings › Vault's reads, never `kept`: the Vault keeps them sealed on the server, off this
// computer's disk.
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";

export const VAULT_KEY = ["vault"] as const;
export const SECRETS_KEY = ["secrets"] as const;

export const vaultQuery = (sources: AtlasSources) =>
  queryOptions({ queryKey: VAULT_KEY, queryFn: () => sources.vaultEntries() });

export const secretsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SECRETS_KEY,
    queryFn: async () => (await engine.request("secret.list", {})).secrets,
  });

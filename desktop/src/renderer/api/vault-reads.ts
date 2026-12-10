// Settings › Vault's reads, never `kept`: the Vault keeps them sealed on the server, off this
// computer's disk.
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import type { VaultSources } from "./engine-vault";

export const VAULT_KEY = ["vault"] as const;
export const VAULT_STATUS_KEY = ["vault", "status"] as const;
export const SECRETS_KEY = ["secrets"] as const;

export const vaultQuery = (api: Pick<VaultSources, "vaultEntries">) =>
  queryOptions({ queryKey: VAULT_KEY, queryFn: () => api.vaultEntries() });

export const vaultStatusQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: VAULT_STATUS_KEY,
    queryFn: () => engine.request("vault.status", {}),
  });

export const secretsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SECRETS_KEY,
    queryFn: async () => (await engine.request("secret.list", {})).secrets,
  });

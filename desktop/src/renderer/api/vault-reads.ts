// Settings › Vault's reads: the user's saved logins and details (`vault.list`) and their command
// secrets by name (`secret.list`). Never `kept`: the Vault keeps them sealed on the server, so they
// stay off this computer's disk; the window reads them ahead while it is open instead
// (app/page-reads.ts), so the page draws at once (live 2026-11-07 it drew grey lines first).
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

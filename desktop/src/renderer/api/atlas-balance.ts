// The user's Atlas balance as Settings → Account shows it: what is available, what holds set aside,
// and
// every entry, newest first. Null where this Atlas keeps no balance.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { AtlasBalance } from "../../contract/generated";
import { useAccountApi } from "./engine-account";
import { kept } from "./page-copy";
import type { AccountApi } from "./settings";

export type { AtlasBalance };

export const ATLAS_BALANCE_KEY = ["atlas-balance"] as const;

export function useAtlasBalance() {
  return useQuery(atlasBalanceQuery(useAccountApi()));
}

export const atlasBalanceQuery = (sources: Pick<AccountApi, "atlasBalance">) =>
  queryOptions({ queryKey: ATLAS_BALANCE_KEY, queryFn: () => sources.atlasBalance(), ...kept });

// The user's Atlas balance as Settings → Account shows it: what is available, what holds set aside,
// and
// every entry, newest first. Null where this Atlas keeps no balance.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { AtlasBalance } from "../../contract/generated";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

export type { AtlasBalance };

export const ATLAS_BALANCE_KEY = ["atlas-balance"] as const;

export function useAtlasBalance() {
  return useQuery(atlasBalanceQuery(useSources()));
}

export const atlasBalanceQuery = (sources: Pick<AtlasSources, "atlasBalance">) =>
  queryOptions({ queryKey: ATLAS_BALANCE_KEY, queryFn: () => sources.atlasBalance(), ...kept });

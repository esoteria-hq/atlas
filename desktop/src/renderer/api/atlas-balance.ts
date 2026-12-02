// The rep's Atlas balance as Settings → Account shows it (`balance.read`): what is available for
// the work Atlas supplies itself, what open holds set aside, and every entry (the testing grant,
// and each Sales quote's hold, charges and release), the newest first. Null where this Atlas keeps
// no balance.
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

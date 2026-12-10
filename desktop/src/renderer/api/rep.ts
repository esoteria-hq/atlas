// The user as the main window names them: Home's greeting, the rail's account chip and Settings'
// Account.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useAccountApi } from "./engine-account";
import { kept } from "./page-copy";
import type { AccountApi } from "./settings";

/** The user as the main window shows them. */
export interface /* allow-word: rep */ Rep {
  /** Their full name, as their sign-in has it; null when nothing names them. */
  name: string | null;
  /** Every address that is them (each connected account's), lowercase: a meeting's guests leave
   * these out. */
  addresses: readonly string[];
}

/** The user's read, for a rename to read again. */
export const REP_KEY = ["rep"] as const;

export function useRep() {
  return useQuery(repQuery(useAccountApi()));
}

export const repQuery = (sources: Pick<AccountApi, "rep">) =>
  queryOptions({ queryKey: REP_KEY, queryFn: () => sources.rep(), ...kept });
